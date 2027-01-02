# -*- coding: utf-8 -*-
"""realtime_r8.py — V0.8.0 双地/三地交易日实时估值（CN ∪ HK ∪ US 驱动）.

核心口径（见《012920_双地交易日实时估值方案设计_V0.8.0_20270101.md》）：
  * 实时观察日历 = CN ∪ HK ∪ US（美股 23/5，官方日历 + 提前收盘）；
  * 目标净值日 T = 今天若为官方净值日则今天，否则下一官方净值日；
    参考日 P = T 的前一个官方净值日；
  * 主口径 = 从 P 到 T 的目标净值日累计结算估算（锚定 P 的有效净值，费用按自然日）；
  * 辅口径 day_delta = 各市场最新交易时段单日变动（今天休市且自 P 未开市 = 0）；
  * 休市市场自 P 之后无新交易时段 -> closed_zero（local=0），不取 prev_close 重算；
  * 全休死区（phase=closed/pre_open 且自 P 以来无任何市场新时段）-> carry 上日收盘块，
    记为 closed_carry_prev_close，不构建目标累计（避免 α−fee 空转漂移）；
  * 汇率：目标日中间价可用用中间价；T=today 且 CN 交易日可用新浪即期代理；否则沿用 P 日中间价；
  * 不重训 G3/G4/G5，G4/G5 系数统一用截至 P 的训练窗口；α 只作用一次；
  * 官方净值日实际披露（nav.csv）优先于规则日历。
"""
from __future__ import annotations

import bisect
import copy
import json
import math
from datetime import date, datetime, time as dtime, timedelta
from functools import lru_cache
from typing import Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import numpy as np

import gn_models as G
import market_calendar as MC
import realtime_quotes as RQ
import realtime_estimator as E

BJ_TZ = ZoneInfo("Asia/Shanghai")
HK_TZ = ZoneInfo("Asia/Hong_Kong")
US_TZ = ZoneInfo("America/New_York")
CN_TZ = ZoneInfo("Asia/Shanghai")
RT_OUT = E.RT_OUT


# ---------------------------------------------------------------- 基础小工具
def _effective_market(market, code, key) -> str:
    key = str(key)
    code = str(code)
    if key in E.US_PROXY_BASE or key.startswith("US:") or key.startswith("IDX_US_"):
        return "US"
    if key.startswith("CH:") or key == "IDX:399006" or key.startswith("IDX:399006"):
        return "CN"
    if key.startswith("HK:") or key in ("IDX:HSI", "IDX:HSTECH", "IDX:HSI_FUT"):
        return "HK"
    if key == "IDX_HSTECH" or key == "IDX_HSI":
        return "HK"
    if key == "IDX_399006":
        return "CN"
    mk = str(market).upper()
    if mk in ("A", "CH", "CN"):
        return "CN"
    if mk == "HK":
        return "HK"
    if mk == "US":
        return "US"
    return "OTHER"


def _quote_td(q: Optional[Dict]) -> Optional[str]:
    if not q:
        return None
    if q.get("market") == "US":
        basis = q.get("price_basis") or ""
        if basis in ("pre", "post", "overnight", "pause", "extended_close", "regular_live") and q.get("session_trade_date"):
            return str(q.get("session_trade_date"))[:10]
        return str(q.get("trade_date"))[:10] if q.get("trade_date") else None
    return str(q.get("trade_date"))[:10] if q.get("trade_date") else None


def _ref_price_for(key: str, q: Optional[Dict], P: str, adj_f: float) -> Tuple[Optional[float], Optional[str]]:
    """参考日 P 的收盘基准价：优先日频精确命中，其次用报价自带的 P 日常规收盘，最后才用昨收。

    盘后/次日凌晨构建目标块时，日频数据往往尚未写入 P 日美股收盘；
    若直接回退 provider prev_close（实际是 P-1 收盘），会把 P 日涨跌重复计入目标累计。
    """
    ref_px, ref_src = E.last_daily_close(key, P)
    if ref_px is not None and ref_src == P:
        return ref_px, ref_src
    if q:
        if (q.get("market") == "US" and q.get("regular_price") is not None
                and str(q.get("trade_date") or "")[:10] == str(P)[:10]):
            return float(q["regular_price"]) * adj_f, "provider_regular_close"
        if q.get("prev_close") is not None:
            return float(q["prev_close"]) * adj_f, "provider_prev_close"
    return ref_px, ref_src


def _is_us_post_close_quote(eff: str, q: Optional[Dict], q_td: Optional[str], P: str, st: Dict) -> bool:
    """美股盘后/延长时段空窗内的最新延长价，对应参考日 P 常规收盘之后的收益。"""
    if not (st.get("us_ext_post") and eff == "US" and q_td == P and q):
        return False
    return (q.get("price_basis") or "") in ("post", "pause", "extended_close")


@lru_cache(maxsize=8)
def _trading_dates(m: str) -> Tuple[str, ...]:
    if m == "CN":
        return tuple(MC.load_cn_trade_dates()[0])
    if m == "HK":
        cal = MC.load_hk_calendar()
        return tuple(sorted(d for d, i in cal.items() if i.get("is_trading")))
    if m == "US":
        cal = MC.load_us_calendar()
        return tuple(sorted(d for d, i in cal.items() if i.get("is_trading")))
    return tuple()


def _has_trading_between(m: str, P: str, today: str) -> bool:
    ds = _trading_dates(m)
    if not ds:
        return False
    i = bisect.bisect_right(ds, P)
    return i < len(ds) and ds[i] < today


def _last_price_date_before(key: str, q_td: str) -> Optional[str]:
    dates = G.PD.get(key) or []
    if not dates:
        return None
    i = bisect.bisect_left(dates, q_td) - 1
    return dates[i] if i >= 0 else None


# ---------------------------------------------------------------- 收盘完成判定
def eod_complete(d: str, now_bj: datetime) -> bool:
    """目标日 d 的相关市场常规收盘是否全部完成（含 10 分钟数据稳定缓冲）。"""
    d = str(d)[:10]
    now_bj = now_bj.astimezone(BJ_TZ)
    d0 = date.fromisoformat(d)
    if d0 > now_bj.date():
        return False
    completes: List[datetime] = []
    if MC.cn_day_info(d)["is_trading"]:
        completes.append(datetime.combine(d0, dtime(15, 5), tzinfo=CN_TZ))
    hk = MC.hk_day_info(d)
    if hk["is_trading"]:
        close_t = dtime(12, 10) if hk.get("is_half_day") else dtime(16, 10)
        completes.append(datetime.combine(d0, close_t, tzinfo=HK_TZ))
    us = MC.us_day_info(d)
    if us["is_trading"]:
        close_t = dtime(13, 10) if us.get("is_early_close") else dtime(16, 10)
        completes.append(datetime.combine(d0, close_t, tzinfo=US_TZ))
    if not completes:
        # 法定披露非交易日：当日 16:00 北京后视为当日数据完成
        return now_bj >= datetime.combine(d0, dtime(16, 0), tzinfo=BJ_TZ)
    return now_bj >= max(completes)


