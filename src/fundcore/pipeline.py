# -*- coding: utf-8 -*-
"""通用影子管线：公共行情 + 产品NAV + 季报持仓 → features → 滚动G4影子模型。

所有输出写入 data/funds/<code>/ 与 output/funds/<code>/；新基金只做 shadow，不改 012920 参数与 lockbox。
"""
from __future__ import annotations

import logging
import importlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from .data_contracts import load_nav

from .registry import FundContext, get_registry
LOG = logging.getLogger(__name__)

CST = timezone(timedelta(hours=8))

BASE_FACTORS = ["SOX", "NDX", "SPX", "IXIC", "ACWI", "HSTECH", "HSI", "CSI800", "CYB", "CBOND"]
ETF_FACTORS = ["EEM", "EWY", "EWT", "QQQ", "SPY", "SOXX", "SMH"]
CNY_FACTORS = ["ACWI", "HSI", "SOX", "NDX", "HSTECH"]


def _load_price_series(common: Path, key: str) -> Optional[pd.Series]:
    pj = json.loads((common / "prices_v2.json").read_text(encoding="utf-8"))
    bucket = None
    if key.startswith("US:") or key.startswith("IDX:"):
        bucket = pj.get("stocks", {}).get(key) or pj.get("factors", {}).get(key)
    if bucket is None:
        return None
    rows = bucket.get("rows") or []
    if not rows:
        return None
    s = pd.Series({str(r["date"]): float(r["close"]) for r in rows if r.get("close") is not None})
    s.index = pd.to_datetime(s.index)
    return s.sort_index()


def _index_series(common: Path, name: str) -> pd.Series:
    p = common / f"idx_{name}.csv"
    if not p.exists():
        return pd.Series(dtype=float)
    d = pd.read_csv(p)
    d["date"] = pd.to_datetime(d["date"])
    return d.drop_duplicates("date").set_index("date")["close"].astype(float).sort_index()


def _daily_ret(s: Optional[pd.Series]) -> pd.Series:
    if s is None or s.empty:
        return pd.Series(dtype=float)
    # 仅使用原始/公共缓存；若缓存含未复权跳变，沿用 prices_adjusted 优先
    return s.pct_change().fillna(0.0)


