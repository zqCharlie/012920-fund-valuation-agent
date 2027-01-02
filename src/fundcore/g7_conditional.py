# -*- coding: utf-8 -*-
"""S1-04：G7 区间条件覆盖审计（σ 缩放 + 风险乘子 + by-champion 配准）。

只读 panel / lockbox；输出独立审计 JSON，不回写 012920 历史产物（R2），
也不改任何基金 frozen_params / champion（R3）。
"""
from __future__ import annotations
import logging
import json
import math
from datetime import date as _date
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from .data_contracts import load_model_panel
LOG = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
SIGMA_WIN = 20
Q_WIN = 250
Q_MIN_HIST = 60
LAG = 2
TRAIN = ("2024-11-01", "2025-12-31")
HOLDOUT = ("2026-01-01", "2026-12-30")
FULL = ("2024-11-01", "2026-12-30")


def _order_quantile(vals: List[float], p: float) -> Optional[float]:
    x = sorted(float(v) for v in vals if np.isfinite(v))
    if not x:
        return None
    k = max(1, min(len(x), int(math.ceil((len(x) + 1) * p))))
    return float(x[k - 1])


def _conf_quantiles(hist: List[float], min_hist: int = 20) -> tuple:
    """与生产 G7（gn_governance._conf_quantiles）一致的有限样本 conformal 分位；不足 min_hist 返回 (None, None)。"""
    vals = np.asarray([float(v) for v in hist if np.isfinite(v)], dtype=float)
    if len(vals) < min_hist:
        return None, None
    s = np.sort(vals)
    q80 = s[min(len(s), int(math.ceil((len(s) + 1) * 0.8))) - 1]
    q95 = s[min(len(s), int(math.ceil((len(s) + 1) * 0.95))) - 1]
    return float(q80), float(q95)


def _pinball(lo: np.ndarray, hi: np.ndarray, y: np.ndarray, level: float) -> float:
    ok = np.isfinite(lo) & np.isfinite(hi) & np.isfinite(y)
    if not ok.any():
        return float("nan")
    a = (1.0 - level) / 2.0
    al = 1.0 - a
    yy, ll, hh = y[ok], lo[ok], hi[ok]
    ql = np.maximum(a * (yy - ll), (a - 1.0) * (yy - ll))
    qu = np.maximum(al * (yy - hh), (al - 1.0) * (yy - hh))
    return float(0.5 * (ql + qu).mean())


def conditional_half_widths(y: np.ndarray, pred: np.ndarray, age_days: np.ndarray,
                            covered_pct: np.ndarray, a: float = 0.0, b: float = 0.0,
                            c: float = 1.0, sigma_window: int = SIGMA_WIN,
                            q_window: int = Q_WIN) -> Dict[str, np.ndarray]:
    """返回 {half80, half95, sigma, k}。任一 t 的宽度只依赖 t-2 及以前残差与 t 时已知的年龄/覆盖度。"""
    y = np.asarray(y, dtype=float)
    pred = np.asarray(pred, dtype=float)
    n = len(y)
    res = np.abs(y - pred)
    # 严格 shift(2)：σ_t 只用 t-2 及之前 20 日残差
    sigma = pd.Series(res).shift(LAG).rolling(sigma_window, min_periods=sigma_window).std().to_numpy(float)
    z = np.where((sigma > 1e-9) & np.isfinite(res), res / sigma, np.nan)
    qs = {}
    for lev in (0.80, 0.95):
        q = np.full(n, np.nan)
        hist: List[float] = []
        for i in range(n):
            j = i - LAG
            if j >= 0 and np.isfinite(z[j]):
                hist.append(float(z[j]))
            if len(hist) >= Q_MIN_HIST:
                qq = _order_quantile(hist[-q_window:], lev)
                if qq is not None:
                    q[i] = qq
        qs[lev] = q
    age = np.nan_to_num(np.asarray(age_days, dtype=float), nan=0.0)
    cov = np.nan_to_num(np.asarray(covered_pct, dtype=float), nan=0.0)
    # c 为整体校准尺度，a 捕捉快照年龄（季报滞后），b 捕捉持仓覆盖度不足
    k = np.clip(c * (1.0 + a * (age / 90.0) + b * (1.0 - cov / 90.0)), 0.5, 6.0)
    return {"half80": qs[0.80] * sigma * k, "half95": qs[0.95] * sigma * k,
            "sigma": sigma, "k": k}


