# -*- coding: utf-8 -*-
"""realtime_quotes.py — V0.7.0 实时行情适配层（A/HK/US 23/5、指数、期货、FX）.

职责：
  1. 将估值键（如 US:NVDA / CH:300308 / HK:700 / IDX:399006）映射到公开行情源代码；
  2. 批量抓取新浪实时行情并解析为统一 Quote 结构；
  3. 识别 A 股 / 港股 / 美股 23/5 当前会话，并标注报价时间、质量与陈旧度；
  4. 计算美股 23/5 会话归属（夜盘 21:00 后归属下一交易日）。

公开源仅作研究估算与降级情况下的备用；字段变化或失败的标的必须显式标记为 missing/stale，
不得静默用旧价格冒充实时价格。
"""
from __future__ import annotations

from datetime import date, datetime, time as dtime, timedelta
import math
import re
from typing import Dict, Iterable, List, Optional, Tuple
from zoneinfo import ZoneInfo

import requests

BJ_TZ = ZoneInfo("Asia/Shanghai")
US_TZ = ZoneInfo("America/New_York")
HK_TZ = ZoneInfo("Asia/Hong_Kong")

SINA_HQ_URL = "https://hq.sinajs.cn/list="
SINA_HEADERS = {
    "Referer": "https://finance.sina.com.cn/",
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
}
# 备用行情源（V1.0.1）：新浪对云主机出口偶发 403 时，按缺失代码回落到腾讯行情（只补缺，不覆盖已取到的新浪报价）
TENCENT_HQ_URL = "https://qt.gtimg.cn/q="
TENCENT_HEADERS = {
    "Referer": "https://finance.qq.com/",
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
}
# 美股备用源（V1.0.2）：新浪始终优先；仅当美股报价缺失或缺少延长时段价时，
# 才批量请求 Robinhood（主延长时段源，24/5）与 CNBC（官方常规收盘/备用延长时段价）。
# 两个接口均为无需 API Key 的公开 Web 接口，不承诺 SLA；只作研究估算降级来源。
ROBINHOOD_QUOTES_URL = "https://api.robinhood.com/marketdata/quotes/"
ROBINHOOD_HEADERS = {
    "Accept": "application/json",
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
}
CNBC_QUOTES_URL = "https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol"
CNBC_HEADERS = {
    "Accept": "application/json",
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
}

# 2025-2028 美股官方日历（data/trade_calendar_us.csv）：
# 旧硬编码已废弃；保留 US_HOLIDAYS 作为兼容常量（2027 Good Friday 正确值为 03-26）。
US_HOLIDAYS = {
    "2025-01-01", "2025-01-20", "2025-02-17", "2025-04-18", "2025-05-26", "2025-06-19",
    "2025-07-04", "2025-09-01", "2025-11-27", "2025-12-25",
    "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25",
    "2026-06-19", "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25",
    "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31",
    "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24",
    "2028-01-17", "2028-02-21", "2028-04-14", "2028-05-29", "2028-06-19",
    "2028-07-04", "2028-09-04", "2028-11-23", "2028-12-25",
}

MARKET_IDS = ("US", "CH", "HK", "IDX")

import market_calendar as MC  # noqa: E402  （不反向依赖本模块）


def _next_weekday(d: date) -> date:
    """兼容旧调用：下一美股交易日（官方日历）。"""
    nxt = MC.next_us_trading_date(d.isoformat())
    return date.fromisoformat(nxt) if nxt else d + timedelta(days=1)


def us_session_at(now: datetime) -> Dict[str, str]:
    """美股 23/5 会话与所属交易日（V0.8.0 官方日历版，见 market_calendar.us_session_at）."""
    return MC.us_session_at(now)


def a_session_at(now: datetime, is_trading_day: bool) -> Dict[str, str]:
    """A 股会话（北京时间）：集合竞价 09:15-09:30，连续竞价 09:30-11:30 / 13:00-15:00。"""
    bj = now.astimezone(BJ_TZ)
    t = bj.time()
    if not is_trading_day:
        return {"session": "closed", "label": "A股休市", "trade_date": bj.date().isoformat()}
    if dtime(9, 15) <= t < dtime(9, 30):
        return {"session": "auction", "label": "A股集合竞价", "trade_date": bj.date().isoformat()}
    if dtime(9, 30) <= t < dtime(11, 30):
        return {"session": "live", "label": "A股交易", "trade_date": bj.date().isoformat()}
    if dtime(11, 30) <= t < dtime(13):
        return {"session": "lunch", "label": "A股午间休市", "trade_date": bj.date().isoformat()}
    if dtime(13) <= t < dtime(15):
        return {"session": "live", "label": "A股交易", "trade_date": bj.date().isoformat()}
    return {"session": "closed", "label": "A股收盘", "trade_date": bj.date().isoformat()}


def hk_session_at(now: datetime, is_trading_day: bool, is_half_day: bool = False) -> Dict[str, str]:
    """港股会话（香港时间）：正常 09:30-12:00、13:00-16:00；半日市 09:30-12:00。

    半日市（农历新年前夕、圣诞节前夕、新年前夕）上午正常交易，12:00 后进入收市竞价并收盘；
    交易日/半日市由 data/trade_calendar_hk.csv（港交所 2026/2027 假期通告）提供。
    """
    hk = now.astimezone(HK_TZ)
    t = hk.time()
    ds = hk.date().isoformat()
    if not is_trading_day:
        return {"session": "closed", "label": "港股休市", "trade_date": ds,
                "is_half_day": False, "session_close": ""}
    if is_half_day:
        if t < dtime(9, 30):
            return {"session": "pre", "label": "港股盘前（半日市）", "trade_date": ds,
                    "is_half_day": True, "session_close": "12:00"}
        if t < dtime(12):
            return {"session": "live", "label": "港股半日市交易", "trade_date": ds,
                    "is_half_day": True, "session_close": "12:00"}
        if t < dtime(12, 10):
            return {"session": "closing", "label": "港股半日市收市竞价", "trade_date": ds,
                    "is_half_day": True, "session_close": "12:00"}
        return {"session": "closed", "label": "港股半日市收盘", "trade_date": ds,
                "is_half_day": True, "session_close": "12:00"}
    if t < dtime(9, 30):
        return {"session": "pre", "label": "港股盘前", "trade_date": ds,
                "is_half_day": False, "session_close": "16:00"}
    if dtime(9, 30) <= t < dtime(12):
        return {"session": "live", "label": "港股交易", "trade_date": ds,
                "is_half_day": False, "session_close": "16:00"}
    if dtime(12) <= t < dtime(13):
        return {"session": "lunch", "label": "港股午间休市", "trade_date": ds,
                "is_half_day": False, "session_close": "16:00"}
    if dtime(13) <= t < dtime(16):
        return {"session": "live", "label": "港股交易", "trade_date": ds,
                "is_half_day": False, "session_close": "16:00"}
    return {"session": "closed", "label": "港股收盘", "trade_date": ds,
            "is_half_day": False, "session_close": "16:00"}


