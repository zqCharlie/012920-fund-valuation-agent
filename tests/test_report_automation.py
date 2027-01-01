# -*- coding: utf-8 -*-
"""定期报告自动更新链路回归：动态年份、公告日、就绪状态与预填提示。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
DATA, OUT = ROOT / "data", ROOT / "output"


class TestReportAutomation(unittest.TestCase):
    def test_fetch_holdings_year_range_is_dynamic(self):
        import fetch_data
        src = (ROOT / "src" / "fetch_data.py").read_text(encoding="utf-8")
        self.assertIn("date.today().year + 1", src)
        self.assertEqual(fetch_data.SLOW_TTL_HOURS, 24)

    def test_full_pub_reads_disclosure_events_dynamically(self):
        import gn_models
        self.assertEqual(gn_models.FULL_PUB.get("2026-06-30"), "2026-08-31")
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "disclosure_events.csv"
            pd.DataFrame([
                {"event_type": "年报", "report_date": "2026-12-31", "pub_date": "2027-03-31"},
                {"event_type": "季报", "report_date": "2027-03-31", "pub_date": "2027-04-21"},
            ]).to_csv(p, index=False)
            mp = gn_models._load_full_pub(p)
        self.assertEqual(mp.get("2026-12-31"), "2027-03-31")
        self.assertNotIn("2027-03-31", mp)  # 季报不是全持仓公告日

    def test_report_update_status_current_all_ready(self):
        import gn_models
        st = gn_models.build_report_update_status(write=False)
        self.assertEqual(st["tracked_from"], "2024-09-30")
        self.assertEqual(st["summary"]["pending_manual"], 0)
        self.assertEqual(st["summary"]["events"], st["summary"]["ready"])
        self.assertEqual(st["events"][-1]["report_period"], "2026Q3")
        self.assertTrue((OUT / "report_update_status.json").exists())

    def test_alloc_prefill_hint(self):
        import gn_models
        a = pd.read_csv(DATA / "asset_alloc.csv", dtype={"report_date": str})
        h = gn_models._alloc_prefill("2026-09-30", a.set_index("report_date"))
        self.assertEqual(h["eq_nav"], 88.32)
        self.assertAlmostEqual(h["nav"], 9643703109.74, delta=1e7)
        q = json.loads((DATA / "quarterly_ref.json").read_text(encoding="utf-8"))["2026-09-30"]
        self.assertAlmostEqual(h["eq_nav"], q["eq_nav"], places=2)


if __name__ == "__main__":
    unittest.main()
