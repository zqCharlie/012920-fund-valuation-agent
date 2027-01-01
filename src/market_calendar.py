# -*- coding: utf-8 -*-
"""market_calendar.py — V0.8.0 四历分离的日历基础层（CN / HK / US / 官方净值日）.

四历各自独立：
  1. CN 交易日历（data/trade_calendar_cn.csv）
  2. HK 交易日历（data/trade_calendar_hk.csv + meta）
  3. US 交易日历（data/trade_calendar_us.csv，2025-2028 官方核对，含提前收盘）
  4. 官方净值日（data/official_nav_calendar.csv + data/nav.csv 实际披露优先）

实时估值以 CN ∪ HK ∪ US 的并集驱动；官方净值日只决定目标净值日 T 与参考日 P；
开放日（CN∩HK∩US）仅展示、不驱动实时。本模块不依赖 realtime_quotes / realtime_estimator。
"""
from __future__ import annotations

from datetime import date, datetime, time as dtime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple
from zoneinfo import ZoneInfo

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
BJ_TZ = ZoneInfo("Asia/Shanghai")
HK_TZ = ZoneInfo("Asia/Hong_Kong")
US_TZ = ZoneInfo("America/New_York")
CN_TZ = ZoneInfo("Asia/Shanghai")

US_CAL_START = "2025-01-01"
US_CAL_END = "2028-12-31"


def _load_csv(path: Path):
    return pd.read_csv(path, dtype=str, keep_default_na=False)


@lru_cache(maxsize=1)
def load_cn_trade_dates() -> Tuple[List[str], Set[str]]:
    p = DATA / "trade_calendar_cn.csv"
    if p.exists():
        df = _load_csv(p)
        col = df.columns[0]
        vals = sorted(df[col].astype(str).str[:10].tolist())
        return vals, set(vals)
    # 旧格式兜底
    df = _load_csv(DATA / "market_calendar.csv")
    vals = sorted(df.loc[df["A"].astype(str) == "1", "date"].str[:10].tolist())
    return vals, set(vals)


@lru_cache(maxsize=1)
def load_hk_calendar() -> Dict[str, Dict]:
    p = DATA / "trade_calendar_hk.csv"
    out: Dict[str, Dict] = {}
    if p.exists():
        df = _load_csv(p)
        for row in df.to_dict("records"):
            ds = str(row.get("date") or row.get("trade_date") or "")[:10]
            if not ds:
                continue
            out[ds] = {
                "date": ds,
                "is_trading": str(row.get("is_trading", "0")).strip() in ("1", "1.0", "True", "true"),
                "is_half_day": str(row.get("is_half_day", "0")).strip() in ("1", "1.0", "True", "true"),
                "session_close": str(row.get("session_close") or "").strip(),
                "holiday": str(row.get("holiday") or "").strip(),
                "source": str(row.get("source") or "").strip(),
            }
    return out


@lru_cache(maxsize=1)
def load_us_calendar() -> Dict[str, Dict]:
    p = DATA / "trade_calendar_us.csv"
    out: Dict[str, Dict] = {}
    if p.exists():
        df = _load_csv(p)
        for row in df.to_dict("records"):
            ds = str(row.get("date") or "")[:10]
            if not ds:
                continue
            out[ds] = {
                "date": ds,
                "is_trading": str(row.get("is_trading", "0")).strip() in ("1", "1.0", "True", "true"),
                "is_early_close": str(row.get("is_early_close", "0")).strip() in ("1", "1.0", "True", "true"),
                "session_close": str(row.get("session_close") or "").strip(),
                "holiday": str(row.get("holiday") or "").strip(),
                "source": str(row.get("source") or "").strip(),
            }
    return out


@lru_cache(maxsize=1)
def load_official_calendar() -> Tuple[List[str], Set[str]]:
    p = DATA / "official_nav_calendar.csv"
    if p.exists():
        df = _load_csv(p)
        days = sorted(d for d, f in zip(df["date"].str[:10], df["is_official_nav_day"])
                      if str(f).strip() in ("1", "1.0"))
        return days, set(days)
    # 兜底：CN 交易日 ∪ 6/30、12/31
    cn_list, _ = load_cn_trade_dates()
    days = sorted(set(cn_list) | {"2022-12-31", "2023-12-31", "2024-06-30", "2025-06-30",
                                  "2025-12-31", "2026-06-30", "2026-12-31"})
    return days, set(days)


