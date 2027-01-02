# -*- coding: utf-8 -*-
"""
models.py — 012920 净值估值模型族（M0–M5），全部逐日滚动、只使用当时可知信息

模型定义（预测目标：净值日 D 的当日净值涨跌幅，单位 %）：
  M0 朴素基准      : 0（随机游走）/ 昨日收益延续
  M1 业绩基准复刻  : 按基金合同业绩比较基准权重（2026-06-01 起换基准）用代理指数复刻，并扣减费用拖累
  M2 持仓穿透      : 最近一期已公告季报的前十大持仓（权重随价格与净值漂移）+ 剩余权益仓位按基准权益代理
                     + 汇率折算 + 费用拖累
  M3 滚动因子回归  : 8 个因子（SOX/NDX/恒生科技/中证800/创业板指/USDCNY/HKDCNY/中债新综合财富）
                     上做 NNLS + Ridge 滚动回归（窗口 60 日，λ=0.003）
  M4 持仓增广回归  : 在 M3 的因子之外，把 M2 的当日预测作为第 9 个特征（“持仓信号”），
                     NNLS + Ridge 学习其权重（窗口 60 日，λ=0.003）——模型自己决定信因子还是信持仓
  M5 在线自适应集成: 专家池 = {M2, M4(W30), M4(W60), M4(W120)}；每日按过去已实现误差的 EWMA-MSE
                     （半衰期 10 日，权重下限 3%，预热 20 日）做逆误差加权 —— 即“每天根据偏差调整模型”

无前视（point-in-time）约定：
  * 季报数据从公告日之后首个净值日起生效（公告在当日净值披露后发布，次日使用才安全）；
  * 因子收益按净值日期 D 对齐：A 股/港股/美股均取当地交易日 D 的收盘（美股 D 日收盘在北京时间 D+1 凌晨），
    节假日用「最近可得价位的比值」自然跨过；
  * 滚动回归只用 t 之前已实现的 (X_s, y_s)；专家权重只用 t-1 及之前的误差；
  * 个股价格用前复权（qfq），避免拆股/送转噪音。
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd
from scipy.optimize import nnls

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
STOCKS = DATA / "stocks"

FEE_ANNUAL = 0.012 + 0.002  # 管理费 1.20% + 托管费 0.20%（A 类，基金合同 §15）
FACTORS = ["r_SOX", "r_NDX", "r_HSTECH", "r_CSI800", "r_CYB", "fx_usd", "fx_hkd", "r_CBOND"]
LAM = 0.003          # Ridge 惩罚（由 2022–2023 开发期选定）
WIN_BASE = 60        # 基准窗口
BLEND_HL = 10.0      # 专家权重 EWMA 半衰期（日）
BLEND_FLOOR = 0.03
BLEND_WARMUP = 20


def load_all():
    feat = pd.read_csv(DATA / "features.csv", parse_dates=["date"]).reset_index(drop=True)
    ev = pd.read_csv(DATA / "report_events.csv", parse_dates=["report_date", "pub_date"])
    top = pd.read_csv(DATA / "holdings_top10.csv", parse_dates=["report_date"], dtype={"code": str})
    return feat, ev, top


_SM_CACHE = None


def market_of(code: str) -> str:
    """A / HK / US / JP / KR / TW / DE；优先读 data/security_master.csv（D4）。
    仅对合法美股字母代码按 US 处理；无法识别的数字代码返回 UNKNOWN（不再兜底 US）。"""
    global _SM_CACHE
    c = str(code).strip().upper()
    if _SM_CACHE is None:
        try:
            _SM_CACHE = pd.read_csv(DATA / "security_master.csv", dtype={"code": str})
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            _SM_CACHE = pd.DataFrame(columns=["code", "market"])
    if len(_SM_CACHE):
        m = _SM_CACHE.loc[_SM_CACHE["code"].str.upper() == c, "market"]
        if len(m):
            return str(m.iloc[0])
        m = _SM_CACHE.loc[_SM_CACHE["code_norm"].str.upper() == c, "market"] if "code_norm" in _SM_CACHE.columns else []
        if len(m):
            return str(m.iloc[0])
    if c.isdigit() and len(c) == 6:
        return "A"
    if c.isdigit() and len(c) == 5:
        return "HK"
    if re.fullmatch(r"\d{3}[A-Z]|\d{4}", c):   # TSE 新代码（如 285A）/ 4 位旧代码
        return "JP"
    if re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,11}", c):
        return "US"
    return "UNKNOWN"


def price_panel(dates: pd.DatetimeIndex, codes: List[str]) -> Dict[str, np.ndarray]:
    out = {}
    for code in codes:
        p = STOCKS / f"{code}.csv"
        if not p.exists():
            continue
        d = pd.read_csv(p, parse_dates=["date"]).sort_values("date")
        m = pd.merge_asof(pd.DataFrame({"date": dates}), d[["date", "close"]], on="date",
                          direction="backward")
        out[code] = m["close"].to_numpy(dtype=float)
    return out


# --------------------------------------------------------------------------------------
# M2 持仓穿透
# --------------------------------------------------------------------------------------
def build_holdings_prediction(feat: pd.DataFrame, ev: pd.DataFrame, top: pd.DataFrame) -> pd.DataFrame:
    dates = pd.DatetimeIndex(feat["date"])
    nav = feat["nav"].to_numpy(dtype=float)
    codes = sorted(top["code"].str.strip().unique())
    px = price_panel(dates, codes)

    fx = pd.read_csv(DATA / "fx_mid.csv", parse_dates=["date"]).sort_values("date")
    fx_al = pd.merge_asof(pd.DataFrame({"date": dates}), fx, on="date", direction="backward")
    fx_usd = fx_al["usd"].to_numpy(dtype=float)
    fx_hkd = fx_al["hkd"].to_numpy(dtype=float)

    bench = feat["bench_ret"].to_numpy(dtype=float)
    cb = feat["r_CBOND"].to_numpy(dtype=float)
    eqbench = (bench - 0.15 * cb) / 0.85  # 业绩基准中的权益部分（0.85 为基准权益权重）

    days = np.r_[np.nan, np.diff(dates.values).astype("timedelta64[D]").astype(float)]
    fee = FEE_ANNUAL * days / 365.0

    n = len(feat)
    out = np.full(n, np.nan)
    out_tw = np.full(n, np.nan)
    out_rw = np.full(n, np.nan)
    out_nh = np.zeros(n)

    ev = ev.dropna(subset=["pub_date"]).sort_values("pub_date").reset_index(drop=True)
    for k, row in ev.iterrows():
        pub = row["pub_date"]
        start = int(np.searchsorted(dates.values, np.datetime64(pub), side="right"))
        end = n if k + 1 >= len(ev) else int(np.searchsorted(dates.values, np.datetime64(ev.loc[k + 1, "pub_date"]), side="right"))
        if start >= end or start == 0:
            continue
        T = row["report_date"]
        iT = int(np.searchsorted(dates.values, np.datetime64(T), side="right")) - 1
        eq = row["equity_pct"]
        if iT < 0 or not np.isfinite(eq):
            continue
        snap = top[top["report_date"] == T].head(10)  # 每期前 10 大（按披露顺序）
        series = []
        for _, h in snap.iterrows():
            code = str(h["code"]).strip()
            if code not in px:
                continue
            fxs = np.ones(n) if market_of(code) == "A" else (fx_hkd if market_of(code) == "HK" else fx_usd)
            p = px[code] * fxs
            if not np.isfinite(p[iT]) or p[iT] <= 0:
                continue
            series.append((float(h["weight"]), p / p[iT]))
        if not series:
            continue
        for i in range(max(start, 1), end):
            wts, wsum = [], 0.0
            nav_ratio_prev = nav[i - 1] / nav[iT] if nav[iT] > 0 else np.nan
            if not np.isfinite(nav_ratio_prev) or nav_ratio_prev <= 0:
                continue
            for w0, rel in series:
                rp = rel[i - 1]
                if not np.isfinite(rp):
                    wts.append(0.0)
                    continue
                w = w0 * rp / nav_ratio_prev
                wts.append(w)
                wsum += w
            if wsum <= 0:
                continue
            scale = eq / wsum if wsum > eq else 1.0
            wsum_scaled = wsum * scale
            resid = max(eq - wsum_scaled, 0.0)
            r = 0.0
            for (w0, rel), w in zip(series, wts):
                if w <= 0 or not np.isfinite(rel[i]) or not np.isfinite(rel[i - 1]) or rel[i - 1] <= 0:
                    continue
                r += w * scale * (rel[i] / rel[i - 1] - 1.0)
            if np.isfinite(eqbench[i]):
                r += resid * eqbench[i]
            if np.isfinite(fee[i]):
                r -= fee[i]
            out[i] = r * 100.0
            out_tw[i] = wsum_scaled
            out_rw[i] = resid
            out_nh[i] = len(series)
    return pd.DataFrame({"date": feat["date"], "m2_pred": out, "m2_top_w": out_tw,
                         "m2_resid_w": out_rw, "m2_n": out_nh}).set_index("date")


# --------------------------------------------------------------------------------------
# NNLS + Ridge 滚动回归
# --------------------------------------------------------------------------------------
def nnls_ridge_fit(X: np.ndarray, y: np.ndarray, lam: float) -> Tuple[float, np.ndarray]:
    xm = X.mean(axis=0)
    ym = float(y.mean())
    Xc = X - xm
    yc = y - ym
    k = X.shape[1]
    A = np.vstack([Xc, np.sqrt(lam) * np.eye(k)])
    b = np.concatenate([yc, np.zeros(k)])
    beta, _ = nnls(A, b)
    alpha = ym - float(xm @ beta)
    return alpha, beta


def rolling_nnls(dates: pd.DatetimeIndex, X: np.ndarray, y: np.ndarray, window: int, lam: float,
                 cols: List[str]) -> Tuple[pd.Series, pd.DataFrame]:
    """逐日滚动：预测 t 时只用 [t-window, t-1] 的 (X,y)。"""
    n = len(y)
    pred = np.full(n, np.nan)
    betas = np.full((n, X.shape[1]), np.nan)
    for i in range(n):
        lo = max(0, i - window)
        xs, ys = X[lo:i], y[lo:i]
        ok = np.isfinite(ys) & np.isfinite(xs).all(axis=1)
        if ok.sum() < 25:
            continue
        alpha, beta = nnls_ridge_fit(xs[ok], ys[ok], lam)
        xt = X[i]
        if not np.isfinite(xt).all():
            continue
        pred[i] = (alpha + float(xt @ beta)) * 100.0
        betas[i] = beta
    return pd.Series(pred, index=dates), pd.DataFrame(betas, index=dates, columns=cols)


# --------------------------------------------------------------------------------------
# 在线专家加权（逆 EWMA-MSE，固定份额）
# --------------------------------------------------------------------------------------
def hedge_blend(preds: pd.DataFrame, y: pd.Series, half_life: float = BLEND_HL,
                floor: float = BLEND_FLOOR, warmup: int = BLEND_WARMUP):
    n = len(preds)
    names = list(preds.columns)
    P = preds.to_numpy(dtype=float)
    Y = y.to_numpy(dtype=float)
    lam = 0.5 ** (1.0 / half_life)
    mse = np.full(len(names), np.nan)
    count = np.zeros(len(names))
    out = np.full(n, np.nan)
    W = np.full((n, len(names)), np.nan)
    for i in range(n):
        avail = np.isfinite(P[i]) & (count >= warmup)
        if avail.any():
            inv = 1.0 / np.maximum(mse[avail], 1e-8)
            w = inv / inv.sum()
            w = np.maximum(w, floor)
            w = w / w.sum()
            out[i] = float(w @ P[i, avail])
            W[i, avail] = w
        # 每日学习：观测到当日真实净值后，用误差更新各专家记忆（当日起可用）
        if np.isfinite(Y[i]):
            err2 = (P[i] - Y[i]) ** 2
            for j in range(len(names)):
                if np.isfinite(err2[j]):
                    mse[j] = err2[j] if not np.isfinite(mse[j]) else lam * mse[j] + (1 - lam) * err2[j]
                    count[j] += 1
    return pd.Series(out, index=preds.index), pd.DataFrame(W, index=preds.index, columns=names)


# --------------------------------------------------------------------------------------
# 组装全部模型预测
# --------------------------------------------------------------------------------------
def build_model_panel(feat: pd.DataFrame, ev: pd.DataFrame, top: pd.DataFrame) -> Dict[str, pd.DataFrame]:
    dates = pd.DatetimeIndex(feat["date"])
    y = pd.Series(feat["ret"].to_numpy(dtype=float) * 100.0, index=dates, name="y")
    days = np.r_[np.nan, np.diff(dates.values).astype("timedelta64[D]").astype(float)]
    fee_pct = FEE_ANNUAL * days / 365.0 * 100.0

    panel = pd.DataFrame({"y": y})
    panel["m0_zero"] = 0.0
    panel["m0_prev"] = y.shift(1)
    panel["m1_bench"] = feat["bench_ret"].to_numpy() * 100.0 - fee_pct

    h = build_holdings_prediction(feat, ev, top)
    panel["m2_hold"] = h["m2_pred"].reindex(dates).to_numpy()
    panel["m2_top_w"] = h["m2_top_w"].reindex(dates).to_numpy()
    panel["m2_resid_w"] = h["m2_resid_w"].reindex(dates).to_numpy()

    X = feat[FACTORS].to_numpy(dtype=float)
    ydec = feat["ret"].to_numpy(dtype=float)

    # M3: 纯因子
    m3, m3_beta = rolling_nnls(dates, X, ydec, WIN_BASE, LAM, FACTORS)
    panel["m3_factor"] = m3.to_numpy()
    m3_beta.to_csv(DATA / "m3_betas.csv")

    # M4: 因子 + 持仓信号（持仓信号在 t 日盘前已知：由 t-1 权重与 t 日行情算出）
    m2_sig = panel["m2_hold"].to_numpy(dtype=float) / 100.0
    Xa = np.column_stack([X, m2_sig])
    m4_betas = {}
    panel["m4_aug"] = np.nan
    aug_cols = {}
    for W in (30, 60, 120):
        p_aug, b_aug = rolling_nnls(dates, Xa, ydec, W, LAM, FACTORS + ["m2_signal"])
        col = f"m4_aug_w{W}"
        panel[col] = p_aug.to_numpy()
        aug_cols[W] = col
        m4_betas[W] = b_aug
        if W == WIN_BASE:
            panel["m4_aug"] = p_aug.to_numpy()
    m4_betas[WIN_BASE].to_csv(DATA / "m4_betas.csv")

    # M5: 在线自适应集成
    experts = pd.DataFrame({
        "e_m2": panel["m2_hold"],
        "e_aug30": panel[aug_cols[30]],
        "e_aug60": panel[aug_cols[60]],
        "e_aug120": panel[aug_cols[120]],
    })
    m5, w5 = hedge_blend(experts, y)
    panel["m5_ensemble"] = m5.to_numpy()
    w5.to_csv(DATA / "m5_expert_weights.csv")

    # 首个交易日无前值 → 丢弃
    panel = panel.iloc[1:].copy()
    return {"panel": panel, "m3_beta": m3_beta.iloc[1:], "m4_beta": m4_betas[WIN_BASE].iloc[1:],
            "m5_weights": w5.iloc[1:], "m2_detail": h}


if __name__ == "__main__":
    feat, ev, top = load_all()
    res = build_model_panel(feat, ev, top)
    res["panel"].to_csv(DATA / "model_panel.csv")
    print(res["panel"].tail(3).round(3).to_string())
    print("saved data/model_panel.csv")
