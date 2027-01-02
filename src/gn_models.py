# -*- coding: utf-8 -*-
"""
gn_models.py — V2 V0.2.0 模型层：G3 全持仓重建核心 / G4 两段式滚动校准 / G5 标准化因子扩展校准

依据 V2 方案 §4（G3/G4/G5）与 WorkBuddy v2 方法（复现并对照）：
  G3  r_core_t：生效快照（季报前十 + 权益仓位/国别约束，或中报/年报全持仓）→
      非前十 50% 用上一期全持仓非前十按国别分配 + 50% 按国别映射因子；现金收益 0；
      权重按 w_i(d0)=w_i(s)·(1+R_i(s→d0))/(1+R_nav(s→d0)) 每日漂移；扣费 1.40%/365×天数。
  G4  两段式滚动校准：R_nav,t + fee_t = α_t + β_t·r_core_t + γ_t·R_SMH,t + δ_t·R_ChiNext,t + ε，
      窗口 W=20、LAG=2（预测 t 只用截至 t-2 的标签）。
  G5  标准化因子扩展校准：特征在滚动窗口内 z-score 标准化，分组约束（核心/因子系数非负）+
      岭惩罚（Ridge positive），因子集 [core, SMH, QQQ, ChiNext, HSI]。

数据：data/nav.csv、data/holdings_full.csv、data/quarterly_ref.json、data/holdings_top10.csv、
      data/security_master.csv、data/prices_v2.json（WorkBuddy 行情库，US 未复权价已做拆股还原）。
产物：data/model_g_panel.csv、output/gn_pk_daily.csv、output/gn_pk_metrics.json、
      output/live_estimate_g_20261230.json
"""
from __future__ import annotations

import bisect
import json
import math
from collections import defaultdict
from datetime import date as _date
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = ROOT / "output"
OUT.mkdir(exist_ok=True)

# ---------------------------------------------------------------- 价格库与汇率
NAV = {}
for r in pd.read_csv(DATA / "nav.csv", parse_dates=["date"]).itertuples(index=False):
    NAV[r.date.strftime("%Y-%m-%d")] = float(r.nav)
DATES = sorted(NAV)

_PJ = json.loads((DATA / "prices_v2.json").read_text(encoding="utf-8"))
SPLIT_LOG = []


def _adjust_splits(rows):
    rows = [dict(r) for r in rows]
    for i in range(1, len(rows)):
        prev, cur = rows[i - 1]["close"], rows[i]["close"]
        if prev <= 0 or cur <= 0:
            continue
        ratio = prev / cur
        if ratio > 1.7:
            k = min([2, 3, 4, 5, 6, 8, 10, 15, 20], key=lambda x: abs(math.log(ratio / x)))
            if abs(math.log(ratio / k)) < 0.22:
                for j in range(i, len(rows)):
                    rows[j]["close"] = round(rows[j]["close"] * k, 6)
                SPLIT_LOG.append((rows[i]["date"], k, round(ratio, 2)))
    return rows


# D7：优先读取 build_price_data.py 生成的复权序列（原始/复权分离）；无则回退到旧逻辑现场还原
PRICES = {}
_ADJ = DATA / "prices_adjusted.json"
if _ADJ.exists():
    _PA = json.loads(_ADJ.read_text(encoding="utf-8"))
    for k, v in _PA["stocks"].items():
        PRICES[k] = v["rows"]
    for k, v in _PA["factors"].items():
        PRICES[k] = v["rows"]
    if (DATA / "price_adjustments.csv").exists():
        for r in pd.read_csv(DATA / "price_adjustments.csv").itertuples(index=False):
            SPLIT_LOG.append((str(r.split_date), int(r.factor), float(r.ratio_raw)))
else:
    for k, v in _PJ["stocks"].items():
        PRICES[k] = _adjust_splits(v["rows"]) if k.startswith("US:") else v["rows"]
    for k, v in _PJ["factors"].items():
        PRICES[k] = _adjust_splits(v["rows"]) if k.startswith("US:") else v["rows"]
FX = _PJ["fx"]
FXD = sorted(FX)
PD = {k: sorted(r["date"] for r in rows) for k, rows in PRICES.items()}
PM = {k: {r["date"]: r["close"] for r in rows} for k, rows in PRICES.items()}


def last_le(seq, d):
    i = bisect.bisect_right(seq, d) - 1
    return seq[i] if i >= 0 else None


def last_nav_date(d):
    i = bisect.bisect_right(DATES, d) - 1
    return DATES[i] if i >= 0 else None


def fx_cny(currency, d):
    dd = last_le(FXD, d)
    if dd is None:
        return 1.0
    r = FX[dd]
    if currency == "CNY":
        return 1.0
    if currency == "USD":
        return r["CNY"]
    return r["CNY"] / r[currency]


