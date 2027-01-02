# -*- coding: utf-8 -*-
"""V3.3.3 新基金模型补齐：M0/M3/M4/M5/G6/G7。

约束：
- 不改变 012920 参数、历史输出与 lockbox；
- 不改变新基金既有 champion、frozen_params（W/LAG/factors/fee/g5_alpha）；
- 只扩展 baseline / reference / challenger 列与治理记录，不伪造数据；
- 所有滚动预测严格按 W/LAG 截止，不使用未来实际值。
"""
from __future__ import annotations

import logging

import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
from scipy.optimize import nnls
LOG = logging.getLogger(__name__)

CST = timezone(timedelta(hours=8))
M3_FACTORS = ["SOX", "NDX", "HSTECH", "CSI800", "CYB", "USD", "HKD", "CBOND"]
M3_CN = ["r_sox", "r_ndx", "r_hstech", "r_csi800", "r_cyb", "fx_usd", "fx_hkd", "r_cbond"]
M4_WINDOWS = (30, 60, 120)
M3_W = 60
M3_MIN = 25
M4_LAMBDA = 0.003
M5_HALFLIFE = 10.0
M5_WARMUP = 20
G6_WARMUP = 15
G7_K = 120
LAG = 2


def _last_le(dates: List[str], d: str) -> Optional[str]:
    import bisect
    i = bisect.bisect_right(dates, d) - 1
    return dates[i] if i >= 0 else None


class _CommonFactors:
    """从 data/common 的指数与汇率中间价计算基线 8 因子（本币/汇率分列）。"""

    def __init__(self, common_data: Path):
        self.series: Dict[str, pd.Series] = {}
        for name in ("SOX", "NDX", "HSTECH", "CSI800", "CYB", "CBOND"):
            p = common_data / f"idx_{name}.csv"
            if p.exists():
                x = pd.read_csv(p)
                x["date"] = x["date"].astype(str).str.slice(0, 10)
                self.series[f"r_{name.lower()}"] = x.drop_duplicates("date").set_index("date")["close"].astype(float).sort_index()
        fx = common_data / "fx_mid.csv"
        if fx.exists():
            x = pd.read_csv(fx)
            x["date"] = x["date"].astype(str).str.slice(0, 10)
            x = x.drop_duplicates("date").set_index("date").sort_index()
            for col, key in (("usd", "fx_usd"), ("hkd", "fx_hkd")):
                if col in x.columns:
                    self.series[key] = x[col].astype(float)

    def _ret(self, key: str, d0: str, d1: str) -> float:
        s = self.series.get(key)
        if s is None or s.empty:
            return float("nan")
        a = _last_le(list(s.index), d0)
        b = _last_le(list(s.index), d1)
        if not a or not b or not np.isfinite(s.get(a, np.nan)) or not np.isfinite(s.get(b, np.nan)):
            return float("nan")
        if key in ("fx_usd", "fx_hkd"):
            return (float(s[b]) / float(s[a]) - 1.0) * 100.0
        return (float(s[b]) / float(s[a]) - 1.0) * 100.0

    def row(self, d0: str, d1: str) -> Dict[str, float]:
        return {k: self._ret(k, d0, d1) for k in M3_CN}


def _metrics(pred: pd.Series, y: pd.Series) -> dict:
    p = pd.to_numeric(pred, errors="coerce").to_numpy(dtype=float)
    a = pd.to_numeric(y, errors="coerce").to_numpy(dtype=float)
    ok = np.isfinite(p) & np.isfinite(a)
    if not ok.any():
        return {"n": 0}
    p = p[ok]; a = a[ok]; e = p - a; ae = np.abs(e)
    return {
        "n": int(ok.sum()), "mae": round(float(ae.mean()), 3),
        "rmse": round(float(np.sqrt((e ** 2).mean())), 3),
        "bias": round(float(e.mean()), 3),
        "hit": round(float((np.sign(p) == np.sign(a)).mean()), 4),
        "corr": round(float(np.corrcoef(p, a)[0, 1]) if np.std(p) > 1e-12 and np.std(a) > 1e-12 else 0.0, 4),
        "within_0.5pp": round(float((ae <= 0.5).mean()), 4),
        "within_1pp": round(float((ae <= 1.0).mean()), 4),
        "p95_abs": round(float(np.percentile(ae, 95)), 3),
        "max_abs": round(float(ae.max()), 3),
    }


