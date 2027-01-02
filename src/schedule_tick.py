#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
schedule_tick.py — V0.9.0「单一时钟 + 到期判定」调度器

由系统 cron 每 2 分钟唤醒一次（也可手动 --once / --dry-run）：
  * 锁：output/.scheduler.lock（原子创建；PID 不存在或超过 20 分钟回收）
  * 状态：output/scheduler_state.json / 日志：output/scheduler_log.jsonl
  * 任务：nav_status → nav_watch（官方净值）→ eod_watch（EOD 冻结）→ morning_daily（早间日更门控）
          → realtime_tick（今日实时刷新，含服务心跳检测/静态兜底）→ weekly/monthly/heal → publish（节流发布）

设计约束（见《012920_定时任务与自动刷新调度方案设计_V0.9.0_20270101.md》）：
  * 时间一律用北京时间；交易日/时段判断用项目内 V0.8.0 状态机，不按中国工作日写死；
  * 任何子进程失败只影响本任务状态，不阻断其他任务；数据落盘优先于发布；
  * 不修改模型参数与 2027 lockbox；不 0 回填/伪造官方净值；live_now 只在有效时由 estimator 原子替换。
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
BJ = ZoneInfo("Asia/Shanghai")

from fundcore.logging_setup import configure_logging, record_failure  # noqa: E402
import logging

LOG = logging.getLogger(__name__)
CONFIG_PATH = ROOT / "config" / "scheduler.json"
LOCK_STALE_SEC = 20 * 60


# ------------------------------------------------------------------ 基础工具
def now_bj() -> datetime:
    return datetime.now(tz=BJ)


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.astimezone(BJ).isoformat(timespec="seconds") if dt else None


def _parse_iso(s: Optional[str]) -> Optional[datetime]:
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(str(s))
        return dt.astimezone(BJ) if dt.tzinfo else dt.replace(tzinfo=BJ)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError):
        return None


def _atomic_write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _read_json(path: Path) -> Optional[dict]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError):
        return None


def _clock(s: str) -> dtime:
    h, m = str(s).split(":", 1)
    return dtime(int(h), int(m))


_TRADING_DAY_CACHE: Dict[str, object] = {}


def _any_market_trading_days() -> set:
    """中/港/美任一市场开市的日期集合（用于周报顺延到最近交易日）。"""
    if "any" in _TRADING_DAY_CACHE:
        return _TRADING_DAY_CACHE["any"]  # type: ignore[return-value]
    days = set()
    cn = ROOT / "data" / "trade_calendar_cn.csv"
    try:
        with cn.open(encoding="utf-8") as f:
            for row in csv.DictReader(f):
                d = (row.get("trade_date") or "").strip()
                if d:
                    days.add(d)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError):
        pass
    for fn, col in (("trade_calendar_hk.csv", "is_trading"), ("trade_calendar_us.csv", "is_trading")):
        try:
            with (ROOT / "data" / fn).open(encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    d = (row.get("date") or "").strip()
                    if d and str(row.get(col, "0")).strip() == "1":
                        days.add(d)
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError):
            pass
    _TRADING_DAY_CACHE["any"] = days
    return days


def _last_trading_day_of_week(d: date) -> Optional[date]:
    """本周（周一至周五）中/港/美任一市场最后开市的日期；整周全休返回 None。"""
    days = _any_market_trading_days()
    monday = d - timedelta(days=d.weekday())
    for i in range(4, -1, -1):
        x = monday + timedelta(days=i)
        if x.isoformat() in days:
            return x
    return None


def _within(now: datetime, window: Tuple[str, str]) -> bool:
    t = now.timetz().replace(tzinfo=None)
    a, b = _clock(window[0]), _clock(window[1])
    return a <= t <= b


def _pid_alive(pid: int) -> bool:
    if not pid or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError):
        return False


class SchedulerLock:
    """文件锁：O_EXCL 原子创建；陈旧锁（PID 退出/超过 20 分钟）自动回收。"""

    def __init__(self, path: Path, now: datetime):
        self.path = path
        self.now = now
        self.acquired = False

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(2):
            try:
                fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
                os.write(fd, json.dumps({"pid": os.getpid(), "started_at": _iso(self.now)}).encode("utf-8"))
                os.close(fd)
                self.acquired = True
                return True
            except FileExistsError:
                info = _read_json(self.path) or {}
                pid = int(info.get("pid", 0) or 0)
                started = _parse_iso(info.get("started_at"))
                age = (self.now - started).total_seconds() if started else LOCK_STALE_SEC + 1
                stale = (pid and not _pid_alive(pid)) or age > LOCK_STALE_SEC
                if stale:
                    try:
                        self.path.unlink()
                        continue
                    except FileNotFoundError:
                        continue
                return False
        return False

    def release(self) -> None:
        if not self.acquired:
            return
        info = _read_json(self.path) or {}
        if int(info.get("pid", 0) or 0) == os.getpid():
            try:
                self.path.unlink()
            except FileNotFoundError:
                pass
        self.acquired = False


def default_runner(cmd: List[str], timeout: int = 120, cwd: Optional[Path] = None) -> Dict:
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=str(cwd or ROOT), capture_output=True, text=True, timeout=timeout)
        out = (p.stdout or "").strip()
        err = (p.stderr or "").strip()
        tail = "\n".join((out + "\n" + err).strip().splitlines()[-4:])[-900:]
        return {"ok": p.returncode == 0, "rc": p.returncode, "seconds": round(time.time() - t0, 2),
                "tail": tail, "stdout": out, "stderr": err}
    except subprocess.TimeoutExpired:
        return {"ok": False, "rc": -9, "seconds": round(time.time() - t0, 2),
                "tail": f"timeout>{timeout}s", "stdout": "", "stderr": f"timeout>{timeout}s"}
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError) as e:
        return {"ok": False, "rc": -1, "seconds": round(time.time() - t0, 2),
                "tail": f"{type(e).__name__}: {e}", "stdout": "", "stderr": str(e)}


def _last_csv_line(path: Path) -> str:
    try:
        lines = [x for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
        return lines[-1] if lines else ""
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError):
        return ""