# ---------------------------------------------------------------- 状态与阶段
def resolve_r8_state(now_bj: Optional[datetime] = None) -> Dict:
    now_bj = (now_bj or datetime.now(tz=BJ_TZ)).astimezone(BJ_TZ)
    today = now_bj.date().isoformat()
    extra = set(G.NAV.keys())
    us_state = MC.us_session_at(now_bj)
    us_td = str(us_state.get("trade_date") or "")[:10]

    # 北京时间凌晨（00:00 后）美股仍在交易前一个美东交易日 D：
    # QDII 的 D 日官方净值要等美股 D 日常规收盘后才成立，因此只要：
    #   - 美股 D 日仍在常规/盘后时段（regular/post）
    #   - D 是官方净值日
    #   - D 的 EOD 尚未完成（未到美股收盘 +10 分钟缓冲）
    # 估值日仍停留在 D，而不是在北京时间零点跳到下一个官方日（否则会把正在交易的美股判为未开市）。
    # 收盘完成后再推进到下一官方日，并沿用刚冻结的 D 日 EOD。
    eval_date = today
    hold_prev_nav = False
    if (us_td and us_td < today and us_state.get("session") in ("regular", "post")
            and MC.is_official_nav_day(us_td, extra) and not eod_complete(us_td, now_bj)):
        eval_date = us_td
        hold_prev_nav = True

    cn_info = MC.cn_day_info(eval_date)
    hk_info = MC.hk_day_info(eval_date)
    cn_info_actual = MC.cn_day_info(today)
    hk_info_actual = MC.hk_day_info(today)

    official_today_actual = MC.is_official_nav_day(today, extra)
    official_eval = MC.is_official_nav_day(eval_date, extra)
    T = eval_date if official_eval else MC.next_official_nav_date(eval_date, extra)
    P = MC.prev_official_nav_date(T, extra)

    # 23/5 延长时段：美股 P 日常规收盘后的盘后（16:00-20:00 ET）及其后的时段空窗
    # （20:00-21:00 间隔、假日/周末不开夜盘）仍是实时行情，且属于目标日 T 的估值路径。
    # 前提：P < T 之间确有美股交易日（如感恩节 T 日美股休市、T 净值沿用 P 收盘，
    # 此时 P 日盘后变动不进 T 净值，不纳入）；仅当 us_td == P 且会话处于盘后/空窗时成立。
    us_td_list = MC.us_trading_dates_between(P, T) if (P and T) else []
    us_ext_post = bool(
        P and T and us_td == P
        and us_state.get("session") in ("post", "pause", "closed")
        and any(P < d <= T for d in us_td_list)
    )

    if hold_prev_nav:
        # 估值日 D 的 CN/HK 日盘已结束，按收盘态展示；美股仍在交易 D 日
        cn_sess = {"session": "closed", "label": "A股收盘", "trade_date": eval_date}
        hk_sess = {"session": "closed",
                   "label": "港股半日市收盘" if hk_info.get("is_half_day") else "港股收盘",
                   "trade_date": eval_date, "is_half_day": bool(hk_info.get("is_half_day")),
                   "session_close": hk_info.get("session_close", "")}
    else:
        cn_sess = RQ.a_session_at(now_bj, cn_info["is_trading"])
        hk_sess = RQ.hk_session_at(now_bj, hk_info["is_trading"], hk_info["is_half_day"])

    cn_active = bool(cn_info["is_trading"] and cn_sess["session"] in ("auction", "live", "lunch"))
    hk_active = bool(hk_info["is_trading"] and hk_sess["session"] in ("live", "lunch", "closing"))

    # US 会话是否属于“当前要推进的目标日”：
    #  - T==eval_date：会话所属交易日必须等于估值日（北京时间凌晨延续的美股 D 日盘中/盘后）；
    #  - T>eval_date（A 股休市等）：会话所属交易日必须晚于 P（自参考日以来的美股新时段）；
    #  - 全休死区（如 2027-01-01 08:35，美东仍是 12-31 盘后）trade_date=P，不计入今日实时。
    if us_state.get("session") == "closed":
        us_active = False
    elif us_ext_post and us_state.get("session") == "post":
        # P 日常规收盘后的盘后延长时段（真实交易）计入目标日 T 的实时累计
        us_active = True
    elif T == eval_date:
        us_active = (us_td == eval_date)
    else:
        us_active = (us_td > P)

    active_markets = []
    if cn_active:
        active_markets.append("CN")
    if hk_active:
        active_markets.append("HK")
    if us_active:
        active_markets.append("US")

    # 自参考日 P 以来各市场是否已出现新交易时段（日历 + 活跃时段/已开盘）
    traded_since: Dict[str, bool] = {}
    if hold_prev_nav:
        # 估值日 D 的 A/HK 日盘早已结束，直接视为 D 日已交易
        cn_started_today = bool(cn_info["is_trading"])
        hk_started_today = bool(hk_info["is_trading"])
    else:
        cn_started_today = bool(cn_info["is_trading"] and now_bj.time() >= dtime(9, 15))
        hk_started_today = bool(hk_info["is_trading"] and now_bj.time() >= dtime(9, 30))
    traded_since["CN"] = bool(_has_trading_between("CN", P, eval_date) or cn_started_today)
    traded_since["HK"] = bool(_has_trading_between("HK", P, eval_date) or hk_started_today)
    traded_since["US"] = bool(_has_trading_between("US", P, eval_date) or us_active or us_ext_post)

    def _mshort_cn() -> str:
        s = cn_sess["session"]
        if s == "auction":
            return "集合竞价"
        if s == "live":
            return "交易中"
        if s == "lunch":
            return "午间休市"
        if cn_info["is_trading"]:
            return "已收盘"
        return "休市"

    def _mshort_hk() -> str:
        s = hk_sess["session"]
        if s == "live":
            return "半日市交易" if hk_info.get("is_half_day") else "交易中"
        if s == "lunch":
            return "午间休市"
        if s == "closing":
            return "收市竞价"
        if s == "pre":
            return "盘前"
        if hk_info["is_trading"]:
            return "已收盘"
        return "休市"

    def _mshort_us() -> str:
        # 盘后状态统一显示「盘后」：16:00-20:00 盘后交易、20:00-21:00 清算间隔，
        # 以及盘后结束后（周末/假日前夜无夜盘）仍使用盘后延长价计入目标日的空窗，均不区分“盘后/盘后已收/盘前”。
        s = us_state.get("session")
        if s in ("post", "pause"):
            return "盘后"
        if s == "closed" and us_ext_post:
            return "盘后"
        if s == "closed" and us_state.get("is_trading_day") and us_state.get("overnight_upcoming") is False:
            return "已收盘"
        m = {"overnight": "夜盘", "pre": "盘前", "regular": "常规盘中",
             "post": "盘后", "pause": "盘后", "closed": "休市"}
        return m.get(s, "休市")

    us_label_disp = _mshort_us()
    if (us_state.get("session") != "closed" or us_ext_post) and not us_active:
        # 例如 01-01 08:35 北京时间的 12-31 美股盘后：仍标注为参考日会话
        us_label_disp = f"{us_label_disp}（{us_state.get('trade_date')}交易日）"

    calendar_last_cn = E.load_trade_dates()[-1] if E.load_trade_dates() else None
    hk_cal = E.load_hk_calendar()
    calendar_last_hk = max(hk_cal.keys()) if hk_cal else None
    us_cal = MC.load_us_calendar()
    calendar_last_us = max(us_cal.keys()) if us_cal else None

    markets = {
        "CN": {
            "market": "CN", "name": "A股", "is_trading_day": bool(cn_info["is_trading"]),
            "session": cn_sess["session"], "session_label": cn_sess["label"],
            "short_label": _mshort_cn(), "is_active": cn_active,
            "is_half_day": False, "session_close": "15:00" if cn_info["is_trading"] else "",
            "holiday": cn_info.get("holiday", ""), "trade_date": eval_date,
            "calendar_stale": bool(now_bj.date().isoformat() > (calendar_last_cn or "")),
            "traded_since_ref": traded_since["CN"],
        },
        "HK": {
            "market": "HK", "name": "港股", "is_trading_day": bool(hk_info["is_trading"]),
            "session": hk_sess["session"], "session_label": hk_sess["label"],
            "short_label": _mshort_hk(), "is_active": hk_active,
            "is_half_day": bool(hk_info.get("is_half_day")),
            "session_close": hk_info.get("session_close", ""),
            "holiday": hk_info.get("holiday", ""), "trade_date": eval_date,
            "calendar_stale": bool(hk_info.get("stale", False)),
            "traded_since_ref": traded_since["HK"],
        },
        "US": {
            "market": "US", "name": "美股",
            "is_trading_day": bool(MC.us_day_info(eval_date)["is_trading"]),
            "session_is_on_trading_date": bool(us_state.get("is_trading_day")),
            "session": us_state.get("session"), "session_label": us_state.get("label"),
            "short_label": us_label_disp, "is_active": us_active,
            "is_early_close": bool(us_state.get("is_early_close")),
            "session_close": us_state.get("session_close", ""),
            "holiday": us_state.get("holiday", ""),
            "trade_date": us_state.get("trade_date"),
            "calendar_date": us_state.get("calendar_date"),
            "calendar_stale": bool(us_state.get("calendar_stale", False)),
            "traded_since_ref": traded_since["US"],
            "ext_post": bool(us_ext_post),
        },
    }

    open_day = bool(cn_info_actual["is_trading"] and hk_info_actual["is_trading"]
                    and MC.us_day_info(today)["is_trading"])

    sessions_since_ref = any(traded_since.values())

    calendar_stale = {
        "cn": bool(now_bj.date().isoformat() > (calendar_last_cn or "")),
        "hk": bool(hk_info.get("stale", False)),
        "us": bool(us_state.get("calendar_stale", False)),
        "overall": bool(now_bj.date().isoformat() > (calendar_last_cn or "")
                        or hk_info.get("stale", False) or us_state.get("calendar_stale", False)),
    }

    official = {
        "target_date": T,
        "ref_date": P,
        "today_is_official_nav_day": bool(official_today_actual),
        "eval_date": eval_date,
        "eval_is_official_nav_day": bool(official_eval),
        "hold_prev_nav": bool(hold_prev_nav),
        "target_is_today": bool(T == today),
        "target_is_eval_date": bool(T == eval_date),
        "target_nav_published": bool(T in G.NAV),
        "ref_nav_published": bool(P in G.NAV),
        "source": "official_nav_calendar+nav.csv",
        "rule_source": "inferred_from_nav_history",
        "calendar_last": max(MC.load_official_calendar()[0]) if MC.load_official_calendar()[0] else None,
    }

    stale_markets = [m for m in ("CN", "HK", "US") if markets[m]["calendar_stale"]]

    return {
        "now_bj": now_bj,
        "today": today,
        "eval_date": eval_date,
        "hold_prev_nav": bool(hold_prev_nav),
        "us_ext_post": bool(us_ext_post),
        "currency_date": eval_date,
        "target_date": T,
        "ref_date": P,
        "is_official_nav_day": bool(official_today_actual),
        "open_day": open_day,
        "official": official,
        "markets": markets,
        "active_markets": active_markets,
        "traded_since_ref": traded_since,
        "sessions_since_ref": sessions_since_ref,
        "calendar": {
            "cn": {"date": today, "is_trading": bool(cn_info_actual["is_trading"]),
                   "eval_date": eval_date, "eval_is_trading": bool(cn_info["is_trading"]),
                   "calendar_last": calendar_last_cn, "stale": calendar_stale["cn"]},
            "hk": {"date": today, "is_trading": bool(hk_info_actual["is_trading"]),
                   "eval_date": eval_date, "eval_is_trading": bool(hk_info["is_trading"]),
                   "is_half_day": bool(hk_info_actual.get("is_half_day")),
                   "holiday": hk_info_actual.get("holiday", ""),
                   "calendar_last": calendar_last_hk, "stale": calendar_stale["hk"]},
            "us": {"date": today, "calendar_date": us_state.get("calendar_date"),
                   "session": us_state.get("session"), "trade_date": us_state.get("trade_date"),
                   "is_trading_day": bool(us_state.get("is_trading_day")),
                   "bj_date_is_trading_day": bool(MC.us_day_info(today)["is_trading"]),
                   "is_early_close": bool(us_state.get("is_early_close")),
                   "holiday": us_state.get("holiday", ""),
                   "calendar_last": calendar_last_us, "stale": calendar_stale["us"]},
            "official": official,
            "active_markets": active_markets,
            "stale_markets": stale_markets,
            "stale": calendar_stale["overall"],
        },
        "calendar_last": calendar_last_cn,
    }