def _nnls_ridge(X: np.ndarray, y: np.ndarray, lam: float = M4_LAMBDA):
    """中心化 + 非负岭：min ||yc - Xc b||^2 + lam||b||^2, b>=0；返回 alpha, beta。"""
    mu = X.mean(axis=0); ybar = float(y.mean())
    Xc = X - mu; yc = y - ybar
    A = np.vstack([Xc, math.sqrt(lam) * np.eye(X.shape[1])])
    b = np.concatenate([yc, np.zeros(X.shape[1])])
    beta, _ = nnls(A, b)
    alpha = ybar - float(mu @ beta)
    return alpha, beta


def _ewma_ensemble(df: pd.DataFrame, experts: Dict[str, np.ndarray], halflife: float,
                   floor: float, warmup: int, lag: int = LAG) -> (np.ndarray, Dict[str, np.ndarray]):
    """逆 EWMA-MSE 专家集成；在 i 时只使用截至 i-lag 已实现的误差。"""
    n = len(df)
    names = list(experts.keys())
    K = len(names)
    lam = 2.0 ** (-1.0 / halflife)
    mse = np.ones(K, dtype=float) * 1.0
    seen = np.zeros(K, dtype=int)
    pred = np.full(n, np.nan)
    weights = {k: np.full(n, np.nan) for k in names}
    y = df["ret_pct"].to_numpy(dtype=float)
    E = {k: np.asarray(experts[k], dtype=float) for k in names}
    for i in range(n):
        # 将 i-lag 的实际误差纳入 EWMA（预测时点 i 只能看到 i-lag 及更早）
        j = i - lag
        if j >= 0 and np.isfinite(y[j]):
            for idx, k in enumerate(names):
                p = E[k][j]
                if np.isfinite(p):
                    err = p - y[j]
                    mse[idx] = lam * mse[idx] + (1.0 - lam) * (err * err)
                    seen[idx] += 1
        avail = [k for k in names if np.isfinite(E[k][i]) and seen[names.index(k)] >= warmup]
        if len(avail) < 1:
            continue
        idxs = [names.index(k) for k in avail]
        inv = 1.0 / np.maximum(mse[idxs], 1e-8)
        w = inv / inv.sum()
        # 权重下限，且只在 avail 内归一
        w = np.maximum(w, floor)
        w = w / w.sum()
        pred[i] = float(sum(w[t] * E[k][i] for t, k in enumerate(avail)))
        for t, k in enumerate(avail):
            weights[k][i] = float(w[t])
    return pred, weights


def _order_quantile(vals: List[float], p: float) -> Optional[float]:
    x = sorted(v for v in vals if np.isfinite(v))
    if not x:
        return None
    k = max(1, min(len(x), int(math.ceil((len(x) + 1) * p))))
    return float(x[k - 1])