def sina_symbol_for_key(key: str) -> Optional[str]:
    """将模型持仓键映射为新浪行情代码；无法映射返回 None。"""
    key = str(key)
    if key.startswith("US:"):
        t = key.split(":", 1)[1].strip().lower()
        # 新浪美股代码允许字母数字与点号；不含点号的普通代码最稳定
        return "gb_" + t.replace(".", "")
    if key.startswith("CH:"):
        c = key.split(":", 1)[1].strip()
        prefix = "sh" if c[:1] in ("5", "6", "9") else "sz"
        return prefix + c
    if key.startswith("HK:"):
        c = key.split(":", 1)[1].strip().split(".")[0]
        if c.isdigit():
            return "rt_hk" + c.zfill(5)
        return None
    if key == "IDX:000300":
        return "sh000300"
    if key == "IDX:000688":
        return "sh000688"
    if key == "IDX:399006":
        return "sz399006"
    if key == "IDX:HSTECH":
        return "rt_hkHSTECH"
    if key == "IDX:HSI":
        return "rt_hkHSI"
    if key == "IDX:HSI_FUT":
        return "rt_hkHSI"
    return None


def _safe_float(v, default=None):
    try:
        if v is None:
            return default
        s = str(v).strip().replace(",", "")
        if s in ("", "-", "--", "0.000"):
            return default
        return float(s)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return default


def _parse_bj_datetime(ds: str, ts: str = "00:00:00") -> Optional[datetime]:
    try:
        ds = ds.replace("/", "-").strip()
        ts = (ts or "00:00:00").strip()
        if len(ts) == 5:
            ts += ":00"
        return datetime.strptime(ds + " " + ts, "%Y-%m-%d %H:%M:%S").replace(tzinfo=BJ_TZ)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return None


def _parse_est_datetime(s: str, now_et: datetime) -> Optional[datetime]:
    """解析新浪美股 'Dec 31 04:00PM EST' 形式时间，年份按 now_et 推断。"""
    if not s:
        return None
    m = re.match(r"([A-Za-z]{3})\s+(\d{1,2})\s+(\d{1,2}):(\d{2})(AM|PM)\s+ES?T", s.strip())
    if not m:
        return None
    mon_s, day_s, hh_s, mm_s, ampm = m.groups()
    months = {m: i for i, m in enumerate(
        ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}
    if mon_s.title() not in months:
        return None
    hh = int(hh_s) % 12 + (12 if ampm == "PM" else 0)
    base_year = now_et.year
    cands = []
    for y in (base_year, base_year - 1, base_year + 1):
        try:
            cands.append(datetime(y, months[mon_s.title()], int(day_s), hh, int(mm_s), tzinfo=US_TZ))
        except ValueError:
            continue
    # 选距离 now_et 最近且不过度超前的年份
    past = [c for c in cands if c <= now_et + timedelta(hours=3)]
    if past:
        return max(past)
    return min(cands, key=lambda c: abs((c - now_et).total_seconds())) if cands else None


def us_ticker_for_key(key: str) -> Optional[str]:
    """从模型键提取真实美股 ticker（必须用 US: 后的真实代码，不能用持仓里的内部代理码）。"""
    s = str(key or "")
    if not s.startswith("US:"):
        return None
    t = s.split(":", 1)[1].strip().upper()
    if not t or t.startswith("IDX_"):
        return None
    return t


def _parse_iso_dt(s, tz) -> Optional[datetime]:
    """解析 ISO 时间（兼容 Z、-0500 与超过 6 位的小数秒），并转换到目标时区。"""
    raw = str(s or "").strip()
    if not raw:
        return None
    raw = raw.replace("Z", "+00:00")
    # Python fromisoformat 最多接受 6 位小数秒；Robinhood venue 时间可到纳秒
    m = re.match(r"^(.*?\.\d{6})\d+(\+.*|-.*)$", raw)
    if m:
        raw = m.group(1) + m.group(2)
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=tz)
        return dt.astimezone(tz)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return None


def _cnbc_time_and_date(s) -> Tuple[Optional[datetime], Optional[str]]:
    """CNBC 的 last_time 可能是 YYYY-MM-DD（休市时）或带时区的 ISO 时间。"""
    raw = str(s or "").strip()
    if not raw:
        return None, None
    if re.match(r"^\d{4}-\d{2}-\d{2}$", raw):
        return None, raw
    dt = _parse_iso_dt(raw, US_TZ)
    if dt is not None:
        return dt, dt.date().isoformat()
    m = re.match(r"^(\d{4}-\d{2}-\d{2})[ T]", raw)
    return None, (m.group(1) if m else None)


def _cnbc_short_date(s) -> Optional[str]:
    """解析 CNBC last_timedate（如 12/31/26 EST）为 YYYY-MM-DD；仅用于日期，不伪造时刻。"""
    raw = str(s or "").strip()
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{2,4})", raw)
    if not m:
        return None
    mo, da, yr = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if yr < 100:
        yr += 2000
    try:
        return date(yr, mo, da).isoformat()
    except ValueError:
        return None


def us_ext_price_is_fresh(ext_time: Optional[datetime], ext_date: Optional[str],
                          us_state: Dict, now: datetime,
                          ext_type: Optional[str] = None) -> bool:
    """按当前美股会话窗口校验延长时段成交是否新鲜。

    - pre：交易日 04:00 ET 起；
    - post/pause：交易日常规收盘（提前收盘日 13:00，否则 16:00 ET）起；
    - overnight：交易日 D 的夜盘自 D-1 21:00 ET 起（北京时间凌晨 00:00–04:00 同属该窗口）；
    - closed：仅接受最近一个美股交易日（us_state.trade_date）常规收盘后的延长时段价，
      用于假日/周末空窗的 extended_close（例如 2027-01-01 保留 12-31 盘后价）；
    - 未来时间 > now+5min 一律拒绝。
    CNBC 休市时只有日期、没有时刻：只在 pre/post/pause/closed 且日期、类型均匹配时接受；
    夜盘无法仅凭日期确认，必须提供精确时间。
    """
    if not us_state:
        return False
    session = str(us_state.get("session") or "")
    td = str(us_state.get("trade_date") or "")[:10]
    if not td:
        return False
    now_et = now.astimezone(US_TZ)
    etype = str(ext_type or "").upper()

    if ext_time is None:
        if not ext_date:
            return False
        if session == "pre":
            return ext_date == td and etype in ("PRE_MKT", "PRE", "PREMARKET")
        if session in ("post", "pause"):
            return ext_date == td and etype in ("POST_MKT", "POST", "POSTMARKET")
        if session == "closed":
            return ext_date == td and etype in ("POST_MKT", "POST", "POSTMARKET")
        # regular / overnight 不接受无精确时间的延长价
        return False

    et = ext_time.astimezone(US_TZ)
    if et > now_et + timedelta(minutes=5):
        return False
    try:
        tdate = date.fromisoformat(td)
    except ValueError:
        return False
    if session == "pre":
        start = datetime.combine(tdate, dtime(4, 0), tzinfo=US_TZ)
        return et >= start and et.date().isoformat() == td
    if session in ("post", "pause"):
        close_t = dtime(13, 0) if us_state.get("is_early_close") else dtime(16, 0)
        start = datetime.combine(tdate, close_t, tzinfo=US_TZ)
        return et >= start and et.date().isoformat() == td and et <= now_et + timedelta(minutes=5)
    if session == "overnight":
        start_date = tdate - timedelta(days=1)
        start = datetime.combine(start_date, dtime(21, 0), tzinfo=US_TZ)
        return et >= start and et <= now_et + timedelta(minutes=5)
    if session == "closed":
        close_t = dtime(13, 0) if us_state.get("is_early_close") else dtime(16, 0)
        start = datetime.combine(tdate, close_t, tzinfo=US_TZ)
        return et >= start and et.date().isoformat() == td and et <= now_et + timedelta(minutes=5)
    return False