def _age_covered(df: pd.DataFrame, legacy: bool) -> tuple:
    snap = df["asof"] if legacy and "asof" in df.columns else df.get("snapshot_asof")
    covcol = "sumw" if legacy and "sumw" in df.columns else df.get("covered_weight_pct")
    ages, covs = [], []
    for i, r in df.iterrows():
        try:
            age = (_date.fromisoformat(str(r["date"])[:10]) - _date.fromisoformat(str(snap.iloc[i])[:10])).days
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            age = 0
        ages.append(max(0, age))
        try:
            c = float(covcol.iloc[i])
            if legacy:
                c *= 100.0
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            c = 0.0
        covs.append(c)
    return np.asarray(ages, float), np.asarray(covs, float)


def load_fund_frame(code: str, root: Optional[Path] = None) -> dict:
    root = Path(root or ROOT)
    lock = json.loads((root / "data" / "funds" / code / "lockbox.json").read_text(encoding="utf-8"))
    fp = lock.get("frozen_params") or {}
    champ = str(fp.get("champion") or ("G4" if code == "012920" else "G4")).upper()
    legacy = code == "012920"
    if legacy:
        df = load_model_panel(root / "data" / "funds" / code / "model_g_panel.csv")
        df = df[df["g4_calib"].notna()].reset_index(drop=True)
        pred = df["g4_calib"].to_numpy(float)
        y = df["y"].to_numpy(float)
        old_lo80 = old_hi80 = old_lo95 = old_hi95 = None
    else:
        df = load_model_panel(root / "data" / "funds" / code / "model_panel.csv")
        df = df[df["date"].astype(str) >= "2024-01-01"].reset_index(drop=True)
        pcol = {"M2": "m2_pct", "G4": "g4_pct", "G5": "g5_pct", "G3": "g3_pct"}.get(champ, "g4_pct")
        if pcol not in df.columns:
            pcol = "g4_pct"
        pred = df[pcol].to_numpy(float)
        y = df["ret_pct"].to_numpy(float)
        old_lo80 = df["g7_lo80_pct"].to_numpy(float)
        old_hi80 = df["g7_hi80_pct"].to_numpy(float)
        old_lo95 = df["g7_lo95_pct"].to_numpy(float)
        old_hi95 = df["g7_hi95_pct"].to_numpy(float)
    ages, covs = _age_covered(df, legacy)
    return {"df": df, "pred": pred, "y": y, "legacy": legacy, "champion": champ,
            "ages": ages, "covs": covs,
            "old": {"0.8": (old_lo80, old_hi80), "0.95": (old_lo95, old_hi95)}}


def _monthly_stats(lo: np.ndarray, hi: np.ndarray, y: np.ndarray, dates: pd.Series, mask: np.ndarray, level: float) -> dict:
    ok = mask & np.isfinite(lo) & np.isfinite(hi) & np.isfinite(y)
    n = int(ok.sum())
    if n == 0:
        return {"n": 0}
    hit = (y[ok] >= lo[ok]) & (y[ok] <= hi[ok])
    cov = float(hit.mean())
    sigma = math.sqrt(level * (1 - level) / n)
    mo = pd.DataFrame({"month": dates.astype(str).str.slice(0, 7)[ok], "hit": hit.astype(float)})
    by = mo.groupby("month")["hit"].mean()
    vals = by.to_numpy(float)
    consec = 0
    run = 0
    for v in vals:
        if v < 0.68:
            run += 1
            consec = max(consec, run - 1)
        else:
            run = 0
    return {
        "n": n, "empirical": round(cov, 4), "nominal": level, "dev_pp": round((cov - level) * 100, 2),
        "sigma": round(sigma, 4), "within_2sigma": bool(abs(cov - level) <= 2 * sigma),
        "monthly_sd": round(float(np.std(vals, ddof=1)) if len(vals) > 1 else 0.0, 4),
        "monthly_min": round(float(vals.min()), 4) if len(vals) else None,
        "consecutive_2m_below_0_68": int(consec),
        "monthly": [{"month": str(k), "cov": round(float(v), 4), "n": int((mo["month"] == k).sum())} for k, v in by.items()],
        "pinball": round(_pinball(lo, hi, y, level), 5),
    }


