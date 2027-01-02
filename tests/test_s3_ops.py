# -*- coding: utf-8 -*-
"""S3-07/08：刷新接口鉴权与语义哈希同源。"""
import json
import unittest
from pathlib import Path
from realtime_server import refresh_auth_ok

ROOT = Path(__file__).resolve().parents[1]


class S3OpsTest(unittest.TestCase):
    def test_refresh_auth_local_without_token(self):
        self.assertTrue(refresh_auth_ok("127.0.0.1", {}))
        self.assertTrue(refresh_auth_ok("::1", {}))
        self.assertFalse(refresh_auth_ok("10.0.0.8", {}))
        self.assertFalse(refresh_auth_ok("10.0.0.8", {"X-FV-Token": "wrong"}))

    def test_refresh_auth_with_token(self):
        self.assertTrue(refresh_auth_ok("10.0.0.8", {"X-FV-Token": "abc"}, token="abc"))
        self.assertFalse(refresh_auth_ok("127.0.0.1", {"X-FV-Token": "bad"}, token="abc"))
        self.assertFalse(refresh_auth_ok("127.0.0.1", {}, token="abc"))

    def test_site_hash_present_and_matches_report(self):
        h = (ROOT / "output" / "site_hash.txt").read_text(encoding="utf-8").strip()
        rep = json.loads((ROOT / "output" / "build_report.json").read_text(encoding="utf-8"))
        self.assertEqual(len(h), 64)
        self.assertEqual(h, rep.get("site_hash"))


class S3CronDeployTest(unittest.TestCase):
    def test_cron_sample_and_installer(self):
        cron = (ROOT / "bin" / "fv-scheduler.cron").read_text(encoding="utf-8")
        self.assertIn("*/2 * * * *", cron)
        self.assertIn("run_schedule_tick.sh", cron)
        self.assertIn("CRON_TZ=Asia/Shanghai", cron)
        self.assertIn("__ROOT__", cron)
        inst = (ROOT / "bin" / "install_cron.sh").read_text(encoding="utf-8")
        self.assertIn("crontab -l", inst)
        self.assertIn("fund-valuation-agent scheduler", inst)
        self.assertFalse("/home/" in cron + inst)
        # 旧脚本里的 AI 定时器依赖已由 cron 样例取代
        self.assertTrue((ROOT / "Dockerfile").exists())
        self.assertIn("FV_API_TOKEN", (ROOT / "docker-compose.yml").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()


class S3LoggingGovernanceTest(unittest.TestCase):
    def test_run_log_contains_run_id_and_failure_record(self):
        import tempfile, shutil
        from fundcore.logging_setup import configure_logging, record_failure
        td = Path(tempfile.mkdtemp(prefix="fv_log_"))
        try:
            logger, run_id, logp = configure_logging(td, "selftest")
            logger.info("hello structured")
            rec = record_failure("stage_x", ValueError("bad field"), root=td, run_id=run_id, fund_code="539002")
            self.assertTrue(logp.exists())
            text = logp.read_text(encoding="utf-8")
            self.assertIn("run_id=", text)
            self.assertIn(run_id, text)
            latest = json.loads((td / "output" / "logs" / "failures" / "stage_x.json").read_text(encoding="utf-8"))
            self.assertEqual(latest["error"], "bad field")
            self.assertEqual(latest["error_type"], "ValueError")
            self.assertEqual(latest["fund_code"], "539002")
            jsonl = (td / "output" / "logs" / "failures.jsonl").read_text(encoding="utf-8")
            self.assertIn("bad field", jsonl)
            self.assertEqual(rec["stage"], "stage_x")
        finally:
            shutil.rmtree(td, ignore_errors=True)

    def test_broad_exception_budget_and_no_fundcore_print(self):
        import re, subprocess
        src = ROOT / "src"
        broad = []
        for p in (src / "fundcore").rglob("*.py"):
            broad += [(str(p.relative_to(ROOT)), i) for i, l in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
                      if re.search(r"except Exception\b", l)]
        # 仅统计 fundcore 的宽捕获并留足预算（任务书全仓 ≤30，fundcore 更严）
        self.assertLessEqual(len(broad), 10, broad)
        prints = []
        for p in (src / "fundcore").rglob("*.py"):
            prints += [(str(p.relative_to(ROOT)), i) for i, l in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
                       if re.search(r"(?<![.\w])print\s*\(", l)]
        self.assertEqual(prints, [])