def resolve_phase_r8(now_bj: datetime, st: Dict) -> Dict:
    now_bj = now_bj.astimezone(BJ_TZ)
    today = st.get("eval_date") or st["today"]
    T = st["target_date"]
    active = list(st.get("active_markets") or [])
    m = st["markets"]

    detail_parts = [
        f"A股：{m['CN']['session_label']}",
        f"港股：{m['HK']['session_label']}",
        f"美股：{m['US']['session_label']}" + (f"（{m['US']['trade_date']}交易日）" if m['US'].get('trade_date') else ""),
    ]
    detail = "；".join(detail_parts)

    def _active_label(mk: str) -> str:
        info = m[mk]
        if mk == "CN":
            s = info["session"]
            return "A股" + ("集合竞价" if s == "auction" else "午间" if s == "lunch" else "盘中")
        if mk == "HK":
            s = info["session"]
            if s == "closing":
                return "港股收市竞价"
            if s == "lunch":
                return "港股午间"
            return "港股半日市" if info.get("is_half_day") else "港股盘中"
        s = info["session"]
        if s == "pause":
            return "美股盘后"
        mp = {"overnight": "夜盘", "pre": "盘前", "regular": "常规盘中", "post": "盘后"}
        return "美股" + mp.get(s, "盘中")

    if active:
        labels = [_active_label(mk) for mk in ("CN", "HK", "US") if mk in active]
        phase_label = " / ".join(labels)
        return {"phase": "live", "phase_label": phase_label, "is_live": True, "mode": "live",
                "detail": detail, "active_markets": active}

    if T == today and st["official"].get("target_nav_published"):
        return {"phase": "official_published", "phase_label": "官方净值已公布", "is_live": False,
                "mode": "eod", "detail": f"官方净值 {T} 已公布：{G.NAV.get(T)}", "active_markets": []}

    if T == today and eod_complete(today, now_bj):
        return {"phase": "eod_pending", "phase_label": "已收盘 · 待官方净值", "is_live": False,
                "mode": "eod", "detail": detail + "；目标日相关市场常规收盘已完成，等待官方净值",
                "active_markets": []}

    ext_note = "；美股盘后延长时段行情已计入目标日累计" if st.get("us_ext_post") else ""
    ext_mode = "live" if st.get("us_ext_post") else "eod"
    if T == today and m["CN"]["is_trading_day"] and now_bj.time() < dtime(9, 15):
        return {"phase": "pre_open", "phase_label": "盘前", "is_live": False, "mode": ext_mode,
                "detail": detail + "；等待 A 股 09:15 集合竞价 / 美股 23/5 时段" + ext_note,
                "active_markets": []}

    if T == today:
        phase_label = "休市"
        extra_detail = detail + ext_note
    else:
        phase_label = f"休市 · 下一官方净值日 {T}"
        if st.get("sessions_since_ref"):
            extra_detail = detail + f"；自参考日 {st['ref_date']} 以来已有市场交易，按目标日累计结算展示" + ext_note
        else:
            extra_detail = detail + f"；自参考日 {st['ref_date']} 以来尚无新交易时段，沿用上日收盘"
    return {"phase": "closed", "phase_label": phase_label, "is_live": False, "mode": ext_mode,
            "detail": extra_detail, "active_markets": []}


