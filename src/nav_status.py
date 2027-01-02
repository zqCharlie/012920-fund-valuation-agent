# -*- coding: utf-8 -*-
"""
nav_status.py — S1 净值状态（对应《012920_净值未更新补充方案》与 V0.9.0 §4.2）

根据最新官方净值、D1 台账最新 live 行与数据质量快照，生成 output/nav_status.json。
不依赖常驻进程：每次由 DAG / 调度 tick / 重试任务调用，幂等更新 last_checked_at / retries。

V0.9.0 修正：
  * 按 official_nav_calendar.csv 计算预计披露日 E（严格晚于 target 的下一个官方净值日）；
  * next_retry_at 不再简单写“次日 07:30”，而是 E 19:30 → 窗口内每 30 分钟 → E+1 07:30；
  * E+1 08:30 仍未披露 → stale_anchor（gap≤2）或 blocked（gap≥3）；
  * stale_anchor 白天每 2 小时重试，晚间 19:30–22:30 恢复 30 分钟一次，22:30 后等次日 07:30。
状态：published / not_published_yet / fetch_error / overnight_wait / stale_anchor / blocked
"""
from __future__ import annotations

import argparse
import json
from datetime import date, datetime, time as dtime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT = ROOT / "data", ROOT / "output"
TZ = timezone(timedelta(hours=8))


def now_cst() -> datetime:
    return datetime.now(TZ)