CUR = {"US": "USD", "CH": "CNY", "HK": "HKD", "KR": "KRW", "JP": "JPY", "TW": "TWD", "DE": "EUR"}
# 无本地行情的 proxies（与 WorkBuddy 一致；报告/页面需明确披露）
PROXY = {
    "JP:285A": ("US:SNDK", "USD"), "JP:8035": ("US:SMH", "USD"), "JP:4062": ("US:SMH", "USD"),
    "JP:6981": ("US:SMH", "USD"), "JP:5803": ("US:SMH", "USD"), "JP:5332": ("US:SPY", "USD"),
    "TW:3037": ("US:SMH", "USD"), "DE:AIXA": ("US:SMH", "USD"),
}
MKT_TO_PX = {"A": "CH", "US": "US", "HK": "HK", "KR": "KR", "JP": "JP", "TW": "TW", "DE": "DE"}
M2C = {"US": "US", "CH": "CN", "A": "CN", "HK": "HK", "KR": "KR", "JP": "JP", "TW": "TW", "DE": "DE"}
CNAME = {"美国": "US", "中国": "CN", "中国内地": "CN", "中国香港": "HK", "日本": "JP", "韩国": "KR", "中国台湾": "TW", "德国": "DE"}


def price_key(market, code):
    market = {"KS": "KR", "KQ": "KR", "A": "CH"}.get(market, market)
    code = str(code).strip()
    for c in [code, code.zfill(5) if code.isdigit() and market == "HK" else code]:
        k = f"{market}:{c}"
        if k in PRICES:
            return k, CUR.get(market, "CNY")
    k0 = f"{market}:{code}"
    if k0 in PROXY and PROXY[k0][0] in PRICES:
        return PROXY[k0]
    # 港股去零兜底
    if market == "HK" and code.isdigit():
        k2 = f"HK:{int(code)}"
        if k2 in PRICES:
            return k2, "HKD"
    return None, None


def ret_local(key, d0, d1):
    a, b = last_le(PD[key], d0), last_le(PD[key], d1)
    if not a or not b or PM[key][a] == 0:
        return None
    return PM[key][b] / PM[key][a] - 1.0


def ret_cny(key, cur, d0, d1):
    r = ret_local(key, d0, d1)
    if r is None:
        return 0.0
    if cur == "CNY":
        return r
    f0, f1 = fx_cny(cur, d0), fx_cny(cur, d1)
    return (1 + r) * (f1 / f0) - 1.0


# ---------------------------------------------------------------- 快照与事件
HF = pd.read_csv(DATA / "holdings_full.csv", dtype={"code": str, "code_norm": str})
HQ = json.loads((DATA / "quarterly_ref.json").read_text(encoding="utf-8"))
TOP = pd.read_csv(DATA / "holdings_top10.csv", dtype={"code": str})
SM = pd.read_csv(DATA / "security_master.csv", dtype={"code": str})
SM_MKT = dict(zip(SM["code"].str.upper(), SM["market"]))


def eff_date(disclosed):
    i = bisect.bisect_right(DATES, disclosed)
    return DATES[i] if i < len(DATES) else None


def full_snapshot(asof):
    sub = HF[(HF["report_date"] == asof) & (HF["pct_nav"] > 0)]
    rows = []
    for r in sub.itertuples(index=False):
        key, cur = price_key(MKT_TO_PX.get(r.market, r.market), r.code_norm)
        if not key:
            continue
        rows.append({"code": r.code_norm, "market": r.market, "country": M2C.get(r.market, r.market), "key": key,
                     "cur": cur, "w": float(r.pct_nav) / 100.0, "name": str(r.name_cn)})
    return rows


def _mkt_of_top(code):
    c = str(code).strip().upper()
    if c in SM_MKT:
        return SM_MKT[c]
    try:
        from models import market_of
        return market_of(c)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return "UNKNOWN"


