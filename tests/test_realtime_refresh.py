# -*- coding: utf-8 -*-
"""多基金实时刷新统一编排测试：范围枚举、校验、逐基金失败隔离、调度全基金路径。"""
import json
import shutil
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from fundcore import realtime_refresh as RR  # noqa: E402
import schedule_tick as ST  # noqa: E402

BJ = ZoneInfo("Asia/Shanghai")


def dt(s):
    return __import__("datetime").datetime.fromisoformat(s).astimezone(BJ)


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def snap(now, vd="2027-01-04", td="2027-01-04", rd="2026-12-31", phase="live",
         champion="G4", main=0.5, nav=3.2, quality="good"):
    return {
        "valuation_date": vd, "target_date": td, "ref_date": rd, "phase": phase,
        "generated_at": now.isoformat(timespec="seconds"), "overall_quality": quality,
        "phase_label": "交易中" if phase == "live" else "休市",
        "today_live": {
            "valuation_date": vd, "target_date": td, "ref_date": rd, "phase": phase,
            "pred_main_pct": main, "est_nav_main": nav,
            "g4_pct": main, "est_nav_g4": nav, "champion": champion,
            "quality": {"level": quality, "flags": []},
        },
        "prev_close": {"valuation_date": "2026-12-31", "g4_pct": 0.1, "m2_pct": 0.1},
    }


def make_root():
    tmp = Path(tempfile.mkdtemp(prefix="rr_test_"))
    (tmp / "config").mkdir(parents=True)
    (tmp / "output" / "realtime").mkdir(parents=True)
    (tmp / "data").mkdir(parents=True)
    shutil.copy(ROOT / "config" / "scheduler.json", tmp / "config" / "scheduler.json")
    for code in ("539002", "002891"):
        p = tmp / "funds" / code / "product.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / "funds" / code / "product.json", p)
    return tmp


