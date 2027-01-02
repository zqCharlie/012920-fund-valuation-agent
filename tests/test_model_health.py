# -*- coding: utf-8 -*-
"""主推模型健康度治理测试（第 3 条）：状态判定、证据链、只读红线。"""
import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from fundcore.model_health import classify_status, evaluate_model_health, load_policy  # noqa: E402


class ModelHealthTest(unittest.TestCase):
    def test_status_thresholds(self):
        base = {"has_ranking": True, "bottom_third_two_months": False,
                "combined_dm_significant_1pct": False, "any_month_bottom_third": False,
                "current_bottom_third": False, "g7_coverage_pass": True}
        self.assertEqual(classify_status(base), "healthy")
        self.assertEqual(classify_status(dict(base, any_month_bottom_third=True)), "watch")
        self.assertEqual(classify_status(dict(base, current_bottom_third=True)), "watch")
        self.assertEqual(classify_status(dict(base, g7_coverage_pass=False)), "watch")
        # 需同时满足：连续两月后 1/3 + 两月合并 DM p<0.01
        self.assertEqual(classify_status(dict(base, bottom_third_two_months=True)), "watch")
        self.assertEqual(classify_status(dict(base, combined_dm_significant_1pct=True)), "watch")
        self.assertEqual(classify_status(dict(base, bottom_third_two_months=True,
                                              combined_dm_significant_1pct=True)), "review_required")
        self.assertEqual(classify_status({"has_ranking": False}), "insufficient_data")

    def test_fund_statuses_and_evidence(self):
        h_legacy = evaluate_model_health("012920")
        h_new = evaluate_model_health("539002")
        h_new2 = evaluate_model_health("002891")
        self.assertEqual(h_legacy["status"], "healthy")
        self.assertEqual(h_new2["status"], "healthy")
        self.assertEqual(h_new["status"], "review_required")
        self.assertEqual(h_new["champion"], "M2")
        self.assertEqual(h_new["current"]["champion_rank"], 9)
        self.assertEqual(h_new["current"]["n_candidates"], 12)
        self.assertEqual([m["month"] for m in h_new["monthly"]["months"]], ["2026-11", "2026-12"])
        self.assertTrue(h_new["monthly"]["both_bottom_third"])
        self.assertTrue(h_new["monthly"]["combined_dm"]["significant_1pct"])
        self.assertLess(h_new["monthly"]["combined_dm"]["p_value"], 0.01)
        self.assertGreaterEqual(len(h_new["triggers"]), 2)
        self.assertFalse(h_new["auto_switch"])
        self.assertFalse(h_new["champion_changed"])

    def test_policy_and_redline(self):
        pol = load_policy()
        self.assertFalse(pol.get("auto_switch"))
        self.assertEqual(pol.get("review_dm_p_max"), 0.01)
        # 012920 lockbox 前缀必须保持不变
        lock = ROOT / "data" / "funds" / "012920" / "lockbox.json"
        if lock.exists():
            self.assertTrue(hashlib.sha256(lock.read_bytes()).hexdigest().startswith("0b93b2e76e38d497"))
        h = evaluate_model_health("012920")
        self.assertFalse(h["champion_changed"])
        self.assertFalse(h["auto_switch"])

    def test_payload_exposes_model_health(self):
        from fundcore.console_adapter import build_all_console_data
        from fundcore.payload.v1_builder import build_v1_payload
        p = build_v1_payload("539002", build_all_console_data(codes=["539002"])["539002"])
        mh = (p.get("meta") or {}).get("model_health") or {}
        self.assertEqual(mh.get("status"), "review_required")
        self.assertEqual(mh.get("champion"), "M2")
        self.assertTrue(mh.get("triggers"))

    def test_committed_health_files_exist_and_parse(self):
        for code in ("012920", "539002", "002891"):
            p = ROOT / "output" / "funds" / code / "model_health.json"
            self.assertTrue(p.exists(), str(p))
            d = json.loads(p.read_text(encoding="utf-8"))
            self.assertEqual(d.get("schema"), "model_health.v2")
            self.assertIn(d.get("status"), ("healthy", "watch", "review_required", "insufficient_data"))
            self.assertFalse(d.get("auto_switch"))
            self.assertTrue(d.get("as_of"))
            self.assertIsInstance(d.get("policy_text"), dict)
            self.assertEqual(len(d.get("checks") or []), 8)
            self.assertEqual(len((d.get("monthly") or {}).get("trend") or []), 6)
            self.assertEqual(len(d.get("candidates") or []), d["current"]["n_candidates"])
            self.assertTrue(any(c.get("is_champion") for c in d["candidates"]))
            for c in d["candidates"]:
                self.assertEqual(len(c.get("monthly") or []), 6)
                self.assertIn("combined", c)
                self.assertIn("dm_vs_champion", c)
            self.assertIn("decision_summary", d)
            self.assertIn("lockbox", d)

    def test_v2_candidate_ranking_and_switch_view(self):
        h = evaluate_model_health("539002")
        self.assertEqual(h["schema"], "model_health.v2")
        self.assertEqual(len(h["candidates"]), 12)
        best = min(h["candidates"], key=lambda c: c["rank"])
        self.assertEqual(best["rank"], 1)
        self.assertTrue(best["is_best"])
        self.assertFalse(best["is_champion"])
        self.assertTrue(best["beats_champion"])
        self.assertLess(best["mae_vs_champion_pp"], 0)
        self.assertLess(best["dm_vs_champion"]["dm_p_value"], 0.01)
        champion = next(c for c in h["candidates"] if c["is_champion"])
        self.assertEqual(champion["key"], "M2")
        self.assertEqual(champion["mae_vs_champion_pp"], 0)
        self.assertIsNone(champion["dm_vs_champion"])
        # 每个候选都带有近 6 个月排名轨迹，供前端切换查看
        self.assertTrue(all(len(c["monthly"]) == 6 for c in h["candidates"]))


if __name__ == "__main__":
    unittest.main()