# ---------------------------------------------------------------- 汇率
def resolve_fx_r8(T: str, P: str, bundle: Dict, now_bj: datetime, st: Dict) -> Dict:
    cache = E._load_fx_cache()
    mid = cache["mid"]
    dual = cache["dual"]
    # 模拟/复盘时间早于 T 时，不得使用“未来”的中间价；T 仅可在 <= 今天时取当日中间价
    mid_val = mid.get(T) if T <= str(st.get("today")) else None
    mid_ref = E._last_row(cache, "mid", P)
    out: Dict[str, Dict] = {"_meta": {}}

    dual_ref = E._last_row(cache, "dual", P) or E._last_row(cache, "dual", "9999-12-31") or {}
    fxq = (bundle or {}).get("fx", {})
    q_usd = (fxq.get("USDCNY") or {}).get("price")
    q_hkd = (fxq.get("USDHKD") or {}).get("price")

    if mid_ref:
        ref_usd = float(mid_ref["usd"])
        ref_hkd = float(mid_ref["hkd"])
    else:
        ref_usd = float(dual_ref.get("cny_per_usd_spot") or G.fx_cny("USD", P))
        ref_usdhkd = float(dual_ref.get("hkd_per_usd_spot") or 7.84)
        ref_hkd = ref_usd / ref_usdhkd

    cn_trading = bool(st.get("markets", {}).get("CN", {}).get("is_trading_day"))
    allow_proxy = bool(T == str(st.get("eval_date") or st.get("today")) and cn_trading)

    if mid_val:
        live_usd = float(mid_val["usd"])
        live_hkd = float(mid_val["hkd"])
        usd_source = hkd_source = f"pboc_mid_{T}"
        mode = "pboc_mid"
        carried = False
    elif allow_proxy and q_usd and q_hkd:
        live_usd = float(q_usd)
        live_usdhkd = float(q_hkd)
        live_hkd = live_usd / live_usdhkd if live_usdhkd else ref_hkd
        usd_source = "sina_spot"
        hkd_source = "sina_spot_cross"
        mode = "sina_spot_cross"
        carried = False
    else:
        live_usd, live_hkd = ref_usd, ref_hkd
        usd_source = hkd_source = "pboc_mid_carried" if mid_ref else "ref_fallback"
        mode = "pboc_mid_carried" if mid_ref else "ref_fallback"
        carried = True

    out["USD"] = {"ref_rate": ref_usd, "live_rate": live_usd,
                  "move_pct": (live_usd / ref_usd - 1) * 100 if ref_usd else 0.0, "source": usd_source}
    out["HKD"] = {"ref_rate": ref_hkd, "live_rate": live_hkd,
                  "move_pct": (live_hkd / ref_hkd - 1) * 100 if ref_hkd else 0.0, "source": hkd_source}
    out["CNY"] = {"ref_rate": 1.0, "live_rate": 1.0, "move_pct": 0.0, "source": "CNY"}

    col_map = {"EUR": "eur_per_usd_spot", "JPY": "jpy_per_usd_spot", "KRW": "krw_per_usd_spot"}
    if carried:
        # 目标日中间价不可用（休市/未来日）：固定参考日价格，跨币种不产生 FX 变动
        for cur, col in col_map.items():
            try:
                r = float(dual_ref[col])
                rate = ref_usd / r if r else 1.0
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
                rate = 1.0
            out[cur] = {"ref_rate": rate, "live_rate": rate, "move_pct": 0.0,
                        "source": "pboc_mid_carried_fx_dual_ref"}
    else:
        dual_val = dual.get(T) or dual_ref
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
    for cur in ("TWD",):
        try:
            r = float(G.fx_cny(cur, P))
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            r = 1.0
        out[cur] = {"ref_rate": r, "live_rate": r, "move_pct": 0.0, "source": "static_fx"}
    out["_meta"] = {
        "valuation_date": T, "ref_date": P,
        "valuation_mid_available": bool(mid_val),
        "source": mode,
        "carried": carried,
        "usdcny_move_pct": out["USD"]["move_pct"], "hkd_cny_move_pct": out["HKD"]["move_pct"],
        "note": ("目标日中间价可用" if mid_val else
                 ("目标日为今日且 CN 交易日，暂用新浪即期交叉代理" if mode == "sina_spot_cross"
                  else "目标日为未来/休市，固定参考日 PBOC 中间价，FX 贡献为 0")),
    }
    return out


# ---------------------------------------------------------------- 锚定
def resolve_anchor_r8(T: str, P: str, bundle: Optional[Dict] = None,
                      now_bj: Optional[datetime] = None, st: Optional[Dict] = None) -> Dict:
    official_date = G.last_nav_date(P)
    official_nav = float(G.NAV[official_date]) if official_date else None
    if P in G.NAV:
        nav_p = float(G.NAV[P])
        return {
            "official_nav": nav_p, "official_nav_date": P,
            "effective_nav": nav_p, "effective_nav_date": P,
            "kind": "official_prev" if P != T else "official_T",
            "provisional": None,
            "chain": [{"date": P, "kind": "official", "nav": nav_p}],
            "target_date": T, "ref_date": P,
        }
    if official_nav is None:
        raise RuntimeError(f"{P} 缺少可用官方锚定净值")
    chain = [{"date": official_date, "kind": "official", "nav": official_nav}]
    cur_nav = official_nav
    cur_date = official_date
    reached = False
    kind = "official_lagged"
    provisional = None
    extra = set(G.NAV.keys())
    for d in MC.official_dates_between(official_date, P, extra):
        if d in G.NAV:
            cur_nav = float(G.NAV[d])
            cur_date = d
            chain.append({"date": d, "kind": "official", "nav": cur_nav})
            if d == P:
                reached = True
                kind = "official_prev"
        else:
            prov = E.load_eod_block(d)
            if prov and prov.get("est_nav_g4"):
                cur_nav = float(prov["est_nav_g4"])
                cur_date = d
                entry = {"date": d, "kind": "eod_provisional", "g4_pct": prov.get("g4_pct"),
                         "est_nav_g4": cur_nav, "source": prov.get("source", "eod_freeze")}
                chain.append(entry)
                provisional = entry
                if d == P:
                    reached = True
                    kind = "provisional_eod_chain"
            else:
                chain.append({"date": d, "kind": "missing", "note": "缺少暂估 EOD，锚定回退"})
                break
        if d == P:
            break
    if reached and cur_date == P:
        if kind != "official_prev":
            kind = "provisional_eod_chain"
    else:
        kind = "official_lagged"
    return {
        "official_nav": official_nav, "official_nav_date": official_date,
        "effective_nav": cur_nav, "effective_nav_date": cur_date,
        "kind": kind, "provisional": provisional, "chain": chain,
        "target_date": T, "ref_date": P,
    }


# ---------------------------------------------------------------- 收益计算（V0.8.0）
def _snapshot_div_r8(rows: List[Dict], P: str, anchor: Dict) -> Tuple[Optional[float], Dict[str, float], str]:
    s = G.last_nav_date(P)
    if not s:
        return None, {str(h["key"]): float(h["w"]) for h in rows}, "no_nav"
    if P in G.NAV:
        nav_p = float(G.NAV[P])
        status = "ok"
    else:
        nav_p = float(anchor.get("effective_nav"))
        status = "anchor_implied"
    rnav = nav_p / float(G.NAV[s]) - 1.0 if (s in G.NAV and nav_p) else 0.0
    out = {}
    for h in rows:
        w0 = float(h["w"])
        key = str(h["key"])
        if P <= s:
            ri = 0.0
        else:
            try:
                ri = G.ret_cny(key, h.get("cur") or E.RQ_CUR_FALLBACK.get(h.get("market"), "CNY"), s, P)
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
                ri = 0.0
        out[key] = w0 * (1.0 + ri) / (1.0 + rnav) if rnav else w0
    return nav_p, out, status