def _csv_live_rows(path: Path) -> List[Dict]:
    if not path.exists():
        return []
    try:
        with path.open(encoding="utf-8", newline="") as f:
            rows = [r for r in csv.DictReader(f) if str(r.get("source", "")) == "live"]
        rows.sort(key=lambda r: str(r.get("valuation_date", ""))[:10])
        return rows
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError):
        return []


def _features_last_date(path: Path) -> Optional[str]:
    if not path.exists():
        return None
    last = None
    try:
        with path.open(encoding="utf-8", newline="") as f:
            rd = csv.DictReader(f)
            for r in rd:
                d = str(r.get("date", ""))[:10]
                if d:
                    last = d if last is None or d > last else last
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError):
        return None
    return last


def validate_live_now(data: Optional[dict], now: datetime, st: dict, phase: dict) -> Tuple[bool, str]:
    """V0.9.0 今日实时快照有效性（不依赖 realtime_estimator 的全局 import）。"""
    if not isinstance(data, dict):
        return False, "missing"
    for k in ("valuation_date", "target_date", "phase", "generated_at", "today_live"):
        if data.get(k) in (None, ""):
            return False, f"missing_field_{k}"
    tl = data.get("today_live")
    if not isinstance(tl, dict) or tl.get("g4_pct") is None or tl.get("est_nav_g4") is None:
        return False, "today_live_missing_core"
    if data.get("overall_quality") == "bad":
        return False, "quality_bad"
    try:
        gen = _parse_iso(data.get("generated_at"))
        if gen is None:
            return False, "generated_at_invalid"
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError):
        return False, "generated_at_invalid"
    if st:
        if data.get("target_date") != st.get("target_date"):
            return False, f"target_date_mismatch({data.get('target_date')}!={st.get('target_date')})"
        if data.get("phase") != phase.get("phase"):
            return False, f"phase_mismatch({data.get('phase')}!={phase.get('phase')})"
        allowed_vd = {str(st.get("target_date")), str(st.get("ref_date"))}
        if str(data.get("valuation_date")) not in allowed_vd:
            return False, f"valuation_date_mismatch({data.get('valuation_date')})"
    return True, ""


def phase_signature(st: dict, phase: dict) -> str:
    active = ",".join(phase.get("active_markets") or [])
    return "|".join([
        str(st.get("eval_date") or st.get("today") or ""),
        str(st.get("target_date") or ""),
        str(st.get("ref_date") or ""),
        str(phase.get("phase") or ""),
        str(phase.get("mode") or ""),
        active,
        "1" if st.get("us_ext_post") else "0",
        "1" if phase.get("is_live") else "0",
    ])


def live_interval(cfg: dict, st: dict, phase: dict) -> int:
    """按当前时段返回今日实时刷新间隔（秒）。"""
    p = str(phase.get("phase") or "")
    if p == "live":
        return int(cfg.get("live_refresh_live_sec", 300))
    if st.get("us_ext_post") or p == "pre_open" or (phase.get("mode") == "live" and phase.get("is_live")):
        return int(cfg.get("live_refresh_ext_sec", 600))
    return int(cfg.get("live_refresh_idle_sec", 900))