def build_features(ctx: FundContext) -> pd.DataFrame:
    common = ctx.common_data
    nav = load_nav(ctx.path("nav.csv"), parse_dates=True).sort_values("date").reset_index(drop=True)
    if nav.empty:
        raise RuntimeError(f"{ctx.code} 缺少 nav.csv")
    # V3.3.2：历史回填后从 2022-01-01 起构建特征（公共因子/个股行情已回溯至 2021）
    start = pd.Timestamp(getattr(ctx, "spec", {}).get("features_start", "2022-01-01"))
    nav = nav[nav["date"] >= start].reset_index(drop=True)
    feat = pd.DataFrame({"date": nav["date"], "nav": nav["nav"].astype(float), "ret": nav["nav"].pct_change().fillna(0.0)})
    feat["ret"] = nav["nav"].pct_change().fillna(0.0).values

    # 公共指数：同日收益
    for name in BASE_FACTORS:
        s = _index_series(common, name)
        r = _daily_ret(s)
        feat[f"r_{name}"] = feat["date"].map(r).fillna(0.0).values

    # 公共 ETF/个股缓存因素
    for name in ETF_FACTORS:
        key = f"US:{name}"
        s = _load_price_series(common, key)
        r = _daily_ret(s)
        if r.empty:
            feat[f"r_{name.lower()}"] = 0.0
        else:
            feat[f"r_{name.lower()}"] = feat["date"].map(r).fillna(0.0).values

    # 汇率（USD/CNY, HKD/CNY 中间价）与人民币折算收益
    fx = pd.read_csv(common / "fx_mid.csv")
    fx["date"] = pd.to_datetime(fx["date"])
    fx = fx.drop_duplicates("date").set_index("date").sort_index()
    for col in ("usd", "hkd"):
        if col in fx.columns:
            r = fx[col].astype(float).pct_change().fillna(0.0)
            feat[f"fx_{col}"] = feat["date"].map(r).fillna(0.0).values
        else:
            feat[f"fx_{col}"] = 0.0
    for name in CNY_FACTORS:
        col = f"r_{name}"
        if col not in feat:
            feat[col] = 0.0
        # USD 指数用 usd 折算；恒生/港股用 hkd
        fxcol = "fx_hkd" if name in ("HSI", "HSTECH") else "fx_usd"
        feat[f"{col}_cny"] = (1 + feat[col]) * (1 + feat[fxcol]) - 1

    # 持仓快照 → r_port / r_top10 / 持仓快照信息
    h = pd.read_csv(ctx.path("holdings_top10.csv"))
    h["report_date"] = pd.to_datetime(h["report_date"])
    if not h.empty:
        # 披露生效日：Q1/Q3 报告后约 30 天，Q4 年报后约 90 天，Q2 中报后约 55 天
        def eff_date(rd: pd.Timestamp) -> pd.Timestamp:
            m = rd.month
            if m == 3:
                return rd + pd.Timedelta(days=30)
            if m == 6:
                return rd + pd.Timedelta(days=55)
            if m == 9:
                return rd + pd.Timedelta(days=30)
            return rd + pd.Timedelta(days=90)
        snaps = []
        for rd, g in h.groupby("report_date"):
            w = g.groupby("proxy_key")["weight"].sum().to_dict()
            snaps.append({"report_date": rd, "effective_date": eff_date(rd), "weights": w, "top10_sum": float(g["weight"].sum())})
        snaps = sorted(snaps, key=lambda x: x["effective_date"])
    else:
        snaps = []

    # 预加载代理收益序列
    proxy_ret: Dict[str, pd.Series] = {}
    for snap in snaps:
        for pk in snap["weights"]:
            if pk not in proxy_ret:
                proxy_ret[pk] = _daily_ret(_load_price_series(common, pk))

    def weights_at(d: pd.Timestamp):
        if not snaps:
            return None
        cur = [s for s in snaps if s["effective_date"] <= d]
        return cur[-1] if cur else snaps[0]

    r_port = np.zeros(len(feat)); r_top10 = np.zeros(len(feat)); top10_sum = np.zeros(len(feat))
    resid_proxy = getattr(ctx_adapter(ctx), "RESIDUAL_PROXY", "US:QQQ") if False else "US:QQQ"
    for i, d in enumerate(feat["date"]):
        snap = weights_at(d)
        if not snap:
            continue
        val = 0.0; val_top = 0.0; sw = 0.0
        for pk, w in snap["weights"].items():
            r = proxy_ret.get(pk)
            rr = float(r.get(d, 0.0)) if r is not None else 0.0
            val += w * rr; val_top += w * rr; sw += w
        # 残余权重使用产品级 residual proxy（由 adapter 提供）；缺省 QQQ
        rp = getattr(ctx_adapter(ctx), "RESIDUAL_PROXY", "US:QQQ") if False else "US:QQQ"
        try:
            adapter = importlib.import_module(f"funds.{ctx.code}.adapter")
            rp = getattr(adapter, "RESIDUAL_PROXY", rp)
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as _e:
            LOG.debug("suppressed exception: %s", _e)
        rr_res = float(proxy_ret.get(rp, pd.Series(dtype=float)).get(d, 0.0)) if proxy_ret.get(rp) is not None else float(feat.iloc[i].get(f"r_{rp.split(':')[-1]}", 0.0))
        val += max(0.0, 1.0 - sw) * rr_res
        r_port[i] = val; r_top10[i] = val_top; top10_sum[i] = sw
    feat["r_port"] = r_port
    feat["r_top10"] = r_top10
    feat["top10_weight_sum"] = top10_sum

    # 基准代理收益
    try:
        adapter = importlib.import_module(f"funds.{ctx.code}.adapter")
        bench = adapter.benchmark_returns(feat) if hasattr(adapter, "benchmark_returns") else None
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        bench = None
    feat["bench_ret"] = bench if bench is not None else feat["r_port"]
    feat["fee_daily"] = 0.014 / 365.0
    feat.to_csv(ctx.path("features.csv"), index=False, encoding="utf-8")
    return feat


