# -*- coding: utf-8 -*-
"""V0.9.0 调度与兜底逻辑测试：NAV 跨周末、EOD 门控、今日实时刷新/兜底、发布节流、锁与原子写。"""
import csv
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import nav_status as NS  # noqa: E402
import schedule_tick as ST  # noqa: E402
import build_site as BS  # noqa: E402
import realtime_estimator as E  # noqa: E402
import daily_agent as DA  # noqa: E402

BJ = ZoneInfo("Asia/Shanghai")


def dt(s):
    return datetime.fromisoformat(s).astimezone(BJ)


class FakeRunner:
    def __init__(self, handler=None):
        self.calls = []
        self.handler = handler or (lambda cmd, timeout, cwd: {"ok": True, "rc": 0, "seconds": 0.0, "tail": "ok", "stdout": "", "stderr": ""})

    def __call__(self, cmd, timeout=120, cwd=None):
        self.calls.append(list(cmd))
        res = self.handler(list(cmd), timeout, cwd)
        if res is None:
            res = {"ok": True, "rc": 0, "seconds": 0.0, "tail": "ok", "stdout": "", "stderr": ""}
        return res


def make_root(cfg_overrides=None):
    tmp = Path(tempfile.mkdtemp(prefix="r9_sched_"))
    (tmp / "config").mkdir(parents=True)
    (tmp / "output" / "realtime").mkdir(parents=True)
    (tmp / "data").mkdir(parents=True)
    cfg = json.loads((ROOT / "config" / "scheduler.json").read_text(encoding="utf-8"))
    if cfg_overrides:
        cfg.update(cfg_overrides)
    (tmp / "config" / "scheduler.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    return tmp


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def live_snapshot(now, vd="2026-12-31", td="2026-12-31", rd="2026-12-30", phase="live", g4=0.5):
    return {
        "valuation_date": vd, "target_date": td, "ref_date": rd, "phase": phase,
        "generated_at": now.isoformat(timespec="seconds"), "overall_quality": "good",
        "today_live": {"g4_pct": g4, "est_nav_g4": 3.2},
    }


class TestNavStatusR9(unittest.TestCase):
    def test_expected_disclosure_cross_holiday(self):
        self.assertEqual(NS.expected_disclosure_date("2026-12-31"), "2027-01-04")
        self.assertEqual(NS.expected_disclosure_date("2027-01-04"), "2027-01-05")

    def test_pending_before_expected_day_waits_until_e_1930(self):
        now = dt("2027-01-01T10:00:00+08:00")
        c = NS.classify_pending(now, "2026-12-31", "2026-12-30")
        self.assertEqual(c["status"], "overnight_wait")
        self.assertEqual(c["expected_disclosure_date"], "2027-01-04")
        self.assertEqual(NS.next_retry_for(c["status"], now, c["expected_disclosure_date"]),
                         "2027-01-04T19:30:00+08:00")

    def test_evening_poll_window_and_overnight(self):
        c = NS.classify_pending(dt("2027-01-04T20:05:00+08:00"), "2026-12-31", "2026-12-30")
        self.assertEqual(c["status"], "not_published_yet")
        self.assertEqual(NS.next_retry_for(c["status"], dt("2027-01-04T20:05:00+08:00"), "2027-01-04"),
                         "2027-01-04T20:35:00+08:00")
        c2 = NS.classify_pending(dt("2027-01-04T22:30:00+08:00"), "2026-12-31", "2026-12-30")
        self.assertEqual(c2["status"], "overnight_wait")
        self.assertEqual(NS.next_retry_for(c2["status"], dt("2027-01-04T22:30:00+08:00"), "2027-01-04"),
                         "2027-01-05T07:30:00+08:00")

    def test_next_day_morning_then_stale_anchor(self):
        morning = dt("2027-01-05T07:30:00+08:00")
        c = NS.classify_pending(morning, "2026-12-31", "2026-12-30")
        self.assertEqual(c["status"], "not_published_yet")
        self.assertEqual(c["reason"], "morning_retry")
        missed = dt("2027-01-05T08:30:00+08:00")
        c2 = NS.classify_pending(missed, "2026-12-31", "2026-12-30")
        self.assertEqual(c2["status"], "stale_anchor")
        nxt = NS.next_retry_for(c2["status"], missed, "2027-01-04")
        self.assertEqual(nxt, "2027-01-05T10:30:00+08:00")
        # 晚间恢复 30 分钟
        eve = dt("2027-01-05T21:00:00+08:00")
        self.assertEqual(NS.next_retry_for("stale_anchor", eve, "2027-01-04"), "2027-01-05T21:30:00+08:00")

    def test_gap3_blocked(self):
        c = NS.classify_pending(dt("2027-01-08T10:00:00+08:00"), "2027-01-06", "2026-12-30")
        self.assertEqual(c["status"], "blocked")
        self.assertEqual(c["reason"], "gap_ge_3_trading_days")

    def test_build_record_keeps_anchor_on_fetch_error(self):
        prev = {"valuation_date": "2026-12-31", "status": "not_published_yet", "retries": 2,
                "anchor_nav": 3.1786, "anchor_nav_date": "2026-12-30"}
        live = {"valuation_date": "2026-12-31", "status": "pending"}
        fresh = {"gate": "pass", "sources": [{"key": "nav", "gate": "pass"}]}
        rec = NS.build_record(dt("2027-01-01T10:00:00+08:00"), "2026-12-30", 3.1786, live, fresh, prev)
        self.assertEqual(rec["expected_disclosure_date"], "2027-01-04")
        self.assertEqual(rec["next_retry_at"], "2027-01-04T19:30:00+08:00")
        self.assertEqual(rec["anchor_nav_date"], "2026-12-30")


class TestEodGate(unittest.TestCase):
    def test_require_eod_missing_raises_before_fallback(self):
        tmp = Path(tempfile.mkdtemp(prefix="r9_eod_"))
        try:
            with mock.patch.object(DA, "OUT", tmp):
                with self.assertRaises(RuntimeError) as cm:
                    DA.predict_for_date("2099-01-01", verbose=False, require_eod=True)
                self.assertIn("EOD 未冻结", str(cm.exception))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_morning_daily_wait_eod_then_requires_eod(self):
        tmp = make_root()
        try:
            (tmp / "data" / "features.csv").write_text("date,x\n2026-12-30,1\n", encoding="utf-8")
            (tmp / "output" / "predictions_ledger.csv").write_text(
                "prediction_id,valuation_date,source,status\nP1,2026-12-30,live,backfilled\n", encoding="utf-8")
            fake = FakeRunner()
            with mock.patch.object(DA, "default_target", return_value="2026-12-31"):
                s = ST.Scheduler(root=tmp, now=dt("2027-01-01T08:30:00+08:00"), runner=fake,
                                 only="morning_daily",
                                 market_state_provider=lambda now: ({}, {}))
                s.run()
            st = json.loads((tmp / "output" / "scheduler_state.json").read_text(encoding="utf-8"))
            self.assertEqual(st["jobs"]["morning_daily"]["last_status"], "wait_eod")
            self.assertEqual(fake.calls, [])

            # EOD 已冻结 -> 执行 run_daily --force --require-eod，并在成功写台账后置发布脏标记
            write_json(tmp / "output" / "realtime" / "eod_20261231.json",
                       {"valuation_date": "2026-12-31", "g4_pct": -0.398})

            def handler(cmd, timeout, cwd):
                if "run_daily.py" in cmd[1]:
                    self.assertIn("--require-eod", cmd)
                    (tmp / "output" / "predictions_ledger.csv").write_text(
                        "prediction_id,valuation_date,source,status\nP1,2026-12-30,live,backfilled\n"
                        "LIVE-2026-12-31,2026-12-31,live,pending\n", encoding="utf-8")
                return {"ok": True, "rc": 0, "seconds": 0.0, "tail": "ok", "stdout": "", "stderr": ""}

            fake2 = FakeRunner(handler)
            with mock.patch.object(DA, "default_target", return_value="2026-12-31"):
                s2 = ST.Scheduler(root=tmp, now=dt("2027-01-01T08:45:00+08:00"), runner=fake2,
                                  only="morning_daily",
                                  market_state_provider=lambda now: ({}, {}))
                s2.run()
            st2 = json.loads((tmp / "output" / "scheduler_state.json").read_text(encoding="utf-8"))
            self.assertEqual(st2["jobs"]["morning_daily"]["last_status"], "done")
            self.assertTrue(st2["jobs"]["publish"]["dirty"])
            self.assertTrue(st2["jobs"]["publish"]["force"])
            self.assertTrue(any("run_daily.py" in c[1] for c in fake2.calls))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestLiveRefreshFallback(unittest.TestCase):
    def test_validate_live_snapshot_rejects_missing_and_mismatch(self):
        now = dt("2026-12-31T10:00:00+08:00")
        st = {"eval_date": "2026-12-31", "target_date": "2026-12-31", "ref_date": "2026-12-30", "us_ext_post": False}
        phase = {"phase": "live", "mode": "live", "is_live": True, "active_markets": ["CN"]}
        ok, why = ST.validate_live_now(None, now, st, phase)
        self.assertFalse(ok)
        ok, why = ST.validate_live_now({"valuation_date": "2026-12-31", "target_date": "2026-12-31",
                                        "phase": "closed", "generated_at": now.isoformat(),
                                        "today_live": {"g4_pct": 0.1, "est_nav_g4": 3.1}}, now, st, phase)
        self.assertFalse(ok)
        self.assertIn("phase_mismatch", why)
        bad = live_snapshot(now)
        bad["overall_quality"] = "bad"
        ok, why = ST.validate_live_now(bad, now, st, phase)
        self.assertFalse(ok)
        self.assertIn("quality_bad", why)
        self.assertTrue(ST.validate_live_now(live_snapshot(now), now, st, phase)[0])

    def test_live_interval_and_phase_transition(self):
        cfg = {"live_refresh_live_sec": 300, "live_refresh_ext_sec": 600, "live_refresh_idle_sec": 900}
        self.assertEqual(ST.live_interval(cfg, {}, {"phase": "live"}), 300)
        self.assertEqual(ST.live_interval(cfg, {"us_ext_post": True}, {"phase": "closed"}), 600)
        self.assertEqual(ST.live_interval(cfg, {}, {"phase": "closed"}), 900)
        s1 = {"eval_date": "2026-12-31", "target_date": "2026-12-31", "ref_date": "2026-12-30"}
        p1 = {"phase": "live", "mode": "live", "is_live": True, "active_markets": ["CN"]}
        p2 = {"phase": "live", "mode": "live", "is_live": True, "active_markets": ["US"]}
        self.assertNotEqual(ST.phase_signature(s1, p1), ST.phase_signature(s1, p2))

    def test_realtime_tick_runs_transition_skips_within_interval_and_heartbeat(self):
        tmp = make_root()
        try:
            now = dt("2026-12-31T10:00:00+08:00")
            st = {"eval_date": "2026-12-31", "target_date": "2026-12-31", "ref_date": "2026-12-30",
                  "us_ext_post": False, "today": "2026-12-31"}
            phase = {"phase": "live", "mode": "live", "is_live": True, "active_markets": ["CN"]}
            provider = lambda n: (st, phase)

            def handler(cmd, timeout, cwd):
                if "realtime_estimator.py" in cmd[1]:
                    write_json(tmp / "output" / "realtime" / "live_now.json",
                               live_snapshot(now, td="2026-12-31", rd="2026-12-30", phase="live"))
                elif "build_site.py" in cmd[1]:
                    (tmp / "output" / "site_hash.txt").write_text("h1\n", encoding="utf-8")
                return {"ok": True, "rc": 0, "seconds": 0.0, "tail": "ok", "stdout": "", "stderr": ""}

            fake = FakeRunner(handler)
            s = ST.Scheduler(root=tmp, now=now, runner=fake, only="realtime_tick", market_state_provider=provider)
            s.run()
            self.assertEqual(sum("realtime_estimator.py" in c[1] for c in fake.calls), 1)
            self.assertEqual(sum("build_site.py" in c[1] for c in fake.calls), 1)
            state1 = json.loads((tmp / "output" / "scheduler_state.json").read_text(encoding="utf-8"))
            self.assertEqual(state1["jobs"]["realtime_tick"]["last_due_reason"], "phase_transition")

            # 2 分钟后同 phase：未到 5 分钟，不重复刷新
            fake2 = FakeRunner(handler)
            now2 = now + timedelta(minutes=2)
            with mock.patch.object(DA, "default_target", return_value="2026-12-31"):
                s2 = ST.Scheduler(root=tmp, now=now2, runner=fake2, only="realtime_tick", market_state_provider=provider)
                s2.run()
            self.assertEqual(fake2.calls, [])

            # 状态切换（CN -> US）即使 2 分钟内也立即刷新
            phase2 = {"phase": "live", "mode": "live", "is_live": True, "active_markets": ["US"]}
            provider2 = lambda n: (st, phase2)
            fake3 = FakeRunner(handler)
            s3 = ST.Scheduler(root=tmp, now=now2, runner=fake3, only="realtime_tick", market_state_provider=provider2)
            s3.run()
            self.assertEqual(sum("realtime_estimator.py" in c[1] for c in fake3.calls), 1)
            st3 = json.loads((tmp / "output" / "scheduler_state.json").read_text(encoding="utf-8"))
            self.assertEqual(st3["jobs"]["realtime_tick"]["last_due_reason"], "phase_transition")

            # 实时服务心跳新鲜：跳过，不双写
            write_json(tmp / "output" / "realtime" / "server_heartbeat.json",
                       {"ts": now2.isoformat(timespec="seconds"), "pid": os.getpid()})
            fake4 = FakeRunner(handler)
            s4 = ST.Scheduler(root=tmp, now=now2 + timedelta(seconds=30), runner=fake4,
                              only="realtime_tick", market_state_provider=provider2)
            s4.run()
            self.assertEqual(fake4.calls, [])
            st4 = json.loads((tmp / "output" / "scheduler_state.json").read_text(encoding="utf-8"))
            self.assertEqual(st4["jobs"]["realtime_tick"]["skipped_reason"], "server_heartbeat_fresh")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_realtime_tick_skips_closed_no_active_markets(self):
        tmp = make_root()
        try:
            now = dt("2027-01-01T16:50:00+08:00")
            st = {"eval_date": "2027-01-01", "target_date": "2027-01-04", "ref_date": "2026-12-31",
                  "us_ext_post": True, "today": "2027-01-01"}
            phase = {"phase": "closed", "mode": "live", "is_live": False, "active_markets": []}
            fake = FakeRunner()
            s = ST.Scheduler(root=tmp, now=now, runner=fake, only="realtime_tick",
                             market_state_provider=lambda n: (st, phase))
            s.run()
            self.assertEqual(fake.calls, [])
            state = json.loads((tmp / "output" / "scheduler_state.json").read_text(encoding="utf-8"))
            self.assertEqual(state["jobs"]["realtime_tick"]["skipped_reason"], "market_closed_no_refresh")
            self.assertIsNone(state["jobs"]["realtime_tick"]["next_attempt_at"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_realtime_failure_keeps_last_snapshot_and_marks_degraded_after_3(self):
        tmp = make_root()
        try:
            now = dt("2026-12-31T10:00:00+08:00")
            old = live_snapshot(now - timedelta(minutes=30), g4=-0.4)
            write_json(tmp / "output" / "realtime" / "live_now.json", old)
            # 旧快照 phase=live target 一致 -> 初始有效；第 1 次失败后按退避不覆盖
            fake = FakeRunner(lambda cmd, t, cwd: {"ok": False, "rc": 1, "seconds": 0.1, "tail": "network down", "stdout": "", "stderr": ""})
            st = {"eval_date": "2026-12-31", "target_date": "2026-12-31", "ref_date": "2026-12-30",
                  "us_ext_post": False, "today": "2026-12-31"}
            phase = {"phase": "live", "mode": "live", "is_live": True, "active_markets": ["CN"]}
            s = ST.Scheduler(root=tmp, now=now, runner=fake, only="realtime_tick",
                             market_state_provider=lambda n: (st, phase))
            s.run()
            after = json.loads((tmp / "output" / "realtime" / "live_now.json").read_text(encoding="utf-8"))
            self.assertEqual(after["today_live"]["g4_pct"], -0.4)
            state = json.loads((tmp / "output" / "scheduler_state.json").read_text(encoding="utf-8"))
            self.assertEqual(state["jobs"]["realtime_tick"]["retries"], 1)
            self.assertEqual(state["jobs"]["realtime_tick"]["degraded"], False)
            # 模拟到第 3 次失败（直接放宽 next_attempt 后重试）
            state["jobs"]["realtime_tick"]["next_attempt_at"] = None
            state["jobs"]["realtime_tick"]["retries"] = 2
            write_json(tmp / "output" / "scheduler_state.json", state)
            s2 = ST.Scheduler(root=tmp, now=now + timedelta(minutes=1), runner=fake, only="realtime_tick",
                              market_state_provider=lambda n: (st, phase))
            s2.run()
            state2 = json.loads((tmp / "output" / "scheduler_state.json").read_text(encoding="utf-8"))
            self.assertEqual(state2["jobs"]["realtime_tick"]["retries"], 3)
            self.assertTrue(state2["jobs"]["realtime_tick"]["degraded"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_live_server_heartbeat_stale_falls_back_to_static(self):
        tmp = make_root({"mode": "live_server"})
        try:
            now = dt("2026-12-31T10:00:00+08:00")
            write_json(tmp / "output" / "realtime" / "server_heartbeat.json",
                       {"ts": (now - timedelta(minutes=5)).isoformat(timespec="seconds"), "pid": os.getpid()})
            st = {"eval_date": "2026-12-31", "target_date": "2026-12-31", "ref_date": "2026-12-30",
                  "us_ext_post": False, "today": "2026-12-31"}
            phase = {"phase": "live", "mode": "live", "is_live": True, "active_markets": ["CN"]}

            def handler(cmd, timeout, cwd):
                if "realtime_estimator.py" in cmd[1]:
                    write_json(tmp / "output" / "realtime" / "live_now.json", live_snapshot(now))
                return {"ok": True, "rc": 0, "seconds": 0.0, "tail": "ok", "stdout": "", "stderr": ""}

            fake = FakeRunner(handler)
            s = ST.Scheduler(root=tmp, now=now, runner=fake, only="realtime_tick",
                             market_state_provider=lambda n: (st, phase))
            s.run()
            state = json.loads((tmp / "output" / "scheduler_state.json").read_text(encoding="utf-8"))
            self.assertTrue(state["jobs"]["realtime_tick"]["failover_static"])
            self.assertTrue(any("realtime_estimator.py" in c[1] for c in fake.calls))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_atomic_live_write_preserves_old_on_failure(self):
        tmp = Path(tempfile.mkdtemp(prefix="r9_live_"))
        try:
            live = tmp / "live_now.json"
            old = live_snapshot(dt("2026-12-31T09:00:00+08:00"), g4=-0.4)
            live.write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
            with mock.patch.object(E, "build_live_now", side_effect=RuntimeError("quote timeout")):
                rc = E.main(["--once", "--no-history", "--out", str(live)])
            self.assertEqual(rc, 1)
            self.assertEqual(json.loads(live.read_text(encoding="utf-8"))["today_live"]["g4_pct"], -0.4)
            ls = json.loads((tmp / "live_state.json").read_text(encoding="utf-8"))
            self.assertEqual(ls["consecutive_failures"], 1)
            self.assertIn("quote timeout", ls["last_error"])
            self.assertFalse(ls["degraded"])
            ok = live_snapshot(dt("2026-12-31T10:00:00+08:00"), g4=0.8)
            with mock.patch.object(E, "build_live_now", return_value=ok):
                rc2 = E.main(["--once", "--no-history", "--out", str(live)])
            self.assertEqual(rc2, 0)
            self.assertEqual(json.loads(live.read_text(encoding="utf-8"))["today_live"]["g4_pct"], 0.8)
            ls2 = json.loads((tmp / "live_state.json").read_text(encoding="utf-8"))
            self.assertEqual(ls2["consecutive_failures"], 0)
            self.assertIsNone(ls2["last_error"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestPublishAndLock(unittest.TestCase):
    def test_semantic_hash_ignores_timestamps_but_detects_value_change(self):
        site = {"meta": {"snapshot": "10:00", "snapshot_id": "SNAP1", "x": 1},
                "nav_status": {"last_checked_at": "t1", "status": "pending", "next_retry_at": "2027-01-04T19:30:00+08:00"}}
        rt = {"gen": "g1", "vd": "2026-12-31", "q": {"fetched": "f1", "counts": {"ok": 1}},
              "curve": {"points": [[1, 2]]}, "t": {"as_of": "a1", "g4": -0.4}}
        site2 = json.loads(json.dumps(site)); site2["meta"]["snapshot"] = "10:05"; site2["nav_status"]["last_checked_at"] = "t2"
        rt2 = json.loads(json.dumps(rt)); rt2["gen"] = "g2"; rt2["q"]["fetched"] = "f2"; rt2["curve"]["points"] = [[2, 3]]; rt2["t"]["as_of"] = "a2"
        h1 = BS.compute_site_hash(site, rt)
        h2 = BS.compute_site_hash(site2, rt2)
        self.assertEqual(h1, h2)
        rt3 = json.loads(json.dumps(rt2)); rt3["t"]["g4"] = 0.5
        self.assertNotEqual(h1, BS.compute_site_hash(site2, rt3))
        site3 = json.loads(json.dumps(site2)); site3["nav_status"]["status"] = "published"
        self.assertNotEqual(h1, BS.compute_site_hash(site3, rt2))

    def test_publish_throttle_and_event_bypass(self):
        tmp = make_root()
        try:
            (tmp / "012920-valuation-console.html").write_text("<html></html>", encoding="utf-8")
            (tmp / "output" / "site_hash.txt").write_text("hash1\n", encoding="utf-8")
            now = dt("2027-01-01T10:00:00+08:00")
            write_json(tmp / "output" / "scheduler_state.json", {"version": 1, "last_tick_at": None, "jobs": {
                "publish": {"last_success": (now - timedelta(seconds=120)).isoformat(timespec="seconds"),
                            "last_hash": "hash1", "dirty": True, "force": False, "retries": 0}}})
            fake = FakeRunner()
            s = ST.Scheduler(root=tmp, now=now, runner=fake, only="publish")
            s.run()
            self.assertEqual(fake.calls, [])
            st = json.loads((tmp / "output" / "scheduler_state.json").read_text(encoding="utf-8"))
            self.assertFalse(st["jobs"]["publish"]["dirty"])  # 语义相同且未到维护周期

            # 事件强制发布绕过节流
            now2 = now + timedelta(seconds=10)
            write_json(tmp / "output" / "scheduler_state.json", {"version": 1, "last_tick_at": None, "jobs": {
                "publish": {"last_success": (now2 - timedelta(seconds=120)).isoformat(timespec="seconds"),
                            "last_hash": "hash1", "dirty": True, "force": True, "retries": 0}}})
            fake2 = FakeRunner(lambda cmd, t, cwd: {"ok": True, "rc": 0, "seconds": 0.1, "tail": "ok",
                                                     "stdout": '{"ok": true, "link_url": "x"}', "stderr": ""})
            s2 = ST.Scheduler(root=tmp, now=now2, runner=fake2, only="publish")
            s2.run()
            self.assertEqual(sum("publish" in " ".join(c) for c in fake2.calls), 1)
            st2 = json.loads((tmp / "output" / "scheduler_state.json").read_text(encoding="utf-8"))
            self.assertFalse(st2["jobs"]["publish"]["dirty"])
            self.assertEqual(st2["jobs"]["publish"]["last_hash"], "hash1")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_publish_failure_backoff_keeps_dirty(self):
        tmp = make_root()
        try:
            (tmp / "012920-valuation-console.html").write_text("<html></html>", encoding="utf-8")
            (tmp / "output" / "site_hash.txt").write_text("hash1\n", encoding="utf-8")
            now = dt("2027-01-01T10:00:00+08:00")
            write_json(tmp / "output" / "scheduler_state.json", {"version": 1, "last_tick_at": None, "jobs": {
                "publish": {"dirty": True, "force": True, "retries": 0}}})
            fake = FakeRunner(lambda cmd, t, cwd: {"ok": False, "rc": 1, "seconds": 0.1, "tail": "publish 503", "stdout": "", "stderr": ""})
            s = ST.Scheduler(root=tmp, now=now, runner=fake, only="publish")
            s.run()
            st = json.loads((tmp / "output" / "scheduler_state.json").read_text(encoding="utf-8"))
            self.assertTrue(st["jobs"]["publish"]["dirty"])
            self.assertEqual(st["jobs"]["publish"]["retries"], 1)
            self.assertIsNotNone(st["jobs"]["publish"]["next_attempt_at"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_lock_exclusive_and_stale_recovery(self):
        tmp = Path(tempfile.mkdtemp(prefix="r9_lock_"))
        try:
            now = dt("2027-01-01T10:00:00+08:00")
            lock_path = tmp / ".scheduler.lock"
            l1 = ST.SchedulerLock(lock_path, now)
            self.assertTrue(l1.acquire())
            l2 = ST.SchedulerLock(lock_path, now)
            self.assertFalse(l2.acquire())
            l1.release()
            # 陈旧锁：PID 不存在且超过 20 分钟
            lock_path.write_text(json.dumps({"pid": 999999, "started_at": (now - timedelta(minutes=30)).isoformat()}),
                                 encoding="utf-8")
            l3 = ST.SchedulerLock(lock_path, now)
            self.assertTrue(l3.acquire())
            l3.release()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestNavWatch(unittest.TestCase):
    def test_nav_watch_backfill_chain(self):
        tmp = make_root()
        try:
            (tmp / "data" / "nav.csv").write_text("date,nav,pct_chg\n2026-12-30,3.1786,0.5\n", encoding="utf-8")
            (tmp / "output" / "predictions_ledger.csv").write_text(
                "prediction_id,valuation_date,source,status\nLIVE-2026-12-31,2026-12-31,live,pending\n", encoding="utf-8")
            write_json(tmp / "output" / "nav_status.json", {
                "valuation_date": "2026-12-31", "expected_nav_date": "2026-12-31",
                "expected_disclosure_date": "2027-01-04", "status": "not_published_yet",
                "next_retry_at": "2027-01-04T20:00:00+08:00", "anchor_nav_date": "2026-12-30"})
            now = dt("2027-01-04T20:05:00+08:00")

            def handler(cmd, timeout, cwd):
                if "fetch_data.py" in cmd[1]:
                    with (tmp / "data" / "nav.csv").open("a", encoding="utf-8") as f:
                        f.write("2026-12-31,3.166,-0.4\n")
                return {"ok": True, "rc": 0, "seconds": 0.0, "tail": "ok", "stdout": "", "stderr": ""}

            fake = FakeRunner(handler)
            s = ST.Scheduler(root=tmp, now=now, runner=fake, only="nav_watch",
                             market_state_provider=lambda n: ({}, {}))
            s.run()
            self.assertEqual(sum("fetch_data.py" in c[1] for c in fake.calls), 1)
            actions = [Path(c[1]).name for c in fake.calls]
            for need in ("daily_agent.py", "ledger.py", "nav_status.py", "build_site_data.py", "build_site.py"):
                self.assertIn(need, actions)
            st = json.loads((tmp / "output" / "scheduler_state.json").read_text(encoding="utf-8"))
            self.assertEqual(st["jobs"]["nav_watch"]["last_event"], "nav_backfilled")
            self.assertTrue(st["jobs"]["publish"]["dirty"])
            self.assertTrue(st["jobs"]["publish"]["force"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_nav_watch_fetch_error_retries_at_5min_not_blocked_by_nav_status_30min(self):
        tmp = make_root()
        try:
            (tmp / "data" / "nav.csv").write_text("date,nav,pct_chg\n2026-12-30,3.1786,0.5\n", encoding="utf-8")
            (tmp / "output" / "predictions_ledger.csv").write_text(
                "prediction_id,valuation_date,source,status\nLIVE-2026-12-31,2026-12-31,live,pending\n", encoding="utf-8")
            write_json(tmp / "output" / "nav_status.json", {
                "valuation_date": "2026-12-31", "status": "fetch_error",
                "next_retry_at": "2027-01-04T20:35:00+08:00"})
            write_json(tmp / "output" / "scheduler_state.json", {"version": 1, "last_tick_at": None, "jobs": {
                "nav_watch": {"retries": 1, "next_attempt_at": "2027-01-04T20:10:00+08:00"}}})
            fake = FakeRunner(lambda cmd, t, cwd: {"ok": False, "rc": 2, "seconds": 0.1, "tail": "network error", "stdout": "", "stderr": ""})
            s = ST.Scheduler(root=tmp, now=dt("2027-01-04T20:11:00+08:00"), runner=fake, only="nav_watch",
                             market_state_provider=lambda n: ({}, {}))
            s.run()
            self.assertEqual(sum("fetch_data.py" in c[1] for c in fake.calls), 1)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_nav_watch_fetch_failure_marks_fetch_error(self):
        tmp = make_root()
        try:
            (tmp / "data" / "nav.csv").write_text("date,nav,pct_chg\n2026-12-30,3.1786,0.5\n", encoding="utf-8")
            (tmp / "output" / "predictions_ledger.csv").write_text(
                "prediction_id,valuation_date,source,status\nLIVE-2026-12-31,2026-12-31,live,pending\n", encoding="utf-8")
            write_json(tmp / "output" / "nav_status.json", {
                "valuation_date": "2026-12-31", "expected_nav_date": "2026-12-31",
                "expected_disclosure_date": "2027-01-04", "status": "not_published_yet",
                "next_retry_at": "2027-01-04T20:00:00+08:00", "anchor_nav_date": "2026-12-30"})
            now = dt("2027-01-04T20:05:00+08:00")
            fake = FakeRunner(lambda cmd, t, cwd: (
                {"ok": False, "rc": 2, "seconds": 0.1, "tail": "network error", "stdout": "", "stderr": ""}
                if "fetch_data.py" in cmd[1] else
                {"ok": True, "rc": 0, "seconds": 0.0, "tail": "ok", "stdout": "", "stderr": ""}))
            s = ST.Scheduler(root=tmp, now=now, runner=fake, only="nav_watch",
                             market_state_provider=lambda n: ({}, {}))
            s.run()
            self.assertTrue(any("--fetch-error" in c for c in fake.calls))
            st = json.loads((tmp / "output" / "scheduler_state.json").read_text(encoding="utf-8"))
            self.assertEqual(st["jobs"]["nav_watch"]["retries"], 1)
            self.assertIsNotNone(st["jobs"]["nav_watch"].get("next_attempt_at"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