def _atomic_write_json(path: Path, obj: Dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _official_dates() -> List[str]:
    p = DATA / "official_nav_calendar.csv"
    if not p.exists():
        return []
    try:
        df = pd.read_csv(p, dtype={"date": str})
        if "is_official_nav_day" in df.columns:
            df = df[df["is_official_nav_day"].astype(int) == 1]
        return sorted(df["date"].astype(str).str[:10].unique().tolist())
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return []


def expected_disclosure_date(target: str, official_dates: Optional[List[str]] = None) -> Optional[str]:
    """预计披露日 E：严格晚于 target 的下一个官方净值日；查不到返回 None。"""
    target = str(target)[:10]
    dates = official_dates if official_dates is not None else _official_dates()
    for d in dates:
        if d > target:
            return d
    return None


def trading_gap(a: str, b: str) -> int:
    """a→b 之间的交易日数（b 含，a 不含）；优先用 market_calendar.csv（US 或 HK 开市）。"""
    if not a or not b or b <= a:
        return 0
    cal = DATA / "market_calendar.csv"
    if cal.exists():
        c = pd.read_csv(cal, dtype={"date": str})
        m = c[(c["date"] > a) & (c["date"] <= b)]
        if len(m):
            open_ = (m.get("US", 1).astype(int) == 1) | (m.get("HK", 1).astype(int) == 1)
            return int(open_.sum())
    return _weekday_gap(a, b)


def pending_gap(a: str, b: str) -> int:
    """待回填缺口：优先按官方净值日历计数（覆盖 2027 年，避免元旦等被当工作日）。"""
    dates = _official_dates()
    if dates and a and b and b > a:
        return int(sum(1 for d in dates if a < d <= b))
    return trading_gap(a, b)


def _weekday_gap(a: str, b: str) -> int:
    d0, d1 = date.fromisoformat(a), date.fromisoformat(b)
    n = 0
    d = d0 + timedelta(days=1)
    while d <= d1:
        if d.weekday() < 5:
            n += 1
        d += timedelta(days=1)
    return n


def _at(d: date, hh: int, mm: int) -> datetime:
    return datetime.combine(d, dtime(hh, mm), tzinfo=TZ)


def stale_next_retry(now: datetime) -> datetime:
    """stale_anchor 稀疏重试：晚间窗口 30 分钟一次，白天 2 小时一次，夜间等次日 07:30。"""
    now = now.astimezone(TZ)
    t = now.time()
    if dtime(22, 30) <= t or t < dtime(7, 30):
        d = now.date() + timedelta(days=1) if t >= dtime(22, 30) else now.date()
        return _at(d, 7, 30)
    if dtime(19, 30) <= t < dtime(22, 30):
        return min(now + timedelta(minutes=30), _at(now.date(), 22, 30))
    cand = now + timedelta(hours=2)
    if t < dtime(19, 30) and cand >= _at(now.date(), 19, 30):
        return _at(now.date(), 19, 30)
    return cand


def next_retry_for(status: str, now: datetime, expected_date: Optional[str]) -> Optional[str]:
    """按状态与预计披露日 E 计算 next_retry_at（ISO，+08:00）。"""
    now = now.astimezone(TZ)
    if status in ("published", "blocked"):
        return None
    if status == "fetch_error":
        return (now + timedelta(minutes=30)).isoformat(timespec="seconds")
    if status == "stale_anchor":
        return stale_next_retry(now).isoformat(timespec="seconds")
    if not expected_date:
        return (now + timedelta(minutes=30)).isoformat(timespec="seconds")
    e = date.fromisoformat(expected_date)
    e_start = _at(e, 19, 30)
    e_end = _at(e, 22, 30)
    e_next_morning = _at(e + timedelta(days=1), 7, 30)
    e_stale_at = _at(e + timedelta(days=1), 8, 30)
    if now < e_start:
        nxt = e_start
    elif now < e_end:
        nxt = min(now + timedelta(minutes=30), e_end)
    elif now < e_next_morning:
        nxt = e_next_morning
    elif now < e_stale_at:
        nxt = min(now + timedelta(minutes=30), e_stale_at)
    else:
        nxt = stale_next_retry(now)
    return nxt.isoformat(timespec="seconds")


def classify_pending(now: datetime, target: str, nav_last_date: str,
                     nav_gate: str = "pass", src_nav_blocked: bool = False) -> Dict:
    """pending live 行的状态机（纯函数，便于测试）。"""
    now = now.astimezone(TZ)
    gap = pending_gap(nav_last_date, target)
    e = expected_disclosure_date(target)
    if nav_gate == "blocked" or src_nav_blocked:
        return {"status": "fetch_error", "reason": "nav_source_blocked",
                "expected_disclosure_date": e, "gap": max(gap, 1)}
    if gap >= 3:
        return {"status": "blocked", "reason": "gap_ge_3_trading_days",
                "expected_disclosure_date": e, "gap": gap}
    if not e:
        # 官方日历超出覆盖范围时退化：按旧的 22:30/次日 07:30 规则，但 gap>=2 视为 stale
        if gap >= 2:
            return {"status": "stale_anchor", "reason": "disclosure_calendar_missing",
                    "expected_disclosure_date": None, "gap": gap}
        t = now.time()
        if t >= dtime(22, 30) or t < dtime(8, 30):
            return {"status": "overnight_wait", "reason": "not_published_yet",
                    "expected_disclosure_date": None, "gap": gap}
        return {"status": "not_published_yet", "reason": "not_published_yet",
                "expected_disclosure_date": None, "gap": gap}
    ed = date.fromisoformat(e)
    e_start, e_end = _at(ed, 19, 30), _at(ed, 22, 30)
    next_morning = _at(ed + timedelta(days=1), 7, 30)
    stale_at = _at(ed + timedelta(days=1), 8, 30)
    if now < e_start:
        status, reason = "overnight_wait", "awaiting_expected_disclosure_day"
    elif now < e_end:
        status, reason = "not_published_yet", "not_published_yet"
    elif now < next_morning:
        status, reason = "overnight_wait", "not_published_yet"
    elif now < stale_at:
        status, reason = "not_published_yet", "morning_retry"
    else:
        status, reason = "stale_anchor", "disclosure_overdue"
    return {"status": status, "reason": reason, "expected_disclosure_date": e, "gap": gap}


def build_record(now: datetime, nav_last_date: str, nav_last: float, live_row: Optional[Dict],
                 fresh: Dict, prev: Optional[Dict] = None, nav_date_override: Optional[str] = None) -> Dict:
    """纯函数：构造 nav_status 记录。live_row 为最新 live 台账行（dict 或 None）。"""
    now = now.astimezone(TZ)
    iso = now.isoformat(timespec="seconds")
    prev = prev or {}
    nav_last_date = str(nav_last_date)[:10]
    if not live_row:
        return {"valuation_date": nav_last_date, "expected_nav_date": nav_last_date,
                "expected_disclosure_date": None,
                "status": "published", "reason": "no_live_ledger", "first_checked_at": iso,
                "last_checked_at": iso, "retries": 0, "next_retry_at": None,
                "anchor_nav_date": nav_last_date, "anchor_nav": nav_last,
                "pending_gap_trading_days": 0, "gate": fresh.get("gate", "pass"),
                "label_available_at": ""}
    target = str(live_row.get("valuation_date"))[:10]
    lr_status = str(live_row.get("status") or "pending")
    nav_gate = fresh.get("gate", "pass")
    src_nav = next((x for x in (fresh.get("sources") or []) if x.get("key") == "nav"), {})
    expected = expected_disclosure_date(target)
    if lr_status == "backfilled":
        status, reason, gap = "published", "official_nav_backfilled", 0
    elif lr_status == "pending":
        cls = classify_pending(now, target, nav_last_date, nav_gate, bool(src_nav.get("gate") == "blocked"))
        status, reason, gap = cls["status"], cls["reason"], cls["gap"]
        expected = cls.get("expected_disclosure_date")
    else:
        status, reason = "not_published_yet", f"ledger_status_{lr_status}"
        gap = max(pending_gap(nav_last_date, target), 1)

    same_prev = (prev.get("valuation_date") == target and prev.get("reason") == reason
                 and prev.get("expected_disclosure_date") == expected)
    retries = int(prev.get("retries", 0)) + 1 if same_prev and status != "published" else 0
    first_checked = prev.get("first_checked_at") if same_prev and status != "published" else iso
    next_retry = None if status == "published" else next_retry_for(status, now, expected)
    if status == "published":
        gap = 0
    elif status != "stale_anchor" and status != "blocked" and status != "fetch_error":
        gap = max(gap, 1)
    label_avail = "" if live_row.get("label_available_at") in (None, "") or pd.isna(live_row.get("label_available_at")) else str(live_row.get("label_available_at"))
    return {
        "valuation_date": target, "expected_nav_date": target, "expected_disclosure_date": expected,
        "status": status, "reason": reason,
        "first_checked_at": first_checked, "last_checked_at": iso, "retries": retries,
        "next_retry_at": next_retry,
        "anchor_nav_date": nav_last_date, "anchor_nav": nav_last,
        "pending_gap_trading_days": int(gap),
        "gate": "pass" if status == "published" else ("blocked" if status == "blocked" else "degraded"),
        "label_available_at": label_avail,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="S1 官方净值状态")
    ap.add_argument("--now", default=None, help="调试/测试用 ISO 时间")
    ap.add_argument("--nav-date", default=None, help="可选：覆盖当前 nav_last_date（仅测试）")
    ap.add_argument("--fetch-error", default=None, help="V0.9.0：净值抓取网络/解析失败时标记 fetch_error（保留上次锚点）")
    a = ap.parse_args(argv)
    now = datetime.fromisoformat(a.now).astimezone(TZ) if a.now else now_cst()
    if a.fetch_error:
        prev = json.loads((OUT / "nav_status.json").read_text(encoding="utf-8")) if (OUT / "nav_status.json").exists() else {}
        rec = dict(prev)
        iso = now.isoformat(timespec="seconds")
        rec.update({
            "status": "fetch_error", "reason": "fetch_nav_failed",
            "last_checked_at": iso,
            "retries": int(prev.get("retries", 0) or 0) + 1,
            "next_retry_at": (now + timedelta(minutes=30)).isoformat(timespec="seconds"),
            "gate": "degraded",
            "last_error": str(a.fetch_error)[:240],
        })
        rec.setdefault("first_checked_at", iso)
        rec.setdefault("pending_gap_trading_days", 1)
        _atomic_write_json(OUT / "nav_status.json", rec)
        print(f"[nav_status] fetch_error: {rec['last_error']} next={rec['next_retry_at']}")
        return 0

    nav = pd.read_csv(DATA / "nav.csv", parse_dates=["date"]).sort_values("date")
    nav_last_date = nav["date"].iloc[-1].strftime("%Y-%m-%d")
    nav_last = float(nav["nav"].iloc[-1])
    if a.nav_date:
        nav_last_date = str(a.nav_date)[:10]
    led = pd.read_csv(OUT / "predictions_ledger.csv", dtype={"valuation_date": str, "status": str})
    live = led[led["source"] == "live"].copy()
    live["valuation_date"] = live["valuation_date"].astype(str).str[:10]
    live = live.sort_values("valuation_date")
    fresh = json.loads((OUT / "data_freshness.json").read_text(encoding="utf-8")) if (OUT / "data_freshness.json").exists() else {}
    prev = json.loads((OUT / "nav_status.json").read_text(encoding="utf-8")) if (OUT / "nav_status.json").exists() else {}
    lr = live.iloc[-1].to_dict() if len(live) else None
    rec = build_record(now, nav_last_date, nav_last, lr, fresh, prev)
    _atomic_write_json(OUT / "nav_status.json", rec)
    print(f"[nav_status] {rec['valuation_date']} {rec['status']} ({rec['reason']}) anchor={rec['anchor_nav_date']} gap={rec['pending_gap_trading_days']} expected={rec.get('expected_disclosure_date')} next={rec.get('next_retry_at')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
