# -*- coding: utf-8 -*-
"""tests/test_r3.py — V0.3.0 关键单测（pytest / unittest 均可运行）"""
import json
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
DATA = ROOT / "data"
OUT = ROOT / "output"


class TestR3(unittest.TestCase):
    def test_285a_proxy_mapping(self):
        import gn_models as G
        self.assertEqual(G.price_key("JP", "285A"), ("US:SNDK", "USD"))

    def test_fee_schedule(self):
        f = pd.read_csv(DATA / "fee_schedule.csv")
        # A/C 自 2022-01-11 起；T 类 2026-11-30 生效，2026-12-31 前销售服务费 0%，2027-01-01 起 0.40%
        def total(cls, date):
            s = f[f["share_class"] == cls]
            s = s[(s["effective_from"] <= date) & ((s["effective_to"].isna()) | (s["effective_to"] >= date))]
            return round(float(s["annual_rate"].sum()), 4)
        self.assertAlmostEqual(total("A", "2026-12-31"), 0.014, places=4)
        self.assertAlmostEqual(total("C", "2026-12-31"), 0.018, places=4)
        self.assertAlmostEqual(total("T", "2026-12-31"), 0.0092, places=4)  # 0.72% + 0.20% + 0% 优惠
        self.assertAlmostEqual(total("T", "2027-01-01"), 0.0132, places=4)  # 加回 0.40% 销售服务费
        t = f[(f["share_class"] == "T") & (f["fee_item"] == "销售服务费")]
        self.assertEqual(len(t), 2)
        self.assertAlmostEqual(float(t.iloc[0]["annual_rate"]), 0.0, places=4)
        self.assertEqual(t.iloc[0]["effective_to"], "2026-12-31")
        self.assertAlmostEqual(float(t.iloc[1]["annual_rate"]), 0.004, places=4)
        self.assertEqual(t.iloc[1]["effective_from"], "2027-01-01")

    def test_conformal_no_lookahead(self):
        import gn_governance as GG
        rng = np.random.default_rng(1)
        y = rng.normal(0, 1, 120)
        p = y + rng.normal(0, 0.3, 120)
        q1 = GG.conformal_intervals(p, y, K=60, lag=2)[0.8]
        y2 = y.copy()
        y2[-3] += 99.0
        q2 = GG.conformal_intervals(p, y2, K=60, lag=2)[0.8]
        self.assertTrue(np.allclose(q1[:-2], q2[:-2], equal_nan=True), "未来值影响了过去区间 → 存在前视")
        self.assertFalse(np.isclose(q1[-1], q2[-1]), "t−2 标签应进入 t 日区间窗口")

    def test_interval_coverage_within_threshold(self):
        g = json.loads((OUT / "gn_governance.json").read_text(encoding="utf-8"))
        c = g["g7"]["coverage"]
        self.assertLessEqual(abs(c["0.8"]["dev_pp"]), 3.0)
        self.assertLessEqual(abs(c["0.95"]["dev_pp"]), 3.0)

    def test_ledger_unique(self):
        import csv
        with open(OUT / "predictions_ledger.csv", encoding="utf-8") as fh:
            led = list(csv.DictReader(fh))
        ids = [r["prediction_id"] for r in led]
        self.assertEqual(len(ids), len(set(ids)))
        live = [r for r in led if r["source"] == "live"]
        self.assertEqual(len(live), len(set(r["valuation_date"] for r in live)))

    def test_model_registry_single_champion(self):
        reg = pd.read_csv(OUT / "model_registry.csv")
        ch = reg[reg["status"].str.startswith("champion")]
        self.assertIn("G4", set(ch["model"]))
        self.assertEqual(sum(ch["status"].str.contains("主推")), 1)

    def test_g6_weights_sum_one(self):
        g = json.loads((OUT / "gn_governance.json").read_text(encoding="utf-8"))
        w = g["g6"]["weights_last"]
        self.assertAlmostEqual(sum(w.values()), 100.0, places=4)

    def test_lockbox_armed(self):
        lb = json.loads((DATA / "lockbox.json").read_text(encoding="utf-8"))
        self.assertEqual(lb["start"], "2027-01-01")
        self.assertEqual(lb["status"], "armed")


if __name__ == "__main__":
    unittest.main(verbosity=2)
