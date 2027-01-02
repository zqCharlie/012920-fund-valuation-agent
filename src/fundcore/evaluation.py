# -*- coding: utf-8 -*-
"""评估协议、候选排名与显著性（S1-01/S1-02）。

- 选型窗口与汇报窗口硬隔离（`assert_windows_disjoint`）：两窗口不得有交集；
- 排名在独立汇报窗口上由 panel 重算（不直接沿用全样本 gn_pk_metrics 数值）；
- 只读 panel / metrics，不回写任何已锁定模型输出；DM/bootstrap 仅用于说明
  “主推在独立汇报窗口是否仍为最优、差距是否显著”，不据此改主推（R3）。
"""
from __future__ import annotations
import logging
import json
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from .data_contracts import load_model_panel
LOG = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
CST = "Asia/Shanghai"


def load_protocol(root: Optional[Path] = None) -> dict:
    root = Path(root or ROOT)
    return json.loads((root / "config" / "eval_protocol.json").read_text(encoding="utf-8"))


def assert_windows_disjoint(protocol: dict) -> dict:
    """S1-01 硬断言：选型窗口结束必须早于汇报窗口开始，两窗口无交集。"""
    sel = protocol.get("selection") or {}
    rep = protocol.get("reporting") or {}
    s0, s1 = str(sel.get("start") or ""), str(sel.get("end") or "")
    r0, r1 = str(rep.get("start") or ""), str(rep.get("end") or "")
    assert s0 and s1 and r0 and r1, "eval_protocol 缺少窗口起止日期"
    assert s1 < r0, f"选型窗口与汇报窗口重叠: selection.end={s1} >= reporting.start={r0}"
    assert not (s0 <= r1 and r0 <= s1), "选型窗口与汇报窗口有交集"
    return {"passed": True, "rule": "selection.end < reporting.start",
            "selection_window": [s0, s1], "reporting_window": [r0, r1],
            "gap_trading_days": 0 if r0 == s1 else None}


def _label_to_key(label: str) -> str:
    """012920 的中文指标键 / 新基金短键 → 统一短键（G4/M4_W120/...）。"""
    s = str(label)
    m = re.match(r"^G\d+_(M[0-5].*)$", s)
    if m:
        s = m.group(1)
    m = re.match(r"^(G[3456]|M[0-5])", s)
    if m:
        base = m.group(1)
        if "W30" in s:
            return base + "_W30"
        if "W60" in s:
            return base + "_W60"
        if "W120" in s:
            return base + "_W120"
        return base
    return s.upper()


NEW_PANEL_MAP = {
    "M1": "m1_pct", "M2": "m2_pct", "M3": "m3_pct", "M4": "m4_pct",
    "M4_W30": "m4_w30_pct", "M4_W60": "m4_w60_pct", "M4_W120": "m4_w120_pct",
    "M5": "m5_pct", "G3": "g3_pct", "G4": "g4_pct", "G5": "g5_pct", "G6": "g6_pct",
    "M0_ZERO": "m0_zero_pct", "M0_PREV": "m0_prev_pct", "MAIN": "pred_main_pct",
}
LEGACY_PANEL_MAP = {
    "M1": "m1_bench", "M2": "m2_hold", "M3": "m3_factor", "M4": "m4_aug",
    "M4_W30": "m4_aug_w30", "M4_W60": "m4_aug_w60", "M4_W120": "m4_aug_w120",
    "M5": "m5_ensemble", "G3": "g3_core", "G4": "g4_calib", "G5": "g5_ridge",
    "M0_ZERO": "m0_zero", "M0_PREV": "m0_prev",
}


def panel_model_frame(code: str, root: Optional[Path] = None) -> pd.DataFrame:
    """返回标准化 panel：date / y / 各候选短键列（M1、M4_W120、G4…）。只读。"""
    root = Path(root or ROOT)
    ddir = root / "data" / "funds" / code
    if code == "012920":
        base = load_model_panel(ddir / "model_panel.csv")
        gpath = ddir / "model_g_panel.csv"
        if gpath.exists():
            g = load_model_panel(gpath)
            keep = [c for c in ("date", "g3_core", "g4_calib", "g5_ridge") if c in g.columns]
            base = base.merge(g[keep], on="date", how="outer")
        src = base
        actual = src["y"] if "y" in src.columns else src["ret_pct"]
        mapping = LEGACY_PANEL_MAP
    else:
        src = load_model_panel(ddir / "model_panel.csv")
        actual = src["ret_pct"] if "ret_pct" in src.columns else src["y"]
        mapping = dict(NEW_PANEL_MAP)
        if "m4_pct" not in src.columns and "m4_w60_pct" in src.columns:
            mapping["M4"] = "m4_w60_pct"
    out = pd.DataFrame({"date": src["date"].astype(str).str.slice(0, 10), "y": pd.to_numeric(actual, errors="coerce")})
    for key, col in mapping.items():
        if col in src.columns:
            out[key] = pd.to_numeric(src[col], errors="coerce")
    return out.sort_values("date").drop_duplicates("date").reset_index(drop=True)


