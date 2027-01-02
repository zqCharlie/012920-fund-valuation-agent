# -*- coding: utf-8 -*-
"""S1-04：G7 条件覆盖审计产物与无前视单测。"""
import json
import unittest
from pathlib import Path

import numpy as np

from fundcore.g7_conditional import conditional_half_widths

ROOT = Path(__file__).resolve().parents[1]
FUNDS = ("012920", "539002", "002891")


class TestG7Conditional(unittest.TestCase):
    def test_outputs_exist_and_shape(self):
        for code in FUNDS:
            p = ROOT / "output" / f"g7_conditional_{code}.json"
            self.assertTrue(p.exists(), p)
            d = json.loads(p.read_text(encoding="utf-8"))
            self.assertEqual(d["schema"], "g7_conditional.v1")
            self.assertEqual(d["based_on"], d["champion"])
            lock = json.loads((ROOT / "data" / "funds" / code / "lockbox.json").read_text(encoding="utf-8"))
            if code != "012920":
                self.assertEqual(d["champion"], lock["frozen_params"]["champion"])
            self.assertIn("a", d["params"])
            self.assertIn("metrics", d)
            for lev in ("0.8", "0.95"):
                for w in ("full", "holdout", "train"):
                    m = d["metrics"][w][lev]
                    self.assertIn("old", m)
                    self.assertIn("new", m)
                    self.assertGreater(m["new"]["n"], 0)

    def test_012920_coverage_targets(self):
        d = json.loads((ROOT / "output" / "g7_conditional_012920.json").read_text(encoding="utf-8"))
        f = d["metrics"]["full"]["0.8"]["new"]
        self.assertTrue(f["within_2sigma"])
        self.assertLessEqual(f["monthly_sd"], 0.095)
        self.assertGreaterEqual(f["monthly_min"], 0.60)
        self.assertEqual(f["consecutive_2m_below_0_68"], 0)
        self.assertTrue(d["metrics"]["full"]["0.95"]["new"]["within_2sigma"])
        self.assertTrue(d["checks"]["coverage_overall"])

    def test_new_funds_registered_by_champion(self):
        for code, champ in (("539002", "M2"), ("002891", "G4")):
            d = json.loads((ROOT / "output" / f"g7_conditional_{code}.json").read_text(encoding="utf-8"))
            self.assertEqual(d["champion"], champ)
            old = d["metrics"]["full"]["0.8"]["old"]
            new = d["metrics"]["full"]["0.8"]["new"]
            self.assertTrue(new["within_2sigma"], (code, new))
            # 条件区间必须相对旧静态区间改善月度覆盖波动
            self.assertLess(new["monthly_sd"], old["monthly_sd"])
            self.assertGreater(new["monthly_min"], old["monthly_min"])

    def test_governance_coverage_unified_with_conditional_baseline(self):
        for code in FUNDS:
            a = json.loads((ROOT / "output" / f"g7_conditional_{code}.json").read_text(encoding="utf-8"))
            g = json.loads((ROOT / "output" / "funds" / code / "gn_governance.json").read_text(encoding="utf-8"))
            cov = g["g7"]["coverage"]
            self.assertEqual(cov.get("baseline"), "existing_g7_marginal")
            self.assertEqual(cov.get("window", {}).get("start"), "2024-11-01")
            for lev in ("0.8", "0.95"):
                old = a["metrics"]["full"][lev]["old"]
                base = a["baseline_coverage"][lev]
                self.assertEqual(cov[lev]["n"], old["n"])
                self.assertEqual(cov[lev]["n"], base["n"])
                self.assertEqual(cov[lev]["empirical"], old["empirical"])
                self.assertEqual(cov[lev]["empirical"], base["empirical"])
                self.assertTrue(cov[lev].get("monthly"), f"{code} {lev} monthly missing")
            cond = g["g7"]["conditional"]
            dec = a["decision"]
            self.assertEqual(cond["status"], dec["status"])
            if dec["overall"]:
                self.assertTrue(dec["adopt"])
            else:
                self.assertFalse(dec["adopt"])
                self.assertEqual(dec["label"], "不采用条件覆盖、保留现有 G7 边际区间")
            exp = cond["experiment"]
            self.assertEqual(exp["rounds"], 1)
            self.assertEqual(exp["grid_size"], 216)
            self.assertEqual(exp["status"], "completed")

    def test_no_lookahead_halfwidth_invariant(self):
        rng = np.random.default_rng(7)
        n = 150
        y = rng.normal(0, 1, n)
        pred = np.zeros(n)
        ages = np.linspace(0, 120, n)
        covs = np.full(n, 80.0)
        base = conditional_half_widths(y, pred, ages, covs, 0.2, 0.25, 0.92)["half80"]
        t = 100
        y2 = y.copy()
        y2[t:] = y2[t:] + 50.0  # 篡改 t 及以后
        mut = conditional_half_widths(y2, pred, ages, covs, 0.2, 0.25, 0.92)["half80"]
        # 宽度 t 只依赖 t-2 及以前残差：t 与 t+1 的宽度都必须不变；t+2 才可使用 t 的残差
        self.assertTrue(np.isfinite(base[t]))
        self.assertAlmostEqual(float(base[t]), float(mut[t]), places=12)
        self.assertAlmostEqual(float(base[t + 1]), float(mut[t + 1]), places=12)
        self.assertNotAlmostEqual(float(base[t + 2]), float(mut[t + 2]), places=6)


if __name__ == "__main__":
    unittest.main()