def _market_traded(eff: str, q_td: Optional[str], P: str, st: Dict) -> bool:
    if eff in ("CN", "HK", "US"):
        return bool(st.get("traded_since_ref", {}).get(eff, False))
    return bool(q_td and q_td > P)


def _position_returns_r8(event: Dict, P: str, bundle: Dict, fx: Dict, st: Dict,
                         scope: str = "cum") -> Tuple[List[Dict], Dict]:
    quotes = (bundle or {}).get("quotes", {})
    rows: List[Dict] = []
    for h in event["weights"]:
        key = h["key"]
        cur = h.get("cur") or E.RQ_CUR_FALLBACK.get(h.get("market"), "CNY")
        eff = _effective_market(h.get("market"), h.get("code"), key)
        q = quotes.get(key)
        adj_f = E.price_factor(key, P)
        ref_px, ref_src = _ref_price_for(key, q, P, adj_f)
        raw_used = q.get("used_price") if q else None
        used_px = (float(raw_used) * adj_f) if raw_used is not None else None
        q_td = _quote_td(q)
        traded = _market_traded(eff, q_td, P, st)
        post_close = _is_us_post_close_quote(eff, q, q_td, P, st)

        local_ret: Optional[float] = None
        proxy = False
        proxy_note = None
        base_px = ref_px
        base_src = ref_src
        if not traded:
            status = "closed_zero"
            local_ret = 0.0
            quality = "closed_zero"
            source = "calendar_closed"
            basis = "closed_zero"
        elif q and used_px and base_px and base_px > 0 and q_td and (q_td > P or post_close):
            if scope == "day":
                prev_d = _last_price_date_before(key, q_td)
                if prev_d and prev_d > P and key in G.PM and prev_d in G.PM[key]:
                    base_px = float(G.PM[key][prev_d])
                    base_src = prev_d
                # else 用参考日 P 的收盘/昨收
            local_ret = float(used_px) / float(base_px) - 1.0
            status = "live" if eff in st.get("active_markets", []) else "traded"
            qq = str(q.get("quality") or "ok")
            if qq == "prev_close":
                qq = "ok" if (q_td > P or post_close) else qq
            quality = qq if qq in ("ok", "stale", "missing", "proxy") else "ok"
            source = (q.get("source") if q else "missing") or "unknown"
            basis = q.get("price_basis")
        elif key in E.US_PROXY_BASE:
            pr, fq, beta = E._proxy_return(key, bundle, P)
            if pr is not None:
                local_ret = pr
                proxy = True
                status = "live" if eff in st.get("active_markets", []) else "traded"
                quality = "proxy"
                source = "futures_proxy"
                basis = f"futures_proxy_beta_{beta:.2f}"
                proxy_note = {"futures": fq.get("key") if fq else None, "beta": round(beta, 3)}
            else:
                status = "missing"
                local_ret = 0.0
                quality = "missing"
                source = "missing"
                basis = "no_price"
        else:
            status = "missing"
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
            "market": h["market"], "effective_market": eff, "country": h.get("country"),
            "class": cls, "cur": cur, "w0_pct": round(h["w"] * 100, 4),
            "ref_price": round(float(base_px), 6) if base_px else None,
            "ref_date_used": base_src,
            "used_price": round(float(used_px), 6) if used_px else None,
            "quote_raw_price": round(float(raw_used), 6) if raw_used is not None else None,
            "price_factor": round(adj_f, 4),
            "price_basis": basis, "source": source, "quality": quality,
            "market_status": status, "closed_zero": status == "closed_zero",
            "session": q.get("session") if q else None,
            "quote_time": (q.get("quote_time").isoformat() if q and q.get("quote_time") else None),
            "trade_date": q_td or (q.get("trade_date") if q else None),
            "quote_trade_date": (q.get("trade_date") if q else None),
            "session_trade_date": (q.get("session_trade_date") if q else None),
            "used_price_date": q_td,
            "local_ret_pct": round(local_ret * 100, 4),
            "fx_ret_pct": round(fx_ret * 100, 4),
            "ret_cny_pct": round(ret_cny * 100, 4),
            "today_ret_pct": round(local_ret * 100, 4),
            "proxy": proxy, "proxy_note": proxy_note,
        })
    return rows, {}


_FACTOR_SPECS = [("SMH", "US:SMH", "USD", "US"), ("QQQ", "US:QQQ", "USD", "US"),
                 ("CN", "IDX:399006", "CNY", "CN"), ("HSI", "IDX:HSI", "CNY", "HK")]


def _factor_returns_r8(bundle: Dict, P: str, fx: Dict, st: Dict,
                       scope: str = "cum") -> Tuple[Dict[str, float], Dict]:
    quotes = (bundle or {}).get("quotes", {})
    out: Dict[str, float] = {}
    detail: Dict[str, Dict] = {}
    for name, key, cur, eff in _FACTOR_SPECS:
        q = quotes.get(key)
        adj_f = E.price_factor(key, P)
        ref_px, ref_src = _ref_price_for(key, q, P, adj_f)
        raw_used = q.get("used_price") if q else None
        used = (float(raw_used) * adj_f) if raw_used is not None else None
        q_td = _quote_td(q)
        traded = _market_traded(eff, q_td, P, st)
        post_close = _is_us_post_close_quote(eff, q, q_td, P, st)
        local: Optional[float] = None
        base_px = ref_px
        base_src = ref_src
        if not traded:
            local, quality, source = 0.0, "closed_zero", "calendar_closed"
            status = "closed_zero"
        elif q and used and ref_px and ref_px > 0 and q_td and (q_td > P or post_close):
            if scope == "day":
                prev_d = _last_price_date_before(key, q_td)
                if prev_d and prev_d > P and key in G.PM and prev_d in G.PM[key]:
                    base_px = float(G.PM[key][prev_d])
                    base_src = prev_d
            local = float(used) / float(base_px) - 1.0
            quality = str(q.get("quality") or "ok")
            if quality == "prev_close" and (q_td > P or post_close):
                quality = "ok"
            if quality not in ("ok", "stale", "missing", "proxy"):
                quality = "ok"
            source = (q.get("source") if q else "missing") or "unknown"
            status = "live" if eff in st.get("active_markets", []) else "traded"
        elif key in E.US_PROXY_BASE:
            pr, fq, beta = E._proxy_return(key, bundle, P)
            if pr is not None:
                local, quality, source = pr, "proxy", "futures_proxy"
                status = "live" if eff in st.get("active_markets", []) else "traded"
            else:
                local, quality, source, status = 0.0, "missing", "missing", "missing"
        else:
            local, quality, source, status = 0.0, "missing", "missing", "missing"
        fxr = float(fx.get(cur, {}).get("move_pct", 0.0)) / 100.0
        ret = (1.0 + local) * (1.0 + fxr) - 1.0
        out[name] = ret
        detail[name] = {
            "key": key, "cur": cur, "market": eff, "effective_market": eff,
            "ref_price": round(base_px, 6) if base_px else None,
            "used_price": round(float(used), 6) if used else None,
            "quote_raw_price": round(float(raw_used), 6) if raw_used is not None else None,
            "price_factor": round(adj_f, 4),
            "ref_date_used": base_src, "local_ret_pct": round(local * 100, 4),
            "fx_ret_pct": round(fxr * 100, 4), "ret_pct": round(ret * 100, 4),
            "source": source, "quality": quality, "market_status": status,
            "price_basis": (q.get("price_basis") if q else None),
            "session": (q.get("session") if q else None),
            "today_ret_pct": round(local * 100, 4),
            "quote_trade_date": (q.get("trade_date") if q else None),
            "session_trade_date": (q.get("session_trade_date") if q else None),
            "used_price_date": q_td,
        }
    return out, detail