def candidates_from_metrics(metrics_doc: dict, exclude_main: bool = True) -> List[dict]:
    raw = metrics_doc.get("metrics") or {}
    out = []
    seen = set()
    for k, v in raw.items():
        if not isinstance(v, dict) or v.get("mae") is None:
            continue
        key = _label_to_key(k)
        if key == "MAIN" and exclude_main:
            continue
        if key in seen:
            continue
        seen.add(key)
        out.append({"key": key, "label": str(k), "mae": round(float(v["mae"]), 4),
                    "rmse": v.get("rmse"), "n": v.get("n"), "hit": v.get("hit"),
                    "source": "metrics_full_sample"})
    return out


def _window_metrics(pred: pd.Series, actual: pd.Series) -> Optional[dict]:
    p = pd.to_numeric(pred, errors="coerce")
    a = pd.to_numeric(actual, errors="coerce")
    ok = p.notna() & a.notna()
    n = int(ok.sum())
    if n == 0:
        return None
    p, a = p[ok].to_numpy(float), a[ok].to_numpy(float)
    err = p - a
    abs_err = np.abs(err)
    corr = None
    if n > 1 and float(np.std(p)) > 0 and float(np.std(a)) > 0:
        corr = round(float(np.corrcoef(p, a)[0, 1]), 4)
    return {"n": n, "mae": round(float(abs_err.mean()), 4),
            "rmse": round(float(math.sqrt(float((err ** 2).mean()))), 4),
            "bias": round(float(err.mean()), 4),
            "hit": round(float(((p * a) >= 0).mean()), 4),
            "corr": corr,
            "within_0.5pp": round(float((abs_err <= 0.5).mean()), 4),
            "within_1pp": round(float((abs_err <= 1.0).mean()), 4),
            "p95_abs": round(float(np.percentile(abs_err, 95)), 3),
            "max_abs": round(float(abs_err.max()), 3)}


def champion_key(metrics_doc: dict, champion: str) -> str:
    c = str(champion or metrics_doc.get("champion") or "G4").strip().upper()
    if c in ("G4两段校准", "G4_两段校准"):
        return "G4"
    return c


def _nw_var(d: np.ndarray, lag: int) -> float:
    """Newey-West HAC 长期方差（lag 自动截断）。"""
    n = len(d)
    if n < 3:
        return float(np.var(d, ddof=1)) if n > 1 else 0.0
    lag = max(1, min(lag, n - 2))
    dc = d - d.mean()
    gamma0 = float(np.dot(dc, dc) / n)
    v = gamma0
    for l in range(1, lag + 1):
        w = 1.0 - l / (lag + 1.0)
        gl = float(np.dot(dc[l:], dc[:-l]) / n)
        v += 2.0 * w * gl
    return max(v, 1e-18)


def _norm_sf(x: float) -> float:
    return 0.5 * math.erfc(x / math.sqrt(2.0))


def dm_bootstrap(champ_pred: np.ndarray, best_pred: np.ndarray, actual: np.ndarray,
                 dates: List[str], seed: int = 20270102, n_boot: int = 1000) -> dict:
    p = np.asarray(champ_pred, dtype=float)
    q = np.asarray(best_pred, dtype=float)
    a = np.asarray(actual, dtype=float)
    ok = np.isfinite(p) & np.isfinite(q) & np.isfinite(a)
    dates = [d for d, keep in zip(dates, ok) if keep]
    p, q, a = p[ok], q[ok], a[ok]
    n = int(len(p))
    if n < 20:
        return {"status": "insufficient_sample", "n": n, "reason": "n<20"}
    d = np.abs(p - a) - np.abs(q - a)  # 正：主推误差更大（更差）
    mean_d = float(d.mean())
    lag = max(1, int(math.floor(4.0 * (n / 100.0) ** (2.0 / 9.0))))
    se = math.sqrt(_nw_var(d, lag) / n)
    stat = mean_d / se if se > 0 else 0.0
    p_dm = float(min(1.0, 2.0 * _norm_sf(abs(stat))))
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(n_boot, n))
    boot = d[idx].mean(axis=1)
    min_tail = min(int((boot <= 0).sum()), int((boot >= 0).sum()))
    p_boot = float(min(1.0, 2.0 * (min_tail + 1) / (n_boot + 1)))
    lo, hi = np.percentile(boot, [2.5, 97.5]).tolist()
    return {
        "status": "ok", "method": "Newey-West HAC DM(5% two-sided) + paired bootstrap",
        "n": n, "window": [dates[0][:10], dates[-1][:10]] if dates else None,
        "mean_loss_diff_pp": round(mean_d, 4),
        "dm_stat": round(float(stat), 4), "dm_p_value": round(p_dm, 6),
        "bootstrap_p_value": round(p_boot, 6), "bootstrap_ci95": [round(float(lo), 4), round(float(hi), 4)],
        "n_boot": n_boot, "seed": seed,
        "significant_5pct": bool(p_dm < 0.05),
        "interpretation": ("差距在 5% 水平显著（主推劣于最佳候选）" if (p_dm < 0.05 and mean_d > 0)
                           else "差距在 5% 水平不显著" if p_dm >= 0.05
                           else "主推显著优于最佳候选（异常）"),
    }