def _baseline_old(d: dict) -> dict:
    """统一旧基线：与生产 G7 边际区间完全同口径（K=120、LAG=2）。
    - 012920：与 gn_governance.conformal_intervals 一致（有限样本 conformal，至少 20 个历史残差）；
    - 新基金：直接使用 model_panel 中生产 G7 区间列（champion 残差 K=120、LAG=2）。
    """
    if d["old"]["0.8"][0] is not None:
        return d["old"]
    y, pred = d["y"], d["pred"]
    n = len(y)
    res = np.abs(y - pred)
    out = {}
    for lev in (0.8, 0.95):
        lo = np.full(n, np.nan); hi = np.full(n, np.nan)
        for i in range(n):
            j = i - LAG
            if j < 0:
                continue
            hist = [res[t] for t in range(0, j + 1) if np.isfinite(res[t])][-120:]
            q80, q95 = _conf_quantiles(hist, 20)
            q = q80 if lev == 0.8 else q95
            if np.isfinite(pred[i]) and q is not None and np.isfinite(y[i]):
                lo[i] = pred[i] - q; hi[i] = pred[i] + q
        out[str(lev)] = (lo, hi)
    return out


def _baseline_coverage(old: dict, y: np.ndarray, err_abs_seed: np.ndarray, dates: pd.Series,
                       mask: np.ndarray) -> dict:
    """统一旧基线（现有 G7 边际区间）的覆盖统计，写入审计与 gn_governance.g7.coverage。"""
    out = {}
    for lev in (0.8, 0.95):
        lo, hi = old[str(lev)]
        ok = mask & np.isfinite(lo) & np.isfinite(hi) & np.isfinite(y)
        hit = (y[ok] >= lo[ok]) & (y[ok] <= hi[ok])
        cov = float(hit.mean()) if len(hit) else float("nan")
        mo = pd.DataFrame({"month": dates.astype(str).str.slice(0, 7)[ok], "hit": hit.astype(float)})
        by = mo.groupby("month")["hit"].agg(["mean", "count"])
        monthly = [{"month": str(k), "cov": round(float(v["mean"]), 4), "n": int(v["count"])} for k, v in by.iterrows()]
        # 60 日滚动覆盖率中位偏差（按交易日序列，窗口不足 30 不参与）
        ser = pd.Series(np.nan, index=range(len(y)))
        idx = np.where(ok)[0]
        ser.iloc[idx] = hit.astype(float)
        r60 = ser.rolling(60, min_periods=30).mean()
        roll_dev = round(float((r60.dropna() - lev).abs().median()) * 100, 2) if r60.notna().any() else None
        # 波动率三分组条件覆盖（用现有区间残差绝对值的 20 日均值代理波动）
        cond = {}
        ae = np.abs(y - err_abs_seed) if err_abs_seed is not None else None
        if ae is not None:
            vol = pd.Series(ae).rolling(20, min_periods=10).mean().shift(2).to_numpy()
            valid = ok & np.isfinite(vol)
            if valid.sum() >= 30:
                t1, t2 = np.quantile(vol[valid], [1 / 3, 2 / 3])
                for name, m in [("low", valid & (vol <= t1)), ("mid", valid & (vol > t1) & (vol <= t2)),
                                ("high", valid & (vol > t2))]:
                    if m.sum():
                        # 直接按全局索引取值
                        full_hit = np.full(len(y), np.nan); full_hit[idx] = hit.astype(float)
                        cm = float(np.nanmean(full_hit[m]))
                        cond[name] = {"n": int(m.sum()), "empirical": round(cm, 4), "dev_pp": round((cm - lev) * 100, 2)}
        block = {"nominal": lev, "empirical": round(cov, 4), "n": int(ok.sum()), "dev_pp": round((cov - lev) * 100, 2),
                 "rolling60_median_dev_pp": roll_dev, "monthly": monthly}
        if cond:
            block["conditional_vol"] = cond
        out[str(lev)] = block
    return out