def _d(s: str) -> date:
    return date.fromisoformat(str(s)[:10])


def cn_day_info(ds: str) -> Dict:
    _, cn_set = load_cn_trade_dates()
    ds = str(ds)[:10]
    return {
        "date": ds,
        "is_trading": ds in cn_set,
        "is_half_day": False,
        "session_close": "15:00" if ds in cn_set else "",
        "holiday": "" if ds in cn_set else "A股休市",
        "source": "trade_calendar_cn.csv",
        "calendar_stale": False,
    }


def hk_day_info(ds: str) -> Dict:
    cal = load_hk_calendar()
    ds = str(ds)[:10]
    info = cal.get(ds)
    if info:
        return dict(info, calendar_stale=False)
    # 日历覆盖外：工作日兜底并标 stale
    wd = _d(ds).weekday()
    return {
        "date": ds, "is_trading": wd < 5, "is_half_day": False,
        "session_close": "16:00" if wd < 5 else "", "holiday": "" if wd < 5 else "周末",
        "source": "fallback_weekday", "calendar_stale": True,
    }


def us_day_info(ds: str) -> Dict:
    cal = load_us_calendar()
    ds = str(ds)[:10]
    info = cal.get(ds)
    if info:
        return dict(info, calendar_stale=False)
    # 覆盖外兜底：工作日非 1/1、7/4、12/25 + 1 月第三个周一/2 月第三个周一/5 月最后一个周一/
    # 9 月第一个周一/11 月第四个周四/6/19 等近似；无法核对，显式标 stale。
    d = _d(ds)
    wd = d.weekday()
    is_tr = wd < 5
    if is_tr and (ds[5:] in ("01-01", "07-04", "12-25", "06-19")):
        is_tr = False
    return {
        "date": ds, "is_trading": is_tr, "is_early_close": False,
        "session_close": "16:00" if is_tr else "", "holiday": "" if is_tr else "未知假日（日历覆盖外）",
        "source": "fallback_weekday", "calendar_stale": True,
    }


def us_trading_dates_between(start: str, end: str) -> List[str]:
    """US 交易日（含端点）。"""
    cal = load_us_calendar()
    start, end = str(start)[:10], str(end)[:10]
    # 若起止在覆盖内，直接过滤 df 键；否则按天兜底
    if cal and start in cal and end in cal:
        return [d for d in sorted(cal) if start <= d <= end and cal[d]["is_trading"]]
    out = []
    d = _d(start)
    e = _d(end)
    while d <= e:
        ds = d.isoformat()
        if us_day_info(ds)["is_trading"]:
            out.append(ds)
        d += timedelta(days=1)
    return out


def last_us_trading_date(ds: str, lookback_days: int = 30) -> Optional[str]:
    d = _d(ds)
    for _ in range(lookback_days):
        cur = d.isoformat()
        if us_day_info(cur)["is_trading"]:
            return cur
        d -= timedelta(days=1)
    return None


def next_us_trading_date(ds: str, lookahead_days: int = 30) -> Optional[str]:
    d = _d(ds) + timedelta(days=1)
    for _ in range(lookahead_days):
        cur = d.isoformat()
        if us_day_info(cur)["is_trading"]:
            return cur
        d += timedelta(days=1)
    return None