# ------------------------------------------------------------------ 调度器
class Scheduler:
    def __init__(self, root: Optional[Path] = None, config_path: Optional[Path] = None,
                 now: Optional[datetime] = None, runner: Optional[Callable] = None,
                 dry_run: bool = False, only: Optional[str] = None,
                 market_state_provider: Optional[Callable] = None):
        self.root = Path(root or ROOT)
        self.out = self.root / "output"
        self.rt = self.out / "realtime"
        self.config_path = Path(config_path) if config_path else (self.root / "config" / "scheduler.json")
        self.cfg = _read_json(self.config_path) or {}
        self.now = (now or now_bj()).astimezone(BJ)
        self.runner = runner or default_runner
        self.dry_run = dry_run
        self.only = only.strip() if only else None
        self.market_state_provider = market_state_provider
        self.state_path = self.out / "scheduler_state.json"
        self.log_path = self.out / "scheduler_log.jsonl"
        self.lock_path = self.out / ".scheduler.lock"
        self.state = self._load_state()
        self.actions: List[Dict] = []
        self._market_cache: Optional[Tuple[dict, dict]] = None

    # ---------- 状态 / 日志
    def _load_state(self) -> dict:
        st = _read_json(self.state_path) or {}
        if not isinstance(st, dict):
            st = {}
        st.setdefault("version", 1)
        st.setdefault("last_tick_at", None)
        st.setdefault("jobs", {})
        return st

    def _j(self, name: str) -> dict:
        jobs = self.state.setdefault("jobs", {})
        return jobs.setdefault(name, {})

    def _save_state(self) -> None:
        self.state["last_tick_at"] = _iso(self.now)
        if self.dry_run:
            return
        _atomic_write_json(self.state_path, self.state)

    def _log(self, job: str, action: str, ok: bool, seconds: float = 0.0,
             detail: str = "", snapshot_id: Optional[str] = None) -> Dict:
        rec = {"ts": _iso(self.now), "job": job, "action": action, "ok": bool(ok),
               "seconds": round(float(seconds or 0), 2), "detail": str(detail or "")[:900],
               "snapshot_id": snapshot_id}
        self.actions.append(rec)
        if not self.dry_run:
            try:
                self.log_path.parent.mkdir(parents=True, exist_ok=True)
                with self.log_path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError):
                pass
        return rec

    def _cmd(self, rel_script: str, args: Optional[List[str]] = None) -> List[str]:
        return [sys.executable, str(self.root / rel_script)] + list(args or [])

    def _run(self, cmd: List[str], timeout: int, job: str, action: str) -> Dict:
        if self.dry_run:
            rec = {"ok": True, "rc": 0, "seconds": 0.0, "tail": "dry_run", "stdout": "", "stderr": ""}
            self._log(job, action, True, 0.0, "DRY-RUN: " + " ".join(cmd))
            return rec
        res = self.runner(cmd, timeout=timeout, cwd=self.root)
        self._log(job, action, bool(res.get("ok")), float(res.get("seconds", 0) or 0),
                  str(res.get("tail", "")))
        return res

    def _mark_dirty(self, reason: str, force: bool = False) -> None:
        pub = self._j("publish")
        if not pub.get("dirty"):
            pub["dirty_since"] = _iso(self.now)
        pub["dirty"] = True
        pub["dirty_reason"] = reason
        if force:
            pub["force"] = True
        if self.dry_run:
            self._log("publish", "mark_dirty", True, 0.0,
                      f"reason={reason} force={bool(force)}")

    # ---------- 市场状态与文件读取
    def _market_state(self) -> Tuple[dict, dict]:
        if self._market_cache is not None:
            return self._market_cache
        if self.market_state_provider is not None:
            self._market_cache = self.market_state_provider(self.now)
            return self._market_cache
        import realtime_r8 as R  # lazy import（较重的数据加载只发生一次）
        st = R.resolve_r8_state(self.now)
        phase = R.resolve_phase_r8(self.now, st)
        self._market_cache = (st, phase)
        return self._market_cache

    def _nav_status(self) -> dict:
        return _read_json(self.out / "nav_status.json") or {}

    def _live_rows(self) -> List[Dict]:
        return _csv_live_rows(self.out / "predictions_ledger.csv")

    def _eod_path(self, d: str) -> Path:
        return self.rt / f"eod_{str(d).replace('-', '')}.json"

    def _heartbeat(self) -> Tuple[bool, Optional[dict], Optional[float]]:
        p = self.rt / "server_heartbeat.json"
        hb = _read_json(p)
        if not hb:
            return False, None, None
        ts = _parse_iso(hb.get("ts"))
        if ts is None:
            return False, hb, None
        age = (self.now - ts).total_seconds()
        fresh = age <= float(self.cfg.get("server_heartbeat_stale_sec", 90))
        return fresh, hb, age

    def _live_file_info(self, st: dict, phase: dict) -> Tuple[bool, str, Optional[dict], Optional[datetime]]:
        data = _read_json(self.rt / "live_now.json")
        ok, reason = validate_live_now(data, self.now, st, phase)
        if not ok:
            return False, reason, data, None
        gen = _parse_iso(data.get("generated_at"))
        return True, "", data, gen

    def _active_new_funds(self) -> List:
        """active 新产品（不含 012920）；测试/空目录下返回空列表。"""
        try:
            from fundcore.registry import get_registry
            reg = get_registry(root=self.root)
            return [ctx for ctx in reg.values()
                    if ctx.code != "012920" and ctx.spec.get("lifecycle", {}).get("status") == "active"]
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError):
            return []

    def _inspect_new_fund(self, ctx) -> dict:
        from fundcore import realtime_refresh as RR
        fund = {"code": ctx.code, "name": ctx.short_name, "kind": "v3", "ctx": ctx}
        try:
            exp = RR.expected_state(fund, self.now)
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError) as e:
            return {"code": ctx.code, "valid": False, "reason": f"expected_state_failed:{type(e).__name__}: {e}",
                    "age_sec": None, "generated_at": None, "data": None}
        item = RR.inspect_fund(self.root, fund, self.now, expected=exp)
        data = item.pop("_data", None)
        item["data"] = data
        return item

    def _inspect_all_funds(self, st: dict, phase: dict) -> Dict[str, dict]:
        """逐基金校验 live_now：012920 沿用原 validate_live_now，新基金用统一校验。"""
        out: Dict[str, dict] = {}
        data = _read_json(self.rt / "live_now.json")
        ok, reason = validate_live_now(data, self.now, st, phase)
        gen = _parse_iso(data.get("generated_at")) if isinstance(data, dict) else None
        out["012920"] = {
            "code": "012920", "valid": bool(ok), "reason": reason, "generated_at": data.get("generated_at") if isinstance(data, dict) else None,
            "age_sec": round(max(0.0, (self.now - gen).total_seconds()), 1) if gen else None,
            "data": data,
        }
        if ok and isinstance(data, dict):
            from fundcore import realtime_refresh as RR
            facts = RR.snapshot_facts(data)
            out["012920"].update({k: facts.get(k) for k in ("valuation_date", "target_date", "ref_date", "phase",
                                                            "champion", "main_pct", "est_nav_main", "quality")})
        for ctx in self._active_new_funds():
            out[ctx.code] = self._inspect_new_fund(ctx)
        return out

    def _refresh_summary(self, name: str = "realtime_refresh_summary.json") -> Optional[dict]:
        return _read_json(self.out / "common" / name)

    def _live_retry(self, job: dict, error: str) -> None:
        job["retries"] = int(job.get("retries", 0) or 0) + 1
        job["last_error"] = str(error)[:500]
        backoffs = self.cfg.get("live_fail_retry_sec", [120, 300, 600])
        idx = min(int(job["retries"]) - 1, len(backoffs) - 1)
        job["next_attempt_at"] = _iso(self.now + timedelta(seconds=int(backoffs[idx])))
        job["degraded"] = int(job["retries"]) >= 3
        job["last_phase"] = job.get("last_phase") if job.get("last_phase") else None
        self._save_state()

    # ---------- 任务：nav_status
    def job_nav_status(self) -> None:
        if self.only and self.only != "nav_status":
            return
        ns = self._nav_status()
        rows = self._live_rows()
        latest_target = str(rows[-1].get("valuation_date"))[:10] if rows else None
        need = (not ns) or ("expected_disclosure_date" not in ns) or (latest_target and ns.get("valuation_date") != latest_target)
        if not need and self.only != "nav_status":
            return
        res = self._run(self._cmd("src/nav_status.py"), int(self.cfg.get("job_timeouts_sec", {}).get("nav_status", 60)),
                        "nav_status", "run")
        job = self._j("nav_status")
        job["last_attempt"] = _iso(self.now)
        if res.get("ok"):
            job.update({"last_success": _iso(self.now), "last_error": None, "retries": 0})
        else:
            job["retries"] = int(job.get("retries", 0) or 0) + 1
            job["last_error"] = str(res.get("tail", ""))[:500]
        self._save_state()

    # ---------- 任务：nav_watch
    def job_nav_watch(self) -> None:
        if self.only and self.only != "nav_watch":
            return
        rows = self._live_rows()
        if not rows:
            return
        latest = rows[-1]
        if str(latest.get("status")) != "pending":
            return
        target = str(latest.get("valuation_date"))[:10]
        ns = self._nav_status()
        if ns.get("valuation_date") != target:
            return
        next_retry = _parse_iso(ns.get("next_retry_at"))
        job = self._j("nav_watch")
        next_attempt = _parse_iso(job.get("next_attempt_at"))
        if ns.get("status") in ("published", "blocked"):
            return
        if ns.get("status") == "fetch_error":
            # 抓取失败走调度器自己的 5 分钟短退避；不被 nav_status 的 30 分钟 next_retry 挡住
            if next_attempt and self.now < next_attempt:
                return
        else:
            if next_retry and self.now < next_retry:
                return
            if next_attempt and self.now < next_attempt:
                return

        before = _last_csv_line(self.root / "data" / "nav.csv")
        tmo = int(self.cfg.get("job_timeouts_sec", {}).get("nav_watch", 600))
        res = self._run(self._cmd("src/fetch_data.py", ["--nav-only"]), tmo, "nav_watch", "fetch_nav")
        job["last_check"] = _iso(self.now)
        job["last_target"] = target
        if not res.get("ok"):
            job["retries"] = int(job.get("retries", 0) or 0) + 1
            job["last_error"] = str(res.get("tail", ""))[:500]
            # nav 抓取网络失败 -> fetch_error（保留上次可用 nav，不把缺失当 0）
            self._run(self._cmd("src/nav_status.py", ["--fetch-error", str(res.get("tail", ""))[:180]]),
                      int(self.cfg.get("job_timeouts_sec", {}).get("nav_status", 60)),
                      "nav_status", "mark_fetch_error")
            job["next_attempt_at"] = _iso(self.now + timedelta(minutes=5))
            self._save_state()
            return

        after = _last_csv_line(self.root / "data" / "nav.csv")
        nav_changed = before != after and after != ""
        if nav_changed:
            steps = [
                ("src/daily_agent.py", ["learn"], "daily_learn"),
                ("src/ledger.py", ["learn"], "ledger_learn"),
                ("src/nav_status.py", [], "nav_status"),
                ("src/build_site_data.py", [], "build_site_data"),
                ("src/build_site.py", [], "build_site"),
            ]
            for script, args, act in steps:
                r = self._run(self._cmd(script, args), tmo, "nav_watch", act)
                if not r.get("ok"):
                    job["retries"] = int(job.get("retries", 0) or 0) + 1
                    job["last_error"] = f"{act}: {str(r.get('tail', ''))[:400]}"
                    job["next_attempt_at"] = _iso(self.now + timedelta(minutes=5))
                    self._save_state()
                    return
            job.update({"last_success": _iso(self.now), "retries": 0, "last_error": None,
                        "next_attempt_at": None, "last_nav_date": after.split(",")[0]})
            job["last_event"] = "nav_backfilled"
            self._mark_dirty("nav_backfilled", force=True)
        else:
            # 未到披露：只刷新状态/next_retry，不重建站点、不发布
            r = self._run(self._cmd("src/nav_status.py"), tmo, "nav_watch", "nav_status")
            if r.get("ok"):
                job.update({"last_attempt": _iso(self.now), "last_error": None})
                job["retries"] = 0
                job["next_attempt_at"] = None
            else:
                job["retries"] = int(job.get("retries", 0) or 0) + 1
                job["last_error"] = str(r.get("tail", ""))[:500]
        self._save_state()

    # ---------- 任务：eod_watch
    def _eod_missing(self, target_date: str, new_funds: List) -> List[str]:
        missing = []
        if not self._eod_path(target_date).exists():
            missing.append("012920")
        for ctx in new_funds:
            p = self.root / "output" / "funds" / ctx.code / "realtime" / f"eod_{target_date.replace('-', '')}.json"
            if not p.exists():
                missing.append(ctx.code)
        return missing

    def job_eod_watch(self) -> None:
        if self.only and self.only != "eod_watch":
            return
        st, phase = self._market_state()
        P = str(st.get("ref_date") or "")
        if not P:
            return
        new_funds = self._active_new_funds()
        missing = self._eod_missing(P, new_funds)
        if not missing:
            return
        try:
            import realtime_r8 as R
            complete = R.eod_complete(P, self.now)
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError):
            complete = False
        if not complete:
            return
        job = self._j("eod_watch")
        next_attempt = _parse_iso(job.get("next_attempt_at"))
        if next_attempt and self.now < next_attempt:
            return
        if new_funds:
            cmd = self._cmd("src/refresh_all_realtime.py", ["--eod", P])
            action = "freeze_eod_all"
        else:
            cmd = self._cmd("src/realtime_estimator.py", ["--once"])
            action = "freeze_eod"
        res = self._run(cmd, int(self.cfg.get("job_timeouts_sec", {}).get("eod_watch", 420)),
                        "eod_watch", action)
        job["last_attempt"] = _iso(self.now)
        missing_after = self._eod_missing(P, new_funds)
        summary = self._refresh_summary("eod_refresh_summary.json") if new_funds else None
        if not res.get("ok") or missing_after or (summary is not None and not summary.get("all_ok")):
            job["retries"] = int(job.get("retries", 0) or 0) + 1
            detail = str(res.get("tail", ""))[:350] or "eod file missing after freeze"
            if summary is not None and summary.get("errors"):
                detail = json.dumps(summary.get("errors"), ensure_ascii=False)[:450]
            job["last_error"] = detail
            job["last_missing"] = missing_after
            job["next_attempt_at"] = _iso(self.now + timedelta(seconds=int(self.cfg.get("eod_retry_sec", 300))))
            self._save_state()
            return
        job.update({"last_date": P, "last_success": _iso(self.now), "retries": 0,
                    "last_error": None, "next_attempt_at": None, "last_missing": []})
        if summary is not None:
            job["funds"] = {c: {k: v.get(k) for k in ("ok", "existed", "refreshed", "eod_path", "error")}
                            for c, v in (summary.get("funds") or {}).items()}
        # 重建页面以嵌入新的实时/上日收盘快照（不重跑 site_data；早间预测会使用 EOD）
        r = self._run(self._cmd("src/build_site.py"),
                      int(self.cfg.get("job_timeouts_sec", {}).get("build_site", 180)),
                      "eod_watch", "build_site")
        if r.get("ok"):
            self._mark_dirty("eod_frozen", force=True)
        else:
            pub = self._j("publish")
            pub["needs_rebuild"] = True
            self._mark_dirty("eod_frozen", force=True)
            pub["last_error"] = "build_site_failed: " + str(r.get("tail", ""))[:300]
        self._save_state()

    # ---------- 任务：morning_daily
    def job_morning_daily(self) -> None:
        if self.only and self.only != "morning_daily":
            return
        window = self.cfg.get("morning_window", ["08:30", "10:30"])
        if not _within(self.now, (window[0], window[1])) and self.only != "morning_daily":
            return
        try:
            import daily_agent as DA
            target = DA.default_target()
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError) as e:
            self._log("morning_daily", "precheck", False, 0.0, f"default_target failed: {e}")
            return
        feat_last = _features_last_date(self.root / "data" / "features.csv")
        job = self._j("morning_daily")
        live_rows = self._live_rows()
        predicted_dates = {str(r.get("valuation_date"))[:10] for r in live_rows}
        if target in predicted_dates:
            # 该目标日已登记（pending/backfilled），不重复跑；保留成功标记
            if job.get("last_target") != target:
                job.update({"last_target": target, "last_status": "already_predicted",
                            "last_seen_at": _iso(self.now)})
            return
        if feat_last and target <= feat_last:
            return
        if job.get("last_target") == target and job.get("last_status") == "done":
            return
        eod = self._eod_path(target)
        if not eod.exists():
            # EOD 门控：缺失则等待，不发布旧 G4
            prev_status = job.get("last_status")
            job.update({"last_target": target, "last_status": "wait_eod",
                        "last_error": f"EOD missing: {eod.name}",
                        "last_attempt": _iso(self.now)})
            if prev_status != "wait_eod" or job.get("last_wait_log_date") != self.now.date().isoformat():
                job["last_wait_log_date"] = self.now.date().isoformat()
                self._log("morning_daily", "wait_eod", False, 0.0,
                          f"target={target} 等待 EOD 冻结（不生成/不发布旧 G4）")
                self._save_state()
            return
        next_attempt = _parse_iso(job.get("next_attempt_at"))
        if next_attempt and self.now < next_attempt:
            return
        max_retries = int(self.cfg.get("morning_max_retries", 5))
        if int(job.get("retries", 0) or 0) >= max_retries and job.get("last_target") == target:
            return
        res = self._run(self._cmd("src/run_daily.py", ["--force", "--require-eod"]),
                        int(self.cfg.get("job_timeouts_sec", {}).get("morning_daily", 900)),
                        "morning_daily", "run_daily_require_eod")
        job["last_attempt"] = _iso(self.now)
        # 校验台账是否出现 target 的 live 行
        after_rows = self._live_rows()
        has_target = any(str(r.get("valuation_date"))[:10] == target for r in after_rows)
        if res.get("ok") and has_target:
            job.update({"last_target": target, "last_success": _iso(self.now), "retries": 0,
                        "last_error": None, "last_status": "done", "next_attempt_at": None})
            self._mark_dirty("morning_daily", force=True)
        else:
            job["retries"] = int(job.get("retries", 0) or 0) + 1
            job["last_target"] = target
            job["last_status"] = "failed"
            job["last_error"] = (str(res.get("tail", ""))[:500] if not res.get("ok")
                                 else "run_daily 返回成功但台账未出现目标日 live 行")
            job["next_attempt_at"] = _iso(self.now + timedelta(seconds=int(self.cfg.get("morning_retry_sec", 900))))
        self._save_state()

    # ---------- 任务：realtime_tick（今日实时刷新与兜底，全基金）
    def job_realtime_tick(self) -> None:
        if self.only and self.only != "realtime_tick":
            return
        st, phase = self._market_state()
        job = self._j("realtime_tick")
        fresh_hb, hb, hb_age = self._heartbeat()
        job["last_checked_at"] = _iso(self.now)
        # 全休死区（phase=closed 且无任何活跃市场）：不要求刷新，不重复失败/降级；
        # 保留上次成功快照与错误历史，等下一交易/延长时段再恢复刷新。
        if str(phase.get("phase") or "") == "closed" and not (phase.get("active_markets") or []):
            job["skipped_reason"] = "market_closed_no_refresh"
            job["next_attempt_at"] = None
            self._save_state()
            return
        new_funds = self._active_new_funds()
        summary_fresh = False
        if fresh_hb and new_funds:
            sm = self._refresh_summary("realtime_refresh_summary.json") or {}
            fin = _parse_iso(sm.get("finished_at"))
            stale_sec = float(self.cfg.get("server_heartbeat_stale_sec", 90))
            summary_fresh = bool(sm.get("all_ok") and fin and (self.now - fin).total_seconds() <= stale_sec)
        if fresh_hb and (not new_funds or summary_fresh):
            # 实时服务存活（<90s 心跳），且同轮摘要覆盖全部基金：调度器跳过避免双写
            job["skipped_reason"] = "server_heartbeat_fresh"
            job["heartbeat_age_sec"] = round(hb_age, 1) if hb_age is not None else None
            self._save_state()
            return
        job["skipped_reason"] = None
        mode = str(self.cfg.get("mode", "static_publish"))
        failover = False
        if mode == "live_server" and self.only != "realtime_tick":
            # 服务心跳丢失 -> 自动切静态兜底（全基金刷新 + build_site + publish）
            failover = True
            if job.get("failover_static") is not True:
                self._log("realtime_tick", "static_failover", True, 0.0,
                          f"realtime_server heartbeat missing/stale={hb_age}")
            job["failover_static"] = True
        elif mode == "live_server" and self.only == "realtime_tick":
            failover = True
            job["failover_static"] = True

        checks = self._inspect_all_funds(st, phase)
        legacy = checks.get("012920") or {}
        ok_live = bool(legacy.get("valid"))
        invalid_reason = legacy.get("reason")
        gen = _parse_iso(legacy.get("generated_at"))
        invalid_codes = [c for c, x in checks.items() if not x.get("valid")]
        ages = [x.get("age_sec") for x in checks.values() if x.get("age_sec") is not None]
        interval = live_interval(self.cfg, st, phase)
        sig = phase_signature(st, phase)
        prev_sig = job.get("last_phase_sig")
        transition = (prev_sig != sig)
        last_success = _parse_iso(job.get("last_success"))
        next_attempt = _parse_iso(job.get("next_attempt_at"))
        if next_attempt and self.now < next_attempt:
            return
        due = False
        why = ""
        if invalid_codes:
            due = True
            if transition and "012920" in invalid_codes:
                why = "phase_transition"
            else:
                c0 = invalid_codes[0]
                why = f"invalid:{c0}({checks[c0].get('reason')})"
        elif transition:
            due, why = True, "phase_transition"
        elif last_success is None:
            due, why = True, "no_last_success"
        elif any(a is not None and a >= interval for a in ages):
            due, why = True, f"interval>={interval}s"
        elif (self.now - last_success).total_seconds() >= interval:
            due, why = True, f"interval>={interval}s"
        if not due:
            return

        if new_funds:
            cmd = self._cmd("src/refresh_all_realtime.py", ["--once"])
            action = "refresh_all_funds"
        else:
            cmd = self._cmd("src/realtime_estimator.py", ["--once"])
            action = "estimator_once"
        res = self._run(cmd, int(self.cfg.get("job_timeouts_sec", {}).get("realtime_tick", 480)),
                        "realtime_tick", action)
        job["last_attempt"] = _iso(self.now)

        summary = self._refresh_summary("realtime_refresh_summary.json") if new_funds else None
        summary_ok = True
        summary_error = ""
        if new_funds:
            if summary is None:
                summary_ok = False
                summary_error = "realtime_refresh_summary.json missing"
            elif not summary.get("all_ok"):
                summary_ok = False
                summary_error = json.dumps(summary.get("errors") or [], ensure_ascii=False)[:450]
            else:
                expected_codes = {"012920"} | {ctx.code for ctx in new_funds}
                got = set((summary.get("funds") or {}).keys())
                if expected_codes - got:
                    summary_ok = False
                    summary_error = f"summary missing funds: {sorted(expected_codes - got)}"
        if summary is not None and isinstance(summary.get("funds"), dict):
            job["funds"] = {c: {k: v.get(k) for k in ("ok", "refreshed", "kept_last", "generated_at",
                                                       "valuation_date", "champion", "main_pct", "est_nav_main", "quality", "error")}
                            for c, v in summary["funds"].items()}
        if not res.get("ok") or not summary_ok:
            self._live_retry(job, summary_error if new_funds and summary_error else str(res.get("tail", ""))[:350])
            job["last_phase"] = phase.get("phase")
            self._save_state()
            return

        # 调度侧复核全部基金的新快照（逐基金校验，避免单只失败被均值掩盖）
        checks2 = self._inspect_all_funds(st, phase)
        invalid2 = [c for c, x in checks2.items() if not x.get("valid")]
        if invalid2:
            c0 = invalid2[0]
            self._live_retry(job, f"new snapshot invalid: {c0}: {checks2[c0].get('reason')}")
            job["last_phase"] = phase.get("phase")
            self._save_state()
            return
        legacy2 = checks2.get("012920") or {}
        data2 = legacy2.get("data") or {}
        gen2 = _parse_iso(legacy2.get("generated_at"))
        fund_states = {
            c: {k: x.get(k) for k in ("valid", "generated_at", "age_sec", "valuation_date", "target_date",
                                      "phase", "champion", "main_pct", "est_nav_main", "quality", "reason")}
            for c, x in checks2.items()
        }

        # 更新页面内嵌 RT 快照（一次构建内嵌全部基金）
        rb = self._run(self._cmd("src/build_site.py"),
                       int(self.cfg.get("job_timeouts_sec", {}).get("build_site", 180)),
                       "realtime_tick", "build_site")
        job.update({
            "last_success": _iso(self.now), "last_phase_sig": sig,
            "last_phase": phase.get("phase"), "last_interval_sec": interval,
            "last_valuation_date": data2.get("valuation_date"),
            "last_snapshot_gen": data2.get("generated_at"),
            "last_snapshot_age_sec": round((self.now - gen2).total_seconds(), 1) if gen2 else None,
            "retries": 0, "last_error": None, "degraded": False,
            "next_attempt_at": None, "last_due_reason": why,
            "funds": fund_states, "all_ok": True,
            "ok_count": len(checks2), "total": len(checks2),
            "refresh_mode": "all_funds" if new_funds else "legacy_only",
        })
        if rb.get("ok"):
            self._mark_dirty("realtime_tick", force=bool(transition or failover))
        else:
            job["build_error"] = str(rb.get("tail", ""))[:400]
            pub = self._j("publish")
            pub["needs_rebuild"] = True
            self._mark_dirty("realtime_tick", force=bool(transition or failover))
        self._save_state()

    # ---------- 任务：周/月/自愈
    def _calendar_due(self, key: str, weekdays: Optional[List[int]] = None,
                      time_s: Optional[str] = None, day_of_month_last: bool = False) -> bool:
        job = self._j(key)
        today = self.now.date().isoformat()
        if job.get("last_date") == today:
            return False
        if day_of_month_last:
            nxt = self.now.date() + timedelta(days=1)
            if nxt.month == self.now.date().month:
                return False
        if weekdays is not None and self.now.weekday() not in weekdays:
            return False
        if time_s and self.now.time() < _clock(time_s):
            return False
        return True

    def job_weekly_review(self) -> None:
        if self.only and self.only != "weekly_review":
            return
        # 周五 17:30 触发；若周五（或最近交易日）为节假日，仍在本周五收盘后归档，
        # 归档日期取本周（周一至周五）中/港/美任一市场最后开市的交易日。
        job = self._j("weekly_review")
        today = self.now.date()
        if job.get("last_date") == today.isoformat():
            return
        if today.weekday() != 4 or self.now.time() < _clock("17:30"):
            return
        target = _last_trading_day_of_week(today)
        if target is None:
            return
        next_attempt = _parse_iso(job.get("next_attempt_at"))
        if next_attempt and self.now < next_attempt:
            return
        job["last_attempt"] = _iso(self.now)
        job["target_trading_day"] = target.isoformat()
        tmo = int(self.cfg.get("job_timeouts_sec", {}).get("weekly_review", 900))
        r = self._run(self._cmd("src/gn_governance.py"), tmo, "weekly_review", "governance_weekly")
        if r.get("ok"):
            dst_dir = self.out / "weekly"
            dst = dst_dir / f"weekly_review_{target.strftime('%Y%m%d')}.md"
            try:
                srcs = sorted(self.out.glob("weekly_review_*.md"), key=lambda p: p.stat().st_mtime, reverse=True)
                src = srcs[0] if srcs else None
                if src is not None and src.exists():
                    dst_dir.mkdir(parents=True, exist_ok=True)
                    if src.resolve() != dst.resolve():
                        dst.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
                else:
                    r = dict(r, ok=False, tail="weekly review source file missing")
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError) as e:
                r = dict(r, ok=False, tail=f"archive failed: {e}")
        if r.get("ok"):
            job.update({"last_date": today.isoformat(), "last_success": _iso(self.now),
                        "retries": 0, "last_error": None, "archive_path": str(dst) if r.get("ok") else None})
            self._mark_dirty("weekly_review", force=True)
        else:
            job["retries"] = int(job.get("retries", 0) or 0) + 1
            job["last_error"] = str(r.get("tail", ""))[:500]
            job["next_attempt_at"] = _iso(self.now + timedelta(hours=1))
        self._save_state()

    def _generate_monthly_archive(self) -> Path:
        month = self.now.strftime("%Y-%m")
        lines = [f"# 012920 月度归档 · {month}", "",
                 f"生成时间：{_iso(self.now)}", ""]
        rows = self._live_rows()
        last = rows[-1] if rows else None
        if last:
            lines.append(f"- 最新 live 台账：{last.get('valuation_date')} / {last.get('status')} / "
                         f"G4 {last.get('g4_calib')}% / 主推 {last.get('pred_main')}%")
        try:
            import pandas as pd
            mae = pd.read_csv(self.out / "monthly_mae.csv")
            if "month" in mae.columns:
                lines += ["", "## 月度 MAE", "", mae.tail(3).to_markdown(index=False) if hasattr(mae, "to_markdown") else mae.tail(3).to_string(index=False)]
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError):
            pass
        dst = self.out / f"monthly_archive_{self.now.strftime('%Y%m')}.md"
        dst.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return dst

    def job_monthly_archive(self) -> None:
        if self.only and self.only != "monthly_archive":
            return
        if not self._calendar_due("monthly_archive", time_s="18:00", day_of_month_last=True):
            return
        job = self._j("monthly_archive")
        next_attempt = _parse_iso(job.get("next_attempt_at"))
        if next_attempt and self.now < next_attempt:
            return
        try:
            if not self.dry_run:
                dst = self._generate_monthly_archive()
                detail = dst.name
            else:
                detail = "DRY-RUN monthly archive"
            self._log("monthly_archive", "generate", True, 0.0, detail)
            job.update({"last_date": self.now.date().isoformat(), "last_success": _iso(self.now),
                        "retries": 0, "last_error": None})
            self._mark_dirty("monthly_archive", force=False)
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError) as e:
            job["retries"] = int(job.get("retries", 0) or 0) + 1
            job["last_error"] = f"{type(e).__name__}: {e}"
            self._log("monthly_archive", "generate", False, 0.0, job["last_error"])
        self._save_state()

    def job_heal_refresh(self) -> None:
        if self.only and self.only != "heal_refresh":
            return
        if not self._calendar_due("heal_refresh", weekdays=[6], time_s="06:00"):
            return
        job = self._j("heal_refresh")
        next_attempt = _parse_iso(job.get("next_attempt_at"))
        if next_attempt and self.now < next_attempt:
            return
        job["last_attempt"] = _iso(self.now)
        tmo = int(self.cfg.get("job_timeouts_sec", {}).get("heal_refresh", 1800))
        r1 = self._run(self._cmd("src/fetch_data.py", ["--force"]), tmo, "heal_refresh", "fetch_force")
        if r1.get("ok"):
            r2 = self._run(self._cmd("src/run_daily.py", ["--force", "--require-eod"]), tmo, "heal_refresh", "run_daily_force")
        else:
            r2 = {"ok": False, "tail": "skipped due fetch failure"}
        if r1.get("ok") and r2.get("ok"):
            job.update({"last_date": self.now.date().isoformat(), "last_success": _iso(self.now),
                        "retries": 0, "last_error": None, "next_attempt_at": None})
            self._mark_dirty("heal_refresh", force=True)
        else:
            job["retries"] = int(job.get("retries", 0) or 0) + 1
            job["last_error"] = (str(r1.get("tail", ""))[:250] if not r1.get("ok") else str(r2.get("tail", ""))[:400])
            job["next_attempt_at"] = _iso(self.now + timedelta(minutes=30))
        self._save_state()

    # ---------- 任务：publish
    def job_publish(self) -> None:
        if self.only and self.only != "publish":
            return
        pub = self._j("publish")
        mode = str(self.cfg.get("mode", "static_publish"))
        rt_job = self._j("realtime_tick")
        fallback_publish = bool(rt_job.get("failover_static"))
        if mode == "live_server" and not fallback_publish:
            return
        html = self.root / "valuation-console.html"
        if not html.exists():
            return
        hash_file = self.out / "site_hash.txt"
        site_hash = ""
        try:
            site_hash = hash_file.read_text(encoding="utf-8").strip()
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError):
            site_hash = ""
        last_success = _parse_iso(pub.get("last_success"))
        elapsed = (self.now - last_success).total_seconds() if last_success else None
        min_iv = int(self.cfg.get("publish_min_interval_sec", 300))
        force_iv = int(self.cfg.get("publish_force_refresh_sec", 1800))
        dirty = bool(pub.get("dirty"))
        force = bool(pub.get("force"))
        # 无变化且未到 30 分钟：清 dirty 等待维护发布
        if dirty and not force and site_hash and site_hash == pub.get("last_hash") and elapsed is not None and elapsed < force_iv:
            pub["dirty"] = False
            pub["dirty_since"] = None
            self._save_state()
            return
        due = dirty or force or (last_success is not None and elapsed is not None and elapsed >= force_iv)
        if not due:
            return
        next_attempt = _parse_iso(pub.get("next_attempt_at"))
        if next_attempt and self.now < next_attempt:
            return
        if not force and elapsed is not None and elapsed < min_iv and not (elapsed >= force_iv):
            return
        tmo = int(self.cfg.get("job_timeouts_sec", {}).get("publish", 180))
        if pub.get("needs_rebuild"):
            rb = self._run(self._cmd("src/build_site.py"),
                           int(self.cfg.get("job_timeouts_sec", {}).get("build_site", 180)),
                           "publish", "rebuild_site")
            if not rb.get("ok"):
                self._publish_failed(pub, "rebuild_site_failed: " + str(rb.get("tail", ""))[:400])
                self._save_state()
                return
            pub["needs_rebuild"] = False
            try:
                site_hash = hash_file.read_text(encoding="utf-8").strip()
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError):
                pass
        publisher = (os.environ.get("FV_PUBLISHER") or self.cfg.get("publisher") or "auto").strip().lower()
        pub["publisher"] = publisher
        if publisher == "none":
            pub.update({"last_attempt": _iso(self.now), "dirty": False, "dirty_since": None,
                        "force": False, "last_error": None, "next_attempt_at": None,
                        "skipped_reason": "publisher=none"})
            self._save_state()
            return
        lark = (os.environ.get(self.cfg.get("lark_cli_env", "FV_LARK_CLI"))
                or self.cfg.get("lark_cli") or shutil.which("lark-cli") or "lark-cli")
        app_env = self.cfg.get("publish_app_id_env", "FV_APP_ID")
        app_id = os.environ.get(app_env) or self.cfg.get("app_id", "app_17n0gknder1")
        cmd = [lark, "html", "+publish", "--file-path", str(html), "--app-id", app_id, "--as", "user"]
        res = self._run(cmd, tmo, "publish", "publish_app")
        ok = bool(res.get("ok"))
        if ok:
            out = str(res.get("stdout") or "")
            for line in reversed(out.strip().splitlines()):
                try:
                    j = json.loads(line)
                    if isinstance(j, dict) and j.get("ok") is False:
                        ok = False
                        break
                except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError):
                    continue
        if ok:
            pub.update({"last_success": _iso(self.now), "last_hash": site_hash or pub.get("last_hash"),
                        "dirty": False, "dirty_since": None, "force": False, "retries": 0,
                        "last_error": None, "next_attempt_at": None})
        else:
            self._publish_failed(pub, str(res.get("tail", ""))[:500] or "publish failed")
        self._save_state()

    def _publish_failed(self, pub: dict, error: str) -> None:
        pub["retries"] = int(pub.get("retries", 0) or 0) + 1
        pub["last_error"] = error
        backoffs = self.cfg.get("publish_retry_backoff_sec", [60, 120, 240])
        idx = min(int(pub["retries"]) - 1, len(backoffs) - 1)
        pub["next_attempt_at"] = _iso(self.now + timedelta(seconds=int(backoffs[idx])))
        # 发布失败不撤 dirty，下次重发；不把数据任务标记失败
        try:
            record_failure("publish", error, root=self.root, run_id=os.environ.get("FV_RUN_ID"))
        except Exception as exc:  # 失败记录本身不得阻断调度
            LOG.warning("record publish failure failed: %s", exc)

    # ---------- 主流程
    def run(self) -> List[Dict]:
        lock = SchedulerLock(self.lock_path, self.now)
        if not self.dry_run and not lock.acquire():
            return [{"ts": _iso(self.now), "job": "scheduler", "action": "lock_busy", "ok": True,
                     "seconds": 0.0, "detail": "another tick is running", "snapshot_id": None}]
        if self.dry_run:
            self.actions.append({"ts": _iso(self.now), "job": "scheduler", "action": "dry_run_tick",
                                 "ok": True, "seconds": 0.0, "detail": "", "snapshot_id": None})
        try:
            if self.only == "build_site":
                r = self._run(self._cmd("src/build_site.py"),
                              int(self.cfg.get("job_timeouts_sec", {}).get("build_site", 180)),
                              "build_site", "build")
                self._log("build_site", "build", bool(r.get("ok")), float(r.get("seconds", 0) or 0),
                          str(r.get("tail", ""))[:400])
                publisher = (os.environ.get("FV_PUBLISHER") or self.cfg.get("publisher") or "auto").strip().lower()
                pub = self._j("publish")
                pub["publisher"] = publisher
                if publisher == "none":
                    pub.update({"last_attempt": _iso(self.now), "skipped_reason": "publisher=none",
                                "last_error": None, "next_attempt_at": None})
                self._save_state()
                return self.actions
            jobs = [self.job_nav_status, self.job_nav_watch, self.job_eod_watch,
                    self.job_morning_daily, self.job_realtime_tick,
                    self.job_weekly_review, self.job_monthly_archive, self.job_heal_refresh,
                    self.job_publish]
            for fn in jobs:
                try:
                    fn()
                except Exception as e:
                    # 单个任务异常不影响其他任务；写日志但不改坏状态（边界宽捕获，带堆栈）
                    LOG.exception("job %s crashed", fn.__name__)
                    self._log(fn.__name__, "exception", False, 0.0, f"{type(e).__name__}: {e}")
            self._save_state()
            return self.actions
        finally:
            if not self.dry_run:
                lock.release()