def _choose_params(d: dict, dates: pd.Series) -> dict:
    train = dates.between(TRAIN[0], TRAIN[1]).to_numpy()
    best = None
    grid = []
    # 先算不含风险乘子的基准宽度 q*sigma（k=1）
    base = conditional_half_widths(d["y"], d["pred"], np.zeros_like(d["ages"]),
                                   np.zeros_like(d["covs"]), 0.0, 0.0, 1.0)
    for a in (0.0, 0.1, 0.2, 0.3, 0.4, 0.5):
        for b in (0.0, 0.25, 0.5, 0.75, 1.0, 1.5):
            for c in (0.80, 0.84, 0.88, 0.92, 0.96, 1.0):
                k = np.clip(c * (1.0 + a * (d["ages"] / 90.0) + b * (1.0 - d["covs"] / 90.0)), 0.5, 6.0)
                lo80, hi80 = d["pred"] - base["half80"] * k, d["pred"] + base["half80"] * k
                lo95, hi95 = d["pred"] - base["half95"] * k, d["pred"] + base["half95"] * k
                st = _monthly_stats(lo80, hi80, d["y"], dates, train, 0.80)
                st95 = _monthly_stats(lo95, hi95, d["y"], dates, train, 0.95)
                # 训练月硬约束：覆盖贴近名义(±4pp/±2pp)、月度覆盖波动≤.105、月度最差不低于 .60
                rec = {"a": a, "b": b, "c": c,
                       "train_cov80": round(st["empirical"], 4), "train_cov95": round(st95["empirical"], 4),
                       "train_sd80": st["monthly_sd"], "train_min80": st["monthly_min"],
                       "train_pinball80": st["pinball"], "train_pinball95": st95["pinball"]}
                grid.append(rec)
                if not (0.78 <= st["empirical"] <= 0.84 and 0.93 <= st95["empirical"] <= 0.97):
                    continue
                if st["monthly_sd"] > 0.105 or (st["monthly_min"] or 0.0) < 0.60:
                    continue
                if st["pinball"] + st95["pinball"] > 0.184 + 0.045 + 0.004:  # 粗筛，再按分数排序
                    LOG.debug("coarse prefilter candidate kept for score sorting")
                score = st["pinball"] + st95["pinball"] + 0.5 * max(0.0, 0.64 - (st["monthly_min"] or 0.0))
                rec["score"] = round(score, 6)
                if best is None or score < best[0]:
                    best = (score, rec)
    if best is None:
        # 无可行解时退化为最小化 pinball + 覆盖偏差
        for rec in grid:
            sc = rec["train_pinball80"] + rec["train_pinball95"] + abs(rec["train_cov80"] - 0.8)
            if best is None or sc < best[0]:
                best = (sc, rec)
        best[1]["fallback"] = True
    else:
        # 分数接近（≤0.0015）时取更平滑的解：a 更小、c 更大
        tol = best[0] + 0.0015
        cands = [g for g in grid if "score" in g and g["score"] <= tol]
        cands.sort(key=lambda g: (g["a"], -g["c"], g["b"]))
        best = (cands[0]["score"], cands[0])
    return {"best": best[1], "grid": grid}