def _resolve_window(root: Path, reporting_start: Optional[str], reporting_end: Optional[str]) -> tuple:
    try:
        cfg = load_protocol(root)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        cfg = {}
    rep = cfg.get("reporting") or {}
    rs = str(reporting_start or rep.get("start") or "2026-01-01")[:10]
    re_ = reporting_end or rep.get("end") or "2026-12-30"
    re_ = None if str(re_) in ("", "None", "rolling_latest") else str(re_)[:10]
    return rs, re_


def compute_ranking(code: str, metrics_doc: dict, root: Optional[Path] = None,
                    champion: Optional[str] = None, reporting_start: Optional[str] = None,
                    validation_window: Optional[List[str]] = None,
                    reporting_end: Optional[str] = None) -> dict:
    """在独立汇报窗口内由 panel 重算候选 MAE/RMSE/hit 与排名；不改变主推。"""
    root = Path(root or ROOT)
    rs, re_ = _resolve_window(root, reporting_start, reporting_end)
    cands = candidates_from_metrics(metrics_doc, exclude_main=True)
    champ = champion_key(metrics_doc, champion or metrics_doc.get("champion") or "G4")
    try:
        panel = panel_model_frame(code, root)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        panel = pd.DataFrame()
    mask = panel["date"] >= rs
    if re_:
        mask &= panel["date"] <= re_
    wf = panel[mask].copy() if len(panel) else panel
    for x in cands:
        k = x["key"]
        if len(wf) and k in wf.columns:
            m = _window_metrics(wf[k], wf["y"])
            if m:
                x.update(m); x["source"] = "panel_reporting_window"
    # 至少有指标值的候选参与排名（缺列的旧候选回退 metrics_doc，不静默删掉）
    avail = [x for x in cands if x.get("mae") is not None]
    avail.sort(key=lambda x: (float(x["mae"]), x["key"]))
    for i, x in enumerate(avail, 1):
        x["rank"] = i
    cands = avail
    by_key = {x["key"]: x for x in cands}
    c = by_key.get(champ)
    best = cands[0] if cands else None
    actual_dates = wf["date"].astype(str).tolist() if len(wf) else []
    report_win = [actual_dates[0], actual_dates[-1]] if actual_dates else [rs, re_]
    sig: Dict[str, Any] = {"status": "not_applicable", "reason": "无有效候选"}
    if c and best:
        if c["key"] == best["key"]:
            sig = {"status": "not_applicable", "reason": "champion_is_best_in_reported_window"}
        else:
            try:
                if len(wf) and c["key"] in wf.columns and best["key"] in wf.columns:
                    d = wf[[c["key"], best["key"], "y", "date"]].dropna()
                    sig = dm_bootstrap(d[c["key"]].to_numpy(float), d[best["key"]].to_numpy(float),
                                       d["y"].to_numpy(float), d["date"].astype(str).tolist())
                else:
                    sig = {"status": "not_computed", "reason": "panel_columns_missing"}
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
                sig = {"status": "error", "reason": f"{type(e).__name__}: {e}"}
    sel = None
    try:
        sel = load_protocol(root).get("selection")
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        sel = None
    if validation_window:
        sel_win = list(validation_window)
    elif sel:
        sel_win = [sel.get("start"), sel.get("end")]
    else:
        sel_win = ["2024-04-01", "2025-12-31"]
    out = {
        "fund_code": code,
        "basis": "walk-forward 独立汇报窗口（选型期之后；含一次因子集选择，非独立前瞻样本）",
        "metric": "MAE(pp)",
        "champion": champ,
        "champion_mae": c["mae"] if c else None,
        "champion_rank": c["rank"] if c else None,
        "n_candidates": len(cands),
        "best": best["key"] if best else None,
        "best_mae": best["mae"] if best else None,
        "champion_is_best": bool(c and best and c["key"] == best["key"]),
        "delta_mae_pp": round(float(c["mae"] - best["mae"]), 4) if c and best else None,
        "candidates": cands,
        "significance": sig,
        "selection_window": sel_win,
        "reporting_window": report_win,
        "n_days": int(len(wf)),
        "window": {
            "start": report_win[0] if report_win else None,
            "end": report_win[1] if report_win else None,
            "n": int(len(wf)),
            "label": (str(report_win[0])[:4] + " 独立汇报窗口（walk-forward）") if report_win and len(str(report_win[0])) >= 4 else "独立汇报窗口（walk-forward）",
            "short_label": (str(report_win[0])[:4] + " 汇报窗口") if report_win and len(str(report_win[0])) >= 4 else "汇报窗口",
            "source": "evaluation_protocol",
        },
        "window_rule": "selection.end < reporting.start（两窗口无交集）",
        "note": "排名由独立汇报窗口的 panel 重算；不改变已锁定主推，不构成投资建议",
    }
    return out