def ctx_adapter(ctx: FundContext):
    return None


def rolling_calib(df: pd.DataFrame, base_col: str, factor_cols: List[str], W: int = 20, LAG: int = 2, fee_annual: float = 0.014) -> pd.DataFrame:
    n = len(df)
    dates = pd.to_datetime(df["date"])
    days = dates.diff().dt.days.fillna(1).clip(lower=1).to_numpy()
    fee = fee_annual / 365.0 * days
    rf = df["ret"].to_numpy(dtype=float)
    base = df[base_col].to_numpy(dtype=float)
    Xb = [np.ones(n), base]
    for f in factor_cols:
        Xb.append(df[f].to_numpy(dtype=float) if f in df else np.zeros(n))
    X = np.column_stack(Xb)
    pred = np.full(n, np.nan)
    coef = np.full((n, X.shape[1]), np.nan)
    for i in range(W + LAG, n):
        tr = slice(i - LAG - W + 1, i - LAG + 1)
        y = rf[tr] + fee[tr]
        try:
            b = np.linalg.lstsq(X[tr], y, rcond=None)[0]
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            continue
        pred[i] = (X[i] @ b - fee[i]) * 100.0
        coef[i] = b
    out = df.copy()
    out["pred_g4"] = pred
    out["pred_port"] = base * 100.0 - fee * 100.0
    out["fee"] = fee
    for j, nm in enumerate(["alpha", "beta"] + factor_cols):
        out[f"coef_{nm}"] = coef[:, j]
    return out