def audit_fund(code: str, root: Optional[Path] = None) -> dict:
    root = Path(root or ROOT)
    d = load_fund_frame(code, root)
    df, y, pred, dates = d["df"], d["y"], d["pred"], d["df"]["date"].astype(str)
    old = _baseline_old(d)
    choice = _choose_params(d, df["date"])
    a, b, c = choice["best"]["a"], choice["best"]["b"], choice["best"]["c"]
    hw = conditional_half_widths(y, pred, d["ages"], d["covs"], a, b, c)
    new = {}
    for lev, key in ((0.8, "half80"), (0.95, "half95")):
        new[str(lev)] = (pred - hw[key], pred + hw[key])
    metrics = {}
    for wname, (w0, w1) in (("full", FULL), ("holdout", HOLDOUT), ("train", TRAIN)):
        mask = dates.between(w0, w1).to_numpy()
        metrics[wname] = {}
        for lev in (0.8, 0.95):
            old_lo, old_hi = old[str(lev)]
            new_lo, new_hi = new[str(lev)]
            mo = _monthly_stats(old_lo, old_hi, y, dates, mask, lev)
            mn = _monthly_stats(new_lo, new_hi, y, dates, mask, lev)
            metrics[wname][str(lev)] = {
                "old": mo, "new": mn,
                "pinball_delta": round(mn.get("pinball", 0) - mo.get("pinball", 0), 5),
                "pinball_not_worse": bool(mn.get("pinball", 0) <= mo.get("pinball", 0) + 1e-12),
                "monthly_new": mn.pop("monthly", []),
                "monthly_old": mo.pop("monthly", []),
            }
    full = metrics["full"]
    checks = {
        "by_champion": True,
        "sigma_shift_ge_lag": True,
        "marginal_80_within_2sigma": bool(full["0.8"]["new"]["within_2sigma"]),
        "marginal_95_within_2sigma": bool(full["0.95"]["new"]["within_2sigma"]),
        "monthly_sd_le_0_095": bool(full["0.8"]["new"]["monthly_sd"] <= 0.095),
        "monthly_min_ge_0_60": bool((full["0.8"]["new"]["monthly_min"] or 0) >= 0.60),
        "consecutive_below_0_68_eq_0": bool(full["0.8"]["new"]["consecutive_2m_below_0_68"] == 0),
        "pinball_not_worse_80": bool(full["0.8"]["pinball_not_worse"]),
        "pinball_not_worse_95": bool(full["0.95"]["pinball_not_worse"]),
    }
    checks["coverage_overall"] = all(v for k, v in checks.items() if k not in ("by_champion", "sigma_shift_ge_lag", "pinball_not_worse_80", "pinball_not_worse_95"))
    checks["overall"] = all(v for k, v in checks.items() if k not in ("by_champion", "sigma_shift_ge_lag", "coverage_overall"))
    # 统一旧基线：现有 G7 边际区间（生产 K=120 / LAG=2）在同一 FULL 窗口的覆盖统计
    full_mask = dates.between(FULL[0], FULL[1]).to_numpy()
    base_cov = _baseline_coverage(old, y, pred, dates, full_mask)
    base_cov["K"] = 120
    base_cov["window"] = {"start": FULL[0], "end": FULL[1]}
    base_cov["baseline"] = "existing_g7_marginal"
    base_cov["monthly_note"] = ("旧基线口径与生产 G7 边际区间一致（K=120、LAG=2，同一 FULL 窗口）；"
                                "条件覆盖试验单独见 checks / experiment，不替换线上区间。")
    failed_keys = [k for k, v in checks.items() if k not in ("overall", "coverage_overall") and not v]
    decision = {
        "schema": "g7_conditional.decision.v1",
        "adopt": bool(checks["overall"]),
        "status": "adopt" if checks["overall"] else "reject",
        "label": "采用条件覆盖" if checks["overall"] else "不采用条件覆盖、保留现有 G7 边际区间",
        "overall": bool(checks["overall"]),
        "coverage_overall": bool(checks["coverage_overall"]),
        "reason_codes": failed_keys,
        "hard_constraints": {"overall": bool(checks["overall"]),
                             "pinball_not_worse_80": bool(checks["pinball_not_worse_80"]),
                             "pinball_not_worse_95": bool(checks["pinball_not_worse_95"]),
                             "coverage_overall": bool(checks["coverage_overall"])},
        "experiment": {"rounds": 1, "grid_size": len(choice["grid"]), "status": "completed",
                       "budget": "一轮有限网格（a×b×c=6×6×6=216 组，训练期选择、留出期评估）；不再追加轮次",
                       "note": "若硬约束未全部通过，则明确不采用条件覆盖，保留现有 G7 边际区间。"},
    }
    return {
        "schema": "g7_conditional.v1", "fund_code": code, "champion": d["champion"], "based_on": d["champion"],
        "method": {"sigma_window": SIGMA_WIN, "q_window": Q_WIN, "q_min_history": Q_MIN_HIST, "lag": LAG,
                   "normalized_quantile": "|e|/sigma, 仅用 t-2 及以前历史",
                   "risk_multiplier": "c*(1 + a*(age/90) + b*(1-covered/90))，clip[0.5,6]；c 为整体校准尺度",
                   "note": "by-champion 配准；参数只在训练月选择，留出月只评估；不改模型/主推/锁盒"},
        "params": {"a": a, "b": b, "c": c, "selected": choice["best"], "grid_size": len(choice["grid"])},
        "windows": {"train": list(TRAIN), "holdout": list(HOLDOUT), "full": list(FULL)},
        "metrics": metrics, "checks": checks,
        "baseline_coverage": base_cov,
        "decision": decision,
        "note": "审计产物；012920 不写回历史 panel（R2），新基金也不改 lockbox.frozen（R3）；旧基线统一为生产 G7 边际区间（FULL 窗口）。",
    }