def compute_suite(df_base: pd.DataFrame, common_data: Path) -> Dict[str, Any]:
    """输入基础 model_panel（含 date/d0/ret_pct/m2_pct/fee_pct/g4_pct/g5_pct/core_ret 等），
    返回扩展列、权重表、beta 表与指标。"""
    d = df_base.copy().reset_index(drop=True)
    n = len(d)
    if n == 0:
        return {"panel": d, "metrics": {}, "betas_m3": [], "betas_m4": [], "weights_m5": [], "weights_g6": [], "g7": []}
    cf = _CommonFactors(common_data)
    # 基线 8 因子（单位：百分点）
    for c in M3_CN:
        d[c] = 0.0
    for i, r in d.iterrows():
        f = cf.row(str(r.get("d0") or ""), str(r.get("date") or ""))
        for c, v in f.items():
            d.at[i, c] = (float(v) if np.isfinite(v) else 0.0)
    y = d["ret_pct"].to_numpy(dtype=float)
    fee = d["fee_pct"].to_numpy(dtype=float) / 100.0
    rf = y / 100.0
    y_gross = rf + fee  # 训练目标：扣费前收益（所有预测输出再扣费）
    m2 = d["m2_pct"].to_numpy(dtype=float)
    F = d[M3_CN].to_numpy(dtype=float) / 100.0

    def roll_nnls(feature_mat: np.ndarray, W: int):
        p = np.full(n, np.nan)
        rows = []
        for i in range(W + LAG, n):
            tr = slice(i - LAG - W + 1, i - LAG + 1)
            Xtr = feature_mat[tr]; ytr = y_gross[tr]; ftr = fee[tr]
            ok = np.isfinite(ytr) & np.isfinite(ftr) & np.all(np.isfinite(Xtr), axis=1)
            if int(ok.sum()) < M3_MIN:
                continue
            alpha, beta = _nnls_ridge(Xtr[ok], ytr[ok], M4_LAMBDA)
            if np.all(np.isfinite(feature_mat[i])):
                p[i] = (alpha + float(feature_mat[i] @ beta) - fee[i]) * 100.0
            bnames = M3_CN + (["m2_signal"] if len(beta) == len(M3_CN) + 1 else [])
            rows.append({"date": str(d.at[i, "date"]), "window": W, "n_obs": int(ok.sum()),
                         "alpha": round(alpha, 6), **{f"b_{name}": round(float(b), 6) for name, b in zip(bnames, beta)}})
        return p, rows

    # M3 纯因子 W=60
    m3, betas_m3 = roll_nnls(F, M3_W)
    d["m3_pct"] = m3
    # M4 因子 + M2 信号，三窗口
    F4 = np.column_stack([F, m2 / 100.0])
    m4_cols = {}
    betas_m4 = []
    for W in M4_WINDOWS:
        p, rows = roll_nnls(F4, W)
        d[f"m4_w{W}_pct"] = p
        m4_cols[W] = p
        betas_m4.extend(rows)
    d["m4_pct"] = d["m4_w60_pct"]
    # M0 零收益/昨日收益基线（仅作参考，不参与主推）
    d["m0_zero_pct"] = 0.0
    d["m0_prev_pct"] = d["ret_pct"].shift(1)

    # M5 = M2 + M4 三窗口专家，EWMA-MSE 集成
    m5, w5 = _ewma_ensemble(d, {"e_m2": m2, **{f"e_aug{w}": m4_cols[w] for w in M4_WINDOWS}},
                            M5_HALFLIFE, 0.03, M5_WARMUP, LAG)
    d["m5_pct"] = m5

    # G5 三窗口（供 G6 专家）：复用现有滚动标准化正约束岭逻辑（与 fit_fund 一致）
    from .model_engine import _rolling_predictions
    # 用 lock factors 由调用方传入；此处默认使用 G4 因子列；通过 df.attrs 传递
    g4_factors = list(df_base.attrs.get("factors") or [])
    g5_w = {}
    if g4_factors:
        for w in M4_WINDOWS:
            _, p5, _, _ = _rolling_predictions(d, "core_ret", g4_factors, w, LAG, 5.0)
            g5_w[w] = np.asarray(p5, dtype=float)
            d[f"g5_w{w}_pct"] = g5_w[w]
    else:
        for w in M4_WINDOWS:
            d[f"g5_w{w}_pct"] = np.nan
    d["g5_w20_pct"] = d.get("g5_w20_pct", pd.Series([np.nan] * n))
    # G6 专家 = M2/G4/G5_W20/G5_W60/G5_W120
    g6_experts = {"e_m2": m2, "e_g4": d["g4_pct"].to_numpy(dtype=float)}
    for w in M4_WINDOWS:
        g6_experts[f"e_g5_{w}"] = d[f"g5_w{w}_pct"].to_numpy(dtype=float)
    g6, w6 = _ewma_ensemble(d, g6_experts, M5_HALFLIFE, 0.03, G6_WARMUP, LAG)
    d["g6_pct"] = g6

    # G7 champion 残差 conformal K=120 / LAG=2
    champion = str(df_base.attrs.get("champion") or "G4")
    champ_key = {"M2": "m2_pct", "G4": "g4_pct", "G5": "g5_pct", "G3": "g3_pct"}.get(champion.upper(), "g4_pct")
    base_pred = d[champ_key].to_numpy(dtype=float) if champ_key in d.columns else d["g4_pct"].to_numpy(dtype=float)
    lo80 = np.full(n, np.nan); hi80 = np.full(n, np.nan); lo95 = np.full(n, np.nan); hi95 = np.full(n, np.nan)
    conf_score = np.full(n, np.nan); conf_level = [""] * n
    abs_res = np.abs(y - base_pred)
    cov80_hist: List[bool] = []
    cov95_hist: List[bool] = []
    for i in range(n):
        j = i - LAG
        if j >= 0 and np.isfinite(base_pred[j]) and np.isfinite(y[j]):
            LOG.debug("residual sample j=%s available", j)
        # 取 j 及之前最近 K 个残差（不含未来）
        hist = [abs_res[t] for t in range(0, j + 1) if np.isfinite(abs_res[t])]
        hist = hist[-G7_K:]
        q80 = _order_quantile(hist, 0.80); q95 = _order_quantile(hist, 0.95)
        if np.isfinite(base_pred[i]) and q80 is not None and q95 is not None:
            lo80[i] = base_pred[i] - q80; hi80[i] = base_pred[i] + q80
            lo95[i] = base_pred[i] - q95; hi95[i] = base_pred[i] + q95
        # 置信评分（沿用 012920 结构：0 高，1-4 中，>=5 低）
        score = 0.0
        if len(cov80_hist) >= 20:
            c80 = float(np.mean(cov80_hist[-60:]))
            if c80 < 0.85: score += 2
            elif c80 < 0.92: score += 1
        snap = str(d.at[i, "snapshot_asof"] or d.at[i, "date"] or "")
        try:
            age = (_date_from(snap) - _date_from(str(d.at[i, "date"]))).days
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            age = 0
        if age > 120: score += 2
        elif age > 60: score += 1
        vals = [v for v in [m2[i], d.at[i, "g4_pct"], d.at[i, "g5_pct"]] if np.isfinite(v)]
        if len(vals) >= 2:
            spread = max(vals) - min(vals)
            if spread > 1.0: score += 2
            elif spread > 0.5: score += 1
        # 股票仓位缺口代理（weight sum 越低缺口越大）
        try:
            ws = float(d.at[i, "weights_sum_pct"]) if pd.notna(d.at[i, "weights_sum_pct"]) else 0.0
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            ws = 0.0
        if ws <= 0: score += 2
        elif ws < 50: score += 1
        conf_score[i] = score
        conf_level[i] = "high" if score == 0 else ("medium" if score <= 4 else "low")

    d["g7_lo80_pct"] = lo80; d["g7_hi80_pct"] = hi80
    d["g7_lo95_pct"] = lo95; d["g7_hi95_pct"] = hi95
    d["g7_conf_score"] = conf_score; d["g7_conf_level"] = conf_level

    # 权重表（按日期）
    weights_m5 = []
    for i in range(n):
        if any(np.isfinite(w5[k][i]) for k in w5):
            weights_m5.append({"date": str(d.at[i, "date"]), **{k: round(float(w5[k][i]) * 100, 4) if np.isfinite(w5[k][i]) else None for k in w5}})
    weights_g6 = []
    for i in range(n):
        if any(np.isfinite(w6[k][i]) for k in w6):
            weights_g6.append({"date": str(d.at[i, "date"]), **{k: round(float(w6[k][i]) * 100, 4) if np.isfinite(w6[k][i]) else None for k in w6}})
    g7_rows = []
    for i in range(n):
        if np.isfinite(lo80[i]):
            g7_rows.append({"date": str(d.at[i, "date"]), "pred": round(float(base_pred[i]), 4),
                            "lo80": round(float(lo80[i]), 4), "hi80": round(float(hi80[i]), 4),
                            "lo95": round(float(lo95[i]), 4), "hi95": round(float(hi95[i]), 4),
                            "conf_score": float(conf_score[i]) if np.isfinite(conf_score[i]) else None,
                            "conf_level": conf_level[i]})
    return {"panel": d, "betas_m3": betas_m3, "betas_m4": betas_m4,
            "weights_m5": weights_m5, "weights_g6": weights_g6, "g7": g7_rows,
            "m3_factors": M3_CN}


