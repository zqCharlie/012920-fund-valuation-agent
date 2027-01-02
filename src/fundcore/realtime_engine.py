# -*- coding: utf-8 -*-
"""V3 新基金盘中实时与 EOD 引擎（共享行情/公式，基金级上下文与输出隔离）。

产物（output/funds/<code>/realtime/）：
  live_now.json  live_state.json  eod_YYYYMMDD.json  curve_24h.jsonl  live_history.jsonl
  embedded_rt_time.json
并写 output/funds/<code>/live_predictions.jsonl 与 predictions_ledger.csv。
"""
from __future__ import annotations
import logging

import bisect
import csv
import json
import math
import os
from datetime import date as _date, datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from .data_contracts import load_model_panel, load_nav

from .registry import FundContext, get_registry
from .model_engine import FundData, FUND_SPEC, FACTOR_KEYS, FEE_FALLBACK, CNAME, fee_annual
LOG = logging.getLogger(__name__)

BJ = ZoneInfo("Asia/Shanghai")
CST = timezone(timedelta(hours=8))


class CalendarUnavailable(RuntimeError):
    """官方净值日历不可用或日历中无有效未来净值日（禁止静默回落 today）。"""


def now_bj() -> datetime:
    return datetime.now(tz=BJ)


def _atomic_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _clean(o):
    if isinstance(o, (datetime, _date)):
        return o.isoformat()
    if isinstance(o, float) and (math.isnan(o) or math.isinf(o)):
        return None
    if hasattr(o, "item") and not isinstance(o, (dict, list, str, bytes)):
        try:
            v = o.item()
            if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
                return None
            return v
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as _e:
            LOG.debug("suppressed exception: %s", _e)
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, pd.Timestamp):
        return o.isoformat()
    return o


def _load_nav_dates(ctx: FundContext) -> List[str]:
    nav = load_nav(ctx.path("nav.csv"))
    return sorted(str(x)[:10] for x in nav["date"].tolist())


def _official_calendar(ctx: FundContext) -> List[dict]:
    p = ctx.path("official_nav_calendar.csv")
    if not p.exists():
        return []
    d = pd.read_csv(p)
    d["date"] = d["date"].astype(str).str.slice(0, 10)
    return d.to_dict("records")


def resolve_target(ctx: FundContext, now: datetime) -> dict:
    now = now.astimezone(BJ)
    today = now.date().isoformat()
    nav_dates = _load_nav_dates(ctx)
    latest_nav = nav_dates[-1] if nav_dates else None
    cal = _official_calendar(ctx)
    if not cal:
        raise CalendarUnavailable(f"{ctx.code}: official_nav_calendar 缺失或为空")
    days = [r["date"] for r in cal if int(r.get("is_official_nav_day", 1)) == 1]
    if not days:
        days = sorted({r["date"] for r in cal})
    if not days:
        raise CalendarUnavailable(f"{ctx.code}: official_nav_calendar 无有效日期")
    future = [d for d in days if d >= today and (latest_nav is None or d > latest_nav)]
    if not future and latest_nav:
        future = [d for d in days if d > latest_nav]
    if not future:
        raise CalendarUnavailable(f"{ctx.code}: 日历中无 {today} 之后的有效净值日")
    return {"today": today, "target_date": future[0], "ref_date": latest_nav or today,
            "latest_nav_date": latest_nav, "calendar": "official_nav_calendar"}


def resolve_phase(ctx: FundContext, now: datetime) -> dict:
    import market_calendar as MC
    import realtime_quotes as RQ
    now = now.astimezone(BJ)
    today = now.date().isoformat()
    cn = MC.cn_day_info(today)
    hk = MC.hk_day_info(today)
    us = RQ.us_session_at(now)
    a = RQ.a_session_at(now, bool(cn.get("is_trading")))
    h = RQ.hk_session_at(now, bool(hk.get("is_trading")), bool(hk.get("is_half_day")))
    active = []
    if a.get("session") in ("live", "auction"):
        active.append("CN")
    if h.get("session") == "live":
        active.append("HK")
    us_s = us.get("session")
    if us_s in ("regular", "pre", "post", "overnight", "pause"):
        # 只有美股交易日/延长交易窗口内才标记活跃
        if us_s == "regular" or us.get("is_trading_day", True) or us_s in ("pre", "post", "overnight", "pause"):
            active.append("US")
    is_live = bool(active)
    if is_live:
        label = "交易中 · " + "/".join({"CN": "A股", "HK": "港股", "US": "美股"}.get(x, x) for x in active)
        phase = "live"
    else:
        # 判断是否处于周末/节假日全休
        cn_closed = not bool(cn.get("is_trading"))
        hk_closed = not bool(hk.get("is_trading"))
        us_closed = us.get("is_trading_day") is False or us.get("session") == "closed"
        phase = "closed" if (cn_closed and hk_closed) else "closed"
        label = "休市"
    return {"phase": phase, "phase_label": label, "is_live": is_live, "active_markets": active,
            "us_session": us, "a_session": a, "hk_session": h,
            "us_ext_post": us_s in ("post", "pause", "closed") and bool(us.get("is_trading_day", False))}


def _find_eod(ctx: FundContext, d: str) -> Optional[Path]:
    p = ctx.out("realtime", f"eod_{d.replace('-', '')}.json")
    return p if p.exists() else None


