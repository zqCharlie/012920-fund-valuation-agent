# -*- coding: utf-8 -*-
"""V1.0.0：模型/实时/站点一致性回归测试（2027-01-01 自检）。"""
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
DATA, OUT = ROOT / "data", ROOT / "output"


class TestR10(unittest.TestCase):
    def test_conformal_excludes_t_minus_1(self):
        import gn_governance as GG
        rng = np.random.default_rng(7)
        y = rng.normal(0, 1, 120)
        p = y + rng.normal(0, 0.3, 120)
        q1 = GG.conformal_intervals(p, y, K=60, lag=2)[0.8]
        y2 = y.copy(); y2[-2] += 99.0          # i-1，不得进入 i 的窗口
        q2 = GG.conformal_intervals(p, y2, K=60, lag=2)[0.8]
        self.assertAlmostEqual(q1[-1], q2[-1], places=12, msg="t−1 残差泄漏进 t 区间")
        y3 = y.copy(); y3[-3] += 99.0          # i-2，应进入窗口
        q3 = GG.conformal_intervals(p, y3, K=60, lag=2)[0.8]
        self.assertFalse(np.isclose(q1[-1], q3[-1]), "t−2 残差未进入 t 区间窗口")

    def test_conformal_next_halves_match_manual(self):
        import gn_governance as GG
        rng = np.random.default_rng(8)
        y = rng.normal(0, 1, 120)
        p = y + rng.normal(0, 0.3, 120)
        q80, q95 = GG.conformal_next_halves(p, y, K=60, lag=2)
        h = np.abs(p - y)[-60:-1]  # index 60..118，不含最后一行 119
        s = np.sort(h)
        want80 = float(s[min(len(s), int(math.ceil((len(s) + 1) * 0.8))) - 1])
        want95 = float(s[min(len(s), int(math.ceil((len(s) + 1) * 0.95))) - 1])
        self.assertAlmostEqual(q80, want80, places=12)
        self.assertAlmostEqual(q95, want95, places=12)

    def test_market_weighted_average_units(self):
        from realtime_r8 import _weighted_avg_pct
        self.assertAlmostEqual(_weighted_avg_pct(0.6156 * -1.2, 61.56), -1.2, places=4)
        self.assertAlmostEqual(_weighted_avg_pct(0.30 * 2.5 + 0.10 * -1.0, 40.0), 1.625, places=4)
        self.assertEqual(_weighted_avg_pct(1.0, 0.0), 0.0)

    def test_lockbox_write_once(self):
        import gn_governance as GG
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "lockbox.json"
            original = {"start": "2027-01-01", "status": "armed", "sentinel": 1}
            p.write_text(json.dumps(original), encoding="utf-8")
            def factory():
                raise AssertionError("已有 lockbox 时不应调用 factory")
            got = GG.ensure_lockbox(p, factory)
            self.assertEqual(got, original)
            self.assertEqual(json.loads(p.read_text(encoding="utf-8")), original)
            p2 = Path(td) / "new.json"
            got2 = GG.ensure_lockbox(p2, lambda: {"status": "armed"})
            self.assertEqual(got2["status"], "armed")
            self.assertTrue(p2.exists())

    def test_g7_live_bound_to_latest_estimate(self):
        gov = json.loads((OUT / "gn_governance.json").read_text(encoding="utf-8"))
        g7 = gov["g7"]
        self.assertEqual(g7["K"], 120)
        live = g7["live"]
        latest = json.loads((OUT / "live_predictions.jsonl").read_text(encoding="utf-8").strip().splitlines()[-1])
        self.assertEqual(live["valuation_date"], latest["target_nav_date"])
        lo, hi = live["interval_80"]
        self.assertLess(lo, live["point_pct"])
        self.assertGreater(hi, live["point_pct"])
        self.assertIn(live["confidence"]["level"], ("高", "中", "低"))
        self.assertIn("K=120", live["method"])
        self.assertIn("LAG=2", live["method"])

    def test_live_prediction_ledger_g7_consistency(self):
        latest = json.loads((OUT / "live_predictions.jsonl").read_text(encoding="utf-8").strip().splitlines()[-1])
        self.assertIn("g7", latest)
        self.assertEqual(latest["g7"]["valuation_date"], latest["target_nav_date"])
        led = pd.read_csv(OUT / "predictions_ledger.csv")
        row = led[(led["source"] == "live") & (led["valuation_date"] == latest["target_nav_date"])].iloc[-1]
        self.assertAlmostEqual(float(row["main_lo80"]), latest["interval_80"][0], places=3)
        self.assertAlmostEqual(float(row["main_hi80"]), latest["interval_80"][1], places=3)
        self.assertIn(str(row["conf_level"]), ("高", "中", "低"))
        self.assertFalse(pd.isna(row["conf_score"]))

    def test_site_live_estimate_not_stale(self):
        site = json.loads((ROOT / "site" / "site_data.json").read_text(encoding="utf-8"))
        gl = site["gn"]["live"]
        self.assertEqual(gl["valuation_date"], site["live"]["target"])
        self.assertAlmostEqual(float(gl["est_nav"]), float(gl["est_nav_g4"]), places=4)
        if gl.get("interval_80"):
            self.assertAlmostEqual(gl["interval_80"][0], gl["g7"]["interval_80"][0], places=3)

    def test_lockbox_frozen_version_k120(self):
        lb = json.loads((DATA / "lockbox.json").read_text(encoding="utf-8"))
        self.assertIn("G7 K=120", lb["frozen_version"])
        self.assertEqual(lb["armed_at"], "2026-12-31")

    def test_poor_snapshot_does_not_overwrite_good_same_target(self):
        import realtime_estimator as RE
        good = {"valuation_date": "2027-01-04", "target_date": "2027-01-04", "phase": "closed",
                "generated_at": "2027-01-01T15:35:47+08:00", "overall_quality": "good",
                "today_live": {"g4_pct": 0.145, "est_nav_g4": 3.1706, "quality": {"level": "good", "usable_weight_pct": 100.0}}}
        poor = dict(good, generated_at="2027-01-01T16:36:07+08:00", overall_quality="poor",
                    today_live={"g4_pct": 0.279, "est_nav_g4": 3.1748,
                                "quality": {"level": "poor", "usable_weight_pct": 30.61}})
        with self.assertRaises(ValueError):
            RE.validate_live_snapshot(poor, previous=good)
        # 无同目标可用快照时仍允许落盘（用于首次部署/跨日）
        RE.validate_live_snapshot(poor, previous=None)


if __name__ == "__main__":
    unittest.main(verbosity=2)
