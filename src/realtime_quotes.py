# -*- coding: utf-8 -*-
"""realtime_quotes.py — R7 实时行情适配层（A/HK/US 23/5、指数、期货、FX）.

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
# 备用行情源：新浪对云主机出口偶发 403 时，按缺失代码回落到腾讯行情（只补缺，不覆盖已取到的新浪报价）
TENCENT_HQ_URL = "https://qt.gtimg.cn/q="
TENCENT_HEADERS = {
    "Referer": "https://finance.qq.com/",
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
    """美股 23/5 会话与所属交易日（R8 官方日历版，见 market_calendar.us_session_at）."""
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
        if v is None or str(v).strip() in ("", "-", "--", "0.000"):
            return default
        return float(v)
    except Exception:
        return default


def _parse_bj_datetime(ds: str, ts: str = "00:00:00") -> Optional[datetime]:
    try:
        ds = ds.replace("/", "-").strip()
        ts = (ts or "00:00:00").strip()
        if len(ts) == 5:
            ts += ":00"
        return datetime.strptime(ds + " " + ts, "%Y-%m-%d %H:%M:%S").replace(tzinfo=BJ_TZ)
    except Exception:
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
    except Exception:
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
            except Exception as e:
                last_err = e
        if last_err is not None:
            out.setdefault("__errors__", []).append(
                f"tencent {chunk[0]}..: {type(last_err).__name__}: {last_err}")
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
            except Exception as e:  # 网络失败重试后继续其他批次，由调用方标记缺失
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

    # 新浪整体/部分失败或缺失时，用腾讯行情补齐缺口；不覆盖已成功解析的新浪报价。
    missing_syms = [sym for sym, aliases in sym_to_aliases.items() if not any(a in filled for a in aliases)]
    fallback_used = False
    fallback_errors: List[str] = []
    if missing_syms:
        traw = _fetch_tencent_raw(missing_syms)
        fallback_errors = list(traw.pop("__errors__", []))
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
        "warnings": primary_errors if fallback_used else [],
        "fallback": {"used": fallback_used, "remaining_missing": len(remaining)},
    }


def _age_seconds(qtime: Optional[datetime], now: datetime) -> Optional[float]:
    if qtime is None:
        return None
    try:
        return max(0.0, (now - qtime.astimezone(now.tzinfo)).total_seconds())
    except Exception:
        return None


def enrich_quotes(bundle: Dict, valuation_date: str, mode: str, now: Optional[datetime] = None,
                  target_date: Optional[str] = None) -> Dict:
    """给统一 Quote 标注使用价格、质量、陈旧度。mode in {'live','eod'}。

    - EOD 模式：使用常规收盘价（美股 regular_price，A/HK 收盘价）；
    - LIVE 模式：A/HK 用最新价；美股常规用 regular_price，盘前/盘后/夜盘优先 ext_price；
    - quality: ok / prev_close / stale / missing / closed_zero（R8 在估值器按市场门控覆盖）。
    R8：同时标注 session_trade_date（美股夜盘/盘前等所属交易日）与 calendar_date。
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
            # 选择使用价格：R8 仅当会话属于“有效当日/目标窗口”时采用扩展时段价；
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