def _weighted_avg_pct(wret: float, weight_pct: float) -> float:
    """wret = Σ(权重分数 × 百分比收益)，weight_pct 为百分数（如 61.56）。返回百分比收益。"""
    wf = weight_pct / 100.0
    return round(wret / wf, 4) if wf else 0.0


def _apply_fit(fit: Dict, core: float, factors: Dict[str, float], fee: float) -> Dict:
    b = fit["g4_b"]
    smh, qqq, cn, hsi = factors["SMH"], factors["QQQ"], factors["CN"], factors["HSI"]
    g4_ret = float(b[0] + b[1] * core + b[2] * smh + b[3] * cn - fee)
    gp = fit["g5_params"]
    x = np.array([core, smh, qqq, cn, hsi], dtype=float)
    z = (x - np.array(gp["mu"])) / np.array(gp["sd"])
    g5_ret = float(gp["intercept"] + np.dot(np.array(gp["coef"]), z) - fee)
    contrib = {
        "alpha": round(float(b[0]) * 100, 4),
        "beta_core": round(float(b[1]) * core * 100, 4),
        "gamma_smh": round(float(b[2]) * smh * 100, 4),
        "delta_cn": round(float(b[3]) * cn * 100, 4),
        "fee": round(-float(fee) * 100, 4),
    }
    return {"g4_ret": g4_ret, "g5_ret": g5_ret,
            "g4_pct": g4_ret * 100.0, "g5_pct": g5_ret * 100.0,
            "g4_contrib_pct": contrib}


# ---------------------------------------------------------------- 目标累计块
def build_target_block_r8(T: str, P: str, mode: str, bundle: Dict, now_bj: datetime,
                          st: Dict, phase: Dict, anchor: Optional[Dict] = None,
                          fx: Optional[Dict] = None) -> Dict:
    now_bj = now_bj.astimezone(BJ_TZ)
    event = G.snapshot_at(T)
    if event is None:
        raise RuntimeError(f"找不到 {T} 的生效持仓快照")
    anchor = anchor or resolve_anchor_r8(T, P, bundle, now_bj, st)
    fx = fx or resolve_fx_r8(T, P, bundle, now_bj, st)
    eff_anchor = float(anchor["effective_nav"])

    cum_pos, _ = _position_returns_r8(event, P, bundle, fx, st, "cum")
    factors, factor_detail = _factor_returns_r8(bundle, P, fx, st, "cum")
    _, wd_map, drift_status = _snapshot_div_r8(event["weights"], P, anchor)

    for p in cum_pos:
        w0 = p["w0_pct"] / 100.0
        wd = wd_map.get(p["key"], w0)
        p["wd_pct"] = round(wd * 100, 4)
        p["contrib_pct"] = round(wd * p["ret_cny_pct"], 3)
    core_cum = sum(wd_map.get(p["key"], p["w0_pct"] / 100.0) * (p["ret_cny_pct"] / 100.0)
                   for p in cum_pos)
    days = max(1, (date.fromisoformat(T) - date.fromisoformat(P)).days)
    fee = E.FEE_DAILY(days)
    rows_hist = G.series(end=P)
    fit = E._fit_g4_g5(rows_hist, P, core_cum, factors, fee)
    g3_pct = (core_cum - fee) * 100.0
    est_g3 = eff_anchor * (1 + g3_pct / 100.0)
    est_g4 = eff_anchor * (1 + fit["g4_pct"] / 100.0)
    est_g5 = eff_anchor * (1 + fit["g5_pct"] / 100.0)

    # 辅口径：各市场最新交易时段单日变动（同一组 G4/G5 系数、1 天费用、同一 FX）
    day_pos, _ = _position_returns_r8(event, P, bundle, fx, st, "day")
    day_factors, day_fdetail = _factor_returns_r8(bundle, P, fx, st, "day")
    for p in day_pos:
        wd = wd_map.get(p["key"], p["w0_pct"] / 100.0)
        p["wd_pct"] = round(wd * 100, 4)
        p["contrib_pct"] = round(wd * p["ret_cny_pct"], 3)
    core_day = sum(wd_map.get(p["key"], p["w0_pct"] / 100.0) * (p["ret_cny_pct"] / 100.0)
                   for p in day_pos)
    fee1 = E.FEE_DAILY(1)
    day_g3 = (core_day - fee1) * 100.0
    day_fit = _apply_fit(fit, core_day, day_factors, fee1)
    day_est_g4 = eff_anchor * (1 + day_fit["g4_pct"] / 100.0)

    # 质量统计
    q_weight = {"ok": 0.0, "prev_close": 0.0, "stale": 0.0, "missing": 0.0,
                "proxy": 0.0, "closed_zero": 0.0}
    for p in cum_pos:
        wd = wd_map.get(p["key"], p["w0_pct"] / 100.0)
        q = p["quality"] if p["quality"] in q_weight else "missing"
        q_weight[q] += wd
    total_wd = sum(wd_map.get(p["key"], p["w0_pct"] / 100.0) for p in cum_pos) or 1.0
    q_pct = {k: round(v / total_wd * 100, 2) for k, v in q_weight.items()}
    usable_pct = (q_pct["ok"] + q_pct["prev_close"] + q_pct["closed_zero"] + q_pct["proxy"])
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
        "closed_zero_weight_pct": q_pct["closed_zero"],
        "drift_status": drift_status,
        "note": (f"可用行情覆盖 {usable_pct:.1f}% 权重；休市计 0（closed_zero）{q_pct['closed_zero']:.1f}%，"
                 f"缺失 {q_pct['missing']:.1f}%，代理 {q_pct['proxy']:.1f}%，陈旧 {q_pct['stale']:.1f}%"),
    }

    # 分市场归因（核心 β 贡献 + G4 因子修正；alpha 与 fee 单列）
    beta = float(fit["g4_coef"]["beta_core"])
    us_basis = None
    for p in cum_pos:
        if p["effective_market"] == "US" and p.get("price_basis") not in (None, "closed_zero", "no_price"):
            us_basis = p.get("price_basis")
            break
    by_market: Dict[str, Dict] = {}
    for mk in ("US", "CN", "HK", "OTHER"):
        by_market[mk] = {
            "market": mk, "status": None, "is_active": mk in (st.get("active_markets") or []),
            "price_basis": us_basis if mk == "US" else None,
            "ext_post": bool(mk == "US" and st.get("us_ext_post")),
            "weight_pct": 0.0, "cum_pct": 0.0, "day_pct": 0.0,
            "core_contrib_pct": 0.0, "factor_contrib_pct": 0.0, "contrib_pct": 0.0,
            "day_contrib_pct": 0.0, "closed_zero_weight_pct": 0.0,
        }
    day_map = {p["key"]: p for p in day_pos}
    for p in cum_pos:
        mk = p["effective_market"]
        wd = wd_map.get(p["key"], p["w0_pct"] / 100.0)
        bm = by_market[mk]
        bm["weight_pct"] += wd * 100.0
        bm["core_contrib_pct"] += beta * wd * p["ret_cny_pct"]
        if p["closed_zero"]:
            bm["closed_zero_weight_pct"] += wd * 100.0
        dp = day_map.get(p["key"])
        if dp:
            bm["day_contrib_pct"] += beta * wd * dp["ret_cny_pct"]
        # 市场累计/单日平均收益（权重归一，含汇率，不含 β）
        bm.setdefault("_wret", 0.0)
        bm["_wret"] += wd * p["ret_cny_pct"]
        bm.setdefault("_wday", 0.0)
        if dp:
            bm["_wday"] += wd * dp["ret_cny_pct"]
    # G4 因子修正归因
    fcontrib = fit["g4_contrib_pct"]
    by_market["US"]["factor_contrib_pct"] += float(fcontrib.get("gamma_smh", 0.0))
    by_market["CN"]["factor_contrib_pct"] += float(fcontrib.get("delta_cn", 0.0))
    d_fcontrib = day_fit["g4_contrib_pct"]
    by_market["US"]["day_factor_contrib_pct"] = float(d_fcontrib.get("gamma_smh", 0.0))
    by_market["CN"]["day_factor_contrib_pct"] = float(d_fcontrib.get("delta_cn", 0.0))
    for mk, bm in by_market.items():
        bm["contrib_pct"] = bm["core_contrib_pct"] + bm["factor_contrib_pct"]
        bm["day_contrib_pct"] = bm["day_contrib_pct"] + float(bm.get("day_factor_contrib_pct", 0.0))
        w = bm["weight_pct"]
        bm["cum_pct"] = _weighted_avg_pct(bm.get("_wret", 0.0), w)
        bm["day_pct"] = _weighted_avg_pct(bm.get("_wday", 0.0), w)
        bm.pop("_wret", None)
        bm.pop("_wday", None)
        for k in ("weight_pct", "core_contrib_pct", "factor_contrib_pct", "contrib_pct",
                  "day_contrib_pct", "closed_zero_weight_pct"):
            bm[k] = round(float(bm[k]), 4)
        if mk in ("US", "CN", "HK"):
            traded = bool(st.get("traded_since_ref", {}).get(mk, False))
            if mk in (st.get("active_markets") or []):
                bm["status"] = "live"
            elif not traded:
                bm["status"] = "closed_zero"
            else:
                bm["status"] = "traded"
        else:
            bm["status"] = "closed_zero" if (bm["weight_pct"] == 0 or abs(bm["core_contrib_pct"]) < 1e-12 and bm["closed_zero_weight_pct"] == bm["weight_pct"]) else "traded"

    comps = {"已披露证券": 0.0, "未知组合因子": 0.0, "基金与ETF": 0.0, "现金与固收": 0.0, "汇率": 0.0}
    for p in cum_pos:
        comps[p["class"]] += p["contrib_pct"]
    top_contrib = sorted(cum_pos, key=lambda x: -abs(x["contrib_pct"]))[:10]
    pos_out = []
    for p in cum_pos:
        d = dict(p)
        d.pop("proxy_note", None)
        pos_out.append(d)

    by_sum = sum(b["contrib_pct"] for b in by_market.values())
    g4_closure = round(by_sum + float(fcontrib.get("alpha", 0.0)) + float(fcontrib.get("fee", 0.0)), 4)

    out = {
        "display_name": None,
        "display_role": None,
        "legacy_name": None,
        "valuation_date": T,
        "target_date": T,
        "ref_date": P,
        "window_days": days,
        "calc_basis": "target_settlement",
        "carry_from": None,
        "as_of": now_bj.isoformat(timespec="seconds"),
        "mode": mode,
        "phase": phase.get("phase", mode),
        "phase_label": phase.get("phase_label", ""),
        "phase_detail": phase.get("detail", ""),
        "is_live": bool(phase.get("is_live", False)),
        "active_markets": phase.get("active_markets", []),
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
        "by_market": by_market,
        "by_market_bridge": {
            "alpha_pct": fcontrib.get("alpha"),
            "fee_pct": fcontrib.get("fee"),
            "by_market_sum_pct": round(by_sum, 4),
            "reconstructed_g4_pct": g4_closure,
            "g4_pct": round(fit["g4_pct"], 3),
            "closure_error": round(g4_closure - round(fit["g4_pct"], 3), 4),
        },
        "day_delta": {
            "g3_pct": round(day_g3, 3),
            "g4_pct": round(day_fit["g4_pct"], 3),
            "g5_pct": round(day_fit["g5_pct"], 3),
            "est_nav_g4": round(day_est_g4, 4),
            "fee_pct": round(fee1 * 100, 4),
            "fee_days": 1,
            "core_pct": round(core_day * 100, 3),
            "factor_returns_pct": {k: round(v * 100, 3) for k, v in day_factors.items()},
            "factor_detail": day_fdetail,
            "contrib_pct": day_fit["g4_contrib_pct"],
            "by_market": {mk: {"status": b["status"], "contrib_pct": b["day_contrib_pct"]}
                          for mk, b in by_market.items()},
            "note": "各市场最新交易时段单日变动（休市/未开市=0），复用主口径同一组 G4/G5 系数与 1 天费用、同一 FX",
        },
        "target_meta": {
            "target_date": T, "ref_date": P, "window_days": days,
            "anchor_chain": anchor.get("chain"),
            "anchor_kind": anchor.get("kind"),
            "official": st.get("official"),
            "g4_closure_check": round(g4_closure - round(fit["g4_pct"], 3), 4),
        },
        "note": "研究估算，非官方净值；目标净值日累计结算口径基于公开行情与定期报告，正式净值以基金公告为准。",
    }
    return out


