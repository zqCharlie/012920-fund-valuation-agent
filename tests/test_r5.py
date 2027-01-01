# -*- coding: utf-8 -*-
import json, sys, unittest
from pathlib import Path
import pandas as pd
ROOT = Path(__file__).resolve().parents[1]
DATA, OUT = ROOT / "data", ROOT / "output"

class TestR5(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r5 = json.loads((OUT / "r5_audit.json").read_text(encoding="utf-8"))
        cls.hold = pd.read_csv(DATA / "cohort_holdings_pit.csv", dtype={"fund_code": str, "code": str})
        cls.full = pd.read_csv(DATA / "cohort_full_holdings.csv", dtype={"fund_code": str, "code": str})

    def test_pit_publish_dates(self):
        self.assertEqual(len(self.hold), 450)
        self.assertTrue(self.hold["publish_date"].notna().all())
        self.assertTrue((self.hold["publish_date"] > self.hold["report_date"]).all())
        self.assertGreater(self.hold["lag_days"].min(), 10)
        self.assertLess(self.hold["lag_days"].max(), 60)

    def test_full_holdings_and_overlap(self):
        self.assertEqual(len(self.full), 1060)
        self.assertEqual(set(self.full["report_date"].unique()), {"2024-06-30", "2025-06-30", "2026-06-30"})
        f26 = self.r5["cohort_full_overlap"]["2026-06-30"]
        for c in ("001513", "010013", "506002"):
            self.assertGreater(f26[c]["shared_n"], f26[c]["top10_shared_n"])
            self.assertGreater(f26[c]["shared_weight_in_012920_pct"], 10)

    def test_security_master_merged(self):
        sm = pd.read_csv(DATA / "security_master.csv", dtype=str)
        self.assertGreaterEqual(len(sm), 450)
        self.assertEqual(sm["code"].str.upper().nunique(), len(sm))
        codes = set(sm["code"].astype(str))
        self.assertIn("300308", codes)
        self.assertEqual(self.r5["security_master"]["before"] + self.r5["security_master"]["added"], len(sm))

    def test_fx_and_hk_metadata(self):
        fx = self.r5["mr4_fx"]["master_usd_cny"]
        self.assertGreater(fx["corr_cny"], 0.9)
        self.assertGreaterEqual(fx["n"], 96)
        hk = json.loads((DATA / "hk_shadow.json").read_text(encoding="utf-8"))
        self.assertEqual(len(hk["source"]["sha256"]), 64)
        self.assertEqual(hk["source"]["pages"], 2)
        self.assertEqual(hk["source"]["page_refs"]["top10"], 2)
        self.assertEqual(hk["rdma"] if False else hk["rmb_share"]["master_LU3410895637"]["monthly_point_nav"], 83.414)

    def test_mr6_r5_no_premature_promotion(self):
        mr = self.r5["mr6_r5"]
        self.assertFalse(mr["theme_etf"]["G4_plus_theme"]["significant_better"])
        self.assertFalse(mr["g3_dynamic_lambda"]["G4_dyn"]["significant_better"])
        self.assertIn("主推 G4", mr["verdict"]["action"])
        reg = (OUT / "model_registry.csv").read_text(encoding="utf-8")
        self.assertIn("G4", reg)
        self.assertNotIn("C2", reg)

    def test_pending_and_site_data(self):
        items = " ".join(x["item"] for x in self.r5["pending"])
        self.assertIn("C1", items)
        self.assertIn("RMB", items)
        sd = json.loads((ROOT / "site" / "site_data.json").read_text(encoding="utf-8"))
        self.assertIn("r5", sd["gn"])
        self.assertGreater(len(sd["gn"]["r5"]["disclosure_frequency"]), 3)

if __name__ == "__main__":
    unittest.main()