def parse_robinhood_us_quote(key: str, symbol: str, row: Dict, now: datetime,
                             us_state: Optional[Dict] = None) -> Optional[Dict]:
    """解析 Robinhood quotes?bounds=24_5 单只美股结果为统一 Quote。

    - regular_price 取 last_trade_price（注意：它不是官方收盘集合竞价价，需在组合报价时
      优先用 CNBC 官方 last 覆盖）；
    - 延长时段价取 last_non_reg_trade_price（其次 last_extended_hours_trade_price），
      并用 venue_last_non_reg_trade_time 做会话窗口新鲜度校验；
    - previous_close 保留供应商字段（可能滞后常规交易日），仅作为最后兜底昨收。
    """
    if not isinstance(row, dict):
        return None
    us_state = us_state or us_session_at(now)
    regular = _safe_float(row.get("last_trade_price"))
    if regular is None or not math.isfinite(regular) or regular <= 0:
        return None
    reg_dt = _parse_iso_dt(row.get("venue_last_trade_time"), US_TZ)
    trade_date = reg_dt.date().isoformat() if reg_dt else None
    prev = _safe_float(row.get("previous_close"))
    ext_raw = _safe_float(row.get("last_non_reg_trade_price"))
    if ext_raw is None:
        ext_raw = _safe_float(row.get("last_extended_hours_trade_price"))
    ext_dt = _parse_iso_dt(row.get("venue_last_non_reg_trade_time"), US_TZ)
    ext_date = ext_dt.date().isoformat() if ext_dt else None
    ext_price = None
    ext_time = None
    if (ext_raw is not None and math.isfinite(ext_raw) and ext_raw > 0
            and us_ext_price_is_fresh(ext_dt, ext_date, us_state, now)):
        ext_price = ext_raw
        ext_time = ext_dt
    ext_pct = ((ext_price / regular - 1.0) * 100.0) if ext_price and regular else None
    quote_time = ext_time or reg_dt
    ticker = str(row.get("symbol") or us_ticker_for_key(key) or "").upper()
    return {
        "key": key, "symbol": symbol, "external_symbol": ticker, "name": ticker or symbol,
        "source": "robinhood", "regular_source": "robinhood", "ext_source": "robinhood" if ext_price else None,
        "regular_price_kind": "last_trade", "market": "US", "currency": "USD",
        "price": regular, "regular_price": regular, "ext_price": ext_price,
        "prev_close": prev, "pct_chg": ((regular / prev - 1.0) * 100.0) if prev and prev > 0 else None,
        "ext_pct_chg": ext_pct,
        "ext_chg": (ext_price - regular) if (ext_price and regular) else None,
        "open": None, "high": None, "low": None,
        "trade_date": trade_date, "quote_time": quote_time,
        "ext_date": ext_time.date().isoformat() if ext_time else None,
        "regular_time": reg_dt, "ext_time": ext_time,
        "remote_time_bj": None, "session_hint": None, "raw_fields": [],
        "provider_meta": {
            "venue_last_trade_time": row.get("venue_last_trade_time"),
            "venue_last_non_reg_trade_time": row.get("venue_last_non_reg_trade_time"),
            "last_non_reg_trade_price_source": row.get("last_non_reg_trade_price_source"),
            "previous_close_date": row.get("previous_close_date"),
            "trading_halted": row.get("trading_halted"),
        },
    }


def parse_cnbc_us_quote(key: str, symbol: str, obj: Dict, now: datetime,
                        us_state: Optional[Dict] = None) -> Optional[Dict]:
    """解析 CNBC restQuote 单只美股为统一 Quote。

    regular_price 用 CNBC last（官方常规收盘/最新常规价）；ExtendedMktQuote 仅在
    时段窗口校验通过时作为延长时段价（夜盘无精确时间时拒绝，避免把盘后/盘前旧价误当夜盘）。
    """
    if not isinstance(obj, dict):
        return None
    us_state = us_state or us_session_at(now)
    regular = _safe_float(obj.get("last"))
    if regular is None or not math.isfinite(regular) or regular <= 0:
        return None
    reg_dt, reg_date = _cnbc_time_and_date(obj.get("last_time"))
    prev = _safe_float(obj.get("previous_day_closing"))
    ext = obj.get("ExtendedMktQuote") if isinstance(obj.get("ExtendedMktQuote"), dict) else {}
    ext_raw = _safe_float(ext.get("last"))
    ext_dt, ext_date = _cnbc_time_and_date(ext.get("last_time"))
    if not ext_date:
        ext_date = _cnbc_short_date(ext.get("last_timedate"))
    ext_type = str(ext.get("type") or "").strip().upper()
    ext_price = None
    ext_time = None
    if (ext_raw is not None and math.isfinite(ext_raw) and ext_raw > 0
            and us_ext_price_is_fresh(ext_dt, ext_date, us_state, now, ext_type=ext_type)):
        ext_price = ext_raw
        ext_time = ext_dt
    ext_pct = ((ext_price / regular - 1.0) * 100.0) if ext_price and regular else None
    name = str(obj.get("shortName") or obj.get("name") or obj.get("symbol") or us_ticker_for_key(key) or symbol)
    ticker = str(obj.get("symbol") or obj.get("feedSymbol") or us_ticker_for_key(key) or "").upper().lstrip("@")
    quote_time = ext_time or reg_dt
    return {
        "key": key, "symbol": symbol, "external_symbol": ticker, "name": name,
        "source": "cnbc", "regular_source": "cnbc", "ext_source": "cnbc" if ext_price else None,
        "regular_price_kind": "official_close", "market": "US", "currency": "USD",
        "price": regular, "regular_price": regular, "ext_price": ext_price,
        "prev_close": prev, "pct_chg": ((regular / prev - 1.0) * 100.0) if prev and prev > 0 else None,
        "ext_pct_chg": ext_pct,
        "ext_chg": (ext_price - regular) if (ext_price and regular) else None,
        "open": _safe_float(obj.get("open")), "high": _safe_float(obj.get("high")),
        "low": _safe_float(obj.get("low")),
        "trade_date": reg_date, "quote_time": quote_time,
        "ext_date": ext_date if ext_price else None,
        "regular_time": reg_dt, "ext_time": ext_time,
        "remote_time_bj": None, "session_hint": None, "raw_fields": [],
        "provider_meta": {
            "curmktstatus": obj.get("curmktstatus"),
            "ext_type": ext_type or None,
            "ext_source": ext.get("source"),
            "last_time": obj.get("last_time"),
            "ext_last_time": ext.get("last_time"),
            "ext_last_timedate": ext.get("last_timedate"),
        },
    }