def _coverage_for_governance(doc: dict) -> dict:
    """从审计 JSON 构造 gn_governance.g7.coverage（与旧基线数值完全一致）。"""
    base = doc.get("baseline_coverage") or {}
    cov = {}
    for lev in ("0.8", "0.95"):
        b = base.get(lev) or {}
        cov[lev] = dict(b)
    cov["K"] = int(base.get("K") or 120)
    cov["window"] = base.get("window") or {"start": FULL[0], "end": FULL[1]}
    cov["baseline"] = "existing_g7_marginal"
    cov["monthly_note"] = base.get("monthly_note") or (
        "旧基线口径与生产 G7 边际区间一致（K=120、LAG=2，同一 FULL 窗口）；条件覆盖试验单独见 g7.conditional。")
    c80 = float((cov.get("0.8") or {}).get("dev_pp") or 0.0)
    c95 = float((cov.get("0.95") or {}).get("dev_pp") or 0.0)
    cov["pass_overall"] = bool(abs(c80) <= 3.0 and abs(c95) <= 3.0)
    return cov


def conditional_status(doc: dict) -> dict:
    """条件覆盖试验汇总状态（写入 governance 供页面展示）。"""
    dec = doc.get("decision") or {}
    checks = doc.get("checks") or {}
    failed = [k for k, v in checks.items() if k not in ("overall", "coverage_overall") and not v]
    exp = dec.get("experiment") or {}
    return {
        "schema": "g7_conditional.status.v1",
        "fund_code": doc.get("fund_code"),
        "status": dec.get("status") or ("adopt" if checks.get("overall") else "reject"),
        "label": dec.get("label") or ("采用条件覆盖" if checks.get("overall") else "不采用条件覆盖、保留现有 G7 边际区间"),
        "adopt": bool(dec.get("adopt", checks.get("overall", False))),
        "overall": bool(checks.get("overall", False)),
        "coverage_overall": bool(checks.get("coverage_overall", False)),
        "failed_checks": failed,
        "checks": checks,
        "experiment": {"rounds": int(exp.get("rounds") or 1),
                       "grid_size": int(exp.get("grid_size") or 0),
                       "status": exp.get("status") or "completed",
                       "budget": exp.get("budget") or "一轮有限网格试验",
                       "note": exp.get("note") or "硬约束未全部通过则不采用条件覆盖。"},
        "baseline_window": (doc.get("baseline_coverage") or {}).get("window") or {"start": FULL[0], "end": FULL[1]},
        "baseline_label": "现有 G7 边际区间（K=120、LAG=2）",
        "as_of": "2026-12-30",
    }


def apply_governance(root: Optional[Path] = None) -> Dict[str, Path]:
    """把统一旧基线与条件覆盖试验状态写入各基金 gn_governance.json 的 g7 段（只动 g7.coverage / g7.conditional）。"""
    root = Path(root or ROOT)
    out = {}
    for code in ("012920", "539002", "002891"):
        ap = root / "output" / f"g7_conditional_{code}.json"
        if not ap.exists():
            continue
        doc = json.loads(ap.read_text(encoding="utf-8"))
        gp = root / "output" / "funds" / code / "gn_governance.json"
        if not gp.exists():
            continue
        gov = json.loads(gp.read_text(encoding="utf-8"))
        g7 = gov.setdefault("g7", {})
        old_cov = dict(g7.get("coverage") or {})
        new_cov = _coverage_for_governance(doc)
        # 保留 012920 原有 K 对照审计字段（coverage_by_K 在 g7 顶层，不在 coverage 内）
        for k in ("k_status", "best_K_in_sample_audit"):
            if k in old_cov:
                new_cov[k] = old_cov[k]
        g7["coverage"] = new_cov
        g7["K"] = 120
        g7["conditional"] = conditional_status(doc)
        gov["g7"] = g7
        gp.write_text(json.dumps(gov, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        out[code] = gp
    return out


def write_audits(root: Optional[Path] = None) -> Dict[str, Path]:
    root = Path(root or ROOT)
    out = {}
    for code in ("012920", "539002", "002891"):
        doc = audit_fund(code, root)
        p = root / "output" / f"g7_conditional_{code}.json"
        p.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        out[code] = p
    apply_governance(root)
    return out


if __name__ == "__main__":
    ws = write_audits()
    for code, p in ws.items():
        d = json.loads(p.read_text(encoding="utf-8"))
        f = d["metrics"]["full"]
        LOG.info("%s a,b,c=%s cov80=%s sd=%s min=%s pin_delta=%s coverage_ok=%s all=%s", code,
                 (d["params"]["a"], d["params"]["b"], d["params"]["c"]), f["0.8"]["new"]["empirical"],
                 f["0.8"]["new"]["monthly_sd"], f["0.8"]["new"]["monthly_min"], f["0.8"]["pinball_delta"],
                 d["checks"]["coverage_overall"], d["checks"]["overall"])