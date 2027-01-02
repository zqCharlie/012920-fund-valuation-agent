# -*- coding: utf-8 -*-
"""构建门禁测试：minifier 回退、失败报告自洽、语义哈希与子树摘要。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

import build_site as BS  # noqa: E402


class BuildGatesTest(unittest.TestCase):
    def test_minifier_light_fallback_and_require_terser(self):
        with mock.patch.object(BS, "_find_terser", return_value=None):
            text, kind = BS._minify_js("var x = 1; /* block comment */\nvar z = \'ok\';\nvar y = x || 2;\n", require_terser=False)
            self.assertEqual(kind, "light")
            self.assertNotIn("block comment", text)
            self.assertIn('"', text)  # 单引号归一为双引号（确定性轻压缩）
            with self.assertRaises(RuntimeError):
                BS._minify_js("var x = 1;", require_terser=True)

    def test_failure_report_overwrites_stale_success(self):
        with tempfile.TemporaryDirectory() as td:
            rep = Path(td) / "build_report.json"
            fail = Path(td) / "build_failure.json"
            rep.write_text(json.dumps({"ok": True, "html_gzip_bytes": 405000, "site_hash": "old",
                                       "minifier": "terser"}), encoding="utf-8")
            with mock.patch.object(BS, "BUILD_REPORT", rep), mock.patch.object(BS, "BUILD_FAILURE", fail):
                BS._write_failure_report(RuntimeError("boom"))
            r = json.loads(rep.read_text(encoding="utf-8"))
            f = json.loads(fail.read_text(encoding="utf-8"))
            self.assertFalse(r["ok"])
            self.assertEqual(r["error"], "boom")
            self.assertEqual(r["error_type"], "RuntimeError")
            self.assertNotIn("html_gzip_bytes", r)
            self.assertNotIn("site_hash", r)
            self.assertNotIn("minifier", r)
            self.assertEqual(r["budget"]["terser_max"], BS.MAX_HTML_GZIP_BYTES)
            self.assertEqual(r["budget"]["light_max"], BS.MAX_HTML_GZIP_BYTES_LIGHT)
            self.assertEqual(f["ok"], False)
            self.assertNotIn("html_gzip_bytes", f)

    def test_semantic_hash_volatile_rules_and_digest(self):
        def mk(ts, nav, quote_time, retry):
            site = {"meta": {"generated_at": ts, "snapshot": ts, "fund": "539002"},
                    "data": {"frozen_at": ts, "quote_time": quote_time, "next_retry_at": retry,
                             "checked_at": ts, "armed_at": ts, "fetched_quote": ts, "retry_count": retry,
                             "nav": nav, "date": "2026-01-02"}}
            rt = {"gen": ts, "q": {"fetched": ts, "price": 1.2}, "curve": [[1, 2]]}
            extra = {"manifest": {"built_at": ts, "funds": 3},
                     "funds": {"539002": {"generated_at": ts, "checked_at": ts, "value": nav}}}
            return site, rt, extra

        a = mk("2027-01-01T00:00:00", 1.727, "2027-01-01T10:00:00", "2027-01-01T11:00:00")
        b = mk("2027-01-02T00:00:00", 1.727, "2027-01-02T10:00:00", "2027-01-02T11:00:00")
        c = mk("2027-01-02T00:00:00", 1.728, "2027-01-02T10:00:00", "2027-01-02T11:00:00")
        self.assertEqual(BS.compute_site_hash(*a), BS.compute_site_hash(*b))
        self.assertNotEqual(BS.compute_site_hash(*a), BS.compute_site_hash(*c))
        da = BS.compute_hash_inputs_digest(*a)
        db = BS.compute_hash_inputs_digest(*b)
        dc = BS.compute_hash_inputs_digest(*c)
        self.assertEqual(da, db)
        for key in ("site", "rt", "multi", "multi.manifest", "multi.funds.539002"):
            self.assertIn(key, da)
        self.assertNotEqual(da["multi.funds.539002"], dc["multi.funds.539002"])
        self.assertNotEqual(da["site"], dc["site"])

    def test_committed_report_has_budget_and_digest(self):
        p = ROOT / "output" / "build_report.json"
        if not p.exists():
            self.skipTest("build_report missing")
        r = json.loads(p.read_text(encoding="utf-8"))
        self.assertTrue(r.get("ok"))
        self.assertIn(r.get("minifier"), ("terser", "light"))
        b = r.get("budget") or {}
        self.assertEqual(b.get("terser_max"), 440000)
        self.assertEqual(b.get("light_max"), 455000)
        self.assertEqual(b.get("path"), r.get("minifier"))
        self.assertLessEqual(r["html_gzip_bytes"], b["html_gzip_bytes_max"])
        d = r.get("hash_inputs_digest") or {}
        for key in ("site", "rt", "multi", "multi.manifest", "multi.funds.539002", "multi.funds.002891"):
            self.assertRegex(d.get(key, ""), r"^[0-9a-f]{64}$", key)
        h = (ROOT / "output" / "site_hash.txt").read_text(encoding="utf-8").strip()
        self.assertEqual(h, r.get("site_hash"))


if __name__ == "__main__":
    unittest.main()