def compose_us_backup_quote(key: str, symbol: str, rh_q: Optional[Dict],
                            cnbc_q: Optional[Dict]) -> Optional[Dict]:
    """合并美股备用源报价：常规收盘优先 CNBC（官方 last），延长时段优先 Robinhood。

    只由两个已通过会话新鲜度校验的备用解析结果合成；不读取/覆盖任何新浪报价。
    """
    if not rh_q and not cnbc_q:
        return None
    use_cnbc_reg = False
    if cnbc_q and cnbc_q.get("regular_price"):
        if not rh_q or not rh_q.get("regular_price"):
            use_cnbc_reg = True
        else:
            rh_d = str(rh_q.get("trade_date") or "")
            cn_d = str(cnbc_q.get("trade_date") or "")
            # CNBC 日期不旧于 Robinhood 时，用 CNBC 官方常规收盘价
            use_cnbc_reg = bool(cn_d and (not rh_d or cn_d >= rh_d))
    reg_q = cnbc_q if use_cnbc_reg else rh_q
    if not reg_q or not reg_q.get("regular_price"):
        return None
    ext_q = rh_q if (rh_q and rh_q.get("ext_price")) else (
        cnbc_q if (cnbc_q and cnbc_q.get("ext_price")) else None)

    q = dict(reg_q)
    q["key"] = key
    q["symbol"] = symbol
    q["market"] = "US"
    q["currency"] = "USD"
    if cnbc_q and cnbc_q.get("name"):
        q["name"] = cnbc_q["name"]
    # 常规时间：CNBC 休市只有日期时，用同一交易日的 Robinhood 交易所时间补足
    if (rh_q and rh_q.get("regular_time")
            and str(rh_q.get("trade_date") or "") == str(q.get("trade_date") or "")):
        q["regular_time"] = rh_q.get("regular_time")
    if reg_q is rh_q and cnbc_q and str(cnbc_q.get("trade_date") or "") == str(q.get("trade_date") or ""):
        for f in ("open", "high", "low"):
            if q.get(f) is None and cnbc_q.get(f) is not None:
                q[f] = cnbc_q.get(f)

    if ext_q:
        q["ext_price"] = ext_q.get("ext_price")
        q["ext_date"] = ext_q.get("ext_date")
        q["ext_time"] = ext_q.get("ext_time")
        q["ext_source"] = ext_q.get("source")
    else:
        q["ext_price"] = None
        q["ext_date"] = None
        q["ext_time"] = None
        q["ext_source"] = None
    reg_price = q.get("regular_price")
    if q.get("ext_price") and reg_price:
        q["ext_pct_chg"] = (float(q["ext_price"]) / float(reg_price) - 1.0) * 100.0
        q["ext_chg"] = float(q["ext_price"]) - float(reg_price)
    else:
        q["ext_pct_chg"] = None
        q["ext_chg"] = None
    q["quote_time"] = q.get("ext_time") or q.get("regular_time") or q.get("quote_time")
    q["regular_source"] = reg_q.get("source")

    parts: List[str] = []
    for src in ("robinhood", "cnbc"):
        used = (reg_q.get("source") == src) or (ext_q and ext_q.get("source") == src)
        if used:
            parts.append(src)
    q["sources"] = parts
    q["source"] = "+".join(parts) if parts else (reg_q.get("source") or "unknown")
    return q


def fill_us_ext_from_backup(q: Dict, rh_q: Optional[Dict], cnbc_q: Optional[Dict]) -> Optional[str]:
    """给已有新浪美股报价补缺失的延长时段字段；不改 regular/prev/trade_date，并返回补充源。"""
    if not q or q.get("market") != "US" or q.get("ext_price"):
        return None
    cand = None
    src = None
    if rh_q and rh_q.get("ext_price"):
        cand, src = rh_q, "robinhood"
    elif cnbc_q and cnbc_q.get("ext_price"):
        cand, src = cnbc_q, "cnbc"
    if not cand:
        return None
    q["ext_price"] = cand.get("ext_price")
    q["ext_date"] = cand.get("ext_date")
    q["ext_time"] = cand.get("ext_time")
    q["ext_source"] = src
    reg = q.get("regular_price")
    if q.get("ext_price") and reg:
        q["ext_pct_chg"] = (float(q["ext_price"]) / float(reg) - 1.0) * 100.0
        q["ext_chg"] = float(q["ext_price"]) - float(reg)
    if cand.get("ext_time"):
        cur_qt = q.get("quote_time")
        if cur_qt is None or cand["ext_time"] > cur_qt:
            q["quote_time"] = cand["ext_time"]
    return src


def parse_a_quote(key: str, symbol: str, fields: List[str], now: datetime) -> Optional[Dict]:
    if len(fields) < 32:
        return None
    price = _safe_float(fields[3])
    prev = _safe_float(fields[2])
    if price is None or prev is None or price <= 0:
        return None
    qtime = _parse_bj_datetime(fields[30], fields[31])
    return {
        "key": key, "symbol": symbol, "name": fields[0], "source": "sina", "market": "CH",
        "currency": "CNY", "price": price, "regular_price": price, "ext_price": None,
        "prev_close": prev, "pct_chg": (price / prev - 1.0) * 100 if prev else None,
        "open": _safe_float(fields[1]), "high": _safe_float(fields[4]), "low": _safe_float(fields[5]),
        "trade_date": fields[30].strip(), "quote_time": qtime, "ext_date": None, "regular_time": qtime,
        "session_hint": None, "raw_fields": fields,
    }


def parse_hk_quote(key: str, symbol: str, fields: List[str], now: datetime) -> Optional[Dict]:
    if len(fields) < 19:
        return None
    price = _safe_float(fields[6])
    prev = _safe_float(fields[3])
    if price is None or prev is None or price <= 0:
        return None
    qdate = fields[17].strip().replace("/", "-")
    qtime = _parse_bj_datetime(qdate, fields[18]) if qdate else None
    if qtime is not None:
        qtime = qtime.replace(tzinfo=HK_TZ)
    return {
        "key": key, "symbol": symbol, "name": fields[1], "source": "sina", "market": "HK",
        "currency": "HKD", "price": price, "regular_price": price, "ext_price": None,
        "prev_close": prev, "pct_chg": _safe_float(fields[8]),
        "open": _safe_float(fields[2]), "high": _safe_float(fields[4]), "low": _safe_float(fields[5]),
        "trade_date": qdate, "quote_time": qtime, "ext_date": None, "regular_time": qtime,
        "session_hint": None, "raw_fields": fields,
    }