def _fund_protocol_doc(code: str, root: Path, protocol: dict) -> dict:
    assert_windows_disjoint(protocol)
    pk_path = root / "output" / "funds" / code / "gn_pk_metrics.json"
    pk = json.loads(pk_path.read_text(encoding="utf-8"))
    rep = protocol["reporting"]
    rs, re_ = str(rep["start"]), str(rep["end"])
    try:
        frame = panel_model_frame(code, root)
        wf = frame[(frame["date"] >= rs) & (frame["date"] <= re_)] if re_ else frame[frame["date"] >= rs]
        dates = wf["date"].astype(str).tolist()
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        dates = []
    champion = pk.get("champion") or "G4"
    ranking = compute_ranking(code, pk, root=root, champion=champion,
                              reporting_start=rs, reporting_end=re_,
                              validation_window=[protocol["selection"]["start"], protocol["selection"]["end"]])
    rstart, rend = (dates[0], dates[-1]) if dates else (rs, re_)
    ranking["reporting_window"] = [rstart, rend]
    if isinstance(ranking.get("window"), dict):
        ranking["window"].update({"start": rstart, "end": rend, "n": len(dates) if dates else ranking.get("n_days"),
                                  "short_label": (rstart[:4] + " 汇报窗口") if len(str(rstart)) >= 4 else "汇报窗口"})
    lockbox_review = None
    if rend:
        lb_start = protocol["lockbox_review"]["start"]
        lockbox_review = {"window": [max(lb_start, rstart), rend], "label": protocol["lockbox_review"]["label"]}
    return {
        "fund_code": code, "protocol_version": protocol["version"], "generated_for": "audit",
        "selection_window": [protocol["selection"]["start"], protocol["selection"]["end"]],
        "selection_label": protocol["selection"]["label"],
        "reporting_window": [rstart, rend], "reporting_label": protocol["reporting"]["label"],
        "overlap_with_selection": bool(rstart <= protocol["selection"]["end"]),
        "window_assertion": assert_windows_disjoint(protocol),
        "lockbox_review": lockbox_review,
        "champion": champion,
        "ranking": ranking,
        "prospective": protocol["prospective"],
        "note": "选型窗口与汇报窗口已硬隔离且两窗口无交集；汇报窗口数值由 panel 重算；前瞻评估从 2027-01-04 起按 live_freeze 单独统计，n<60 不出显著性。",
    }


def write_protocol_audits(root: Optional[Path] = None) -> Dict[str, Path]:
    root = Path(root or ROOT)
    protocol = load_protocol(root)
    assert_windows_disjoint(protocol)
    out_dir = root / "output"
    out_dir.mkdir(parents=True, exist_ok=True)
    written: Dict[str, Path] = {}
    reg_codes = []
    try:
        from .registry import get_registry
        reg_codes = [c.code for c in get_registry(root=root).values()]
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        reg_codes = [c for c in ("012920", "539002", "002891") if (root / "output" / "funds" / c).exists()]
    for code in reg_codes:
        doc = _fund_protocol_doc(code, root, protocol)
        p = out_dir / f"eval_protocol_{code}.json"
        p.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        written[code] = p
    return written


if __name__ == "__main__":
    ws = write_protocol_audits()
    for code, p in ws.items():
        d = json.loads(p.read_text(encoding="utf-8"))
        r = d["ranking"]
        LOG.info("%s champion=%s rank=%s/%s best=%s window=%s n=%s sig=%s", code, r["champion"],
                 r["champion_rank"], r["n_candidates"], r["best"], r["reporting_window"],
                 r.get("n_days"), (r.get("significance") or {}).get("status"))