def run_shadow(ctx: FundContext, W: int = 20, LAG: int = 2) -> Dict:
    ctx.ensure_dirs()
    feat = build_features(ctx)
    mp = ctx.spec.get("model_profile", {})
    base_col = mp.get("base_col", "r_port")
    factor_cols = mp.get("factors", ["r_smh", "r_eem"])
    mp.update({"W": W, "LAG": LAG})
    df = rolling_calib(feat, base_col, factor_cols, W=W, LAG=LAG, fee_annual=float(mp.get("fee_annual", 0.014)))
    df.to_csv(ctx.path("features.csv"), index=False, encoding="utf-8")  # 追加模型列（保留兼容列）
    df.to_csv(ctx.path("shadow_backtest.csv"), index=False, encoding="utf-8")

    valid = df.dropna(subset=["pred_g4"]).copy()
    def metrics(sub: pd.DataFrame) -> Dict:
        if sub.empty:
            return {"n": 0}
        act = sub["ret"].to_numpy() * 100.0
        p = sub["pred_g4"].to_numpy()
        base_p = sub["pred_port"].to_numpy()
        err = p - act
        abs_a = np.abs(act)
        return {
            "n": int(len(sub)),
            "start": str(sub["date"].iloc[0].date()) if hasattr(sub["date"].iloc[0], "date") else str(sub["date"].iloc[0]),
            "end": str(sub["date"].iloc[-1].date()) if hasattr(sub["date"].iloc[-1], "date") else str(sub["date"].iloc[-1]),
            "mae": round(float(np.mean(np.abs(err))), 4),
            "rmse": round(float(np.sqrt(np.mean(err ** 2))), 4),
            "dir_acc": round(float(np.mean(np.sign(p) == np.sign(act))), 4),
            "corr": round(float(np.corrcoef(p, act)[0, 1]), 4) if np.std(p) > 0 and np.std(act) > 0 else None,
            "base_mae": round(float(np.mean(np.abs(base_p - act))), 4),
            "base_dir_acc": round(float(np.mean(np.sign(base_p) == np.sign(act))), 4),
        }
    m_all = metrics(valid)
    m_60 = metrics(valid.tail(60))
    m_20 = metrics(valid.tail(20))
    latest = df.iloc[-1]
    # 最近一日模型预测与可读快照
    latest_dict = {
        "date": str(latest["date"].date()),
        "nav": round(float(latest["nav"]), 4),
        "ret_pct": round(float(latest["ret"]) * 100.0, 4),
        "pred_g4_pct": (round(float(latest["pred_g4"]), 4) if pd.notna(latest["pred_g4"]) else None),
        "pred_port_pct": round(float(latest["pred_port"]), 4),
        "bench_ret_pct": round(float(latest["bench_ret"]) * 100.0, 4),
        "top10_weight_sum": round(float(latest.get("top10_weight_sum", 0.0)), 4),
        "base_col": base_col,
        "factors": factor_cols,
        "W": W, "LAG": LAG,
        "tier": mp.get("tier", "L2-shadow"),
        "shadow": True,
        "disclaimer": "影子模型：常规仓位/行业代理估算，非官方净值；proxy 收益来自公共行情缓存；不使用 012920 参数与 lockbox。",
        "coef": {k: (None if pd.isna(latest.get(k)) else round(float(latest.get(k)), 6)) for k in ["coef_alpha", "coef_beta"] + [f"coef_{x}" for x in factor_cols]},
    }
    snap = {
        "schema_version": 1,
        "code": ctx.code,
        "name": ctx.short_name,
        "generated_at": datetime.now(tz=CST).isoformat(timespec="seconds"),
        "profile": ctx.spec,
        "latest": latest_dict,
        "metrics": {"all": m_all, "last60": m_60, "last20": m_20},
        "holdings": latest_holdings(ctx),
        "nav_series": nav_series_tail(ctx, 120),
    }
    (ctx.out("shadow_metrics.json")).write_text(json.dumps({
        "code": ctx.code, "name": ctx.short_name, "generated_at": snap["generated_at"],
        "model_profile": mp, "metrics": snap["metrics"], "latest": latest_dict,
        "note": "新基金影子基线：公开净值/季报 + 公共因子代理；非官方估值，不构成投资建议。"
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    (ctx.out("shadow_latest.json")).write_text(json.dumps(snap, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"code": ctx.code, "metrics": snap["metrics"], "latest": latest_dict, "rows": len(df)}


def latest_holdings(ctx: FundContext) -> Dict:
    p = ctx.path("holdings_top10.csv")
    if not p.exists():
        return {"report_date": None, "rows": [], "sum_weight": 0.0}
    h = pd.read_csv(p)
    if h.empty:
        return {"report_date": None, "rows": [], "sum_weight": 0.0}
    last = h[h["report_date"] == h["report_date"].max()].copy()
    rows = last[["code", "name", "weight", "market", "proxy_key"]].to_dict("records")
    for r in rows:
        r["weight"] = round(float(r["weight"]) * 100.0, 2)
    return {"report_date": str(last["report_date"].iloc[0]), "rows": rows, "sum_weight": round(float(last["weight"].sum()) * 100.0, 2)}


def nav_series_tail(ctx: FundContext, n: int = 120) -> List[Dict]:
    nav = load_nav(ctx.path("nav.csv"))
    if nav.empty:
        return []
    nav = nav.tail(n)
    out = []
    for i, r in nav.iterrows():
        out.append({"date": str(r["date"]), "nav": round(float(r["nav"]), 4),
                    "pct_chg": (None if pd.isna(r.get("pct_chg")) else round(float(r["pct_chg"]), 4))})
    return out


def run_all_new_funds(root: Optional[Path] = None, codes: Optional[List[str]] = None) -> List[Dict]:
    reg = get_registry(root=root)
    out = []
    for ctx in reg.values():
        if codes and ctx.code not in codes:
            continue
        if ctx.code == "012920":
            continue
        out.append(run_shadow(ctx))
    return out