# ---------------------------------------------------------------- 主构建
def build_live_now_r8(now: Optional[datetime] = None, fetch: bool = True,
                      bundle: Optional[Dict] = None) -> Dict:
    E.reload_data_if_changed()
    now_bj = (now or datetime.now(tz=BJ_TZ)).astimezone(BJ_TZ)
    st = resolve_r8_state(now_bj)
    phase = resolve_phase_r8(now_bj, st)
    today = st["today"]
    eval_date = st.get("eval_date") or today
    T = st["target_date"]
    P = st["ref_date"]

    # 行情抓取（若未传入）
    if bundle is None:
        if fetch:
            keys = []
            for d in filter(None, [T, P]):
                ev = G.snapshot_at(d)
                if ev:
                    keys.extend(h["key"] for h in ev["weights"])
            keys += ["US:QQQ", "US:SMH", "US:SPY", "IDX:399006", "IDX:HSI", "IDX:HSTECH"]
            raw_bundle = RQ.fetch_quotes(keys, now_bj)
        else:
            raw_bundle = {"quotes": {}, "futures": {}, "fx": {}, "errors": [],
                          "generated_at": now_bj.isoformat(timespec="seconds"), "now": now_bj}
    else:
        raw_bundle = bundle

    # 目标日行情副本（用于目标块 / 行情摘要）
    bt = copy.deepcopy(raw_bundle)
    bt.setdefault("now", now_bj)
    RQ.enrich_quotes(bt, T, phase["mode"], now_bj, target_date=T)

    # 1) 上日收盘 P：优先读已有冻结（不覆盖）；无冻结且 P 日相关市场常规收盘已完成 -> 构建并冻结
    prev_block = E.load_eod_block(P)
    built_prev_now = False
    # 跨零点延续 D 日交易时 P=D-1 的 EOD 应已冻结；若缺失，不能用 D 日的实时行情冒充 P 日收盘去补建
    allow_build_prev = not (st.get("hold_prev_nav") and P != eval_date)
    if prev_block is None and eod_complete(P, now_bj) and allow_build_prev:
        try:
            bp = copy.deepcopy(raw_bundle)
            bp.setdefault("now", now_bj)
            RQ.enrich_quotes(bp, P, "eod", now_bj)
            ph_prev = {"phase": "closed", "phase_label": "收盘", "is_live": False}
            prev_block = E.build_estimate(P, "eod", bp, now_bj, "上日收盘", "prev_close_eod", ph_prev)
            E.freeze_eod(prev_block)
            built_prev_now = True
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            prev_block = None
    if prev_block is not None:
        prev_block = dict(prev_block)
        prev_block["display_name"] = "上日收盘"
        prev_block["display_role"] = "prev_close_eod"
        prev_block["legacy_name"] = "实时估值"
        prev_block = E.attach_official(prev_block)

    # 2) 目标锚定（用于 target_meta 与今日块）
    try:
        anchor_t = resolve_anchor_r8(T, P, bt, now_bj, st)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        anchor_t = None

    # 3) 今日实时块
    is_carry = bool(prev_block is not None and phase["phase"] in ("closed", "pre_open")
                    and not st["sessions_since_ref"])
    if is_carry:
        today_block = copy.deepcopy(prev_block)
        today_block["display_name"] = "今日实时"
        today_block["display_role"] = "intraday_live"
        today_block["legacy_name"] = None
        today_block["phase"] = phase["phase"]
        today_block["phase_label"] = phase["phase_label"]
        today_block["phase_detail"] = phase["detail"]
        today_block["is_live"] = False
        today_block["mode"] = prev_block.get("mode", "eod")
        today_block["calc_basis"] = "closed_carry_prev_close"
        today_block["carry_from"] = "prev_close"
        today_block["target_date"] = T
        today_block["ref_date"] = P
        today_block["window_days"] = max(1, (date.fromisoformat(T) - date.fromisoformat(P)).days)
        today_block["target_meta"] = {
            "target_date": T, "ref_date": P,
            "window_days": max(1, (date.fromisoformat(T) - date.fromisoformat(P)).days),
            "anchor_chain": (anchor_t or {}).get("chain"),
            "anchor_kind": (anchor_t or {}).get("kind"),
            "official": st.get("official"),
            "carried_from": "prev_close",
            "note": "全休死区：自参考日以来尚无新交易时段，沿用上日收盘最近收盘块，不构建目标累计",
        }
        today_block["active_markets"] = []
        today_block["note"] = (f"{phase['detail']}；当前沿用 {today_block.get('valuation_date')} 收盘估算，"
                               f"下一交易时段开始后切换为目标净值日 {T} 累计结算。")
    else:
        mode_use = phase["mode"]
        eod_t = E._eod_path(T)
        if phase["phase"] == "eod_pending" and eod_t.exists():
            today_block = E.load_eod_block(T)
            if today_block is None:
                today_block = build_target_block_r8(T, P, mode_use, bt, now_bj, st, phase, anchor_t)
        else:
            today_block = build_target_block_r8(T, P, mode_use, bt, now_bj, st, phase, anchor_t)
        today_block["display_name"] = "今日实时"
        today_block["display_role"] = "intraday_live"
        today_block["legacy_name"] = None
        today_block["phase"] = phase["phase"]
        today_block["phase_label"] = phase["phase_label"]
        today_block["phase_detail"] = phase["detail"]
        today_block["is_live"] = bool(phase["is_live"])
        today_block["active_markets"] = phase.get("active_markets", [])
        today_block["target_date"] = T
        today_block["ref_date"] = P
        today_block["calc_basis"] = "target_settlement"
        today_block["carry_from"] = None
        if phase["phase"] == "eod_pending" and T == eval_date and eod_complete(T, now_bj):
            E.freeze_eod(today_block)
        if phase["phase"] == "official_published":
            today_block = E.attach_official(today_block)

    # 4) 行情摘要与曲线
    hk_info = E.hk_day_info(today)
    hk_sess = st["markets"]["HK"]
    curve = E.build_curve_24h(now_bj, today_block, hours=24, max_points=288)
    quotes = bt.get("quotes", {})
    q_counts = {"total": len(quotes), "ok": 0, "prev_close": 0, "stale": 0, "missing": 0, "proxy": 0}
    source_counts: Dict[str, int] = {}
    for q in quotes.values():
        qq = q.get("quality", "ok")
        if qq in q_counts:
            q_counts[qq] += 1
        elif qq != "total":
            q_counts["ok"] += 1
        src = str(q.get("source") or "unknown")
        source_counts[src] = source_counts.get(src, 0) + 1
    missing_keys = []
    for ev_d in {T, P}:
        ev = G.snapshot_at(ev_d) if ev_d else None
        if not ev:
            continue
        for h in ev["weights"]:
            if h["key"] not in quotes and h["key"] not in missing_keys:
                missing_keys.append(h["key"])
    q_counts["missing"] = len(missing_keys)

    cn_today = st["calendar"]["cn"]["is_trading"]
    hk_day_for_legacy = E.hk_day_info(today)
    hk_cal = E.load_hk_calendar()
    legacy_hk = {
        "today": today,
        "is_trading_today": bool(hk_info["is_trading"]),
        "is_half_day": bool(hk_info["is_half_day"]),
        "session_close": hk_info["session_close"],
        "holiday": hk_info.get("holiday") or "",
        "calendar_last": max(hk_cal.keys()) if hk_cal else None,
        "stale": hk_info.get("stale", False),
    }

    out = {
        "schema_version": "r8.live_now.v1",
        "generated_at": now_bj.isoformat(timespec="seconds"),
        "today": today,
        "eval_date": eval_date,
        "hold_prev_nav": bool(st.get("hold_prev_nav")),
        "us_ext_post": bool(st.get("us_ext_post")),
        "valuation_date": today_block.get("valuation_date"),
        "target_date": T,
        "ref_date": P,
        "is_official_nav_day": st["is_official_nav_day"],
        "open_day": st["open_day"],
        "is_trading_today": bool(cn_today),
        "calendar_stale": st["calendar"]["stale"],
        "calendar_last": st["calendar_last"],
        "calendar": st["calendar"],
        "hk_calendar": legacy_hk,
        "phase": phase["phase"],
        "phase_label": phase["phase_label"],
        "is_live": phase["is_live"],
        "phase_detail": phase["detail"],
        "active_markets": phase.get("active_markets", []),
        "sessions_since_ref": st["sessions_since_ref"],
        "overall_quality": today_block.get("quality", {}).get("level", "unknown"),
        "display_order": ["今日实时", "上日收盘"],
        "naming": {"live": "今日实时", "prev_close": "上日收盘", "legacy_prev_close": "实时估值"},
        "today_live": today_block,
        "prev_close": prev_block,
        "quote_summary": {
            "counts": q_counts,
            "source_counts": source_counts,
            "missing_keys": missing_keys[:30],
            "fetch_errors": (bt.get("errors") or [])[:10],
            "fetch_warnings": (bt.get("warnings") or [])[:10],
            "fallback": bt.get("fallback"),
            "quotes_fetched_at": bt.get("generated_at") or now_bj.isoformat(timespec="seconds"),
            "fx": {k: v for k, v in (today_block.get("fx_meta") or {}).items()},
            "us_session": st["markets"]["US"],
            "a_session": {"session": st["markets"]["CN"]["session"],
                          "label": st["markets"]["CN"]["session_label"],
                          "trade_date": st["markets"]["CN"]["trade_date"]},
            "hk_session": {"session": st["markets"]["HK"]["session"],
                           "label": st["markets"]["HK"]["session_label"],
                           "trade_date": st["markets"]["HK"]["trade_date"],
                           "is_half_day": hk_sess["is_half_day"],
                           "session_close": hk_sess["session_close"]},
        },
        "curve_24h": curve,
        "prev_close_source": ("eod_freeze" if P and E._eod_path(P).exists() else
                              ("built_now" if built_prev_now else ("legacy" if prev_block else "missing"))),
        "note": ("今日实时与上日收盘为研究估算，不是官方净值；实时观察日历 = CN∪HK∪US（美股23/5），"
                 "目标净值日累计结算为主口径，今日盘面为副指标；官方净值公布后上日收盘自动补充误差并保留原估算。"),
    }
    E.ensure_finite(out)
    return out
