# -*- coding: utf-8 -*-
"""realtime_estimator.py — V0.7.0 今日实时 / 上日收盘估值引擎.

输出（output/realtime/）：
  - live_now.json           最新实时页快照（含 今日实时 与 上日收盘 两块）
  - eod_<YYYYMMDD>.json     每个估值日常规收盘后的 EOD 冻结（只写一次，不覆盖）
  - eod_freezes.csv         EOD 冻结台账
  - live_history.jsonl      每次实时/收盘估算的轻量历史，用于后续影子校准

约束：
  * 复用 gn_models 的生效持仓快照、历史序列、G4/G5 同一窗口与系数；不修改 lockbox；
  * 盘中实时不重估模型参数，仅用最新行情/期货代理计算当日收益；
  * 官方 NAV 回填口径不变；原有 daily/live_estimate_g_*.json 与 predictions_ledger 不改名、不覆盖。
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import math
import os
import sys
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import gn_models as G  # noqa: E402
import market_calendar as MC  # noqa: E402
import realtime_quotes as RQ  # noqa: E402
from realtime_quotes import BJ_TZ, us_session_at, a_session_at, hk_session_at  # noqa: E402

DATA = ROOT / "data"
OUT = ROOT / "output"
RT_OUT = OUT / "realtime"
RT_OUT.mkdir(parents=True, exist_ok=True)
LIVE_STATE_PATH = RT_OUT / "live_state.json"

FEE_ANNUAL = 0.014
FEE_DAY = FEE_ANNUAL / 365.0
US_PROXY_BASE = {
    "US:QQQ": ("HF_NQ", "US:QQQ", 1.0),
    "US:SPY": ("HF_ES", "US:SPY", 1.0),
    "US:SMH": ("HF_NQ", "US:QQQ", None),   # beta = SMH vs QQQ
    "US:EWT": ("HF_ES", "US:SPY", None),   # beta = EWT vs SPY
    "US:EWG": ("HF_ES", "US:SPY", None),
    "US:EWY": ("HF_ES", "US:SPY", None),
}

_TRADE_DATES: Optional[List[str]] = None
_HK_CAL: Optional[Dict[str, Dict]] = None
_FX_CACHE: Optional[Dict] = None
_DATA_SIG: Optional[Tuple] = None
_DATA_WATCH = [
    "nav.csv", "prices_adjusted.json", "quarterly_ref.json", "holdings_full.csv",
    "holdings_top10.csv", "fx_mid.csv", "fx_dual_track.csv", "trade_calendar_cn.csv",
    "trade_calendar_hk.csv", "trade_calendar_us.csv", "official_nav_calendar.csv",
    "disclosure_events.csv",
]


def _data_signature() -> Tuple:
    vals = []
    for name in _DATA_WATCH:
        p = DATA / name
        try:
            st = p.stat()
            vals.append((name, st.st_mtime_ns, st.st_size))
        except OSError:
            vals.append((name, None, None))
    return tuple(vals)


def reload_data_if_changed(force: bool = False):
    """长驻实时服务：当日更/官方净值/新披露/汇率中间价写入后，自动重载 gn_models 全局数据。

    gn_models 在 import 时缓存 NAV/PRICES/EVENTS；若不重载，长驻服务会永远锚在启动日的官方净值，
    也无法感知新季报/年报与新行情。这里用数据文件签名判断，变化时重载模块并清空本地缓存。
    """
    global _TRADE_DATES, _HK_CAL, _FX_CACHE, _DATA_SIG, _ADJ_FACTORS
    sig = _data_signature()
    if force or (_DATA_SIG is not None and sig != _DATA_SIG):
        try:
            import importlib
            importlib.reload(G)
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            pass
        _TRADE_DATES = None
        _HK_CAL = None
        _FX_CACHE = None
        _ADJ_FACTORS = None
    _DATA_SIG = sig


# ---------------------------------------------------------------- 日历与阶段
def load_trade_dates() -> List[str]:
    global _TRADE_DATES
    if _TRADE_DATES is not None:
        return _TRADE_DATES
    p = DATA / "trade_calendar_cn.csv"
    if p.exists():
        df = pd.read_csv(p)
        col = df.columns[0]
        _TRADE_DATES = sorted(df[col].astype(str).str[:10].tolist())
    else:
        cal = pd.read_csv(DATA / "market_calendar.csv")
        _TRADE_DATES = sorted(cal.loc[cal["A"] == 1, "date"].astype(str).str[:10].tolist())
    return _TRADE_DATES


def load_hk_calendar() -> Dict[str, Dict]:
    """港股交易日历（港交所 2026/2027 假期通告生成的 data/trade_calendar_hk.csv）。"""
    global _HK_CAL
    if _HK_CAL is not None:
        return _HK_CAL
    out: Dict[str, Dict] = {}
    p = DATA / "trade_calendar_hk.csv"
    if p.exists():
        try:
            df = pd.read_csv(p, dtype={"date": str}, keep_default_na=False)
            for _, r in df.iterrows():
                ds = str(r["date"])[:10]
                out[ds] = {
                    "is_trading": bool(int(r.get("is_trading", 0) or 0)),
                    "is_half_day": bool(int(r.get("is_half_day", 0) or 0)),
                    "session_close": str(r.get("session_close") or ""),
                    "holiday": str(r.get("holiday") or ""),
                    "source": str(r.get("source") or ""),
                }
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            out = {}
    _HK_CAL = out
    return out


def hk_day_info(d: str) -> Dict:
    """返回某日港股交易日/半日市信息；超出日历覆盖范围时按工作日兜底并标 stale。"""
    cal = load_hk_calendar()
    if d in cal:
        info = dict(cal[d])
        info["date"] = d
        info["stale"] = False
        info["calendar_last"] = max(cal.keys()) if cal else None
        return info
    fallback_trading = date.fromisoformat(d).weekday() < 5
    return {
        "date": d, "is_trading": fallback_trading, "is_half_day": False,
        "session_close": "16:00" if fallback_trading else "", "holiday": "",
        "source": "fallback", "stale": True,
        "calendar_last": max(cal.keys()) if cal else None,
    }


def prev_trading_date(d: str) -> Optional[str]:
    dates = load_trade_dates()
    prior = [x for x in dates if x < d]
    return prior[-1] if prior else None


def next_trading_date(d: str) -> Optional[str]:
    dates = load_trade_dates()
    nxt = [x for x in dates if x > d]
    return nxt[0] if nxt else None


def resolve_valuation_date(now_bj: Optional[datetime] = None) -> Dict:
    """根据 A 股交易日历判断当前估值日 T。

    返回 {today, valuation_date, is_trading_today, calendar_stale, prev_trade_date}。
    若今天不在交易日历（周末/节假日），T 取最近一个交易日；若今天晚于日历最后一天，
    calendar_stale=True（需要更新交易日历）。
    """
    now_bj = (now_bj or datetime.now(tz=BJ_TZ)).astimezone(BJ_TZ)
    today = now_bj.date().isoformat()
    dates = load_trade_dates()
    dset = set(dates)
    if today in dset:
        T = today
        is_tr = True
    else:
        prior = [x for x in dates if x <= today]
        T = prior[-1] if prior else today
        is_tr = False
    stale = today > (dates[-1] if dates else today)
    return {
        "today": today,
        "valuation_date": T,
        "is_trading_today": is_tr,
        "calendar_stale": stale,
        "calendar_last": dates[-1] if dates else None,
        "prev_trade_date": prev_trading_date(T),
    }


def resolve_phase(now_bj: datetime, val_info: Dict) -> Dict:
    """给出当前实时阶段与显示标签。"""
    now_bj = now_bj.astimezone(BJ_TZ)
    T = val_info["valuation_date"]
    is_tr = val_info["is_trading_today"]
    official_t = G.NAV.get(T)
    if official_t is not None:
        return {"phase": "official", "phase_label": "已公布", "is_live": False, "mode": "eod",
                "detail": f"官方净值 {T} 已公布"}
    if not is_tr:
        label = "休市" if not val_info.get("calendar_stale") else "休市（日历待更新）"
        return {"phase": "closed", "phase_label": label, "is_live": False, "mode": "eod",
                "detail": "今日无 A 股交易，显示最近交易日收盘估算"}
    a = a_session_at(now_bj, True)
    hk_info = hk_day_info(now_bj.astimezone(BJ_TZ).date().isoformat())
    hk = hk_session_at(now_bj, hk_info["is_trading"], hk_info["is_half_day"])
    us = us_session_at(now_bj)
    t_bj = now_bj.time()
    if t_bj < dtime(9, 15):
        return {"phase": "pre_open", "phase_label": "盘前", "is_live": True, "mode": "live",
                "detail": "A 股开盘前，使用可用盘前/夜盘/期货信号"}
    if t_bj < dtime(16, 0):
        if a["session"] in ("auction", "live"):
            lab = "盘中"
        elif a["session"] == "lunch":
            lab = "午间"
        else:
            lab = "盘中"
        return {"phase": "live", "phase_label": lab, "is_live": True, "mode": "live",
                "detail": f"{a['label']} / {hk['label']} / {us['label']}"}
    # 16:00 之后：看美股 T 日会话是否已经开始（23/5）
    if us.get("trade_date") == T and us.get("session") in ("pre", "regular", "post", "overnight", "pause"):
        return {"phase": "us_live", "phase_label": "美股" + us.get("label", "").replace("美股", ""),
                "is_live": True, "mode": "live",
                "detail": f"{us['label']}（{us['trade_date']} 交易日）"}
    return {"phase": "eod_pending", "phase_label": "收盘待公布", "is_live": False, "mode": "eod",
            "detail": "A/HK 已收盘，等待美股常规收盘或官方净值"}


# ---------------------------------------------------------------- 汇率
def _load_fx_cache() -> Dict:
    global _FX_CACHE
    if _FX_CACHE is not None:
        return _FX_CACHE
    mid = pd.read_csv(DATA / "fx_mid.csv", dtype={"date": str}).set_index("date").to_dict("index")
    dual_p = DATA / "fx_dual_track.csv"
    dual = pd.read_csv(dual_p, dtype={"date": str}).set_index("date").to_dict("index") if dual_p.exists() else {}
    _FX_CACHE = {"mid": mid, "dual": dual, "mid_dates": sorted(mid.keys()), "dual_dates": sorted(dual.keys())}
    return _FX_CACHE


def _last_row(cache: Dict, kind: str, d: str) -> Optional[Dict]:
    dates = cache["mid_dates"] if kind == "mid" else cache["dual_dates"]
    prior = [x for x in dates if x <= d]
    if not prior:
        return None
    return cache[kind].get(prior[-1])


def resolve_fx(valuation_date: str, ref_date: str, bundle: Dict) -> Dict:
    """解析估值日与参考日各币种兑人民币汇率。

    优先使用估值日的人民币中间价（fx_mid），与官方 QDII 估值口径一致；若估值日中间价尚未
    发布，则用实时外汇报价相对参考日即期汇率的变动作为代理。
    返回 {currency: {ref_rate, live_rate, move_pct, source}, _meta: {...}}。
    """
    cache = _load_fx_cache()
    mid = cache["mid"]
    dual = cache["dual"]
    mid_val = mid.get(valuation_date)
    mid_ref = _last_row(cache, "mid", ref_date)
    out: Dict[str, Dict] = {"_meta": {}}

    # 参考日的即期汇率（fx_dual_track）
    dual_ref = _last_row(cache, "dual", ref_date) or _last_row(cache, "dual", "9999-12-31") or {}
    dual_val = dual.get(valuation_date) or dual_ref
    fxq = bundle.get("fx", {}) if bundle else {}
    q_usd = (fxq.get("USDCNY") or {}).get("price")
    q_hkd = (fxq.get("USDHKD") or {}).get("price")

    if mid_ref:
        ref_usd = float(mid_ref["usd"])
        ref_hkd = float(mid_ref["hkd"])
        ref_usdhkd = ref_usd / ref_hkd if ref_hkd else 7.84
    else:
        ref_usd = float(dual_ref.get("cny_per_usd_spot") or G.fx_cny("USD", ref_date))
        ref_usdhkd = float(dual_ref.get("hkd_per_usd_spot") or 7.84)
        ref_hkd = ref_usd / ref_usdhkd

    if mid_val:
        live_usd = float(mid_val["usd"])
        live_hkd = float(mid_val["hkd"])
        usd_source = f"pboc_mid_{valuation_date}"
        hkd_source = f"pboc_mid_{valuation_date}"
    elif q_usd and q_hkd:
        live_usd = float(q_usd)
        live_usdhkd = float(q_hkd)
        live_hkd = live_usd / live_usdhkd if live_usdhkd else ref_hkd
        usd_source = "sina_spot"
        hkd_source = "sina_spot_cross"
    else:
        live_usd, live_hkd = ref_usd, ref_hkd
        usd_source = hkd_source = "ref_fallback"

    out["USD"] = {"ref_rate": ref_usd, "live_rate": live_usd,
                  "move_pct": (live_usd / ref_usd - 1) * 100 if ref_usd else 0.0, "source": usd_source}
    out["HKD"] = {"ref_rate": ref_hkd, "live_rate": live_hkd,
                  "move_pct": (live_hkd / ref_hkd - 1) * 100 if ref_hkd else 0.0, "source": hkd_source}
    out["CNY"] = {"ref_rate": 1.0, "live_rate": 1.0, "move_pct": 0.0, "source": "CNY"}

    # 其他币种：用 fx_dual_track 的即期交叉汇率；无估值日行时保持不变（仅作极少量非美/非港持仓的近似）
    col_map = {"EUR": "eur_per_usd_spot", "JPY": "jpy_per_usd_spot", "KRW": "krw_per_usd_spot"}
    for cur, col in col_map.items():
        try:
            r = float(dual_ref[col])
            l = float(dual_val[col])
            ref_cny = ref_usd / r if r else 1.0
            live_cny = (live_usd if mid_val else ref_usd) / l if l else ref_cny
            out[cur] = {"ref_rate": ref_cny, "live_rate": live_cny,
                        "move_pct": (live_cny / ref_cny - 1) * 100 if ref_cny else 0.0,
                        "source": "fx_dual_track"}
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            out[cur] = {"ref_rate": 1.0, "live_rate": 1.0, "move_pct": 0.0, "source": "fallback_1"}
    # 其余币种（如 TWD 无即期列）：按官方中间价静态，仅 0 变动
    for cur in ("TWD",):
        try:
            r = float(G.fx_cny(cur, ref_date))
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            r = 1.0
        out[cur] = {"ref_rate": r, "live_rate": r, "move_pct": 0.0, "source": "static_fx"}
    out["_meta"] = {
        "valuation_date": valuation_date, "ref_date": ref_date,
        "valuation_mid_available": bool(mid_val),
        "source": "pboc_mid" if mid_val else ("sina_spot_cross" if (q_usd and q_hkd) else "ref_fallback"),
        "usdcny_move_pct": out["USD"]["move_pct"], "hkd_cny_move_pct": out["HKD"]["move_pct"],
    }
    return out


# ---------------------------------------------------------------- 参考价与行情
def last_daily_close(key: str, ref_date: str) -> Tuple[Optional[float], Optional[str]]:
    if key not in G.PM:
        return None, None
    dates = G.PD[key]
    if not dates:
        return None, None
    i = 0
    lo, hi = 0, len(dates) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if dates[mid] <= ref_date:
            i, lo = mid, mid + 1
        else:
            hi = mid - 1
    d = dates[i] if dates and dates[0] <= ref_date else None
    if not d:
        return None, None
    return float(G.PM[key][d]), d


_ADJ_FACTORS: Optional[Dict[str, List[Tuple[str, float]]]] = None


def _load_adj_factors() -> Dict[str, List[Tuple[str, float]]]:
    """读取 build_price_data.py 的拆股还原因子；日频 prices_adjusted 对美股为原始价×累计因子，
    因此实时原始报价必须乘以同一因子才能与日频参考价在同一价格尺度上比较。"""
    global _ADJ_FACTORS
    if _ADJ_FACTORS is not None:
        return _ADJ_FACTORS
    out: Dict[str, List[Tuple[str, float]]] = {}
    p = DATA / "price_adjustments.csv"
    if p.exists():
        df = pd.read_csv(p, dtype={"security_key": str, "split_date": str})
        for r in df.itertuples(index=False):
            out.setdefault(str(r.security_key), []).append((str(r.split_date)[:10], float(r.factor)))
    for k in out:
        out[k].sort()
    _ADJ_FACTORS = out
    return out


def price_factor(key: str, asof_date: str) -> float:
    """返回 asof_date（含）之前已生效的累计拆股还原因子；无因子返回 1.0。"""
    f = 1.0
    for d, k in _load_adj_factors().get(key, []):
        if d <= asof_date:
            f *= k
    return f


def rolling_beta(key: str, base_key: str, end_date: str, window: int = 60) -> float:
    """用最近 window 个共同交易日收益估计 key 对 base 的 β；失败返回 1.0。"""
    try:
        da, db = G.PD.get(key), G.PD.get(base_key)
        if not da or not db:
            return 1.0
        common = sorted(set(x for x in da if x <= end_date) & set(x for x in db if x <= end_date))
        common = common[-(window + 1):]
        if len(common) < 12:
            return 1.0
        ra = np.array([G.PM[key][common[i]] / G.PM[key][common[i - 1]] - 1 for i in range(1, len(common))])
        rb = np.array([G.PM[base_key][common[i]] / G.PM[base_key][common[i - 1]] - 1 for i in range(1, len(common))])
        var = float(np.var(rb))
        if var < 1e-12:
            return 1.0
        beta = float(np.cov(ra, rb, ddof=0)[0, 1] / var)
        if not math.isfinite(beta):
            return 1.0
        return float(min(2.0, max(0.2, beta)))
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return 1.0


def _futures_return(bundle: Dict, name: str) -> Tuple[Optional[float], Optional[Dict]]:
    q = (bundle or {}).get("futures", {}).get(name)
    if not q:
        return None, None
    p, pc = q.get("price"), q.get("prev_close")
    if not p or not pc:
        return None, q
    return p / pc - 1.0, q


def _proxy_return(key: str, bundle: Dict, ref_date: str) -> Tuple[Optional[float], Optional[Dict], float]:
    spec = US_PROXY_BASE.get(key)
    if not spec:
        return None, None, 1.0
    fut_name, base_key, fixed_beta = spec
    fret, fq = _futures_return(bundle, fut_name)
    if fret is None:
        return None, fq, 1.0
    beta = fixed_beta if fixed_beta is not None else rolling_beta(key, base_key, ref_date)
    return beta * fret, fq, beta


def _quote_quality_for(q: Optional[Dict], mode: str) -> str:
    if not q:
        return "missing"
    return str(q.get("quality") or "missing")


def compute_position_returns(event: Dict, ref_date: str, bundle: Dict, fx: Dict) -> Tuple[List[Dict], Dict]:
    """逐持仓计算人民币收益、贡献与质量。返回 (positions, summary)."""
    quotes = (bundle or {}).get("quotes", {})
    rows: List[Dict] = []
    for h in event["weights"]:
        key = h["key"]
        cur = h.get("cur") or RQ_CUR_FALLBACK.get(h.get("market"), "CNY")
        q = quotes.get(key)
        adj_f = price_factor(key, ref_date)
        ref_px, ref_src = last_daily_close(key, ref_date)
        # 若日频行情没有更新到 ref_date，优先用行情商的昨收（美股/港股/A 股均为上一常规交易日收盘）
        ref_exact = bool(ref_px is not None and ref_src == ref_date)
        if not ref_exact and q and q.get("prev_close"):
            ref_px = float(q["prev_close"]) * adj_f
            ref_src = "provider_prev_close"
        raw_used = q.get("used_price") if q else None
        used_px = (float(raw_used) * adj_f) if raw_used is not None else None
        quality = _quote_quality_for(q, (bundle or {}).get("mode", "live"))
        source = (q.get("source") if q else "missing") or "unknown"
        basis = q.get("price_basis") if q else None
        proxy = False
        proxy_note = None
        local_ret: Optional[float] = None
        if q and used_px and ref_px and ref_px > 0:
            local_ret = float(used_px) / float(ref_px) - 1.0
        elif key in US_PROXY_BASE:
            pr, fq, beta = _proxy_return(key, bundle, ref_date)
            if pr is not None:
                local_ret = pr
                proxy = True
                quality = "proxy"
                source = "futures_proxy"
                basis = f"futures_proxy_beta_{beta:.2f}"
                proxy_note = {"futures": fq.get("key") if fq else None, "beta": round(beta, 3)}
        if local_ret is None:
            local_ret = 0.0
            quality = "missing"
            source = "missing"
            basis = "no_price"
        fx_info = fx.get(cur, {"move_pct": 0.0, "source": "none"})
        fx_ret = float(fx_info.get("move_pct", 0.0)) / 100.0
        ret_cny = (1.0 + local_ret) * (1.0 + fx_ret) - 1.0
        cls = "未知组合因子" if str(h["code"]).startswith("IDX_") else (
            "基金与ETF" if str(h["code"]).startswith("ETF") else "已披露证券")
        rows.append({
            "key": key, "code": h["code"], "name": h.get("name", h["code"]),
            "market": h["market"], "country": h.get("country"), "class": cls,
            "cur": cur, "w0_pct": round(h["w"] * 100, 4),
            "ref_price": round(float(ref_px), 6) if ref_px else None,
            "ref_date_used": ref_src, "used_price": round(float(used_px), 6) if used_px else None,
            "quote_raw_price": round(float(raw_used), 6) if raw_used is not None else None,
            "price_factor": round(adj_f, 4),
            "price_basis": basis, "source": source, "quality": quality,
            "session": q.get("session") if q else None,
            "quote_time": (q.get("quote_time").isoformat() if q and q.get("quote_time") else None),
            "trade_date": q.get("trade_date") if q else None,
            "local_ret_pct": round(local_ret * 100, 4),
            "fx_ret_pct": round(fx_ret * 100, 4),
            "ret_cny_pct": round(ret_cny * 100, 4),
            "proxy": proxy, "proxy_note": proxy_note,
        })
    return rows, {}


RQ_CUR_FALLBACK = {"US": "USD", "CH": "CNY", "HK": "HKD", "KR": "KRW",
                   "JP": "JPY", "TW": "TWD", "DE": "EUR", "IDX": "CNY"}


def compute_factor_returns(bundle: Dict, ref_date: str, fx: Dict) -> Tuple[Dict[str, float], Dict]:
    """实时因子收益（与 gn_models.f_ret 口径一致）：SMH/QQQ/CN/HSI。"""
    quotes = (bundle or {}).get("quotes", {})
    specs = [("SMH", "US:SMH", "USD"), ("QQQ", "US:QQQ", "USD"),
             ("CN", "IDX:399006", "CNY"), ("HSI", "IDX:HSI", "CNY")]
    out, detail = {}, {}
    for name, key, cur in specs:
        q = quotes.get(key)
        adj_f = price_factor(key, ref_date)
        ref_px, ref_src = last_daily_close(key, ref_date)
        if (ref_px is None or ref_src != ref_date) and q and q.get("prev_close"):
            ref_px, ref_src = float(q["prev_close"]) * adj_f, "provider_prev_close"
        raw_used = q.get("used_price") if q else None
        used = (float(raw_used) * adj_f) if raw_used is not None else None
        local = None
        quality = _quote_quality_for(q, (bundle or {}).get("mode", "live"))
        source = (q.get("source") if q else "missing") or "unknown"
        if q and used and ref_px and ref_px > 0:
            local = float(used) / float(ref_px) - 1.0
        elif key in US_PROXY_BASE:
            pr, fq, beta = _proxy_return(key, bundle, ref_date)
            if pr is not None:
                local, quality, source = pr, "proxy", "futures_proxy"
        if local is None:
            local, quality, source = 0.0, "missing", "missing"
        fxr = float(fx.get(cur, {}).get("move_pct", 0.0)) / 100.0
        out[name] = (1.0 + local) * (1.0 + fxr) - 1.0
        detail[name] = {"key": key, "cur": cur, "ref_price": round(ref_px, 6) if ref_px else None,
                        "used_price": round(float(used), 6) if used else None,
                        "quote_raw_price": round(float(raw_used), 6) if raw_used is not None else None,
                        "price_factor": round(adj_f, 4),
                        "ref_date_used": ref_src, "local_ret_pct": round(local * 100, 4),
                        "fx_ret_pct": round(fxr * 100, 4), "ret_pct": round(out[name] * 100, 4),
                        "source": source, "quality": quality}
    return out, detail


# ---------------------------------------------------------------- 锚定与 EOD 读取
def _eod_path(d: str) -> Path:
    return RT_OUT / f"eod_{d.replace('-', '')}.json"


def _legacy_live_path(d: str) -> Path:
    return OUT / f"live_estimate_g_{d.replace('-', '')}.json"


def _block_from_legacy(o: Dict) -> Dict:
    anchor = float(o.get("anchor_nav") or 0)
    g4 = float(o.get("g4_calib_pct") or 0.0)
    g5 = float(o.get("g5_ridge_pct") or 0.0)
    g3 = float(o.get("g3_core_pct") or 0.0)
    return {
        "valuation_date": o.get("valuation_date"),
        "g3_pct": g3, "g4_pct": g4, "g5_pct": g5,
        "est_nav_g3": round(anchor * (1 + g3 / 100.0), 4) if anchor else None,
        "est_nav_g4": o.get("est_nav_g4") or (round(anchor * (1 + g4 / 100.0), 4) if anchor else None),
        "est_nav_g5": o.get("est_nav_g5") or (round(anchor * (1 + g5 / 100.0), 4) if anchor else None),
        "anchor": {"official_nav": o.get("anchor_nav"), "official_nav_date": o.get("anchor_nav_date"),
                   "effective_nav": o.get("anchor_nav"), "effective_nav_date": o.get("anchor_nav_date"),
                   "kind": "official_legacy"},
        "snapshot": {"asof": o.get("snapshot_asof"), "src": o.get("snapshot_src"),
                     "published": o.get("snapshot_published")},
        "weights_covered_pct": o.get("weights_covered"),
        "factor_returns_pct": o.get("factor_returns_pct"),
        "g4_coef": o.get("g4_coef"),
        "g4_contrib_pct": o.get("g4_contrib_pct"),
        "fee_pct": o.get("fee_pct"),
        "source": "legacy_live_estimate_g",
    }


def load_eod_block(d: str) -> Optional[Dict]:
    """读取某估值日已冻结的 EOD；若没有，再尝试旧 live_estimate_g_*.json 或按日频数据计算。"""
    p = _eod_path(d)
    if p.exists():
        try:
            x = json.loads(p.read_text(encoding="utf-8"))
            x["source"] = "eod_freeze"
            return x
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            pass
    lp = _legacy_live_path(d)
    if lp.exists():
        try:
            return _block_from_legacy(json.loads(lp.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            pass
    # 日频数据已经覆盖到 d 时，用 gn_models.live_estimate 兜底
    try:
        last_dates = [G.PD[k][-1] for k in ("US:SMH", "IDX:399006") if G.PD.get(k)]
        if last_dates and min(last_dates) >= d and d in G.NAV:
            return _block_from_legacy(G.live_estimate(d))
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        pass
    return None


def resolve_anchor(valuation_date: str, bundle: Optional[Dict] = None) -> Dict:
    """解析估值日 T 的有效锚：
    1) 若官方 NAV(T) 已披露 -> 用官方 T；
    2) 若官方 NAV(T-1) 已披露 -> 用官方 T-1；
    3) 若官方仍停留在 T-2 或更早 -> 用 T-1 的 EOD 估算桥接（暂估锚），并保留官方锚信息。
    """
    T = valuation_date
    p = prev_trading_date(T)
    official_date = G.last_nav_date(T)
    official_nav = float(G.NAV[official_date]) if official_date else None
    if official_date == T:
        return {"official_nav": official_nav, "official_nav_date": official_date,
                "effective_nav": official_nav, "effective_nav_date": official_date,
                "kind": "official_T", "provisional": None}
    if p and official_date == p:
        return {"official_nav": official_nav, "official_nav_date": official_date,
                "effective_nav": official_nav, "effective_nav_date": official_date,
                "kind": "official_prev", "provisional": None}
    # 官方滞后：T-1 的 EOD 估算暂估
    prov = load_eod_block(p) if p else None
    if prov and prov.get("est_nav_g4"):
        return {"official_nav": official_nav, "official_nav_date": official_date,
                "effective_nav": float(prov["est_nav_g4"]), "effective_nav_date": p,
                "kind": "provisional_eod_bridge",
                "provisional": {"source": prov.get("source", "eod_freeze"),
                                "valuation_date": p, "g4_pct": prov.get("g4_pct"),
                                "est_nav_g4": prov.get("est_nav_g4")}}
    return {"official_nav": official_nav, "official_nav_date": official_date,
            "effective_nav": official_nav, "effective_nav_date": official_date,
            "kind": "official_lagged", "provisional": None}


# ---------------------------------------------------------------- 估算主逻辑
def _snapshot_div(rows: List[Dict], ref_date: str) -> Tuple[Optional[float], Dict[str, float], str]:
    """计算 ref_date 时点的漂移权重 wd = w0*(1+R(s→ref))/(1+R_nav(s→ref))。"""
    s = G.last_nav_date(ref_date)
    if not s:
        return None, {str(h["key"]): float(h["w"]) for h in rows}, "no_nav"
    rnav = G.NAV[ref_date] / G.NAV[s] - 1.0 if (ref_date in G.NAV and s in G.NAV) else 0.0
    out = {}
    for h in rows:
        w0 = float(h["w"])
        try:
            ri = G.ret_cny(h["key"], h.get("cur") or RQ_CUR_FALLBACK.get(h.get("market"), "CNY"), s, ref_date)
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            ri = 0.0
        out[str(h["key"])] = w0 * (1.0 + ri) / (1.0 + rnav) if rnav else w0
    return (G.NAV[ref_date] if ref_date in G.NAV else None), out, ("ok" if ref_date in G.NAV else "nav_ref_fallback")


def _fit_g4_g5(rows_hist: List[Dict], ref_date: str, core_today: float,
               factors: Dict[str, float], fee: float) -> Dict:
    df = pd.DataFrame(rows_hist)
    n = len(df)
    W, LAG = G.W_DEF, G.LAG_DEF
    if n < W + LAG:
        raise RuntimeError(f"历史序列不足：n={n}, 需要>={W + LAG}")
    rf = df["rf"].to_numpy()
    fee_a = df["fee"].to_numpy()
    core_a = df["core"].to_numpy()
    smh_a = np.array([G.f_ret("SMH", r) for r in rows_hist])
    qqq_a = np.array([G.f_ret("QQQ", r) for r in rows_hist])
    cn_a = np.array([G.f_ret("CN", r) for r in rows_hist])
    hsi_a = np.array([G.f_ret("HSI", r) for r in rows_hist])
    tr = slice(n - LAG - W + 1, n - LAG + 1)
    X = np.column_stack([np.ones(n), core_a, smh_a, cn_a])
    b = np.linalg.lstsq(X[tr], rf[tr] + fee_a[tr], rcond=None)[0]
    smh, qqq, cn, hsi = factors["SMH"], factors["QQQ"], factors["CN"], factors["HSI"]
    g4_ret = float(b[0] + b[1] * core_today + b[2] * smh + b[3] * cn - fee)
    from sklearn.linear_model import Ridge
    F = np.column_stack([core_a, smh_a, qqq_a, cn_a, hsi_a])
    Xtr = F[tr]
    mu = Xtr.mean(0)
    sd = Xtr.std(0)
    sd = np.where(sd < 1e-12, 1.0, sd)
    mdl = Ridge(alpha=5.0, positive=True).fit((Xtr - mu) / sd, rf[tr] + fee_a[tr])
    xnew = (np.array([core_today, smh, qqq, cn, hsi]) - mu) / sd
    g5_ret = float(mdl.predict(xnew.reshape(1, -1))[0] - fee)
    return {
        "g4_ret": g4_ret, "g5_ret": g5_ret,
        "g4_pct": g4_ret * 100.0, "g5_pct": g5_ret * 100.0,
        "g4_b": [float(x) for x in b],
        "g5_params": {"mu": [float(x) for x in mu], "sd": [float(x) for x in sd],
                      "coef": [float(x) for x in mdl.coef_], "intercept": float(mdl.intercept_)},
        "g4_coef": {"alpha_pct": round(float(b[0]) * 100, 4), "beta_core": round(float(b[1]), 4),
                    "gamma_smh": round(float(b[2]), 4), "delta_cn": round(float(b[3]), 4)},
        "g4_contrib_pct": {
            "alpha": round(float(b[0]) * 100, 4),
            "beta_core": round(float(b[1]) * core_today * 100, 4),
            "gamma_smh": round(float(b[2]) * smh * 100, 4),
            "delta_cn": round(float(b[3]) * cn * 100, 4),
            "fee": round(-float(fee) * 100, 4),
        },
        "g5_coef_std": [round(float(x), 4) for x in mdl.coef_],
        "train_window": {"n_rows": n, "W": W, "LAG": LAG, "train_start": rows_hist[tr.start]["date"],
                         "train_end": rows_hist[tr.stop - 1]["date"]},
    }


def build_estimate(valuation_date: str, mode: str, bundle: Optional[Dict], now_bj: datetime,
                   display_name: str, display_role: str, phase_info: Optional[Dict] = None) -> Dict:
    """构建某估值日的估算块。mode='live' 使用实时价；mode='eod' 使用常规收盘价。"""
    now_bj = now_bj.astimezone(BJ_TZ)
    T = valuation_date
    ref_date = prev_trading_date(T)
    if ref_date is None:
        raise RuntimeError(f"缺少 {T} 的前一交易日")
    event = G.snapshot_at(T)
    if event is None:
        raise RuntimeError(f"找不到 {T} 的生效持仓快照")
    anchor = resolve_anchor(T, bundle)
    fx = resolve_fx(T, ref_date, bundle or {})
    positions, _ = compute_position_returns(event, ref_date, bundle or {}, fx)
    factors, factor_detail = compute_factor_returns(bundle or {}, ref_date, fx)

    # 漂移权重（与 gn_models.series/live_estimate 公式一致）
    _, wd_map, drift_status = _snapshot_div(event["weights"], ref_date)
    for p in positions:
        w0 = p["w0_pct"] / 100.0
        wd = wd_map.get(p["key"], w0)
        p["wd_pct"] = round(wd * 100, 4)
        p["contrib_pct"] = round(wd * p["ret_cny_pct"], 3)
    core_today = sum((wd_map.get(p["key"], p["w0_pct"] / 100.0)) *
                     (p["ret_cny_pct"] / 100.0) for p in positions)
    days = max(1, (date.fromisoformat(T) - date.fromisoformat(ref_date)).days)
    fee = FEE_DAILY(days)
    rows_hist = G.series(end=ref_date)
    fit = _fit_g4_g5(rows_hist, ref_date, core_today, factors, fee)
    g3_pct = (core_today - fee) * 100.0
    eff_anchor = float(anchor["effective_nav"]) if anchor.get("effective_nav") else None
    if eff_anchor is None:
        raise RuntimeError(f"{T} 缺少可用锚定净值")
    est_g3 = eff_anchor * (1 + g3_pct / 100.0)
    est_g4 = eff_anchor * (1 + fit["g4_pct"] / 100.0)
    est_g5 = eff_anchor * (1 + fit["g5_pct"] / 100.0)

    # 质量统计
    q_weight = {"ok": 0.0, "prev_close": 0.0, "stale": 0.0, "missing": 0.0, "proxy": 0.0}
    for p in positions:
        wd = wd_map.get(p["key"], p["w0_pct"] / 100.0)
        q = p["quality"] if p["quality"] in q_weight else "missing"
        q_weight[q] += wd
    total_wd = sum(wd_map.get(p["key"], p["w0_pct"] / 100.0) for p in positions) or 1.0
    q_pct = {k: round(v / total_wd * 100, 2) for k, v in q_weight.items()}
    usable_pct = q_pct["ok"] + q_pct["prev_close"]
    if usable_pct >= 90 and q_pct["missing"] <= 5:
        quality_level = "good"
    elif usable_pct >= 75 and q_pct["missing"] <= 15:
        quality_level = "warning"
    else:
        quality_level = "poor"
    quality = {
        "level": quality_level,
        "usable_weight_pct": round(usable_pct, 2),
        "quote_quality_weight_pct": q_pct,
        "missing_weight_pct": q_pct["missing"],
        "proxy_weight_pct": q_pct["proxy"],
        "stale_weight_pct": q_pct["stale"],
        "drift_status": drift_status,
        "note": (f"可用行情覆盖 {usable_pct:.1f}% 权重；缺失 {q_pct['missing']:.1f}%，代理 {q_pct['proxy']:.1f}%，陈旧 {q_pct['stale']:.1f}%"),
    }
    comps = {"已披露证券": 0.0, "未知组合因子": 0.0, "基金与ETF": 0.0, "现金与固收": 0.0, "汇率": 0.0}
    for p in positions:
        comps[p["class"]] += p["contrib_pct"]
    top_contrib = sorted(positions, key=lambda x: -abs(x["contrib_pct"]))[:10]
    # 精简 positions 输出（保留全部字段，但去掉超长 raw）
    pos_out = []
    for p in positions:
        d = dict(p)
        d.pop("proxy_note", None)
        pos_out.append(d)

    out = {
        "display_name": display_name,
        "display_role": display_role,
        "legacy_name": "实时估值" if display_role == "prev_close_eod" else None,
        "valuation_date": T,
        "ref_date": ref_date,
        "as_of": now_bj.isoformat(timespec="seconds"),
        "mode": mode,
        "phase": (phase_info or {}).get("phase", mode),
        "phase_label": (phase_info or {}).get("phase_label", ""),
        "is_live": bool((phase_info or {}).get("is_live", mode == "live")),
        "anchor": anchor,
        "snapshot": {"asof": event["asof"], "src": event["src"], "published": event["published"],
                     "age_days": (date.fromisoformat(T) - date.fromisoformat(event["asof"])).days},
        "weights_covered_pct": round(sum(h["w"] for h in event["weights"]) * 100, 2),
        "weights_effective_pct": round(sum(wd_map.values()) * 100, 2),
        "g3_pct": round(g3_pct, 3),
        "g4_pct": round(fit["g4_pct"], 3),
        "g5_pct": round(fit["g5_pct"], 3),
        "est_nav_g3": round(est_g3, 4),
        "est_nav_g4": round(est_g4, 4),
        "est_nav_g5": round(est_g5, 4),
        "fee_pct": round(fee * 100, 4),
        "fee_days": days,
        "factor_returns_pct": {k: round(v * 100, 3) for k, v in factors.items()},
        "factor_detail": factor_detail,
        "g4_coef": fit["g4_coef"],
        "g4_contrib_pct": fit["g4_contrib_pct"],
        "g4_closure_pct": round(sum(fit["g4_contrib_pct"].values()), 4),
        "g5_coef_std": fit["g5_coef_std"],
        "train_window": fit["train_window"],
        "fx": {k: v for k, v in fx.items() if k != "_meta"},
        "fx_meta": fx.get("_meta", {}),
        "comps_pct": {k: round(v, 3) for k, v in comps.items()},
        "top_contrib": top_contrib,
        "positions": pos_out,
        "quality": quality,
        "note": "研究估算，非官方净值；盘中实时基于公开行情，可能延迟、缺失或使用期货代理；正式净值以基金公告为准。",
    }
    return out


def FEE_DAILY(days: int) -> float:
    return FEE_ANNUAL / 365.0 * days


# ---------------------------------------------------------------- 官方回填附加
def attach_official(block: Dict) -> Dict:
    """给上日收盘块补充官方净值状态与误差（不改写已冻结估算）。"""
    T = block.get("valuation_date")
    out = dict(block)
    if not T:
        return out
    official_date = G.last_nav_date(T)
    if official_date == T:
        nav = float(G.NAV[T])
        prev = prev_trading_date(T)
        actual_pct = (nav / float(G.NAV[prev]) - 1.0) * 100 if prev and prev in G.NAV else None
        est = block.get("est_nav_g4")
        err_nav_pct = (est / nav - 1.0) * 100 if est else None
        out["official"] = {
            "status": "published", "nav_date": T, "nav": nav, "actual_pct_chg": round(actual_pct, 3) if actual_pct is not None else None,
            "est_nav_g4": est, "est_vs_official_pct": round(err_nav_pct, 3) if err_nav_pct is not None else None,
            "g4_error_pp": round(block.get("g4_pct") - actual_pct, 3) if (actual_pct is not None and block.get("g4_pct") is not None) else None,
        }
    else:
        out["official"] = {
            "status": "pending", "nav_date": T, "nav": None, "latest_official_date": official_date,
            "latest_official_nav": float(G.NAV[official_date]) if official_date else None,
            "note": f"{T} 官方净值尚未公布；公布后自动回填误差并保留估算",
        }
    return out


def _compact_history(block: Dict) -> Dict:
    return {
        "as_of": block.get("as_of"), "valuation_date": block.get("valuation_date"),
        "display_role": block.get("display_role"), "mode": block.get("mode"),
        "phase": block.get("phase"), "g3_pct": block.get("g3_pct"), "g4_pct": block.get("g4_pct"),
        "g5_pct": block.get("g5_pct"), "est_nav_g4": block.get("est_nav_g4"),
        "anchor_nav": (block.get("anchor") or {}).get("effective_nav"),
        "anchor_kind": (block.get("anchor") or {}).get("kind"),
        "quality": (block.get("quality") or {}).get("level"),
        "usable_weight_pct": (block.get("quality") or {}).get("usable_weight_pct"),
        "target_date": block.get("target_date"),
        "ref_date": block.get("ref_date"),
        "calc_basis": block.get("calc_basis"),
        "day_g4_pct": (block.get("day_delta") or {}).get("g4_pct"),
    }


def _upsert_eod_csv(block: Dict):
    p = RT_OUT / "eod_freezes.csv"
    exists = p.exists()
    cols = ["valuation_date", "frozen_at", "g3_pct", "g4_pct", "g5_pct", "est_nav_g4", "est_nav_g5",
            "anchor_nav", "anchor_kind", "snapshot_asof", "weights_covered_pct", "quality_level"]
    row = {
        "valuation_date": block.get("valuation_date"), "frozen_at": block.get("as_of"),
        "g3_pct": block.get("g3_pct"), "g4_pct": block.get("g4_pct"), "g5_pct": block.get("g5_pct"),
        "est_nav_g4": block.get("est_nav_g4"), "est_nav_g5": block.get("est_nav_g5"),
        "anchor_nav": (block.get("anchor") or {}).get("effective_nav"),
        "anchor_kind": (block.get("anchor") or {}).get("kind"),
        "snapshot_asof": (block.get("snapshot") or {}).get("asof"),
        "weights_covered_pct": block.get("weights_covered_pct"),
        "quality_level": (block.get("quality") or {}).get("level"),
    }
    if exists:
        df = pd.read_csv(p, dtype={"valuation_date": str})
        df = df[df["valuation_date"] != row["valuation_date"]]
        df = pd.concat([df, pd.DataFrame([row])], ignore_index=True)
    else:
        df = pd.DataFrame([row])
    df[cols].sort_values("valuation_date").to_csv(p, index=False)


def freeze_eod(block: Dict) -> Path:
    d = block["valuation_date"]
    p = _eod_path(d)
    if not p.exists():
        payload = dict(block)
        payload["frozen_at"] = block.get("as_of")
        payload["display_name"] = "上日收盘"
        payload["display_role"] = "prev_close_eod"
        payload["legacy_name"] = "实时估值"
        p.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    _upsert_eod_csv(block)
    return p


CURVE_PATH = RT_OUT / "curve_24h.jsonl"


def append_curve_point(block: Dict, ts: Optional[str] = None):
    """为 24h 页面曲线记录每次刷新点（即使估值不变也记录时间，保证时间轴连续）；保留最近 72h。"""
    if block.get("display_role") != "intraday_live":
        return
    ts = ts or block.get("generated_at") or block.get("as_of") or datetime.now(tz=BJ_TZ).isoformat(timespec="seconds")
    rec = {
        "t": str(ts), "vd": block.get("valuation_date"),
        "g3": block.get("g3_pct"), "g4": block.get("g4_pct"), "g5": block.get("g5_pct"),
        "phase": block.get("phase"), "nav": block.get("est_nav_g4"),
    }
    try:
        if CURVE_PATH.exists() and CURVE_PATH.stat().st_size > 4_000_000:
            cutoff = (datetime.now(tz=BJ_TZ) - timedelta(hours=72)).isoformat(timespec="seconds")
            kept = []
            with CURVE_PATH.open("r", encoding="utf-8", errors="ignore") as rf:
                for line in rf:
                    try:
                        r = json.loads(line)
                        if str(r.get("t") or "") >= cutoff:
                            kept.append(line.rstrip("\n"))
                    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
                        continue
            CURVE_PATH.write_text("\n".join(kept) + ("\n" if kept else ""), encoding="utf-8")
        with CURVE_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        pass


def build_curve_24h(now_bj: datetime, today_block: Optional[Dict], hours: int = 24,
                    max_points: int = 288) -> Dict:
    """构建近 24 小时「今日实时」估算曲线；只使用本地实时快照，不伪造历史。

    数据源：curve_24h.jsonl（每次刷新一个点）+ 兼容旧 live_history.jsonl；再补当前点。
    超过 max_points 时按时间桶降采样（保留每桶最后一个点），确保移动端页面轻量。
    """
    now_bj = now_bj.astimezone(BJ_TZ)
    start = now_bj - timedelta(hours=hours)
    raw: List[Tuple[datetime, Dict]] = []

    def add_rec(ts_s, rec, kind="curve"):
        try:
            t = datetime.fromisoformat(str(ts_s))
            if t.tzinfo is None:
                t = t.replace(tzinfo=BJ_TZ)
            else:
                t = t.astimezone(BJ_TZ)
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            return
        if t < start or t > now_bj + timedelta(minutes=2):
            return
        g4 = rec.get("g4") if kind == "curve" else rec.get("g4_pct")
        g3 = rec.get("g3") if kind == "curve" else rec.get("g3_pct")
        g5 = rec.get("g5") if kind == "curve" else rec.get("g5_pct")
        raw.append((t, {"t": t.isoformat(timespec="seconds"), "g3": g3, "g4": g4, "g5": g5,
                        "phase": rec.get("phase")}))

    for fp, kind in ((CURVE_PATH, "curve"), (RT_OUT / "live_history.jsonl", "history")):
        if not fp.exists():
            continue
        try:
            with fp.open("r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    try:
                        r = json.loads(line)
                    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
                        continue
                    if kind == "history" and r.get("display_role") != "intraday_live":
                        continue
                    add_rec(r.get("t") if kind == "curve" else r.get("as_of"), r, kind)
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            pass

    if today_block:
        t = now_bj
        raw.append((t, {"t": t.isoformat(timespec="seconds"),
                        "g3": today_block.get("g3_pct"), "g4": today_block.get("g4_pct"),
                        "g5": today_block.get("g5_pct"), "phase": today_block.get("phase")}))

    # 去重（同一秒保留最后一条）并按时间排序
    by_ts: Dict[str, Dict] = {}
    for t, rec in sorted(raw, key=lambda x: x[0]):
        by_ts[rec["t"]] = rec
    pts = [by_ts[k] for k in sorted(by_ts.keys())]
    total_pts = len(pts)

    # 降采样：按 24h 等分桶，每桶保留最后一个点
    if len(pts) > max_points:
        span = (now_bj - start).total_seconds()
        bucket = max(1.0, span / max_points)
        buckets: Dict[int, Dict] = {}
        for rec in pts:
            t = datetime.fromisoformat(rec["t"])
            idx = int((t - start).total_seconds() // bucket)
            buckets[idx] = rec
        pts = [buckets[k] for k in sorted(buckets.keys())]

    # 只保留有限数值，避免前端 NaN
    clean = []
    for rec in pts:
        item = {"t": rec["t"], "phase": rec.get("phase")}
        for k in ("g3", "g4", "g5"):
            v = rec.get(k)
            try:
                item[k] = None if v is None or not math.isfinite(float(v)) else round(float(v), 4)
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
                item[k] = None
        clean.append(item)

    return {
        "window_hours": hours,
        "from": start.isoformat(timespec="seconds"),
        "to": now_bj.isoformat(timespec="seconds"),
        "points": clean,
        "count": len(clean),
        "raw_count": total_pts,
        "max_points": max_points,
        "first_point": clean[0]["t"] if clean else None,
        "last_point": clean[-1]["t"] if clean else None,
        "note": "近24小时本地实时快照；盘中每次刷新记录一个点，页面按时间桶降采样展示。",
    }


def append_history(block: Dict, ts: Optional[str] = None):
    """追加实时历史；若与最后一条的估值结果完全相同（如休市静态刷新）则跳过，避免日志膨胀。"""
    append_curve_point(block, ts=ts)
    p = RT_OUT / "live_history.jsonl"
    rec = _compact_history(block)
    key_fields = ("valuation_date", "display_role", "mode", "phase", "g3_pct", "g4_pct", "g5_pct",
                  "est_nav_g4", "anchor_nav", "anchor_kind", "quality")
    if p.exists():
        try:
            with p.open("rb") as rf:
                rf.seek(0, os.SEEK_END)
                size = rf.tell()
                rf.seek(max(0, size - 4096))
                tail = rf.read().decode("utf-8", errors="ignore").strip().splitlines()
            if tail:
                last = json.loads(tail[-1])
                if all(last.get(k) == rec.get(k) for k in key_fields):
                    return
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            pass
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------- 主流程
def build_live_now(now: Optional[datetime] = None, fetch: bool = True,
                   bundle: Optional[Dict] = None) -> Dict:
    """V0.8.0 双地/三地交易日实时估值入口（实现见 realtime_r8.py）。"""
    import realtime_r8 as R8
    return R8.build_live_now_r8(now=now, fetch=fetch, bundle=bundle)


def resolve_r8_state(now_bj: Optional[datetime] = None) -> Dict:
    import realtime_r8 as R8
    return R8.resolve_r8_state(now_bj)


def resolve_phase_r8(now_bj: datetime, st: Dict) -> Dict:
    import realtime_r8 as R8
    return R8.resolve_phase_r8(now_bj, st)


def resolve_anchor_r8(T: str, P: str, bundle: Optional[Dict] = None,
                      now_bj: Optional[datetime] = None, st: Optional[Dict] = None) -> Dict:
    import realtime_r8 as R8
    return R8.resolve_anchor_r8(T, P, bundle, now_bj, st)


def resolve_fx_r8(T: str, P: str, bundle: Dict, now_bj: datetime, st: Dict) -> Dict:
    import realtime_r8 as R8
    return R8.resolve_fx_r8(T, P, bundle, now_bj, st)


def eod_complete(d: str, now_bj: datetime) -> bool:
    import realtime_r8 as R8
    return R8.eod_complete(d, now_bj)


def ensure_finite(obj):
    """递归把 NaN/Inf 转为 None，避免 JSON 非法。"""
    if isinstance(obj, dict):
        for k, v in list(obj.items()):
            if isinstance(v, float) and (not math.isfinite(v)):
                obj[k] = None
            elif isinstance(v, (dict, list)):
                ensure_finite(v)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            if isinstance(v, float) and (not math.isfinite(v)):
                obj[i] = None
            elif isinstance(v, (dict, list)):
                ensure_finite(v)


def _atomic_write_json(path: Path, obj: Dict) -> None:
    """原子写：先写同目录 .tmp，再 os.replace；异常时旧文件保持可用。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def validate_live_snapshot(data: Dict, previous: Optional[Dict] = None) -> None:
    """V0.9.0 写入前有效性校验；不通过则抛错，绝不覆盖上次成功快照。"""
    if not isinstance(data, dict):
        raise ValueError("live_now 不是 JSON 对象")
    for k in ("valuation_date", "target_date", "phase", "generated_at", "today_live"):
        if data.get(k) in (None, ""):
            raise ValueError(f"live_now 缺少字段 {k}")
    tl = data.get("today_live")
    if not isinstance(tl, dict):
        raise ValueError("live_now.today_live 不是对象")
    if tl.get("g4_pct") is None or tl.get("est_nav_g4") is None:
        raise ValueError("today_live 缺少 g4_pct/est_nav_g4 核心字段")
    try:
        datetime.fromisoformat(str(data["generated_at"]))
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
        raise ValueError(f"generated_at 非法：{e}")
    if data.get("overall_quality") == "bad":
        raise ValueError("overall_quality=bad，拒绝覆盖上次可用快照")
    # V1.0.0：全市场行情抓取失败时可能仍生成 poor 快照（核心 alpha+费用、可用权重极低）。
    # 同目标日/同阶段已有 good/warning 快照时保留上次成功快照，避免把可用快照降级成失真估算。
    if (data.get("overall_quality") == "poor" and isinstance(previous, dict)
            and previous.get("overall_quality") in ("good", "warning")
            and previous.get("valuation_date") == data.get("valuation_date")
            and previous.get("target_date") == data.get("target_date")):
        raise ValueError("新快照质量 poor（可用权重 %s%%），保留同目标/时段上次成功快照（%s）" % (
            ((data.get("today_live") or {}).get("quality") or {}).get("usable_weight_pct"), previous.get("generated_at")))