def _date_from(s: str):
    from datetime import date
    parts = str(s)[:10].split("-")
    return date(int(parts[0]), int(parts[1]), int(parts[2]))


def evaluate_suite(d: pd.DataFrame, start: str = "2024-10-11", end: str = "2026-12-30") -> Dict[str, Any]:
    mask = (d["date"].astype(str) >= start) & (d["date"].astype(str) <= end)
    sub = d[mask]
    cols = {
        "m0_prev": "m0_prev_pct", "m1": "m1_pct", "m2": "m2_pct", "m3": "m3_pct",
        "m4": "m4_w60_pct", "m4_w30": "m4_w30_pct", "m4_w60": "m4_w60_pct", "m4_w120": "m4_w120_pct",
        "m5": "m5_pct", "g3": "g3_pct", "g4": "g4_pct", "g5": "g5_pct",
        "g5_w20": "g5_w20_pct", "g5_w60": "g5_w60_pct", "g5_w120": "g5_w120_pct", "g6": "g6_pct",
    }
    metrics = {k: _metrics(sub.get(c, pd.Series(dtype=float)), sub["ret_pct"]) for k, c in cols.items() if c in sub.columns}
    # G7 覆盖率（实际落入区间）：统一使用 FULL 评估窗口 2024-11-01 → end，
    # 与 g7_conditional_*.json 的旧基线（现有 G7 边际区间）完全同口径。
    g7_start = max(str(start), "2024-11-01")
    subg = d[(d["date"].astype(str) >= g7_start) & (d["date"].astype(str) <= end)]
    dates_g = subg["date"].astype(str).reset_index(drop=True)
    g7 = {}
    for p, lcol, hcol in ((0.80, "g7_lo80_pct", "g7_hi80_pct"), (0.95, "g7_lo95_pct", "g7_hi95_pct")):
        ok = subg[lcol].notna() & subg[hcol].notna() & subg["ret_pct"].notna()
        if ok.any():
            hit = (subg.loc[ok, "ret_pct"] >= subg.loc[ok, lcol]) & (subg.loc[ok, "ret_pct"] <= subg.loc[ok, hcol])
            hit_full = pd.Series(np.nan, index=range(len(subg)))
            hit_full.loc[ok] = hit.astype(float).to_numpy()
            ser = pd.Series(np.nan, index=range(len(subg)))
            ser.loc[ok] = hit.astype(float).to_numpy()
            r60 = ser.rolling(60, min_periods=30).mean()
            roll_dev = round(float((r60.dropna() - p).abs().median()) * 100, 2) if r60.notna().any() else None
            mo = pd.DataFrame({"month": dates_g[ok.to_numpy()], "hit": hit.astype(float).to_numpy()})
            mo["month"] = mo["month"].str.slice(0, 7)
            by = mo.groupby("month")["hit"].agg(["mean", "count"])
            monthly = [{"month": str(k), "cov": round(float(v["mean"]), 4), "n": int(v["count"])} for k, v in by.iterrows()]
            g7[f"{p}"] = {"n": int(ok.sum()), "empirical": round(float(hit.mean()), 4),
                          "nominal": p, "dev_pp": round(float((hit.mean() - p) * 100), 2),
                          "rolling60_median_dev_pp": roll_dev, "monthly": monthly}
    g7["K"] = 120
    g7["window"] = {"start": g7_start, "end": end}
    g7["baseline"] = "existing_g7_marginal"
    g7["monthly_note"] = "旧基线口径与生产 G7 边际区间一致（K=120、LAG=2，同一 FULL 窗口）；条件覆盖试验单独见 g7.conditional。"
    if "0.8" in g7 and "0.95" in g7:
        g7["pass_overall"] = bool(abs(g7["0.8"]["dev_pp"]) <= 3.0 and abs(g7["0.95"]["dev_pp"]) <= 3.0)
    return {"start": start, "end": end, "n_dates": int(len(sub)), "metrics": metrics, "g7_coverage": g7}


def suite_by_year(d: pd.DataFrame, start: str = "2024-01-01") -> Dict[str, Any]:
    out = {}
    for yr in sorted(d["date"].astype(str).str.slice(0, 4).unique()):
        if yr < "2024":
            continue
        sub = d[d["date"].astype(str).str.slice(0, 4) == yr]
        out[yr] = {k: _metrics(sub.get(c), sub.get("ret_pct")) for k, c in {
            "m1": "m1_pct", "m2": "m2_pct", "m3": "m3_pct", "m4": "m4_w60_pct", "m5": "m5_pct",
            "g3": "g3_pct", "g4": "g4_pct", "g5": "g5_pct", "g6": "g6_pct"}.items() if c in sub.columns}
    return out