def quarter_weights(asof):
    q = HQ[asof]
    eq = float(q["eq_nav"]) / 100.0
    top = []
    tsub = TOP[TOP["report_date"] == asof].sort_values("seq").head(10)
    for r in tsub.itertuples(index=False):
        code = str(r.code).strip()
        mkt = _mkt_of_top(code)
        key, cur = price_key(MKT_TO_PX.get(mkt, mkt), code)
        if not key:
            continue
        top.append({"code": code, "market": mkt, "country": M2C.get(mkt, mkt), "key": key, "cur": cur,
                    "w": float(r.weight), "name": str(r.name)})
    top_sum = sum(x["w"] for x in top)
    rem_total = max(0.0, eq - top_sum)
    ctry = {CNAME[k]: v / 100.0 for k, v in q.get("country", {}).items() if k in CNAME}
    top_ctry = defaultdict(float)
    for x in top:
        top_ctry[x["country"]] += x["w"]
    rem_c = {c: max(0.0, v - top_ctry.get(c, 0.0)) for c, v in ctry.items()}
    s = sum(rem_c.values())
    if s > 1e-12:
        rem_c = {c: v * rem_total / s for c, v in rem_c.items()}
    out = list(top)
    leftover = rem_total - sum(rem_c.values())
    # 上一期全持仓（asof 之前的最近一期 full）
    full_dates = sorted(HF["report_date"].unique())
    prev_full = [d for d in full_dates if d < asof]
    if prev_full:
        base = full_snapshot(prev_full[-1])
    else:
        base = []
    top_codes = {x["code"].zfill(5) if x["market"] == "HK" and x["code"].isdigit() else x["code"] for x in top}
    rest = [b for b in base if b["code"] not in top_codes]
    by_c = defaultdict(list)
    for b in rest:
        by_c[b["country"]].append(b)
    pool = []
    for c, amt in rem_c.items():
        lst = by_c.get(c, [])
        sw = sum(b["w"] for b in lst)
        if lst and sw > 0:
            for b in lst:
                out.append({**b, "w": 0.5 * amt * b["w"] / sw})
        else:
            pool.append(amt)
    # 50% 国别映射因子
    PROXY_BY_C = {"US": [("US:SMH", "USD", 0.5), ("US:QQQ", "USD", 0.5)], "CN": [("IDX:399006", "CNY", 1.0)],
                  "HK": [("IDX:HSTECH", "CNY", 1.0)], "JP": [("US:SMH", "USD", 1.0)], "KR": [("US:EWY", "USD", 1.0)],
                  "TW": [("US:EWT", "USD", 1.0)], "DE": [("US:EWG", "USD", 1.0)]}
    for c, amt in rem_c.items():
        for key, cur, share in PROXY_BY_C.get(c, [("US:ACWI", "USD", 1.0)]):
            out.append({"code": "IDX_" + key.replace(":", "_"), "market": key.split(":")[0], "country": c, "key": key,
                        "cur": cur, "w": 0.5 * amt * share, "name": key})
    need = sum(pool) + 0.5 * max(0.0, leftover)
    if need > 1e-9:
        if rest:
            sw = sum(b["w"] for b in rest)
            for b in rest:
                out.append({**b, "w": need * b["w"] / sw})
        else:
            out.append({"code": "IDX_US_ACWI", "market": "US", "country": "US", "key": "US:ACWI", "cur": "USD",
                        "w": need, "name": "ACWI"})
    agg = {}
    for x in out:
        k = x["key"]
        if k in agg:
            agg[k]["w"] += x["w"]
        else:
            agg[k] = dict(x)
    return list(agg.values())


FULL_PUB_FALLBACK = {"2022-06-30": "2022-08-30", "2022-12-31": "2023-03-30", "2023-06-30": "2023-08-30",
                     "2023-12-31": "2024-03-29", "2024-06-30": "2024-08-30", "2024-12-31": "2025-03-31",
                     "2025-06-30": "2025-08-30", "2025-12-31": "2026-03-31", "2026-06-30": "2026-08-31"}


def _load_full_pub(events_path=None):
    """中报/年报公告日：优先取 disclosure_events.csv 动态解析结果，历史值作兜底。"""
    mp = dict(FULL_PUB_FALLBACK)
    p = Path(events_path) if events_path is not None else DATA / "disclosure_events.csv"
    if p.exists():
        try:
            d = pd.read_csv(p, dtype=str)
            if {"event_type", "report_date", "pub_date"}.issubset(d.columns):
                d = d[d["event_type"].isin(["中报", "年报"])]
                for _, r in d.iterrows():
                    rd = str(r.get("report_date", "")).strip()
                    pub = str(r.get("pub_date", "")).strip()
                    if not rd or rd == "nan" or not pub or pub == "nan":
                        continue
                    mp[rd] = min(mp[rd], pub) if rd in mp else pub
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:  # 保留历史兜底，不因增量文件格式问题阻断模型
            print(f"[gn_models] 读取 disclosure_events 失败，使用内置 FULL_PUB：{e}")
    return mp


FULL_PUB = _load_full_pub()


def build_events():
    events = []
    for asof, q in HQ.items():
        events.append({"asof": asof, "published": q["disclosed"], "eff": eff_date(q["disclosed"]), "src": "q",
                       "weights": quarter_weights(asof)})
    for asof, pub in FULL_PUB.items():
        if asof not in set(HF["report_date"]):
            continue
        events.append({"asof": asof, "published": pub, "eff": eff_date(pub), "src": "full",
                       "weights": full_snapshot(asof)})
    events = [e for e in events if e["eff"]]
    events.sort(key=lambda e: (e["eff"], 0 if e["src"] == "q" else 1))
    return events


EVENTS = build_events()


def snapshot_at(d):
    ev = [e for e in EVENTS if e["eff"] <= d]
    return ev[-1] if ev else None


def series(start="2024-09-02", end=None):
    end = end or DATES[-1]
    rows = []
    for d in DATES:
        if d < start or d > end:
            continue
        i = DATES.index(d)
        d0 = DATES[i - 1]
        e = snapshot_at(d)
        if e is None:
            continue
        s = last_nav_date(e["asof"])
        s = s if s and s <= d0 else d0
        rnav = NAV[d0] / NAV[s] - 1 if NAV.get(s) else 0.0
        rc = rc_static = sumw = sumw_drift = 0.0
        for h in e["weights"]:
            w0 = h["w"]
            ri = ret_cny(h["key"], h["cur"], s, d0)
            wd = w0 * (1 + ri) / (1 + rnav) if rnav else w0
            rday = ret_cny(h["key"], h["cur"], d0, d)
            rc += wd * rday
            rc_static += w0 * rday
            sumw += w0
            sumw_drift += wd
        days = (_date.fromisoformat(d) - _date.fromisoformat(d0)).days
        fee = 0.014 / 365 * days
        rows.append({"date": d, "d0": d0, "y": (NAV[d] / NAV[d0] - 1) * 100, "rf": NAV[d] / NAV[d0] - 1,
                     "core": rc, "core_static": rc_static, "fee": fee, "days": days, "src": e["src"],
                     "asof": e["asof"], "sumw": sumw, "sumw_drift": sumw_drift})
    return rows