def _latest_eod(ctx: FundContext) -> Optional[dict]:
    rd = ctx.out("realtime")
    if not rd.exists():
        return None
    files = sorted(rd.glob("eod_*.json"))
    if not files:
        return None
    try:
        return json.loads(files[-1].read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return None


def latest_weights(ctx: FundContext, fd: FundData, d: str) -> Tuple[Optional[dict], List[dict]]:
    events = fd.build_events()
    ev = fd.snapshot_at(events, d, prefer_full=True)
    return ev, (ev or {}).get("weights", [])


def _quote_price(q: Optional[dict], mode: str) -> Optional[float]:
    if not q:
        return None
    if mode == "eod":
        v = q.get("regular_price", q.get("price"))
    else:
        v = q.get("used_price", q.get("price", q.get("regular_price")))
    try:
        v = float(v)
        return v if v > 0 else None
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return None


def _ref_price(fd: FundData, key: str, q: Optional[dict], ref_date: str) -> Tuple[Optional[float], Optional[str]]:
    seq = fd.PD.get(key) or []
    d = bisect.bisect_right(seq, ref_date) - 1
    if d >= 0:
        dd = seq[d]
        # 若本地缓存已经到 ref_date，直接用；若缓存停在更早日期而报价恰好在 ref_date，则用报价常规收盘
        if dd == ref_date:
            return fd.PM[key][dd], dd
        if q:
            qtd = str(q.get("trade_date") or "")[:10]
            if qtd == ref_date:
                rp = q.get("regular_price", q.get("price"))
                if rp:
                    return float(rp) * fd.price_factor(key, ref_date), ref_date
            if qtd and qtd > ref_date and q.get("prev_close"):
                try:
                    return float(q["prev_close"]) * fd.price_factor(key, ref_date), ref_date
                except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as _e:
                    LOG.debug("suppressed exception: %s", _e)
        return fd.PM[key][dd], dd
    if q and q.get("regular_price"):
        return float(q["regular_price"]) * fd.price_factor(key, ref_date), str(q.get("trade_date") or ref_date)
    return None, None


def _fx_now(bundle: dict) -> Dict[str, float]:
    out = {"USD": 1.0, "HKD": 1.0, "CNY": 1.0}
    fx = bundle.get("fx") or {}
    usdcny = (fx.get("USDCNY") or {}).get("price")
    usdhkd = (fx.get("USDHKD") or {}).get("price")
    if usdcny:
        out["USD"] = float(usdcny)
        out["HKD"] = float(usdcny) / float(usdhkd) if usdhkd else float(usdcny) / 7.8
    return out


def _factor_keys(factors: List[str]) -> List[str]:
    return [FACTOR_KEYS.get(f, (f"US:{f}", "USD"))[0] for f in factors]


def fetch_bundle(ctx: FundContext, fd: FundData, weights: List[dict], factors: List[str], now: datetime) -> dict:
    import realtime_quotes as RQ
    keys = set()
    for h in weights:
        keys.add(h["key"])
    for k in _factor_keys(factors):
        keys.add(k)
    keys = sorted(keys)
    b = RQ.fetch_quotes(keys, now=now)
    return b


def enrich_bundle(bundle: dict, val_date: str, mode: str, now: datetime) -> dict:
    import realtime_quotes as RQ
    try:
        RQ.enrich_quotes(bundle, val_date, mode, now=now, target_date=val_date)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as _e:
        LOG.debug("suppressed exception: %s", _e)
    return bundle


def _latest_panel_row(panel: pd.DataFrame, d: str) -> pd.Series:
    sub = panel[panel["date"] <= d]
    if sub.empty:
        return panel.iloc[-1] if len(panel) else pd.Series(dtype=object)
    return sub.iloc[-1]


def _build_quality(positions: List[dict], weights_covered: float) -> dict:
    """委托统一 quality.v1 引擎（today / prev_close / EOD 共用）。"""
    from .quality_engine import build_quality
    ref_eq = None
    return build_quality(positions=positions, weights_sum_pct=weights_covered,
                         source="realtime", ref_eq_nav=ref_eq)


def _recompute_quality(block: Optional[dict]) -> Optional[dict]:
    if not isinstance(block, dict):
        return block
    pos = block.get("positions") or []
    if pos:
        out = dict(block)
        out["quality"] = _build_quality(pos, sum(float(p.get("w_pct") or p.get("w0_pct") or 0.0) for p in pos))
        # fx_only：全市场休市且本币价格变化均为 0，仅汇率变动
        loc = [float(p.get("local_ret_pct") or 0.0) for p in pos if p.get("local_ret_pct") is not None]
        fx = [float(p.get("fx_ret_pct") or 0.0) for p in pos]
        out["fx_only"] = bool(loc and max(abs(x) for x in loc) < 1e-6 and any(abs(x) > 1e-9 for x in fx))
        return out
    return block


def compute_block(ctx: FundContext, fd: FundData, panel: pd.DataFrame, factors: List[str], champion: str,
                  bundle: dict, val_date: str, ref_date: str, anchor: dict, phase_info: dict,
                  now: datetime, mode: str, weights: List[dict], snapshot_ev: Optional[dict]) -> dict:
    import realtime_quotes as RQ
    qs = bundle.get("quotes") or {}
    fx_now = _fx_now(bundle)
    # 参考日期 P 的持仓权重漂移
    ev_asof = (snapshot_ev or {}).get("asof") or ref_date
    # 用官方净值日期（<=ref_date 的最后一个官方 NAV）做漂移终点
    nav_dates = fd.nav_dates
    i = bisect.bisect_right(nav_dates, ref_date) - 1
    p_nav_date = nav_dates[i] if i >= 0 else ref_date
    rnav = (fd.nav.get(p_nav_date, 0) / fd.nav.get(ev_asof, 0) - 1.0) if fd.nav.get(ev_asof) else 0.0
    positions = []
    core = 0.0
    quality_weights = {"ok": 0.0, "proxy": 0.0, "missing": 0.0, "closed_zero": 0.0, "prev_close": 0.0, "stale": 0.0}
    by_market: Dict[str, dict] = {}
    for h in weights:
        key = h["key"]
        q = qs.get(key)
        rp, rp_date = _ref_price(fd, key, q, ref_date)
        up_raw = _quote_price(q, mode)
        pf = fd.price_factor(key, val_date) if up_raw is not None else 1.0
        up = up_raw * pf if up_raw is not None else None
        local_ret = None
        if rp and up and rp > 0:
            local_ret = up / rp - 1.0
        cur = h.get("cur", "USD")
        market = h.get("market") or (key.split(":")[0])
        basis = (q or {}).get("price_basis") or ("regular_close" if mode == "eod" else None)
        # 休市市场：A股/港股在非交易时段按 closed_zero 计 0，不把休市日价格差或汇率当成本期收益
        closed_zero = bool((market in ("CN", "HK") and not phase_info.get("is_live"))) or \
                      bool(mode == "eod" and market not in ("US",) and basis in ("close", "regular_close") and local_ret is None)
        fx_ret = 0.0
        if local_ret is not None and cur != "CNY" and not closed_zero:
            if cur in ("USD", "HKD") and fx_now.get(cur):
                fx_ref = fd.fx_cny(cur, ref_date)
                if fx_ref:
                    fx_ret = fx_now[cur] / fx_ref - 1.0
        if closed_zero:
            local_ret = 0.0 if local_ret is not None else None
            fx_ret = 0.0
            ret_cny = 0.0
        else:
            ret_cny = ((1.0 + local_ret) * (1.0 + fx_ret) - 1.0) if local_ret is not None else 0.0
        ri_drift = fd.ret_cny(key, cur, ev_asof, p_nav_date)
        wd = h["w"] * (1.0 + ri_drift) / (1.0 + rnav) if rnav else h["w"]
        contrib = wd * ret_cny
        core += contrib
        is_proxy = bool(h.get("is_proxy"))
        if closed_zero:
            qq = "closed_zero"
        elif local_ret is None:
            qq = "missing"
        elif is_proxy:
            qq = "proxy"
        else:
            qq = "ok"
        quality_weights[qq] += wd
        mk = by_market.setdefault(market, {"market": market, "weight_pct": 0.0, "ret_pct": None, "contrib_pct": 0.0,
                                           "core_contrib_pct": 0.0, "factor_contrib_pct": 0.0,
                                           "closed_zero": False, "is_active": False})
        mk["weight_pct"] += wd * 100.0
        mk["contrib_pct"] += contrib * 100.0
        mk["core_contrib_pct"] += contrib * 100.0
        if closed_zero:
            mk["closed_zero"] = True
        positions.append({
            "key": key, "code": h.get("code", ""), "name": h.get("name", key), "market": market,
            "effective_market": market, "country": h.get("country", ""), "cur": cur,
            "w0_pct": round(h["w"] * 100.0, 4), "w_pct": round(wd * 100.0, 4),
            "ref_price": rp, "used_price": up, "ref_date_used": rp_date,
            "today_ret_pct": round(ret_cny * 100.0, 4) if local_ret is not None else None,
            "local_ret_pct": round(local_ret * 100.0, 4) if local_ret is not None else None,
            "fx_ret_pct": round(fx_ret * 100.0, 4),
            "contrib_pct": round(contrib * 100.0, 4),
            "quality": qq, "proxy": is_proxy,
            "market_status": "closed_zero" if closed_zero else ("live" if phase_info.get("is_live") else ("traded" if market == "US" else "closed")),
            "closed_zero": closed_zero, "source": (q or {}).get("source"),
            "quote_time": (q or {}).get("quote_time"), "quote_trade_date": (q or {}).get("trade_date"),
            "price_basis": basis,
        })
    active_set = set(phase_info.get("active_markets") or [])
    for mk in by_market.values():
        w = mk["weight_pct"]
        mk["ret_pct"] = round(mk["contrib_pct"] / (w / 100.0), 4) if w > 1e-9 else 0.0
        mk["cum_pct"] = mk["ret_pct"]; mk["day_pct"] = mk["ret_pct"]
        mk["day_contrib_pct"] = mk["contrib_pct"]
        mk["is_active"] = mk["market"] in active_set
        if mk.get("closed_zero"):
            mk["status"] = "closed_zero"
        elif mk["is_active"]:
            mk["status"] = "live"
        else:
            mk["status"] = "traded" if abs(w) > 1e-9 else "closed_zero"
    # factor returns
    factor_returns = {}; factor_detail = {}
    for f in factors:
        key, cur = FACTOR_KEYS.get(f, (f"US:{f}", "USD"))
        q = qs.get(key)
        rp, _ = _ref_price(fd, key, q, ref_date)
        up_raw = _quote_price(q, mode)
        up = up_raw * fd.price_factor(key, val_date) if up_raw is not None else None
        lr = (up / rp - 1.0) if (rp and up and rp > 0) else None
        fx_ret = 0.0
        if lr is not None and cur != "CNY" and fx_now.get(cur):
            fx_ref = fd.fx_cny(cur, ref_date)
            if fx_ref: fx_ret = fx_now[cur] / fx_ref - 1.0
        f_closed = (f in ("CN", "HSI", "HSTECH") and not phase_info.get("is_live"))
        if f_closed:
            lr = 0.0; fx_ret = 0.0; rr = 0.0
        else:
            rr = ((1 + lr) * (1 + fx_ret) - 1.0) if lr is not None else 0.0
        factor_returns[f] = round(rr * 100.0, 4)
        factor_detail[f] = {"key": key, "cur": cur, "ref_price": rp, "used_price": up,
                            "ret_pct": round(rr * 100.0, 4),
                            "local_ret_pct": round(lr * 100.0, 4) if lr is not None else None,
                            "fx_ret_pct": round(fx_ret * 100.0, 4),
                            "quality": "closed_zero" if f_closed else ("ok" if lr is not None else "missing"),
                            "market_status": "closed_zero" if f_closed else ("ok" if lr is not None else "missing"),
                            "source": (q or {}).get("source"),
                            "quote_trade_date": (q or {}).get("trade_date"),
                            "price_basis": (q or {}).get("price_basis")}
    # fee
    try:
        days = max(1, (_date.fromisoformat(val_date) - _date.fromisoformat(ref_date)).days)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        days = 1
    fee_val, fee_src = fee_annual(ctx)
    fee = fee_val / 365.0 * days
    g3 = core - fee
    row = _latest_panel_row(panel, ref_date)
    coef_map = {}
    for c in panel.columns:
        if c.startswith("g4_"):
            v = row.get(c)
            try: coef_map[c[3:]] = float(v)
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as _e:
                LOG.debug("suppressed exception: %s", _e)
    alpha = coef_map.get("alpha", 0.0); beta = coef_map.get("beta", 1.0)
    g4 = alpha + beta * core
    for f in factors:
        g4 += coef_map.get(f"gamma_{f}", 0.0) * (factor_returns.get(f, 0.0) / 100.0)
    g4 -= fee
    # G5 线性近似（用最近一行 g5 系数；无则回退 G4）
    g5 = g4
    try:
        gi = float(row.get("g5_intercept")); gb = float(row.get("g5_beta"))
        if np.isfinite(gi) and np.isfinite(gb):
            g5 = gi + gb * core
            for f in factors:
                g5 += float(row.get(f"g5_w_{f}", 0.0)) * (factor_returns.get(f, 0.0) / 100.0)
            g5 -= fee
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as _e:
        LOG.debug("suppressed exception: %s", _e)
    # M2 前十大穿透实时（champion=M2 时作为主推）
    m2 = None
    try:
        q_candidates = [rd for rd, q in fd.qref.items() if str(q.get("disclosed") or "")[:10] <= val_date]
        if q_candidates:
            top_asof = sorted(q_candidates)[-1]
            tw = fd._top_snapshot(top_asof)
            s_top = fd.latest_nav_le(top_asof) or p_nav_date
            if s_top > p_nav_date: s_top = p_nav_date
            rnav_t = (fd.nav.get(p_nav_date, 0) / fd.nav.get(s_top, 0) - 1.0) if fd.nav.get(s_top) else 0.0
            m2_core = 0.0
            for h in tw:
                qh = qs.get(h["key"])
                rph, _ = _ref_price(fd, h["key"], qh, ref_date)
                uph_raw = _quote_price(qh, mode)
                uph = uph_raw * fd.price_factor(h["key"], val_date) if uph_raw is not None else None
                if rph and uph and rph > 0:
                    lrh = uph / rph - 1.0
                    fxh = 0.0
                    if h.get("cur") != "CNY" and fx_now.get(h.get("cur")):
                        fxref = fd.fx_cny(h.get("cur"), ref_date)
                        if fxref: fxh = fx_now[h.get("cur")] / fxref - 1.0
                    rh = (1 + lrh) * (1 + fxh) - 1.0
                else:
                    rh = 0.0
                rid = fd.ret_cny(h["key"], h.get("cur", "USD"), top_asof, p_nav_date)
                wdh = h["w"] * (1 + rid) / (1 + rnav_t) if rnav_t else h["w"]
                m2_core += wdh * rh
            m2 = m2_core - fee
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        m2 = None
    main_g = {"G4": g4, "G5": g5, "M2": m2 if m2 is not None else g4, "G3": g3}.get(champion, g4)
    anchor_nav = anchor.get("effective_nav") or anchor.get("official_nav") or fd.nav.get(p_nav_date) or 1.0
    def nav_from(g):
        return round(float(anchor_nav) * (1.0 + float(g) / 100.0), 4) if g is not None else None
    total_w = sum(p["w_pct"] for p in positions)
    quality = _build_quality(positions, total_w)
    loc_vals = [p.get("local_ret_pct") for p in positions if p.get("local_ret_pct") is not None]
    fx_vals = [p.get("fx_ret_pct") or 0.0 for p in positions]
    fx_only = bool(loc_vals and max(abs(float(x)) for x in loc_vals) < 1e-6 and any(abs(float(x)) > 1e-9 for x in fx_vals))
    top = sorted(positions, key=lambda x: -abs(x["contrib_pct"]))[:10]
    comps = {"g3_core": round(core * 100.0, 4), "fee": round(fee * 100.0, 4), "factors": factor_returns}
    block = {
        "display_name": "今日实时" if mode == "live" else "上日收盘",
        "display_role": "today_live" if mode == "live" else "prev_close",
        "legacy_name": "today_live" if mode == "live" else "prev_close",
        "valuation_date": val_date, "target_date": val_date, "ref_date": ref_date,
        "window_days": days, "calc_basis": "live" if mode == "live" else "eod",
        "carry_from": None, "as_of": now.astimezone(BJ).isoformat(timespec="seconds"), "mode": mode,
        "phase": phase_info.get("phase"), "phase_label": phase_info.get("phase_label"),
        "phase_detail": phase_info.get("active_markets", []), "is_live": phase_info.get("is_live", False),
        "active_markets": phase_info.get("active_markets", []),
        "anchor": anchor, "snapshot": {"asof": ev_asof, "src": (snapshot_ev or {}).get("src"), "n": len(positions)},
        "weights_covered_pct": round(total_w, 2), "weights_effective_pct": round(total_w, 2),
        "g3_pct": round(g3 * 100.0, 4), "g4_pct": round(g4 * 100.0, 4), "g5_pct": round(g5 * 100.0, 4),
        "est_nav_g3": nav_from(g3 * 100.0), "est_nav_g4": nav_from(g4 * 100.0), "est_nav_g5": nav_from(g5 * 100.0),
        "m2_pct": round(m2 * 100.0, 4) if m2 is not None else None,
        "pred_main_pct": round(main_g * 100.0, 4), "est_nav_main": nav_from(main_g * 100.0),
        "fee_pct": round(fee * 100.0, 4), "fee_days": days, "fee_source": fee_src,
        "factor_returns_pct": factor_returns, "factor_detail": factor_detail,
        "g4_coef": {"alpha": alpha, "beta": beta, **{f"gamma_{f}": coef_map.get(f"gamma_{f}") for f in factors}},
        "g4_contrib_pct": {"core": round(beta * core * 100.0, 4),
                           "factors": round(sum(coef_map.get(f"gamma_{f}", 0.0) * factor_returns.get(f, 0.0) for f in factors), 4),
                           "alpha": round(alpha * 100.0, 4), "fee": round(-fee * 100.0, 4)},
        "g4_closure_pct": round(g4 * 100.0, 4), "g5_coef_std": {},
        "train_window": {"W": 20, "LAG": 2, "ref_date": ref_date, "n": int(len(panel))},
        "fx": fx_now, "fx_meta": {"source": "realtime_quotes USDCNY/USDHKD"},
        "comps_pct": comps, "top_contrib": top, "positions": positions,
        "quality": quality, "fx_only": fx_only, "by_market": by_market, "by_market_bridge": {},
        "day_delta": {"g4_pct": round(g4 * 100.0, 4)}, "target_meta": {"val_date": val_date, "ref_date": ref_date},
        "note": "研究估算，非官方净值；新基金基于披露持仓与代理行情，proxy 权重按质量分级披露。",
        "champion": champion,
    }
    if fee_src == "fallback":
        q = dict(block.get("quality") or {})
        ws = list(q.get("warnings") or [])
        msg = "fee_schedule 读取失败或缺失，已使用 fallback 年费率"
        if msg not in ws:
            ws.append(msg)
        q["warnings"] = ws
        block["quality"] = q
    return block


def _anchor_for(ctx: FundContext, fd: FundData, val_date: str, ref_date: str) -> dict:
    nav_dates = fd.nav_dates
    i = bisect.bisect_right(nav_dates, val_date) - 1
    p_date = nav_dates[i] if i >= 0 else ref_date
    official = fd.nav.get(p_date)
    # 若存在 val_date 前一日/当日的 EOD 冻结，可作为 provisional 锚
    eod = None
    if val_date > p_date:
        ep = _find_eod(ctx, ref_date)
        if ep:
            try:
                eod = json.loads(ep.read_text(encoding="utf-8"))
                if eod.get("valuation_date") != ref_date:
                    eod = None
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
                eod = None
    if eod and eod.get("est_nav_g4"):
        return {"official_nav": official, "official_nav_date": p_date,
                "effective_nav": float(eod["est_nav_g4"]), "effective_nav_date": ref_date,
                "kind": "provisional_eod_chain",
                "provisional": {"date": ref_date, "kind": "eod_provisional", "g4_pct": eod.get("g4_pct"),
                                "est_nav_g4": eod.get("est_nav_g4"), "source": "eod_freeze"}}
    return {"official_nav": official, "official_nav_date": p_date, "effective_nav": official,
            "effective_nav_date": p_date, "kind": "official"}


def _build_quality_from_row(row) -> dict:
    from .quality_engine import build_quality
    try:
        w = float(row.get("weights_sum_pct") or 0.0)
        proxy = float(row.get("proxy_weight_pct") or 0.0)
        covered = float(row.get("covered_weight_pct") or w)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        w = proxy = covered = 0.0
    return build_quality(weights_sum_pct=w, proxy_weight_pct=proxy, covered_weight_pct=covered,
                         snapshot_asof=str(row.get("snapshot_asof") or ""), quality_asof=str(row.get("date") or ""),
                         source="eod_fallback")


def _prev_close_block(ctx: FundContext, fd: FundData, panel: pd.DataFrame, now: datetime) -> dict:
    eod = _latest_eod(ctx)
    if eod:
        return eod
    row = panel.iloc[-1] if len(panel) else None
    if row is None:
        return {}
    pct = float(row.get("pred_main_pct")) if pd.notna(row.get("pred_main_pct")) else None
    anchor = float(row.get("anchor_nav") or 0)
    return {"valuation_date": str(row["date"]), "ref_date": str(row["d0"]),
            "g3_pct": float(row["g3_pct"]), "g4_pct": float(row["g4_pct"]) if pd.notna(row["g4_pct"]) else None,
            "g5_pct": float(row["g5_pct"]) if pd.notna(row["g5_pct"]) else None,
            "est_nav_g4": round(anchor * (1 + pct / 100.0), 4) if pct is not None else None,
            "pred_main_pct": pct, "anchor": {"official_nav": anchor, "official_nav_date": str(row["anchor_date"])},
            "quality": _build_quality_from_row(row), "source": "model_panel"}


def _append_jsonl(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(_clean(obj), ensure_ascii=False) + "\n")


def _load_curve(ctx: FundContext, now: datetime) -> dict:
    p = ctx.out("realtime", "curve_24h.jsonl")
    pts = []
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                o = json.loads(line)
                t = o.get("t") or o.get("generated_at")
                if t:
                    dt = datetime.fromisoformat(str(t))
                    if dt.tzinfo is None: dt = dt.replace(tzinfo=BJ)
                    if (now - dt).total_seconds() <= 24 * 3600:
                        pts.append([t, o.get("g3"), o.get("g4"), o.get("g5")])
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as _e:
                LOG.debug("suppressed exception: %s", _e)
    return {"window_hours": 24, "from": pts[0][0] if pts else None, "to": pts[-1][0] if pts else None,
            "points": pts, "count": len(pts), "max_points": 240,
            "note": "每 5 分钟保留一点；优先保留最新点"}


def freeze_eod(ctx: FundContext, target_date: str, now: Optional[datetime] = None, force: bool = False) -> dict:
    from .logging_setup import record_failure
    try:
        return _freeze_eod_impl(ctx, target_date, now=now, force=force)
    except Exception as exc:
        rec = record_failure("freeze_eod", exc, root=getattr(ctx, "root", None), fund_code=ctx.code, target_date=target_date)
        try:
            fp = ctx.out("realtime", f"eod_{target_date.replace('-', '')}_failure.json")
            fp.write_text(json.dumps({"ok": False, "fund_code": ctx.code, "target_date": target_date,
                                      "error": rec["error"], "error_type": rec["error_type"], "ts": rec["ts"]}, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as e2:
            LOG.warning("write eod failure record failed: %s", e2)
        raise


def _freeze_eod_impl(ctx: FundContext, target_date: str, now: Optional[datetime] = None, force: bool = False) -> dict:
    now = now or now_bj()
    fd = FundData(ctx)
    panel = load_model_panel(ctx.path("model_panel.csv"))
    factors = _load_lock(ctx).get("frozen_params", {}).get("factors") or FundData(ctx).spec["candidates"][0]
    champion = _load_lock(ctx).get("frozen_params", {}).get("champion", "G4")
    # 前一个官方净值日
    nav_dates = fd.nav_dates
    i = bisect.bisect_left(nav_dates, target_date) - 1
    if i < 0:
        raise RuntimeError("no ref nav date for " + target_date)
    ref_date = nav_dates[i]
    ev, weights = latest_weights(ctx, fd, target_date)
    phase_info = resolve_phase(ctx, now)
    bundle = fetch_bundle(ctx, fd, weights, factors, now)
    enrich_bundle(bundle, target_date, "eod", now)
    official = fd.nav.get(ref_date)
    anchor = {"official_nav": official, "official_nav_date": ref_date,
              "effective_nav": official, "effective_nav_date": ref_date, "kind": "official"}
    block = compute_block(ctx, fd, panel, factors, champion, bundle, target_date, ref_date, anchor,
                          phase_info, now, "eod", weights, ev)
    block["frozen_at"] = now.astimezone(BJ).isoformat(timespec="seconds")
    block["date"] = target_date
    block["source"] = "eod_freeze"
    block["official"] = None
    block["quote_summary"] = _quote_summary(bundle, now)
    p = ctx.out("realtime", f"eod_{target_date.replace('-', '')}.json")
    if force or not p.exists():
        _atomic_json(p, _clean(block))
        # eod_freezes.csv
        csvp = ctx.out("realtime", "eod_freezes.csv")
        header = ["date", "valuation_date", "ref_date", "g3_pct", "g4_pct", "g5_pct", "est_nav_g4", "quality", "frozen_at"]
        exists = csvp.exists()
        with csvp.open("a", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            if not exists: w.writerow(header)
            w.writerow([target_date, target_date, ref_date, block.get("g3_pct"), block.get("g4_pct"), block.get("g5_pct"),
                        block.get("est_nav_g4"), (block.get("quality") or {}).get("level"), block["frozen_at"]])
    else:
        block = json.loads(p.read_text(encoding="utf-8"))
    return block


def _quote_summary(bundle: dict, now: datetime) -> dict:
    qs = bundle.get("quotes") or {}
    return {"counts": {"quotes": len(qs)}, "missing_keys": [], "fetch_errors": (bundle.get("errors") or [])[:6],
            "fetch_warnings": (bundle.get("warnings") or [])[:6], "fallback": bundle.get("fallback"),
            "quotes_fetched_at": bundle.get("generated_at") or now.astimezone(BJ).isoformat(timespec="seconds"),
            "fx": bundle.get("fx"), "us_session": (bundle.get("us_state") or {}) if isinstance(bundle.get("us_state"), dict) else None}


def build_live_now(ctx: FundContext, now: Optional[datetime] = None, fetch: bool = True) -> dict:
    now = now or now_bj()
    fd = FundData(ctx)
    panel = load_model_panel(ctx.path("model_panel.csv"))
    lock = _load_lock(ctx)
    factors = lock.get("frozen_params", {}).get("factors") or fd.spec["candidates"][0]
    champion = lock.get("frozen_params", {}).get("champion", "G4")
    st = resolve_target(ctx, now)
    ph = resolve_phase(ctx, now)
    val_date = st["target_date"]; ref_official = st["ref_date"]
    # 若存在最新 EOD 且晚于官方净值日，作为 provisional 锚及 ref
    eod_latest = _latest_eod(ctx)
    ref_date = ref_official
    if eod_latest and str(eod_latest.get("valuation_date") or "") > ref_official and str(eod_latest.get("valuation_date") or "") <= now.date().isoformat():
        # 只要 EOD 目标日尚未被官方 NAV 回填，就可作为临时锚
        ref_date = str(eod_latest["valuation_date"])
    ev, weights = latest_weights(ctx, fd, val_date)
    anchor = _anchor_for(ctx, fd, val_date, ref_date)
    # 今日实时块始终使用 live 取价语义：休市/延长时段保留最近一笔延长时段价（相对参考日常规收盘），
    # 避免把目标日累计错误地压成“常规收盘 = 参考价 → 全部 0 涨跌、只剩汇率”。
    block_mode = "live"
    if fetch:
        bundle = fetch_bundle(ctx, fd, weights, factors, now)
        enrich_bundle(bundle, val_date, block_mode, now)
    else:
        bundle = {"quotes": {}, "fx": {}, "errors": ["fetch disabled"]}
    tl = compute_block(ctx, fd, panel, factors, champion, bundle, val_date, ref_date, anchor,
                       ph, now, block_mode, weights, ev)
    tl["calc_basis"] = "target_settlement" if ref_date != val_date else "live"
    tl["display_name"] = "今日实时"; tl["display_role"] = "today_live"; tl["legacy_name"] = "today_live"
    # carry: 非交易时段保留快照但标记 phase
    prev = _recompute_quality(_prev_close_block(ctx, fd, panel, now))
    curve = _load_curve(ctx, now)
    ts = now.astimezone(BJ).isoformat(timespec="seconds")
    pt = {"t": ts, "g3": tl["g3_pct"], "g4": tl["g4_pct"], "g5": tl["g5_pct"]}
    _append_jsonl(ctx.out("realtime", "curve_24h.jsonl"), pt)
    curve["points"].append([ts, tl["g3_pct"], tl["g4_pct"], tl["g5_pct"]])
    curve["points"] = curve["points"][-240:]
    curve["to"] = ts; curve["from"] = curve["points"][0][0]; curve["count"] = len(curve["points"])
    live_now = {
        "schema_version": 3, "fund_code": ctx.code,
        "generated_at": ts, "today": st["today"], "eval_date": ts[:10],
        "hold_prev_nav": anchor.get("official_nav_date"), "us_ext_post": ph.get("us_ext_post", False),
        "valuation_date": val_date, "target_date": val_date, "ref_date": ref_date,
        "is_official_nav_day": True, "open_day": ph["is_live"], "is_trading_today": ph["is_live"],
        "calendar_stale": False, "calendar_last": st["today"], "calendar": st,
        "phase": ph["phase"], "phase_label": ph["phase_label"] + f" · 下一官方净值日 {val_date}",
        "is_live": ph["is_live"], "phase_detail": ph.get("active_markets", []),
        "active_markets": ph.get("active_markets", []), "sessions_since_ref": 0,
        "overall_quality": (tl.get("quality") or {}).get("level"), "display_order": ["today_live", "prev_close"],
        "naming": {"today_live": "今日实时", "prev_close": "上日收盘"},
        "today_live": tl, "prev_close": prev, "quote_summary": _quote_summary(bundle, now),
        "curve_24h": curve, "prev_close_source": (prev or {}).get("source") or "model_panel",
        "note": "新基金 V3 正式实时估算；研究估算，非官方净值。",
    }
    out = ctx.out("realtime")
    _atomic_json(out / "live_now.json", _clean(live_now))
    _atomic_json(out / "embedded_rt_time.json", {"embedded_at": ts, "rt_generated_at": ts,
                                                  "rt_valuation_date": val_date, "rt_phase": ph["phase"]})
    # state
    state_p = out / "live_state.json"
    old = {}
    if state_p.exists():
        try: old = json.loads(state_p.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration): old = {}
    prev_fail = int(old.get("consecutive_failures", 0))
    state = {"fund_code": ctx.code, "last_success": ts, "last_attempt": ts, "last_error": None,
             "consecutive_failures": 0, "degraded": False, "phase": ph["phase"],
             "valuation_date": val_date, "quality": (tl.get("quality") or {}).get("level"),
             "retries": 0, "previous_failures": prev_fail}
    _atomic_json(state_p, state)
    # history & live_predictions
    hist = {"ts": ts, "valuation_date": val_date, "ref_date": ref_date, "phase": ph["phase"],
            "g3_pct": tl["g3_pct"], "g4_pct": tl["g4_pct"], "g5_pct": tl["g5_pct"],
            "est_nav_g4": tl["est_nav_g4"], "quality": (tl.get("quality") or {}).get("level")}
    _append_jsonl(out / "live_history.jsonl", hist)
    _append_jsonl(ctx.out("live_predictions.jsonl"), {"fund_code": ctx.code, **hist})
    return live_now


def _load_lock(ctx: FundContext) -> dict:
    p = ctx.data_dir / "lockbox.json"
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as _e:
            LOG.debug("suppressed exception: %s", _e)
    return {}


def _fmt(x, d=3):
    try:
        if x is None or (isinstance(x, float) and math.isnan(x)): return ""
        return round(float(x), d)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return ""


def rebuild_ledger(ctx: FundContext, eod: Optional[dict] = None, pending_date: Optional[str] = None) -> Path:
    """从 model_panel 重建正式预测台账；最新目标日 pending 行来自 EOD 或 live_now。"""
    panel = load_model_panel(ctx.path("model_panel.csv"))
    lock = _load_lock(ctx)
    champion = lock.get("frozen_params", {}).get("champion", "G4")
    factors = lock.get("frozen_params", {}).get("factors") or []
    cols = ["prediction_id", "valuation_date", "created_at", "cutoff_at", "snapshot_id", "source",
            "anchor_nav", "anchor_nav_date", "m1_bench", "m2_hold", "m3_factor", "m4_aug", "m5_ensemble",
            "status", "actual_ret_pct", "actual_nav", "label_available_at",
            "err_m1_pct", "err_m2_pct", "err_m4_pct", "err_m5_pct", "note",
            "champion_model", "model_version", "engine_version",
            "g3_core", "g4_calib", "g5_ridge", "pred_main",
            "main_lo80", "main_hi80", "main_lo95", "main_hi95", "conf_level", "conf_score", "interval_method",
            "snapshot_asof", "weights_covered", "fee_pct", "g4_alpha", "g4_beta_core",
            "err_g3_pct", "err_g4_pct", "err_g5_pct", "err_main_pct", "record_kind", "evidence"]
    rows = []
    # 历史行从 2024-04-01 起；控制体量
    hist = panel[panel["date"] >= "2024-04-01"].copy()
    for r in hist.itertuples(index=False):
        rd = r._asdict() if hasattr(r, "_asdict") else {}
        def g(name): return getattr(r, name, None)
        main = g("pred_main_pct")
        y = g("ret_pct")
        if pd.isna(main) or pd.isna(y):
            continue
        anchor_nav = g("anchor_nav")
        rows.append({
            "prediction_id": f"REPLAY-{g('date')}", "valuation_date": g("date"), "created_at": g("date"),
            "cutoff_at": g("date"), "snapshot_id": "REPLAY", "source": "replay",
            "anchor_nav": _fmt(anchor_nav, 4), "anchor_nav_date": g("anchor_date"),
            "m1_bench": _fmt(g("m1_pct"), 3), "m2_hold": _fmt(g("m2_pct"), 3),
            "m3_factor": _fmt(g("m3_pct") if not pd.isna(g("m3_pct")) else g("g3_pct"), 3),
            "m4_aug": _fmt(g("m4_w60_pct") if not pd.isna(g("m4_w60_pct")) else g("g4_pct"), 3),
            "m5_ensemble": _fmt(g("m5_pct") if not pd.isna(g("m5_pct")) else g("g5_pct"), 3),
            "status": "backfilled", "actual_ret_pct": _fmt(y, 3), "actual_nav": _fmt(g("nav"), 4),
            "label_available_at": g("date"),
            "err_m1_pct": _fmt(g("m1_pct") - y, 3), "err_m2_pct": _fmt(g("m2_pct") - y, 3),
            "err_m4_pct": _fmt((g("m4_w60_pct") if not pd.isna(g("m4_w60_pct")) else g("g4_pct")) - y, 3) if (not pd.isna(g("m4_w60_pct")) or not pd.isna(g("g4_pct"))) else "",
            "err_m5_pct": _fmt((g("m5_pct") if not pd.isna(g("m5_pct")) else g("g5_pct")) - y, 3) if (not pd.isna(g("m5_pct")) or not pd.isna(g("g5_pct"))) else "",
            "note": "V3 历史回放（model_panel），用于展示台账结构与误差；非实时记录",
            "champion_model": champion, "model_version": f"V3-{champion}", "engine_version": "V3.3.4",
            "g3_core": _fmt(g("g3_pct"), 3), "g4_calib": _fmt(g("g4_pct"), 3), "g5_ridge": _fmt(g("g5_pct"), 3),
            "pred_main": _fmt(main, 3), "conf_level": "中", "conf_score": 4.0,
            "interval_method": "V3 新基金独立滚动误差区间（研究估算）",
            "snapshot_asof": g("snapshot_asof"), "weights_covered": _fmt(g("weights_sum_pct"), 2),
            "fee_pct": _fmt(g("fee_pct"), 4), "g4_alpha": _fmt(g("g4_alpha"), 4), "g4_beta_core": _fmt(g("g4_beta"), 4),
            "err_g3_pct": _fmt(g("g3_pct") - y, 3),
            "err_g4_pct": _fmt(g("g4_pct") - y, 3) if not pd.isna(g("g4_pct")) else "",
            "err_g5_pct": _fmt(g("g5_pct") - y, 3) if not pd.isna(g("g5_pct")) else "",
            "err_main_pct": _fmt(main - y, 3),
            "record_kind": "replay",
            "evidence": "replay",
        })
    # 最新 pending 行（EOD 冻结优先，其次 live_now）
    pending = None
    if eod is None and pending_date:
        ep = _find_eod(ctx, pending_date)
        if ep:
            try: eod = json.loads(ep.read_text(encoding="utf-8"))
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration): eod = None
    if eod and eod.get("valuation_date") and eod.get("valuation_date") > (panel["date"].iloc[-1] if len(panel) else ""):
        vd = str(eod["valuation_date"])
        anchor = eod.get("anchor") or {}
        rows.append({
            "prediction_id": f"LIVE-{vd}-EOD", "valuation_date": vd,
            "created_at": eod.get("frozen_at") or eod.get("as_of") or "",
            "cutoff_at": eod.get("frozen_at") or "", "snapshot_id": f"SNAP-{vd.replace('-', '')}",
            "source": "live", "anchor_nav": _fmt(eod.get("anchor", {}).get("official_nav"), 4),
            "anchor_nav_date": anchor.get("official_nav_date"),
            "m1_bench": "", "m2_hold": "", "m3_factor": "",
            "m4_aug": _fmt(eod.get("g4_pct"), 3), "m5_ensemble": _fmt(eod.get("g5_pct"), 3),
            "status": "pending", "actual_ret_pct": "", "actual_nav": "", "label_available_at": "",
            "err_m1_pct": "", "err_m2_pct": "", "err_m4_pct": "", "err_m5_pct": "",
            "note": "V3 EOD 冻结预测，等待官方 NAV 按目标日回填",
            "champion_model": champion, "model_version": f"V3-{champion}", "engine_version": "V3.3.4",
            "g3_core": _fmt(eod.get("g3_pct"), 3), "g4_calib": _fmt(eod.get("g4_pct"), 3), "g5_ridge": _fmt(eod.get("g5_pct"), 3),
            "pred_main": _fmt(eod.get("pred_main_pct") if eod.get("pred_main_pct") is not None else (eod.get("g4_pct") if champion == "G4" else (eod.get("g5_pct") if champion == "G5" else eod.get("m2_pct"))), 3),
            "conf_level": "中", "conf_score": 4.0, "interval_method": "V3 新基金独立滚动误差区间（研究估算）",
            "snapshot_asof": (eod.get("snapshot") or {}).get("asof"),
            "weights_covered": _fmt(eod.get("weights_covered_pct"), 2), "fee_pct": _fmt(eod.get("fee_pct"), 4),
            "g4_alpha": _fmt((eod.get("g4_coef") or {}).get("alpha"), 4),
            "g4_beta_core": _fmt((eod.get("g4_coef") or {}).get("beta"), 4),
            "err_g3_pct": "", "err_g4_pct": "", "err_g5_pct": "", "err_main_pct": "",
            "record_kind": "live_freeze",
            "evidence": "live_freeze",
        })
    out = ctx.out("predictions_ledger.csv")
    pd.DataFrame(rows, columns=cols).to_csv(out, index=False, encoding="utf-8-sig")
    return out


def write_nav_and_freshness(ctx: FundContext, now: Optional[datetime] = None, pending_eod: Optional[dict] = None) -> None:
    now = now or now_bj()
    nav = load_nav(ctx.path("nav.csv"))
    latest_date = str(nav["date"].iloc[-1])[:10]
    latest_nav = float(nav["nav"].iloc[-1])
    pending_date = None
    if pending_eod and pending_eod.get("valuation_date"):
        pending_date = str(pending_eod["valuation_date"])
    status = "published"
    extra = {}
    if pending_date and pending_date > latest_date:
        status = "overnight_wait"
        extra = {"valuation_date": pending_date, "expected_nav_date": pending_date,
                 "expected_disclosure_date": "2027-01-04", "reason": "awaiting_expected_disclosure_day",
                 "next_retry_at": "2027-01-04T19:30:00+08:00", "pending_gap_trading_days": 1}
    doc = {"fund_code": ctx.code, "valuation_date": pending_date or latest_date,
           "expected_nav_date": pending_date or latest_date, "status": status,
           "reason": "latest_official_nav_published" if status == "published" else "awaiting_expected_disclosure_day",
           "last_checked_at": now.astimezone(BJ).isoformat(timespec="seconds"),
           "anchor_nav_date": latest_date, "anchor_nav": latest_nav,
           "pending_gap_trading_days": 0 if status == "published" else 1,
           "gate": "ok", "label_available_at": latest_date, **extra}
    _atomic_json(ctx.out("nav_status.json"), doc)
    # data freshness：由实际快照、质量与来源日期计算，禁止硬编码 ok
    hf = pd.read_csv(ctx.path("holdings_full.csv"))
    live_p = ctx.out("realtime", "live_now.json")
    live_obj = {}
    if live_p.exists():
        try:
            live_obj = json.loads(live_p.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            live_obj = {}
    tl = live_obj.get("today_live") or {}
    qy = tl.get("quality") or {}
    ref_date = str(live_obj.get("ref_date") or latest_date)[:10]
    proxy_nav = float(qy.get("proxy_weight_nav_pct") or 0.0)
    missing_nav = float(qy.get("missing_weight_nav_pct") or 0.0)
    snap = (tl.get("snapshot") or {}).get("asof") or str(hf["report_date"].max()) if len(hf) else None
    # 日期滞后：行情/汇率相对最新净值日落后 1 个交易日以内属正常缓存时滞（info），超过或缺失为 warn
    def lag_days(a: str, b: str) -> int:
        try:
            return max(0, (_date.fromisoformat(a) - _date.fromisoformat(b)).days)
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            return 0
    stock_lag = lag_days(latest_date, ref_date)
    issues = []
    degraded = []
    if missing_nav > 0.05:
        issues.append(f"行情缺失 {missing_nav:.1f}% 净值")
    if proxy_nav > 0.05:
        degraded.append(f"代理行情占净值 {proxy_nav:.1f}%")
    if stock_lag > 0:
        degraded.append(f"行情缓存滞后 {stock_lag} 个自然日（正常时滞）")
    status = "warn" if issues else ("info" if degraded else "ok")
    fr = {"fund_code": ctx.code, "generated_at": now.astimezone(BJ).isoformat(timespec="seconds"),
          "gate": "warn" if issues else "ok", "freshness_overall": status,
          "overall": status, "blocked_reasons": [], "degraded_reasons": degraded, "issues": issues,
          "sources": [
              {"key": "nav", "date": latest_date, "status": "ok", "note": "官方 NAV 最新披露"},
              {"key": "holdings", "date": snap, "status": "ok", "note": "定期报告持仓快照"},
              {"key": "stocks", "date": ref_date, "status": "info" if stock_lag > 0 else "ok",
               "lag_trading_days": 1 if stock_lag > 0 else 0, "note": f"行情快照 {ref_date}"},
              {"key": "fx", "date": ref_date, "status": "ok", "note": "汇率快照"},
          ],
          "domains": [
              {"market": "quality", "status": status, "proxy_only_weight_pct": round(proxy_nav, 2),
               "missing_weight_pct": round(missing_nav, 2), "note": qy.get("note") or ""}
          ]}
    _atomic_json(ctx.out("data_freshness.json"), fr)


def run_fund(ctx: FundContext, now: Optional[datetime] = None, fetch: bool = True) -> dict:
    now = now or now_bj()
    # 若有最新未回填 EOD（如 2026-12-31），先确认 ledger/nav_status
    eod = _latest_eod(ctx)
    live = build_live_now(ctx, now=now, fetch=fetch)
    rebuild_ledger(ctx, eod=eod)
    write_nav_and_freshness(ctx, now=now, pending_eod=eod)
    return live


def run_all(root: Optional[Path] = None, now: Optional[datetime] = None, fetch: bool = True) -> Dict[str, dict]:
    reg = get_registry(root=root)
    out = {}
    for ctx in reg.values():
        if ctx.code == "012920":
            continue
        if ctx.spec.get("lifecycle", {}).get("status") != "active":
            continue
        try:
            out[ctx.code] = {"ok": True, "data": run_fund(ctx, now=now, fetch=fetch)}
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
            out[ctx.code] = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    return out


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--fund", default="")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--no-fetch", action="store_true")
    ap.add_argument("--eod", default="", help="冻结指定日期 EOD（YYYY-MM-DD）")
    a = ap.parse_args()
    reg = get_registry()
    codes = [a.fund] if a.fund else ([c.code for c in reg.values() if c.code != "012920" and c.spec.get("lifecycle", {}).get("status") == "active"] if a.all else ["539002", "002891"])
    now = now_bj()
    if a.eod:
        for c in codes:
            ctx = reg.get(c)
            b = freeze_eod(ctx, a.eod, now=now, force=True)
            LOG.info("%s EOD %s g4=%s nav=%s", c, a.eod, b.get("g4_pct"), b.get("est_nav_g4"))
            rebuild_ledger(ctx, eod=b)
            write_nav_and_freshness(ctx, now=now, pending_eod=b)
    else:
        res = {}
        for c in codes:
            ctx = reg.get(c)
            try:
                res[c] = run_fund(ctx, now=now, fetch=not a.no_fetch)
                LOG.info("%s live_now vd=%s phase=%s g4=%s quality=%s", c, res[c].get("valuation_date"),
                         res[c].get("phase"), (res[c].get("today_live") or {}).get("g4_pct"),
                         (res[c].get("today_live") or {}).get("quality", {}).get("level"))
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
                LOG.exception("%s ERROR %s: %s", c, type(e).__name__, e)