def main(argv=None) -> int:
    configure_logging(ROOT, "schedule_tick", run_id=os.environ.get("FV_RUN_ID"))
    ap = argparse.ArgumentParser(description="V0.9.0 定时任务调度 tick（单一时钟 + 到期判定）")
    ap.add_argument("--now", default=None, help="调试/测试用 ISO 时间（默认当前北京时间）")
    ap.add_argument("--config", default="", help="调度配置路径（默认 config/scheduler.json）")
    ap.add_argument("--dry-run", action="store_true", help="只计算并打印到期动作，不执行/不写状态")
    ap.add_argument("--only", default="", help="只运行某个任务（nav_status/nav_watch/eod_watch/morning_daily/realtime_tick/...）")
    a = ap.parse_args(argv)
    now = datetime.fromisoformat(a.now).astimezone(BJ) if a.now else now_bj()
    sched = Scheduler(config_path=Path(a.config) if a.config else None, now=now,
                      dry_run=a.dry_run, only=a.only or None)
    actions = sched.run()
    if a.dry_run:
        print(json.dumps({"now": _iso(now), "actions": actions}, ensure_ascii=False, indent=2))
    else:
        ran = [x for x in actions if x.get("action") not in ("lock_busy", "dry_run_tick")]
        if ran:
            print(json.dumps({"now": _iso(now), "actions": ran}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