class TestRealtimeRefreshCore(unittest.TestCase):
    def test_active_funds_enumerates_legacy_and_active_products(self):
        tmp = make_root()
        try:
            funds = RR.active_funds(tmp)
            self.assertEqual([f["code"] for f in funds], ["012920", "539002", "002891"])
            self.assertEqual(funds[0]["kind"], "legacy")
            self.assertTrue(all(f["kind"] == "v3" for f in funds[1:]))
            # inactive 产品不进入刷新范围
            p = tmp / "funds" / "539002" / "product.json"
            spec = json.loads(p.read_text(encoding="utf-8"))
            spec["lifecycle"]["status"] = "paused"
            p.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
            self.assertEqual([f["code"] for f in RR.active_funds(tmp)], ["012920", "002891"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_structural_only_skips_calendar_and_freshness(self):
        tmp = make_root()
        try:
            for code in ("012920", "539002", "002891"):
                p = tmp / "output" / ("realtime/live_now.json" if code == "012920" else f"funds/{code}/realtime/live_now.json")
                write_json(p, snap(dt("2020-01-01T09:00:00+08:00"), phase="live"))
            with mock.patch.object(RR, "expected_state", side_effect=AssertionError("calendar must not be called")):
                res = RR.inspect_all(tmp, now=dt("2027-01-02T12:00:00+08:00"), structural_only=True)
            self.assertEqual(res["mode"], "structural")
            self.assertTrue(res["all_valid"])
            self.assertEqual(res["ok_count"], 3)
            self.assertTrue(all(v["structural_only"] for v in res["funds"].values()))
            # 缺核心字段仍会被结构校验拦下
            bad = snap(dt("2027-01-02T12:00:00+08:00"))
            bad["today_live"].pop("pred_main_pct", None); bad["today_live"].pop("main_pct", None); bad["today_live"].pop("g4_pct", None)
            write_json(tmp / "output/realtime/live_now.json", bad)
            res2 = RR.inspect_all(tmp, now=dt("2027-01-02T12:00:00+08:00"), structural_only=True)
            self.assertFalse(res2["funds"]["012920"]["valid"])
            self.assertEqual(res2["funds"]["012920"]["reason"], "today_live_missing_core")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_validate_snapshot_rules(self):
        now = dt("2027-01-04T10:00:00+08:00")
        exp = {"phase": "live", "target_date": "2027-01-04", "ref_date": "2026-12-31"}
        ok, why = RR.validate_snapshot(snap(now, champion="M2"), exp)
        self.assertTrue(ok, why)
        # 质量 bad 拒绝
        bad = snap(now, quality="bad")
        ok, why = RR.validate_snapshot(bad, exp)
        self.assertFalse(ok); self.assertEqual(why, "quality_bad")
        # phase / target 不匹配拒绝
        mismatch = snap(now, phase="closed")
        ok, why = RR.validate_snapshot(mismatch, exp)
        self.assertFalse(ok); self.assertIn("phase_mismatch", why)
        wrong_td = snap(now, td="2027-01-05", vd="2027-01-05")
        ok, why = RR.validate_snapshot(wrong_td, exp)
        self.assertFalse(ok); self.assertIn("target_date_mismatch", why)
        # 缺少核心预测拒绝
        missing = snap(now)
        missing["today_live"].pop("pred_main_pct"); missing["today_live"].pop("g4_pct")
        ok, why = RR.validate_snapshot(missing, exp)
        self.assertFalse(ok); self.assertEqual(why, "today_live_missing_core")
        # 刷新时间早于本轮开始拒绝
        old = snap(now - timedelta(minutes=10))
        ok, why = RR.validate_snapshot(old, exp, require_after=now)
        self.assertFalse(ok); self.assertIn("not_refreshed", why)

    def test_refresh_all_success_and_partial_failure_isolation(self):
        tmp = make_root()
        try:
            now = dt("2027-01-04T10:00:00+08:00")
            # 旧快照（539002 已存在合法旧值，用于验证失败不覆盖）
            write_json(tmp / "output" / "funds" / "539002" / "realtime" / "live_now.json",
                       snap(now - timedelta(minutes=20), vd="2027-01-04", td="2027-01-04",
                            phase="live", champion="M2", main=-0.2, nav=1.7))
            # 全部成功：mock 三个引擎写入新快照
            def leg():
                write_json(tmp / "output" / "realtime" / "live_now.json",
                           snap(now, phase="live", champion="G4", main=0.4, nav=3.17))
            def v3(f):
                p = tmp / "output" / "funds" / f["code"] / "realtime" / "live_now.json"
                write_json(p, snap(now, phase="live", champion="M2" if f["code"] == "539002" else "G4"))
            res = RR.refresh_all(tmp, now=now, legacy_refresher=leg, v3_refresher=v3)
            # 这里用独立 now（引擎按当前系统时间）无法通过 freshness，故改为直接验证汇总结构前先看结果
            # 该用例的 mock 快照时间=now，而 refresh_all 的 finished_at 使用 now_bj；freshness 只比较 started_at=now
            self.assertTrue(res["all_ok"], res.get("errors"))
            self.assertEqual(res["ok_count"], 3)
            self.assertEqual(res["fund_codes"], ["012920", "539002", "002891"])
            self.assertEqual(res["funds"]["539002"]["champion"], "M2")
            self.assertTrue((tmp / "output" / "common" / "realtime_refresh_summary.json").exists())

            # 539002 失败：上次成功快照仍合法，保留旧快照；012920/002891 成功；all_ok=False
            now2 = now + timedelta(minutes=1)
            # 先把 539002 上一次成功快照记为已知值，验证失败不会覆盖
            write_json(tmp / "output" / "funds" / "539002" / "realtime" / "live_now.json",
                       snap(now - timedelta(minutes=30), vd="2027-01-04", td="2027-01-04",
                            phase="live", champion="M2", main=-0.2, nav=1.7))
            def leg2():
                write_json(tmp / "output" / "realtime" / "live_now.json",
                           snap(now2, phase="live", champion="G4"))
            def v3_2(f):
                if f["code"] == "539002":
                    raise RuntimeError("quote timeout")
                write_json(tmp / "output" / "funds" / f["code"] / "realtime" / "live_now.json",
                           snap(now2, phase="live", champion="G4"))
            res2 = RR.refresh_all(tmp, now=now2, legacy_refresher=leg2, v3_refresher=v3_2)
            self.assertFalse(res2["all_ok"])
            self.assertEqual(res2["ok_count"], 2)
            self.assertFalse(res2["funds"]["539002"]["ok"])
            self.assertTrue(res2["funds"]["539002"]["kept_last"])
            self.assertIn("quote timeout", res2["funds"]["539002"]["error"])
            kept = json.loads((tmp / "output" / "funds" / "539002" / "realtime" / "live_now.json").read_text(encoding="utf-8"))
            self.assertAlmostEqual(kept["today_live"]["pred_main_pct"], -0.2)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_refresh_eod_all_does_not_overwrite_existing(self):
        tmp = make_root()
        try:
            now = dt("2027-01-04T08:00:00+08:00")
            d = "2026-12-31"
            write_json(tmp / "output" / "funds" / "539002" / "realtime" / "eod_20261231.json",
                       {"valuation_date": d, "g4_pct": 0.1, "est_nav_g4": 1.7, "frozen_at": "old"})
            calls = {"legacy": 0, "v3": []}
            def leg():
                calls["legacy"] += 1
                write_json(tmp / "output" / "realtime" / "eod_20261231.json",
                           {"valuation_date": d, "g4_pct": 0.2, "est_nav_g4": 3.1, "frozen_at": now.isoformat()})
            def eod(f):
                calls["v3"].append(f["code"])
                write_json(tmp / "output" / "funds" / f["code"] / "realtime" / "eod_20261231.json",
                           {"valuation_date": d, "g4_pct": 0.3, "est_nav_g4": 2.0, "frozen_at": now.isoformat()})
            res = RR.refresh_eod_all(tmp, d, now=now, legacy_refresher=leg, eod_refresher=eod)
            self.assertTrue(res["all_ok"], res.get("errors"))
            # 已存在的 539002 EOD 不被覆盖，也不应调用其冻结
            self.assertEqual(calls["v3"], ["002891"])
            kept = json.loads((tmp / "output" / "funds" / "539002" / "realtime" / "eod_20261231.json").read_text(encoding="utf-8"))
            self.assertEqual(kept["frozen_at"], "old")
            self.assertTrue(res["funds"]["539002"]["existed"])
            self.assertFalse(res["funds"]["539002"]["refreshed"])
            self.assertTrue(res["funds"]["002891"]["refreshed"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class FakeRunner:
    def __init__(self, handler):
        self.calls = []
        self.handler = handler
    def __call__(self, cmd, timeout=120, cwd=None):
        self.calls.append(list(cmd))
        return self.handler(list(cmd), timeout, cwd)


class TestSchedulerAllFunds(unittest.TestCase):
    def test_realtime_tick_runs_unified_all_fund_refresh(self):
        tmp = make_root()
        try:
            now = dt("2027-01-04T10:00:00+08:00")
            st = {"eval_date": "2027-01-04", "target_date": "2027-01-04", "ref_date": "2026-12-31",
                  "us_ext_post": False, "today": "2027-01-04"}
            phase = {"phase": "live", "mode": "live", "is_live": True, "active_markets": ["CN"]}
            fake_ctx = [SimpleNamespace(code="539002", short_name="建信"),
                        SimpleNamespace(code="002891", short_name="华夏")]
            new_live = lambda code: snap(now, champion="M2" if code == "539002" else "G4")
            summary = {
                "schema_version": 1, "mode": "live", "all_ok": True, "ok_count": 3, "refreshed_count": 3, "total": 3,
                "finished_at": now.isoformat(timespec="seconds"),
                "funds": {
                    "012920": {"ok": True, "refreshed": True, "kept_last": False, "generated_at": now.isoformat(timespec="seconds"),
                               "valuation_date": "2027-01-04", "champion": "G4", "main_pct": 0.4, "est_nav_main": 3.17, "quality": "good", "error": None},
                    "539002": {"ok": True, "refreshed": True, "kept_last": False, "generated_at": now.isoformat(timespec="seconds"),
                               "valuation_date": "2027-01-04", "champion": "M2", "main_pct": 0.1, "est_nav_main": 1.71, "quality": "warning", "error": None},
                    "002891": {"ok": True, "refreshed": True, "kept_last": False, "generated_at": now.isoformat(timespec="seconds"),
                               "valuation_date": "2027-01-04", "champion": "G4", "main_pct": 0.2, "est_nav_main": 2.03, "quality": "warning", "error": None},
                }, "errors": [],
            }
            def handler(cmd, timeout, cwd):
                if "refresh_all_realtime.py" in cmd[1]:
                    write_json(tmp / "output" / "realtime" / "live_now.json", snap(now))
                    for code in ("539002", "002891"):
                        write_json(tmp / "output" / "funds" / code / "realtime" / "live_now.json", new_live(code))
                    write_json(tmp / "output" / "common" / "realtime_refresh_summary.json", summary)
                elif "build_site.py" in cmd[1]:
                    (tmp / "output" / "site_hash.txt").write_text("h1\n", encoding="utf-8")
                return {"ok": True, "rc": 0, "seconds": 0.0, "tail": "ok", "stdout": "", "stderr": ""}
            fake = FakeRunner(handler)
            with mock.patch.object(ST.Scheduler, "_active_new_funds", return_value=fake_ctx), \
                 mock.patch.object(ST.Scheduler, "_inspect_new_fund",
                                   side_effect=lambda ctx: {"code": ctx.code, "valid": True, "reason": "",
                                                            "generated_at": now.isoformat(timespec="seconds"), "age_sec": 0.0,
                                                            "data": new_live(ctx.code), "valuation_date": "2027-01-04",
                                                            "target_date": "2027-01-04", "phase": "live",
                                                            "champion": "M2" if ctx.code == "539002" else "G4",
                                                            "main_pct": 0.1, "est_nav_main": 1.7, "quality": "warning"}):
                s = ST.Scheduler(root=tmp, now=now, runner=fake, only="realtime_tick",
                                 market_state_provider=lambda n: (st, phase))
                s.run()
            self.assertEqual(sum("refresh_all_realtime.py" in c[1] for c in fake.calls), 1)
            self.assertEqual(sum("realtime_estimator.py" in c[1] for c in fake.calls), 0)
            self.assertEqual(sum("build_site.py" in c[1] for c in fake.calls), 1)
            state = json.loads((tmp / "output" / "scheduler_state.json").read_text(encoding="utf-8"))
            job = state["jobs"]["realtime_tick"]
            self.assertTrue(job["all_ok"])
            self.assertEqual(job["refresh_mode"], "all_funds")
            self.assertEqual(job["ok_count"], 3)
            self.assertEqual(set(job["funds"].keys()), {"012920", "539002", "002891"})
            self.assertEqual(job["retries"], 0)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_realtime_tick_partial_failure_keeps_retry_and_does_not_build(self):
        tmp = make_root()
        try:
            now = dt("2027-01-04T10:00:00+08:00")
            st = {"eval_date": "2027-01-04", "target_date": "2027-01-04", "ref_date": "2026-12-31",
                  "us_ext_post": False, "today": "2027-01-04"}
            phase = {"phase": "live", "mode": "live", "is_live": True, "active_markets": ["CN"]}
            fake_ctx = [SimpleNamespace(code="539002", short_name="建信"),
                        SimpleNamespace(code="002891", short_name="华夏")]
            summary = {"all_ok": False, "funds": {"012920": {"ok": True}, "539002": {"ok": False}, "002891": {"ok": True}},
                       "errors": [{"fund": "539002", "error": "RuntimeError: quote timeout"}]}
            def handler(cmd, timeout, cwd):
                if "refresh_all_realtime.py" in cmd[1]:
                    write_json(tmp / "output" / "common" / "realtime_refresh_summary.json", summary)
                return {"ok": False, "rc": 1, "seconds": 0.1, "tail": "one fund failed", "stdout": "", "stderr": ""}
            fake = FakeRunner(handler)
            with mock.patch.object(ST.Scheduler, "_active_new_funds", return_value=fake_ctx), \
                 mock.patch.object(ST.Scheduler, "_inspect_new_fund",
                                   return_value={"code": "x", "valid": True, "reason": "", "generated_at": now.isoformat(timespec="seconds"),
                                                 "age_sec": 0.0, "data": snap(now)}):
                s = ST.Scheduler(root=tmp, now=now, runner=fake, only="realtime_tick",
                                 market_state_provider=lambda n: (st, phase))
                s.run()
            self.assertEqual(sum("refresh_all_realtime.py" in c[1] for c in fake.calls), 1)
            self.assertEqual(sum("build_site.py" in c[1] for c in fake.calls), 0)
            state = json.loads((tmp / "output" / "scheduler_state.json").read_text(encoding="utf-8"))
            job = state["jobs"]["realtime_tick"]
            self.assertEqual(job["retries"], 1)
            self.assertIn("539002", job["last_error"])
            self.assertFalse(job.get("all_ok", False))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()


class TestLegacyAdapterS3(unittest.TestCase):
    def test_upper_layer_has_no_literal_legacy_branch(self):
        src = (ROOT / "src" / "fundcore" / "realtime_refresh.py").read_text(encoding="utf-8")
        self.assertNotIn('kind.*legacy', src)
        self.assertNotIn('== "legacy"', src)
        # 除 adapter 本体外，fundcore 不得再按字符串 legacy 识别引擎
        import re
        hits = []
        for p in (ROOT / "src" / "fundcore").rglob("*.py"):
            if "adapters" in p.parts:
                continue
            for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                if re.search(r"kind.*legacy", line):
                    hits.append((str(p.relative_to(ROOT)), i))
        self.assertEqual(hits, [])

    def test_legacy_adapter_expected_state_wraps_r8(self):
        from fundcore.adapters import Legacy012920Adapter
        now = dt("2027-01-04T10:00:00+08:00")
        a = Legacy012920Adapter(ROOT)
        exp = a.expected_state(now)
        for k in ("target_date", "ref_date", "phase", "is_live", "active_markets", "calendar_source"):
            self.assertIn(k, exp)
        self.assertEqual(exp["calendar_source"], "legacy_union")
        self.assertTrue(a.live_path(ROOT).as_posix().endswith("output/realtime/live_now.json"))
        self.assertTrue(a.eod_path("2026-12-31", ROOT).as_posix().endswith("output/realtime/eod_20261231.json"))