# ---------------------------------------------------------------- 因子与校准
def f_ret(name, r):
    if name == "CN":
        return ret_cny("IDX:399006", "CNY", r["d0"], r["date"])
    if name == "HSI":
        return ret_cny("IDX:HSI", "CNY", r["d0"], r["date"])
    if name == "HSTECH":
        return ret_cny("IDX:HSTECH", "CNY", r["d0"], r["date"])
    return ret_cny("US:" + name, "USD", r["d0"], r["date"])


W_DEF, LAG_DEF = 20, 2


def predict_calib(rows, base, factors, W=W_DEF, LAG=LAG_DEF):
    n = len(rows)
    rf = np.array([r["rf"] for r in rows]); fee = np.array([r["fee"] for r in rows])
    fX = np.column_stack([np.array([f_ret(f, r) for r in rows]) for f in factors]) if factors else np.empty((n, 0))
    X = np.column_stack([np.ones(n), base, fX])
    p = np.full(n, np.nan)
    for i in range(W + LAG, n):
        tr = slice(i - LAG - W + 1, i - LAG + 1)
        b = np.linalg.lstsq(X[tr], rf[tr] + fee[tr], rcond=None)[0]
        p[i] = b[0] + b[1] * base[i] + (X[i, 2:] @ b[2:] if fX.shape[1] else 0.0) - fee[i]
    return p * 100.0  # 转 %


def predict_g5(rows, base, factors=("SMH", "QQQ", "CN", "HSI"), W=W_DEF, LAG=LAG_DEF, alpha=5.0):
    """标准化因子扩展校准：窗口内 z-score + Ridge(positive=True)。"""
    from sklearn.linear_model import Ridge
    n = len(rows)
    rf = np.array([r["rf"] for r in rows]); fee = np.array([r["fee"] for r in rows])
    F = np.column_stack([base] + [np.array([f_ret(f, r) for r in rows]) for f in factors])
    p = np.full(n, np.nan)
    for i in range(W + LAG, n):
        tr = slice(i - LAG - W + 1, i - LAG + 1)
        Xtr, Xte = F[tr], F[i:i + 1]
        mu, sd = Xtr.mean(0), Xtr.std(0)
        sd = np.where(sd < 1e-12, 1.0, sd)
        model = Ridge(alpha=alpha, positive=True)
        model.fit((Xtr - mu) / sd, rf[tr] + fee[tr])
        p[i] = float(model.predict((Xte - mu) / sd)[0]) - fee[i]
    return p * 100.0


def _metrics(pred_pct, y_pct):
    e = pred_pct - y_pct
    ok = np.isfinite(e)
    if ok.sum() == 0:
        return {}
    e = e[ok]; p = pred_pct[ok]; a = y_pct[ok]
    ae = np.abs(e)
    return {"n": int(ok.sum()), "mae": round(float(ae.mean()), 3), "rmse": round(float(np.sqrt((e ** 2).mean())), 3),
            "bias": round(float(e.mean()), 3), "p95_abs": round(float(np.percentile(ae, 95)), 3),
            "max_abs": round(float(ae.max()), 3), "hit": round(float((np.sign(p) == np.sign(a)).mean()), 4),
            "corr": round(float(np.corrcoef(p, a)[0, 1]) if np.std(p) > 0 else 0.0, 4),
            "within_0.5pp": round(float((ae <= 0.5).mean()), 4), "within_1pp": round(float((ae <= 1.0).mean()), 4)}


def dm_test(e1, e2, lag=5):
    d = np.abs(e1) - np.abs(e2)
    T = len(d); dbar = d.mean()
    gamma = [np.sum((d[k:] - dbar) * (d[:-k] - dbar)) / T for k in range(1, lag + 1)]
    var = (np.mean((d - dbar) ** 2) + 2 * sum((1 - k / (lag + 1)) * gamma[k - 1] for k in range(1, lag + 1))) / T
    stat = dbar / math.sqrt(var) if var > 0 else 0.0
    from scipy import stats
    return {"mean_diff_pp": round(float(dbar), 4), "dm_stat": round(float(stat), 2),
            "p_value": round(float(2 * (1 - stats.norm.cdf(abs(stat)))), 6), "n": int(T)}