def parse_us_quote(key: str, symbol: str, fields: List[str], now: datetime) -> Optional[Dict]:
    if len(fields) < 28:
        return None
    now_et = now.astimezone(US_TZ)
    regular = _safe_float(fields[1])
    prev = _safe_float(fields[26])
    if regular is None or prev is None or regular <= 0:
        return None
    ext = _safe_float(fields[21])
    reg_dt = _parse_est_datetime(fields[25], now_et)
    ext_dt = _parse_est_datetime(fields[24], now_et)
    reg_date = reg_dt.date().isoformat() if reg_dt else None
    ext_date = ext_dt.date().isoformat() if ext_dt else None
    try:
        remote_bj = fields[3].strip()
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        remote_bj = ""
    return {
        "key": key, "symbol": symbol, "name": fields[0], "source": "sina", "market": "US",
        "currency": "USD", "price": regular, "regular_price": regular,
        "ext_price": ext if (ext is not None and ext > 0) else None,
        "prev_close": prev, "pct_chg": _safe_float(fields[2]),
        "ext_pct_chg": _safe_float(fields[22]), "ext_chg": _safe_float(fields[23]),
        "open": _safe_float(fields[5]), "high": _safe_float(fields[6]), "low": _safe_float(fields[7]),
        "trade_date": reg_date, "quote_time": ext_dt or reg_dt, "ext_date": ext_date,
        "regular_time": reg_dt, "ext_time": ext_dt, "remote_time_bj": remote_bj,
        "session_hint": None, "raw_fields": fields,
    }


def parse_fx_quote(name: str, fields: List[str], now: datetime) -> Optional[Dict]:
    if len(fields) < 10:
        return None
    bid, ask = _safe_float(fields[1]), _safe_float(fields[2])
    if bid is None and ask is None:
        return None
    price = (bid + ask) / 2.0 if bid and ask else (bid or ask)
    # 日期一般位于最后或倒数第二个字段
    dstr = next((x.strip() for x in reversed(fields) if re.match(r"^\d{4}-\d{2}-\d{2}$", x.strip())), None)
    tstr = fields[0].strip() if re.match(r"^\d{2}:\d{2}:\d{2}$", fields[0].strip()) else "00:00:00"
    qtime = _parse_bj_datetime(dstr, tstr) if dstr else None
    return {
        "key": name, "symbol": "", "name": fields[9] if len(fields) > 9 else name,
        "source": "sina", "market": "FX", "currency": "CNY",
        "price": price, "regular_price": price, "ext_price": None, "prev_close": None,
        "pct_chg": None, "trade_date": dstr, "quote_time": qtime, "raw_fields": fields,
    }


def parse_futures_quote(key: str, fields: List[str], now: datetime) -> Optional[Dict]:
    if len(fields) < 14:
        return None
    last = _safe_float(fields[0])
    prev = _safe_float(fields[7]) or _safe_float(fields[8])
    if last is None or prev is None or last <= 0 or prev <= 0:
        return None
    dstr, tstr = fields[12].strip(), fields[6].strip()
    qtime = _parse_bj_datetime(dstr, tstr)
    return {
        "key": key, "symbol": "", "name": fields[13], "source": "sina", "market": "FUT",
        "currency": "USD", "price": last, "regular_price": last, "ext_price": None,
        "prev_close": prev, "pct_chg": (last / prev - 1.0) * 100,
        "open": _safe_float(fields[2]), "high": _safe_float(fields[4]), "low": _safe_float(fields[5]),
        "trade_date": dstr, "quote_time": qtime, "raw_fields": fields,
    }


def tencent_symbol_for_sina(sym: str) -> Optional[str]:
    """将新浪代码映射为腾讯行情代码；无法映射返回 None。"""
    s = str(sym or "")
    if s.startswith("gb_"):
        return "us" + s[3:].upper()
    if s.startswith("rt_hk"):
        return "hk" + s[5:]
    if s == "fx_susdcny":
        return "whUSDCNY"
    if s == "fx_susdhkd":
        return "whUSDHKD"
    if s.startswith(("sh", "sz", "hf_")):
        return s
    return None