def update_live_state(state_path: Path, ok: bool, data: Optional[Dict], error: Optional[str],
                      now: datetime) -> Dict:
    """写 output/realtime/live_state.json：成功清错，失败保留 last_success 并累计连续失败。"""
    rec: Dict = {}
    try:
        if state_path.exists():
            rec = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        rec = {}
    iso = now.astimezone(BJ_TZ).isoformat(timespec="seconds")
    rec["last_attempt"] = iso
    rec["updated_at"] = iso
    if ok and data:
        rec.update({
            "last_success": data.get("generated_at") or iso,
            "last_error": None,
            "consecutive_failures": 0,
            "degraded": False,
            "last_quality": data.get("overall_quality"),
            "last_valuation_date": data.get("valuation_date"),
            "last_phase": data.get("phase"),
        })
    else:
        failures = int(rec.get("consecutive_failures", 0) or 0) + 1
        rec.update({
            "last_error": error or "unknown error",
            "consecutive_failures": failures,
            "degraded": failures >= 3,
        })
        rec.setdefault("last_success", None)
    try:
        _atomic_write_json(state_path, rec)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        pass
    return rec


def main(argv=None):
    ap = argparse.ArgumentParser(description="V0.7.0 实时估值估算引擎（今日实时 / 上日收盘）")
    ap.add_argument("--once", action="store_true", help="运行一次并写 output/realtime/live_now.json")
    ap.add_argument("--out", default=str(RT_OUT / "live_now.json"), help="输出 JSON 路径")
    ap.add_argument("--state-out", default="", help="live_state.json 路径（默认与 --out 同目录）")
    ap.add_argument("--now", default=None, help="调试用：指定 ISO 时间（默认当前北京时间）")
    ap.add_argument("--no-history", action="store_true", help="不追加 live_history.jsonl")
    ap.add_argument("--no-fetch", action="store_true", help="不抓取外部行情（离线/测试用）")
    args = ap.parse_args(argv)

    now = datetime.fromisoformat(args.now).astimezone(BJ_TZ) if args.now else datetime.now(tz=BJ_TZ)
    p = Path(args.out)
    p.parent.mkdir(parents=True, exist_ok=True)
    state_path = Path(args.state_out) if args.state_out else (p.parent / "live_state.json")
    try:
        out = build_live_now(now=now, fetch=not args.no_fetch)
        prev = None
        if p.exists():
            try:
                prev = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
                prev = None
        validate_live_snapshot(out, previous=prev)
        _atomic_write_json(p, out)
        if not args.no_history:
            try:
                append_history(out["today_live"], ts=out.get("generated_at"))
                if out.get("prev_close") and out["prev_close"].get("valuation_date") != out["today_live"].get("valuation_date"):
                    append_history(out["prev_close"], ts=out.get("generated_at"))
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
                pass
        update_live_state(state_path, True, out, None, now)
        print(json.dumps({
            "ok": True, "out": str(p), "valuation_date": out["valuation_date"],
            "target_date": out.get("target_date"), "ref_date": out.get("ref_date"),
            "phase": out.get("phase"), "phase_label": out.get("phase_label"),
            "today_g4_pct": out["today_live"].get("g4_pct"),
            "today_est_nav_g4": out["today_live"].get("est_nav_g4"),
            "prev_close_date": (out.get("prev_close") or {}).get("valuation_date"),
            "prev_close_g4_pct": (out.get("prev_close") or {}).get("g4_pct"),
            "prev_close_est_nav_g4": (out.get("prev_close") or {}).get("est_nav_g4"),
            "quality": out.get("overall_quality"),
        }, ensure_ascii=False))
        return 0
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
        msg = f"{type(e).__name__}: {e}"
        update_live_state(state_path, False, None, msg, now)
        print(json.dumps({"ok": False, "error": msg, "out": str(p)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