def block_boot(e1, e2, B=2000, bl=5, seed=20261231):
    rng = np.random.default_rng(seed)
    d = np.abs(e1) - np.abs(e2)
    T = len(d); nb = int(math.ceil(T / bl)); out = []
    for _ in range(B):
        starts = rng.integers(0, T - bl + 1, nb)
        s = np.concatenate([d[a:a + bl] for a in starts])[:T]
        out.append(s.mean())
    out = np.array(out)
    return {"mean_diff_pp": round(float(d.mean()), 4), "ci_lo": round(float(np.percentile(out, 2.5)), 4),
            "ci_hi": round(float(np.percentile(out, 97.5)), 4), "prob_better": round(float((out > 0).mean()), 4)}


def calib_coef_history(rows, base, factors=("SMH", "CN"), W=W_DEF, LAG=LAG_DEF):
    """G4 每日滚动系数时间序列（α/β_core/γ_SMH/δ_CN），用于 MR2 风格暴露与审计。"""
    n = len(rows)
    rf = np.array([r["rf"] for r in rows]); fee = np.array([r["fee"] for r in rows])
    fX = np.column_stack([np.array([f_ret(f, r) for r in rows]) for f in factors]) if factors else np.empty((n, 0))
    X = np.column_stack([np.ones(n), base, fX])
    out = []
    for i in range(W + LAG, n):
        tr = slice(i - LAG - W + 1, i - LAG + 1)
        b = np.linalg.lstsq(X[tr], rf[tr] + fee[tr], rcond=None)[0]
        pred = (b[0] + b[1] * base[i] + (X[i, 2:] @ b[2:] if fX.shape[1] else 0.0) - fee[i]) * 100
        out.append({"date": rows[i]["date"], "alpha_pct": round(float(b[0]) * 100, 4),
                    "beta_core": round(float(b[1]), 4), "gamma_smh": round(float(b[2]), 4) if fX.shape[1] > 0 else 0.0,
                    "delta_cn": round(float(b[3]), 4) if fX.shape[1] > 1 else 0.0,
                    "pred_g4_pct": round(float(pred), 4), "y_pct": round(float(rows[i]["y"]), 4)})
    return out


def build_panel():
    rows = series()
    df = pd.DataFrame(rows)
    core_pct = (df["core"].to_numpy() - df["fee"].to_numpy()) * 100.0
    g4 = predict_calib(rows, df["core"].to_numpy(), ["SMH", "CN"])
    g5 = predict_g5(rows, df["core"].to_numpy())
    df["g3_core"] = core_pct
    df["g4_calib"] = g4
    df["g5_ridge"] = g5
    df["y"] = df["y"].astype(float)
    return df