def _parse_tencent_dt(s: str, tz) -> Optional[datetime]:
    s = (s or "").strip()
    for fmt in ("%Y%m%d%H%M%S", "%Y/%m/%d %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=tz)
        except ValueError:
            continue
    return None


def _parse_tencent_fx_quote(name: str, fields: List[str], now: datetime) -> Optional[Dict]:
    if len(fields) < 8:
        return None
    price = _safe_float(fields[3])
    if price is None or price <= 0:
        return None
    qt = _parse_tencent_dt(fields[5] if len(fields) > 5 else "", BJ_TZ)
    dstr = fields[21].strip() if len(fields) > 21 and re.match(r"^\d{4}-\d{2}-\d{2}$", fields[21].strip()) else (
        qt.date().isoformat() if qt else None)
    return {
        "key": name, "symbol": "", "name": fields[1] or name,
        "source": "tencent", "market": "FX", "currency": "CNY",
        "price": price, "regular_price": price, "ext_price": None,
        "prev_close": _safe_float(fields[6]) if len(fields) > 6 else None,
        "pct_chg": _safe_float(fields[13]) if len(fields) > 13 else None,
        "trade_date": dstr, "quote_time": qt, "raw_fields": fields,
    }


def parse_tencent_quote(key: str, sym: str, fields: List[str], now: datetime) -> Optional[Dict]:
    """把腾讯行情字段转换为与新浪解析器一致的最小 Quote 结构。"""
    if sym.startswith("hf_"):
        q = parse_futures_quote(key, fields, now)
        if q:
            q["source"] = "tencent"
        return q
    if sym.startswith("fx_"):
        return _parse_tencent_fx_quote(key, fields, now)
    if len(fields) < 35:
        return None
    price, prev = _safe_float(fields[3]), _safe_float(fields[4])
    if price is None or prev is None or price <= 0 or prev <= 0:
        return None
    if sym.startswith("gb_"):
        qt = _parse_tencent_dt(fields[30], US_TZ)
        if qt is None:
            return None
        qdate = qt.date().isoformat()
        return {
            "key": key, "symbol": sym, "name": fields[1], "source": "tencent", "market": "US",
            "currency": "USD", "price": price, "regular_price": price, "ext_price": None,
            "prev_close": prev, "pct_chg": (price / prev - 1.0) * 100,
            "open": _safe_float(fields[5]), "high": _safe_float(fields[33]), "low": _safe_float(fields[34]),
            "trade_date": qdate, "quote_time": qt, "ext_date": None,
            "regular_time": qt, "ext_time": None, "raw_fields": fields,
        }
    if sym.startswith("rt_hk"):
        qt = _parse_tencent_dt(fields[30], HK_TZ)
        if qt is None:
            return None
        qdate = qt.date().isoformat()
        return {
            "key": key, "symbol": sym, "name": fields[1], "source": "tencent", "market": "HK",
            "currency": "HKD", "price": price, "regular_price": price, "ext_price": None,
            "prev_close": prev, "pct_chg": (price / prev - 1.0) * 100,
            "open": _safe_float(fields[5]), "high": _safe_float(fields[33]), "low": _safe_float(fields[34]),
            "trade_date": qdate, "quote_time": qt, "ext_date": None, "regular_time": qt,
            "session_hint": None, "raw_fields": fields,
        }
    if sym.startswith(("sh", "sz")):
        qt = _parse_tencent_dt(fields[30], BJ_TZ)
        if qt is None:
            return None
        qdate = qt.date().isoformat()
        return {
            "key": key, "symbol": sym, "name": fields[1], "source": "tencent", "market": "CH",
            "currency": "CNY", "price": price, "regular_price": price, "ext_price": None,
            "prev_close": prev, "pct_chg": (price / prev - 1.0) * 100,
            "open": _safe_float(fields[5]), "high": _safe_float(fields[33]), "low": _safe_float(fields[34]),
            "trade_date": qdate, "quote_time": qt, "ext_date": None, "regular_time": qt,
            "session_hint": None, "raw_fields": fields,
        }
    return None


def _fetch_tencent_raw(symbols: Iterable[str], timeout: int = 12, retries: int = 1) -> Dict[str, List[str]]:
    """按新浪代码批次抓取腾讯行情；失败记入 __errors__，由上层显式标 missing。"""
    syms = list(dict.fromkeys(s for s in symbols if s))
    out: Dict[str, List[str]] = {}
    for i in range(0, len(syms), 40):
        chunk = syms[i:i + 40]
        code_to_sym = {}
        for sym in chunk:
            tc = tencent_symbol_for_sina(sym)
            if tc:
                code_to_sym[tc] = sym
        if not code_to_sym:
            continue
        last_err = None
        for attempt in range(retries + 1):
            try:
                resp = requests.get(TENCENT_HQ_URL + ",".join(code_to_sym), headers=TENCENT_HEADERS,
                                    timeout=timeout)
                resp.raise_for_status()
                text = resp.content.decode("gbk", errors="replace")
                for line in text.splitlines():
                    m = re.match(r'v_([A-Za-z0-9_]+)="(.*)";?\s*$', line.strip())
                    if not m:
                        continue
                    code, payload = m.group(1), m.group(2)
                    orig = code_to_sym.get(code)
                    if orig and payload:
                        # 腾讯股票/指数/外汇用 ~ 分隔；期货沿用新浪的逗号分隔字段
                        out[orig] = payload.split(",") if orig.startswith("hf_") else payload.split("~")
                last_err = None
                break
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
                last_err = e
        if last_err is not None:
            out.setdefault("__errors__", []).append(
                f"tencent {chunk[0]}..: {type(last_err).__name__}: {last_err}")
    return out


def _fetch_robinhood_raw(tickers: Iterable[str], timeout: int = 12, retries: int = 1) -> Dict:
    """批量抓取 Robinhood 24/5 美股报价；按 ticker 返回原始 results 行，异常写入 __errors__。"""
    syms = list(dict.fromkeys(str(t).strip().upper() for t in tickers if str(t).strip()))
    out: Dict = {}
    for i in range(0, len(syms), 40):
        chunk = syms[i:i + 40]
        last_err = None
        for attempt in range(retries + 1):
            try:
                resp = requests.get(
                    ROBINHOOD_QUOTES_URL,
                    params={"symbols": ",".join(chunk), "bounds": "24_5", "include_inactive": "true"},
                    headers=ROBINHOOD_HEADERS, timeout=timeout)
                resp.raise_for_status()
                data = resp.json() or {}
                for row in data.get("results") or []:
                    if not isinstance(row, dict):
                        continue
                    t = str(row.get("symbol") or "").upper()
                    if t:
                        out[t] = row
                last_err = None
                break
            except requests.HTTPError as e:
                last_err = e
                code = getattr(getattr(e, "response", None), "status_code", None)
                if code in (403, 429):
                    break
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
                last_err = e
        if last_err is not None:
            out.setdefault("__errors__", []).append(
                f"robinhood {chunk[0]}..: {type(last_err).__name__}: {last_err}")
    return out


def _fetch_cnbc_raw(tickers: Iterable[str], timeout: int = 12, retries: int = 1) -> Dict:
    """批量抓取 CNBC quote-html-webservice 美股报价；按 ticker 返回原始报价对象。"""
    syms = list(dict.fromkeys(str(t).strip().upper() for t in tickers if str(t).strip()))
    out: Dict = {}
    for i in range(0, len(syms), 40):
        chunk = syms[i:i + 40]
        last_err = None
        for attempt in range(retries + 1):
            try:
                resp = requests.get(
                    CNBC_QUOTES_URL,
                    params={"symbols": "|".join(chunk), "requestMethod": "itv", "noform": "1",
                            "partnerId": "2", "fund": "1", "exthrs": "1", "output": "json", "events": "1"},
                    headers=CNBC_HEADERS, timeout=timeout)
                resp.raise_for_status()
                data = resp.json() or {}
                result = data.get("FormattedQuoteResult") or {}
                rows = result.get("FormattedQuote") or []
                if isinstance(rows, dict):
                    rows = [rows]
                want = set(chunk)
                for row in rows:
                    if not isinstance(row, dict):
                        continue
                    keys = [str(row.get("symbol") or "").upper().lstrip("@"),
                            str(row.get("feedSymbol") or "").upper().lstrip("@"),
                            str(row.get("altSymbol") or "").upper().lstrip("@")]
                    for k in keys:
                        if k and (k in want or not out.get(k)):
                            out.setdefault(k, row)
                            if k in want:
                                break
                last_err = None
                break
            except requests.HTTPError as e:
                last_err = e
                code = getattr(getattr(e, "response", None), "status_code", None)
                if code in (403, 429):
                    break
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
                last_err = e
        if last_err is not None:
            out.setdefault("__errors__", []).append(
                f"cnbc {chunk[0]}..: {type(last_err).__name__}: {last_err}")
    return out


def _fetch_sina_raw(symbols: Iterable[str], timeout: int = 12, retries: int = 2) -> Dict[str, List[str]]:
    syms = list(dict.fromkeys(s for s in symbols if s))
    out: Dict[str, List[str]] = {}
    # 新浪单次 URL 不宜过长，按 35 个代码分批
    for i in range(0, len(syms), 35):
        chunk = syms[i:i + 35]
        last_err = None
        for attempt in range(retries + 1):
            try:
                resp = requests.get(SINA_HQ_URL + ",".join(chunk), headers=SINA_HEADERS,
                                    timeout=timeout)
                resp.raise_for_status()
                resp.encoding = "gbk"
                for line in resp.text.splitlines():
                    m = re.match(r'var hq_str_([A-Za-z0-9_]+)="(.*)";?\s*$', line.strip())
                    if not m:
                        continue
                    sym, payload = m.group(1), m.group(2)
                    if payload:
                        out[sym] = payload.split(",")
                last_err = None
                break
            except requests.HTTPError as e:
                last_err = e
                code = getattr(getattr(e, "response", None), "status_code", None)
                # 403/429 是源站/网关策略拦截，立即失败交给备用源，避免重试放大封锁
                if code in (403, 429):
                    break
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:  # 网络失败重试后继续其他批次，由调用方标记缺失
                last_err = e
        if last_err is not None:
            # 记录到特殊错误键，由上层转成 fetch_errors；不抛出阻断其他批次
            out.setdefault("__errors__", []).append(f"{chunk[0]}..: {type(last_err).__name__}: {last_err}")
    return out


def fetch_quotes(keys: Iterable[str], now: Optional[datetime] = None) -> Dict:
    """抓取全部持仓键 + 指数/期货/FX 的实时行情。

    返回 {generated_at, quotes: {key: quote}, factors: {...}, fx: {...}, futures: {...}, errors: [...]}.
    """
    now = now or datetime.now(tz=BJ_TZ)
    keys = list(dict.fromkeys(keys))
    key_to_sym: Dict[str, str] = {}
    for k in keys:
        sym = sina_symbol_for_key(k)
        if sym:
            key_to_sym[k] = sym
    # 因子、期货、汇率固定补充
    extra = {
        "US:QQQ": "gb_qqq", "US:SMH": "gb_smh", "US:SPY": "gb_spy",
        "IDX:000300": "sh000300", "IDX:000688": "sh000688",
        "IDX:399006": "sz399006", "IDX:HSI": "rt_hkHSI", "IDX:HSTECH": "rt_hkHSTECH",
        "USDCNY": "fx_susdcny", "USDHKD": "fx_susdhkd",
        "HF_NQ": "hf_NQ", "HF_ES": "hf_ES",
    }
    sym_to_aliases: Dict[str, List[str]] = {}
    for k, s in list(key_to_sym.items()) + list(extra.items()):
        sym_to_aliases.setdefault(s, [])
        if k not in sym_to_aliases[s]:
            sym_to_aliases[s].append(k)

    symbols = list(sym_to_aliases)
    raw = _fetch_sina_raw(symbols)
    primary_errors = list(raw.pop("__errors__", []))
    quotes: Dict[str, Dict] = {}
    futures: Dict[str, Dict] = {}
    fx: Dict[str, Dict] = {}
    us_state = us_session_at(now)
    filled = set()

    def _store(alias: str, sym: str, q: Dict) -> None:
        if sym.startswith("hf_"):
            futures[alias] = q
        elif sym.startswith("fx_"):
            fx[alias] = q
        else:
            q["session_hint"] = us_state["session"] if q.get("market") == "US" else None
            quotes[alias] = q
        filled.add(alias)

    for sym, aliases in sym_to_aliases.items():
        fields = raw.get(sym)
        if not fields:
            continue
        for alias in aliases:
            if sym.startswith("gb_"):
                q = parse_us_quote(alias, sym, fields, now)
            elif sym.startswith("rt_hk"):
                q = parse_hk_quote(alias, sym, fields, now)
            elif sym.startswith(("sh", "sz")):
                q = parse_a_quote(alias, sym, fields, now)
            elif sym.startswith("fx_"):
                q = parse_fx_quote(alias, fields, now)
            elif sym.startswith("hf_"):
                q = parse_futures_quote(alias, fields, now)
            else:
                q = None
            if q:
                _store(alias, sym, q)

    # 第一步：仅针对美股缺口启用 V1.0.2 备用源。
    # 缺口包括：①新浪完全未返回该美股；②新浪返回了报价但缺延长时段价（盘前/盘后/夜盘/休市空窗）。
    # 两个备用源只补缺，不覆盖新浪已成功解析的常规字段；A/HK/指数/FX/期货不走本分支。
    fallback_used = False
    fallback_errors: List[str] = []
    provider_counts = {"robinhood": 0, "cnbc": 0, "tencent": 0}
    us_backup_attempted = False
    us_ext_fields_filled = 0
    warnings_all: List[str] = list(primary_errors)
    ext_sessions = ("pre", "post", "overnight", "pause", "closed")
    us_gap_syms: List[str] = []
    for sym, aliases in sym_to_aliases.items():
        if not sym.startswith("gb_"):
            continue
        if not any(a in filled for a in aliases):
            us_gap_syms.append(sym)
        elif us_state.get("session") in ext_sessions and any(
                a in quotes and quotes[a].get("market") == "US" and not quotes[a].get("ext_price")
                for a in aliases):
            us_gap_syms.append(sym)

    if us_gap_syms:
        us_backup_attempted = True
        ticker_for_sym: Dict[str, str] = {}
        for sym in us_gap_syms:
            for alias in sym_to_aliases[sym]:
                t = us_ticker_for_key(alias)
                if t:
                    ticker_for_sym[sym] = t
                    break
        tickers = list(dict.fromkeys(ticker_for_sym.values()))
        rh_raw = _fetch_robinhood_raw(tickers) if tickers else {}
        rh_errs = list(rh_raw.pop("__errors__", []))
        cnbc_raw = _fetch_cnbc_raw(tickers) if tickers else {}
        cnbc_errs = list(cnbc_raw.pop("__errors__", []))
        warnings_all.extend(rh_errs + cnbc_errs)

        for sym in us_gap_syms:
            ticker = ticker_for_sym.get(sym)
            if not ticker:
                continue
            rh_row = rh_raw.get(ticker)
            cnbc_row = cnbc_raw.get(ticker)
            aliases = sym_to_aliases[sym]
            if not any(a in filled for a in aliases):
                for alias in aliases:
                    if alias in filled:
                        continue
                    rh_q = parse_robinhood_us_quote(alias, sym, rh_row, now, us_state) if rh_row else None
                    cnbc_q = parse_cnbc_us_quote(alias, sym, cnbc_row, now, us_state) if cnbc_row else None
                    q = compose_us_backup_quote(alias, sym, rh_q, cnbc_q)
                    if not q:
                        continue
                    fallback_used = True
                    for src in q.get("sources") or []:
                        if src in provider_counts:
                            provider_counts[src] += 1
                    _store(alias, sym, q)
            else:
                # 新浪已有报价，仅补缺失的延长时段字段，source 保持 sina
                for alias in aliases:
                    q0 = quotes.get(alias)
                    if not q0 or q0.get("market") != "US" or q0.get("ext_price"):
                        continue
                    rh_q = parse_robinhood_us_quote(alias, sym, rh_row, now, us_state) if rh_row else None
                    cnbc_q = parse_cnbc_us_quote(alias, sym, cnbc_row, now, us_state) if cnbc_row else None
                    ext_src = fill_us_ext_from_backup(q0, rh_q, cnbc_q)
                    if ext_src:
                        fallback_used = True
                        us_ext_fields_filled += 1
                        if ext_src in provider_counts:
                            provider_counts[ext_src] += 1

    # 第二步：所有市场（含美股备用源仍未补齐的常规缺口）最后回落腾讯；不覆盖已填报价。
    missing_syms = [sym for sym, aliases in sym_to_aliases.items() if not any(a in filled for a in aliases)]
    if missing_syms:
        traw = _fetch_tencent_raw(missing_syms)
        fallback_errors = list(traw.pop("__errors__", []))
        warnings_all.extend(fallback_errors)
        for sym in missing_syms:
            fields = traw.get(sym)
            if not fields:
                continue
            for alias in sym_to_aliases[sym]:
                if alias in filled:
                    continue
                q = parse_tencent_quote(alias, sym, fields, now)
                if q:
                    fallback_used = True
                    provider_counts["tencent"] += 1
                    _store(alias, sym, q)
    remaining = [sym for sym, aliases in sym_to_aliases.items() if not any(a in filled for a in aliases)]
    errors = list(fallback_errors)
    if remaining:
        errors.append("行情缺失（备用源未覆盖）: " + ",".join(remaining[:10]))

    return {
        "generated_at": now.astimezone(BJ_TZ).isoformat(timespec="seconds"),
        "now": now,
        "quotes": quotes,
        "futures": futures,
        "fx": fx,
        "errors": errors,
        "warnings": warnings_all,
        "fallback": {
            "used": fallback_used,
            "remaining_missing": len(remaining),
            "providers": provider_counts,
            "us_backup_attempted": us_backup_attempted,
            "us_ext_fields_filled": us_ext_fields_filled,
        },
    }


def _age_seconds(qtime: Optional[datetime], now: datetime) -> Optional[float]:
    if qtime is None:
        return None
    try:
        return max(0.0, (now - qtime.astimezone(now.tzinfo)).total_seconds())
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return None


def enrich_quotes(bundle: Dict, valuation_date: str, mode: str, now: Optional[datetime] = None,
                  target_date: Optional[str] = None) -> Dict:
    """给统一 Quote 标注使用价格、质量、陈旧度。mode in {'live','eod'}。

    - EOD 模式：使用常规收盘价（美股 regular_price，A/HK 收盘价）；
    - LIVE 模式：A/HK 用最新价；美股常规用 regular_price，盘前/盘后/夜盘优先 ext_price；
    - quality: ok / prev_close / stale / missing / closed_zero（V0.8.0 在估值器按市场门控覆盖）。
    V0.8.0：同时标注 session_trade_date（美股夜盘/盘前等所属交易日）与 calendar_date。
    """
    now = now or bundle.get("now") or datetime.now(tz=BJ_TZ)
    today_str = now.astimezone(BJ_TZ).date().isoformat()
    us_state = us_session_at(now)
    quotes = bundle.get("quotes", {})
    for key, q in quotes.items():
        market = q.get("market")
        if market == "US":
            session = us_state["session"]
            trade_date = us_state["trade_date"]
            q["session"] = session
            q["session_label"] = us_state["label"]
            q["session_trade_date"] = trade_date
            q["calendar_date"] = us_state.get("calendar_date")
            q["is_early_close"] = us_state.get("is_early_close", False)
            # 选择使用价格：V0.8.0 仅当会话属于“有效当日/目标窗口”时采用扩展时段价；
            # 是否计入由估值器按 session_trade_date 与 ref_date 门控，这里只标注价格来源。
            if mode == "eod":
                used = q.get("regular_price")
                basis = "regular_close"
            else:
                # 23/5：盘前/盘后/夜盘等延长时段的价格就是实时行情；
                # 盘后结束后的休市空窗（假日前夜/周末）保留最近一笔延长时段收盘价，
                # 使目标日累计估算在下一时段开启前不回退到常规收盘。
                ext_dated = (str(q.get("ext_date") or "")[:10] == str(trade_date or "")[:10])
                if session in ("pre", "post", "overnight", "pause") and q.get("ext_price"):
                    used = q.get("ext_price")
                    basis = session
                elif session == "closed" and q.get("ext_price") and ext_dated:
                    used = q.get("ext_price")
                    basis = "extended_close"
                else:
                    used = q.get("regular_price")
                    basis = "regular_live" if session == "regular" else "regular_close"
            q["used_price"] = used
            q["price_basis"] = basis
            # 质量：EOD 对照 valuation_date；LIVE 对照当前美股会话所属交易日
            # （目标净值日 T 可能是长假后的未来日，不能拿 T 当“今天”而把实时报价误判为 stale）
            td = q.get("trade_date")
            eff_td = trade_date if (mode == "live" and basis in ("pre", "post", "overnight", "pause", "extended_close")
                                     and used is not None) else td
            ref_td = trade_date if mode == "live" else valuation_date
            if eff_td == ref_td:
                q["quality"] = "ok"
            elif eff_td and ref_td and eff_td < ref_td:
                q["quality"] = "prev_close" if mode == "live" and session in ("pre", "overnight", "closed", "pause") else "stale"
            else:
                q["quality"] = "stale"
            q["stale_seconds"] = _age_seconds(q.get("regular_time") or q.get("quote_time"), now)
        elif market in ("CH", "HK"):
            q["used_price"] = q.get("price")
            q["price_basis"] = "close" if mode == "eod" else "live"
            q["session"] = "closed" if mode == "eod" else "live"
            td = q.get("trade_date")
            ref_td = today_str if mode == "live" else valuation_date
            if td == ref_td:
                q["quality"] = "ok"
            elif td and ref_td and td < ref_td:
                q["quality"] = "prev_close" if mode == "live" else "stale"
            else:
                q["quality"] = "stale"
            q["stale_seconds"] = _age_seconds(q.get("quote_time"), now)
        else:
            q["used_price"] = q.get("price")
            q["price_basis"] = "close"
            q["quality"] = "ok"
            q["stale_seconds"] = _age_seconds(q.get("quote_time"), now)
    # FX / 期货也要带质量
    for name, q in bundle.get("fx", {}).items():
        q["used_price"] = q.get("price")
        q["quality"] = "ok" if q.get("price") else "missing"
        q["stale_seconds"] = _age_seconds(q.get("quote_time"), now)
    for name, q in bundle.get("futures", {}).items():
        q["used_price"] = q.get("price")
        q["quality"] = "ok" if q.get("price") else "missing"
        q["stale_seconds"] = _age_seconds(q.get("quote_time"), now)
    bundle["us_state"] = us_state
    bundle["mode"] = mode
    bundle["valuation_date"] = valuation_date
    bundle["target_date"] = target_date
    return bundle