def us_session_at(now: datetime) -> Dict:
    """美股 23/5 会话（官方日历版）.

    时段（ET，按当日交易日 D 的日历）：
      00:00-04:00 夜盘（归属 D，承接前一晚 21:00 开始的夜盘）；
      04:00-09:30 盘前；09:30-收盘（正常 16:00 / 提前 13:00）常规；
      收盘-20:00 盘后；20:00-21:00 时段间隔（pause）；
      21:00-24:00 夜盘归属下一交易日 D+1 —— 仅当今晚为周日-周四（local weekday ∈ Sun..Thu）
      且自然次日 D+1 是美股交易日（假日前一晚不开夜盘；假日当晚若次日交易则恢复）；
      周五、周六晚不开夜盘。

    假日/周末：00:00-21:00 一律 closed；若当晚为周日-周四且次日为交易日，21:00 起进入
    次日（D+1）的夜盘（例如感恩节周四 21:00 ET → 周五 11-27 夜盘；周日 21:00 → 周一）。
    """
    et = now.astimezone(US_TZ)
    d = et.date()
    ds = d.isoformat()
    t = et.time()
    wd = d.weekday()  # Mon=0 .. Sun=6
    info = us_day_info(ds)
    stale = bool(info.get("calendar_stale"))

    def tm(h: int, m: int = 0) -> dtime:
        return dtime(h, m)

    def evening_overnight() -> Optional[Dict]:
        # 今晚 21:00 之后是否开盘：周日至周四且自然次日为交易日
        if wd not in (6, 0, 1, 2, 3):
            return None
        nd = (d + timedelta(days=1)).isoformat()
        if us_day_info(nd)["is_trading"]:
            return {"session": "overnight", "label": "美股夜盘", "trade_date": nd,
                    "calendar_date": ds, "is_trading_day": bool(info["is_trading"]),
                    "is_early_close": bool(info.get("is_early_close")),
                    "session_close": info.get("session_close", ""),
                    "holiday": info.get("holiday", ""), "calendar_stale": stale}
        return None

    if info["is_trading"]:
        close_h, close_m = 16, 0
        if info.get("is_early_close"):
            close_h, close_m = 13, 0
        close_t = dtime(close_h, close_m)
        if t < tm(4):
            return {"session": "overnight", "label": "美股夜盘", "trade_date": ds,
                    "calendar_date": ds, "is_trading_day": True,
                    "is_early_close": bool(info.get("is_early_close")),
                    "session_close": info.get("session_close", ""), "holiday": "",
                    "calendar_stale": stale}
        if t < tm(9, 30):
            return {"session": "pre", "label": "美股盘前", "trade_date": ds,
                    "calendar_date": ds, "is_trading_day": True,
                    "is_early_close": bool(info.get("is_early_close")),
                    "session_close": info.get("session_close", ""), "holiday": "",
                    "calendar_stale": stale}
        if t < close_t:
            return {"session": "regular", "label": "美股常规盘中", "trade_date": ds,
                    "calendar_date": ds, "is_trading_day": True,
                    "is_early_close": bool(info.get("is_early_close")),
                    "session_close": info.get("session_close", ""), "holiday": "",
                    "calendar_stale": stale}
        if t < tm(20):
            return {"session": "post", "label": "美股盘后", "trade_date": ds,
                    "calendar_date": ds, "is_trading_day": True,
                    "is_early_close": bool(info.get("is_early_close")),
                    "session_close": info.get("session_close", ""), "holiday": "",
                    "calendar_stale": stale}
        next_info = us_day_info((d + timedelta(days=1)).isoformat())
        next_hol = str(next_info.get("holiday") or "")
        no_night_reason = "假日前夜盘不开" if (next_hol and next_hol != "周末") else "周末夜盘不开"
        ov = evening_overnight()
        if t < tm(21):
            if ov:
                return {"session": "pause", "label": "美股时段间隔", "trade_date": ds,
                        "calendar_date": ds, "is_trading_day": True,
                        "is_early_close": bool(info.get("is_early_close")),
                        "session_close": info.get("session_close", ""), "holiday": "",
                        "calendar_stale": stale, "overnight_upcoming": True}
            # 假日前一晚（或周五晚）20:00-21:00 清算间隔后无夜盘：仍属盘后时段（延长时段价有效），
            # 状态统一称“盘后”，仅在明细里说明夜盘不开，避免误以为 21:00 开夜盘或回到盘前。
            return {"session": "pause", "label": f"美股盘后（{no_night_reason}）", "trade_date": ds,
                    "calendar_date": ds, "is_trading_day": True,
                    "is_early_close": bool(info.get("is_early_close")),
                    "session_close": info.get("session_close", ""), "holiday": "",
                    "calendar_stale": stale, "overnight_upcoming": False,
                    "next_holiday": next_hol}
        if ov:
            return ov
        return {"session": "closed", "label": f"美股盘后（{no_night_reason}）", "trade_date": ds,
                "calendar_date": ds, "is_trading_day": True,
                "is_early_close": bool(info.get("is_early_close")),
                "session_close": info.get("session_close", ""), "holiday": "",
                "calendar_stale": stale, "overnight_upcoming": False,
                "next_holiday": next_hol}

    # 非交易日（周末或假日）
    if t >= tm(21):
        ov = evening_overnight()
        if ov:
            return ov
    label = "美股周末休市" if wd >= 5 and not info.get("holiday") else "美股休市"
    return {"session": "closed", "label": label, "trade_date": last_us_trading_date(ds),
            "calendar_date": ds, "is_trading_day": False, "is_early_close": False,
            "session_close": "", "holiday": info.get("holiday", ""), "calendar_stale": stale}