def live_estimate(dnew=None):
    """按最新生效快照与 W=20/LAG=2 的系数，给出 dnew 的 G3/G4/G5 收盘后估算（%）。"""
    if dnew is None:
        dnew = DATES[-1]
    dprev = last_nav_date(dnew)
    if dprev == dnew:
        i = DATES.index(dnew); dprev = DATES[i - 1]
    rows = series(end=dprev)
    df = pd.DataFrame(rows)
    core_pct = (df["core"].to_numpy() - df["fee"].to_numpy()) * 100.0
    g4 = predict_calib(rows, df["core"].to_numpy(), ["SMH", "CN"])
    n = len(rows)
    e = snapshot_at(dnew)
    s = min(last_nav_date(e["asof"]), dprev)
    rnav = NAV[dprev] / NAV[s] - 1
    rc = 0.0
    comps = {"已披露证券": 0.0, "未知组合因子": 0.0, "基金与ETF": 0.0, "现金与固收": 0.0, "汇率": 0.0}
    positions = []
    for h in e["weights"]:
        w0 = h["w"]
        ri = ret_cny(h["key"], h["cur"], s, dprev)
        wd = w0 * (1 + ri) / (1 + rnav) if rnav else w0
        rr = ret_cny(h["key"], h["cur"], dprev, dnew)
        rc += wd * rr
        cls = "未知组合因子" if str(h["code"]).startswith("IDX_") else ("基金与ETF" if str(h["code"]).startswith("ETF") else "已披露证券")
        comps[cls] += wd * rr
        positions.append({"code": h["code"], "name": h.get("name", h["code"]), "market": h["market"],
                          "class": cls, "w0_pct": round(w0 * 100, 2), "wd_pct": round(wd * 100, 2),
                          "ret_pct": round(rr * 100, 2), "contrib_pct": round(wd * rr * 100, 3)})
    # 组内补充：现金类权重不产生收益；汇率先归入组合内已按人民币计价的收益，不重复计入
    comps["现金与固收"] = 0.0
    comps["汇率"] = 0.0
    days = (_date.fromisoformat(dnew) - _date.fromisoformat(dprev)).days
    fee = 0.014 / 365 * days
    core_today = rc
    smh = f_ret("SMH", {"d0": dprev, "date": dnew})
    cn = f_ret("CN", {"d0": dprev, "date": dnew})
    qqq = f_ret("QQQ", {"d0": dprev, "date": dnew})
    hsi = f_ret("HSI", {"d0": dprev, "date": dnew})
    # G4 系数：最后一期可用训练窗
    rf = df["rf"].to_numpy(); fee_a = df["fee"].to_numpy(); core_a = df["core"].to_numpy()
    X = np.column_stack([np.ones(n), core_a, np.array([f_ret("SMH", r) for r in rows]), np.array([f_ret("CN", r) for r in rows])])
    tr = slice(n - LAG_DEF - W_DEF + 1, n - LAG_DEF + 1)
    b = np.linalg.lstsq(X[tr], rf[tr] + fee_a[tr], rcond=None)[0]
    g4_live = (b[0] + b[1] * core_today + b[2] * smh + b[3] * cn - fee) * 100
    # G5 系数
    F = np.column_stack([core_a] + [np.array([f_ret(f, r) for r in rows]) for f in ("SMH", "QQQ", "CN", "HSI")])
    Xtr = F[tr]; mu, sd = Xtr.mean(0), Xtr.std(0); sd = np.where(sd < 1e-12, 1.0, sd)
    from sklearn.linear_model import Ridge
    mdl = Ridge(alpha=5.0, positive=True).fit((Xtr - mu) / sd, rf[tr] + fee_a[tr])
    xnew = (np.array([core_today, smh, qqq, cn, hsi]) - mu) / sd
    g5_live = (float(mdl.predict(xnew.reshape(1, -1))[0]) - fee) * 100
    out = {
        "valuation_date": dnew, "anchor_nav_date": dprev, "anchor_nav": NAV[dprev],
        "snapshot_asof": e["asof"], "snapshot_src": e["src"], "snapshot_published": e["published"],
        "snapshot_age_days": (_date.fromisoformat(dnew) - _date.fromisoformat(e["asof"])).days,
        "weights_covered": round(sum(h["w"] for h in e["weights"]) * 100, 2),
        "g3_core_pct": round((core_today - fee) * 100, 3), "g4_calib_pct": round(float(g4_live), 3),
        "g5_ridge_pct": round(float(g5_live), 3),
        "factor_returns_pct": {"SMH": round(smh * 100, 3), "QQQ": round(qqq * 100, 3),
                               "ChiNext": round(cn * 100, 3), "HSI": round(hsi * 100, 3)},
        "fee_pct": round(fee * 100, 4),
        "g4_coef": {"alpha_pct": round(float(b[0]) * 100, 4), "beta_core": round(float(b[1]), 4),
                    "gamma_smh": round(float(b[2]), 4), "delta_cn": round(float(b[3]), 4)},
        "g4_contrib_pct": {
            "alpha": round(float(b[0]) * 100, 4),
            "beta_core": round(float(b[1]) * core_today * 100, 4),
            "gamma_smh": round(float(b[2]) * smh * 100, 4),
            "delta_cn": round(float(b[3]) * cn * 100, 4),
            "fee": round(-float(fee) * 100, 4),
        },
        "g4_closure_check": round(float(b[0] + b[1] * core_today + b[2] * smh + b[3] * cn - fee) * 100, 4),
        "comps_pct": {k: round(v * 100, 3) for k, v in comps.items()},
        "top_contrib": sorted(positions, key=lambda x: -abs(x["contrib_pct"]))[:10],
        "g5_coef_std": [round(float(x), 4) for x in mdl.coef_],
        "est_nav_g4": round(NAV[dprev] * (1 + float(g4_live) / 100), 4),
        "est_nav_g5": round(NAV[dprev] * (1 + float(g5_live) / 100), 4),
        "note": "研究估算，非官方净值；G3=全持仓核心（未校准），G4/G5=滚动校准后",
    }
    # g4 闭合自检：四项 contrib 与 fee 之和应等于 g4_calib_pct
    s = sum(out["g4_contrib_pct"].values())
    out["g4_contrib_sum"] = round(s, 4)
    return out


def _alloc_prefill(rd, alloc):
    """从 F10 资产配置表预填可自动推导的字段；国别/行业仍需报告原文解析。"""
    if alloc is None or rd not in alloc.index:
        return None
    row = alloc.loc[rd]
    if isinstance(row, pd.DataFrame):
        row = row.iloc[-1]
    try:
        nav_yi = float(row.get("net_assets_yi"))
        eq_pct = float(row.get("equity_pct"))
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return None
    if not (np.isfinite(nav_yi) and np.isfinite(eq_pct)):
        return None
    nav_val = round(nav_yi * 1e8, 2)
    return {"asof": rd, "nav": nav_val, "eq_nav": round(eq_pct * 100, 2),
            "equity_value": round(nav_val * eq_pct, 2),
            "note": "由 asset_alloc 自动预填，仍需与报告原文核对并补 country/sector"}


def build_report_update_status(write=True):
    """检查最新定期报告是否已具备模型输入，并写出待人工补齐清单。"""
    evp = DATA / "disclosure_events.csv"
    if not evp.exists():
        out = {"as_of": DATES[-1] if DATES else None, "error": "disclosure_events.csv 不存在"}
        if write:
            (OUT / "report_update_status.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        return out
    ev = pd.read_csv(evp, dtype=str).fillna("")
    qp = DATA / "quarterly_ref.json"
    qref = json.loads(qp.read_text(encoding="utf-8")) if qp.exists() else {}

    def _dates(fname):
        fp = DATA / fname
        if not fp.exists():
            return set()
        d = pd.read_csv(fp, dtype=str)
        return set(d["report_date"].dropna().astype(str)) if "report_date" in d.columns else set()

    top_dates = _dates("holdings_top10.csv")
    hf_dates = _dates("holdings_full.csv")
    alloc = None
    ap = DATA / "asset_alloc.csv"
    if ap.exists():
        a = pd.read_csv(ap, dtype={"report_date": str})
        if "report_date" in a.columns:
            a["report_date"] = a["report_date"].astype(str).str[:10]
            alloc = a.drop_duplicates("report_date", keep="last").set_index("report_date")
    q_start = min(qref) if qref else "2024-09-30"
    tracked = ev[ev["report_date"].astype(str) >= q_start].copy() if len(ev) else ev
    rows = []
    for _, r in tracked.iterrows():
        rd, et, pub = str(r["report_date"]), str(r["event_type"]), str(r["pub_date"])
        qq = qref.get(rd) if isinstance(qref, dict) else None
        missing, optional = [], []
        if not isinstance(qq, dict):
            missing.append("quarterly_ref")
        else:
            if not qq.get("country"):
                missing.append("quarterly_ref.country")
            if not qq.get("eq_nav"):
                missing.append("quarterly_ref.eq_nav")
            if not qq.get("sector"):
                optional.append("quarterly_ref.sector")
            if not qq.get("pdf"):
                optional.append("quarterly_ref.pdf")
        if rd not in top_dates:
            missing.append("holdings_top10")
        if et in ("中报", "年报"):
            if rd not in hf_dates:
                missing.append("holdings_full")
            if rd not in FULL_PUB:
                missing.append("full_pub")
        item = {"event_id": r.get("event_id", ""), "event_type": et,
                "report_period": str(r.get("report_period", "")), "report_date": rd, "pub_date": pub,
                "status": "ready" if not missing else "pending_manual",
                "missing": missing, "optional_missing": optional}
        if qq is None:
            # 同一报告期末可能先后有季报与中报/年报；quarterly_ref 的 disclosed 取最早的季报公告日
            first_pub = ev.loc[ev["report_date"].astype(str) == rd, "pub_date"].min()
            hint = {"asof": rd, "disclosed": first_pub if first_pub else pub}
            ah = _alloc_prefill(rd, alloc)
            if ah:
                hint.update(ah)
            item["prefill_hint"] = hint
        rows.append(item)
    pending = [x for x in rows if x["status"] != "ready"]
    out = {
        "as_of": DATES[-1] if DATES else None,
        "generated_at": _date.today().isoformat(),
        "tracked_from": q_start,
        "summary": {"events": len(rows), "ready": len(rows) - len(pending), "pending_manual": len(pending)},
        "pending": pending,
        "events": rows[-12:],
        "rule": "季报需 quarterly_ref(country/eq_nav)+holdings_top10；中报/年报另需 holdings_full 与公告日；公告日自动取 disclosure_events.csv",
    }
    if write:
        (OUT / "report_update_status.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def main():
    upd = build_report_update_status(write=True)
    if upd.get("summary", {}).get("pending_manual", 0):
        pend = [f"{x['report_period']}({','.join(x['missing'])})" for x in upd.get("pending", [])]
        print("[gn_models][报告] 待人工补齐：" + "；".join(pend))
    df = build_panel()
    df.to_csv(DATA / "model_g_panel.csv", index=False)
    # 与现有模型面板按日期合并（公共样本 PK）
    old = pd.read_csv(DATA / "model_panel.csv", parse_dates=["date"]).set_index("date")
    old.index = old.index.strftime("%Y-%m-%d")
    m = df.set_index("date").join(old[["y", "m1_bench", "m2_hold", "m3_factor", "m4_aug", "m5_ensemble"]], rsuffix="_old")
    m["m1_bench"] = m["m1_bench_old"] if "m1_bench_old" in m else m["m1_bench"]
    m["y"] = m["y_old"] if "y_old" in m else m["y"]
    m = m.sort_index()
    # 公共样本：2024-10-11 起（与 WorkBuddy backtest_v2 n=541 对齐）
    pk = m.dropna(subset=["g4_calib", "g5_ridge", "m5_ensemble", "m1_bench"]).copy()
    pk = pk.loc["2024-10-11":]
    out = {}
    models = {"G1_M1合同基准代理": "m1_bench", "G2_M2前十大穿透": "m2_hold", "M3_纯因子": "m3_factor",
              "M4_因子+信号": "m4_aug", "M5_在线集成": "m5_ensemble", "G3_全持仓核心": "g3_core",
              "G4_两段校准": "g4_calib", "G5_标准化岭": "g5_ridge"}
    yv = pk["y"].to_numpy(float)
    for name, col in models.items():
        out[name] = _metrics(pk[col].to_numpy(float), yv)
    # 分年度
    by_year = {}
    for yr in sorted(set(str(x)[:4] for x in pk.index)):
        sub = pk[pk.index.str.startswith(yr)]
        by_year[yr] = {name: _metrics(sub[col].to_numpy(float), sub["y"].to_numpy(float))["mae"] for name, col in models.items()}
        by_year[yr]["n"] = int(len(sub))
    # 分报告类型（季报快照 q / 全持仓半年报 full）
    by_src = {}
    for _s, sub in pk.groupby("src"):
        by_src[str(_s)] = {name: _metrics(sub[col].to_numpy(float), sub["y"].to_numpy(float))["mae"] for name, col in models.items()}
        by_src[str(_s)]["n"] = int(len(sub))
    # 显著性：G4/G5 vs M5、G4 vs G3、G5 vs G4
    sig = {}
    e = lambda col: pk[col].to_numpy(float) - yv
    for a, b_, lab in [("g4_calib", "m5_ensemble", "G4_vs_M5"), ("g5_ridge", "m5_ensemble", "G5_vs_M5"),
                       ("g4_calib", "g3_core", "G4_vs_G3"), ("g5_ridge", "g4_calib", "G5_vs_G4"),
                       ("g4_calib", "m2_hold", "G4_vs_G2")]:
        sig[lab] = {"dm": dm_test(e(a), e(b_)), "boot": block_boot(e(a), e(b_))}
    # 敏感性：W ∈ {10,15,20,30,40}；因子集；漂移/静态；Kioxia 代理已内建
    rows = series()
    base = np.array([r["core"] for r in rows])
    core_series = np.array([r["core"] for r in rows])
    y_full = np.array([r["y"] for r in rows])
    sens = {"W": {}, "factors": {}, "lag": {}}
    for W in [10, 15, 20, 30, 40]:
        p = predict_calib(rows, base, ["SMH", "CN"], W=W, LAG=LAG_DEF)
        sens["W"][str(W)] = _metrics(p, y_full)["mae"]
    for fs in [("SMH", "CN"), ("SMH", "CN", "QQQ"), ("SMH", "CN", "QQQ", "HSI"), ("SMH", "CN", "HSTECH")]:
        p = predict_calib(rows, base, list(fs))
        sens["factors"]["+".join(fs)] = _metrics(p, y_full)["mae"]
    for LAG in [0, 1, 2, 3]:
        p = predict_calib(rows, base, ["SMH", "CN"], W=W_DEF, LAG=LAG)
        sens["lag"][str(LAG)] = _metrics(p, y_full)["mae"]
    # 漂移 vs 无漂移（静态权重）
    rows_static = [dict(r, core=r["core_static"]) for r in rows]
    base_static = np.array([r["core"] for r in rows_static])
    p_static = predict_calib(rows_static, base_static, ["SMH", "CN"])
    sens["drift"] = {"drift_base": _metrics(pk["g4_calib"].to_numpy(float), pk["y"].to_numpy(float))["mae"],
                     "no_drift_static": _metrics(p_static, y_full)["mae"],
                     "note": "no_drift 用静态权重 core_static；公共样本口径与主表一致"}
    # Kioxia 代理敏感性：默认 SNDK vs 替代 MU
    old_proxy = PROXY.get("JP:285A")
    try:
        PROXY["JP:285A"] = ("US:MU", "USD")
        rows_mu = series()
        base_mu = np.array([r["core"] for r in rows_mu])
        p_mu = predict_calib(rows_mu, base_mu, ["SMH", "CN"])
        sens["kioxia_proxy"] = {"base_SNDK": sens["W"]["20"], "alt_MU": _metrics(p_mu, y_full)["mae"]}
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
        sens["kioxia_proxy"] = {"base_SNDK": sens["W"]["20"], "alt_MU": None, "error": str(e)}
    finally:
        if old_proxy is not None:
            PROXY["JP:285A"] = old_proxy
    # 系数时间序列与实时完整输出
    coef_hist = calib_coef_history(rows, base)
    pd.DataFrame(coef_hist).to_csv(OUT / "g4_coef_history.csv", index=False)
    live = live_estimate()
    res = {"sample": {"start": str(pk.index.min()), "end": str(pk.index.max()), "n": int(len(pk))},
           "metrics": out, "by_year": by_year, "by_source": by_src, "significance": sig, "sensitivity": sens,
           "live": live, "split_log_n": len(SPLIT_LOG), "n_events": len(EVENTS),
           "g4_coef_history_n": len(coef_hist),
           "g5_factors": ["core", "SMH", "QQQ", "ChiNext", "HSI"], "g5_alpha": 5.0}
    (OUT / "gn_pk_metrics.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    pk.reset_index().rename(columns={"index": "date"}).to_csv(OUT / "gn_pk_daily.csv", index=False)
    (OUT / f"live_estimate_g_{str(live.get('valuation_date', DATES[-1])).replace('-', '')}.json").write_text(json.dumps(live, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "live_estimate_g_latest.json").write_text(json.dumps(live, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"sample": res["sample"], "metrics": {k: v["mae"] for k, v in out.items()},
                      "sig": {k: v["dm"] for k, v in sig.items()}, "live": live}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