# ---------------------------------------------------------------- 官方净值日
def official_days(extra: Optional[Set[str]] = None) -> Tuple[List[str], Set[str]]:
    days, s = load_official_calendar()
    if extra:
        merged = sorted(set(days) | set(str(x)[:10] for x in extra))
        return merged, set(merged)
    return days, s


def is_official_nav_day(ds: str, extra: Optional[Set[str]] = None) -> bool:
    ds = str(ds)[:10]
    _, s = official_days(extra)
    if ds in s:
        return True
    # 规则覆盖外：CN 交易日 ∪ 6/30、12/31
    if s and ds < min(s):
        pass
    if ds > max(s):
        _, cn_set = load_cn_trade_dates()
        return (ds in cn_set) or (ds[5:] in ("06-30", "12-31"))
    return False


def is_official_rule_day(ds: str) -> bool:
    """日历文件/规则意义下的官方净值日（不含 extra 实际披露）。"""
    ds = str(ds)[:10]
    _, s = load_official_calendar()
    if ds in s:
        return True
    if ds > max(s):
        _, cn_set = load_cn_trade_dates()
        return (ds in cn_set) or (ds[5:] in ("06-30", "12-31"))
    return False


def next_official_nav_date(ds: str, extra: Optional[Set[str]] = None, lookahead: int = 40) -> str:
    """返回严格大于 ds 的最近官方净值日（优先规则日历，叠加已披露日期 extra）。"""
    d = _d(ds)
    for i in range(1, lookahead + 1):
        cand = (d + timedelta(days=i)).isoformat()
        if is_official_rule_day(cand) or (extra and cand in extra):
            return cand
    # 极端兜底
    return (d + timedelta(days=1)).isoformat()


def prev_official_nav_date(ds: str, extra: Optional[Set[str]] = None, lookback: int = 40) -> str:
    """返回严格小于 ds 的最近官方净值日（规则日历 ∪ 已披露日期 extra）。"""
    d = _d(ds)
    for i in range(1, lookback + 1):
        cand = (d - timedelta(days=i)).isoformat()
        if is_official_rule_day(cand) or (extra and cand in extra):
            return cand
    return (d - timedelta(days=1)).isoformat()


def official_dates_between(start_exclusive: str, end_inclusive: str,
                           extra: Optional[Set[str]] = None) -> List[str]:
    """(start, end] 之间的官方净值日（规则日历 ∪ extra）。"""
    a, b = _d(start_exclusive), _d(end_inclusive)
    out = []
    d = a + timedelta(days=1)
    while d <= b:
        ds = d.isoformat()
        if is_official_rule_day(ds) or (extra and ds in extra):
            out.append(ds)
        d += timedelta(days=1)
    return out


def official_day_info(ds: str, extra: Optional[Set[str]] = None) -> Dict:
    ds = str(ds)[:10]
    rule = is_official_rule_day(ds)
    actual = bool(extra and ds in extra)
    is_cn = cn_day_info(ds)["is_trading"]
    return {
        "date": ds,
        "is_official_nav_day": bool(rule or actual),
        "is_cn_trading_day": is_cn,
        "is_statutory_disclosure_nontrading": bool((not is_cn) and (ds[5:] in ("06-30", "12-31"))),
        "source": "rule_calendar+nav.csv" if actual else ("rule_calendar" if rule else "non_official"),
    }


if __name__ == "__main__":
    for s in ("2026-12-31 23:00", "2027-01-01 08:35", "2027-01-04 10:00"):
        pass
