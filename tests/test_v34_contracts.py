# -*- coding: utf-8 -*-
"""V3.3.2/V3.4 验收：统一 console_payload.v1 契约、经理研究数据与台账一致性。"""
import json
import sys
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from fundcore.contracts import validate_console_payload
from fundcore.payload.v1_builder import build_v1_payload
from fundcore.console_adapter import build_all_console_data


class V34ContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payloads = build_all_console_data(codes=["539002", "002891"])

    def test_v1_builder_validates_new_and_legacy(self):
        for code in ("539002", "002891"):
            v1 = build_v1_payload(code, self.payloads[code])
            self.assertEqual(validate_console_payload(v1), [], code)
            self.assertEqual(v1["schema_version"], "console_payload.v1")
            self.assertIn("overview", v1)
            self.assertIn("realtime", v1)
            self.assertIn("manager", v1)
            self.assertEqual(v1["realtime"]["today_live"]["status"], "available")
            self.assertIn("blocks", v1["quality"])
            self.assertEqual(len(v1["quality"]["blocks"]), 2)
            self.assertTrue(v1["meta"]["capabilities"]["models"])
        legacy = json.loads((ROOT / "site" / "site_data.json").read_text(encoding="utf-8"))
        v1_legacy = build_v1_payload("012920", legacy, None)
        self.assertEqual(validate_console_payload(v1_legacy), [])
        self.assertEqual(v1_legacy["fund"]["code"], "012920")
        self.assertEqual(v1_legacy["fund"]["inception_date"], "2022-01-11")

    def test_metric_and_ranking_window_metadata(self):
        expected = {"539002": (689, 231, "M2", 9), "002891": (727, 241, "G4", 1)}
        for code, (full_n, rep_n, model, rank) in expected.items():
            v1 = build_v1_payload(code, self.payloads[code])
            meta = v1["meta"]
            self.assertEqual(meta["metrics_window"]["n"], full_n, code)
            self.assertEqual(meta["metrics_window"]["start"], "2024-01-02", code)
            self.assertEqual(meta["metrics_window"]["end"], "2026-12-30", code)
            rk = meta["ranking"]
            self.assertEqual(rk["window"]["start"], "2026-01-05", code)
            self.assertEqual(rk["window"]["end"], "2026-12-30", code)
            self.assertEqual(rk["window"]["n"], rep_n, code)
            self.assertIn("2026", rk["window"]["short_label"], code)
            rm = meta["reporting_metrics"]
            self.assertEqual(rm["model"], model, code)
            self.assertEqual(rm["n"], rep_n, code)
            self.assertEqual(rm["rank"], rank, code)
            for field in ("mae", "rmse", "hit", "corr", "within_1pp"):
                self.assertIsNotNone(rm.get(field), f"{code} {field}")
            for mk, mv in v1["gn"]["metrics"].items():
                if isinstance(mv, dict) and mv.get("n"):
                    self.assertEqual(mv["window"]["n"], full_n, f"{code} {mk}")
        legacy = build_v1_payload("012920", json.loads((ROOT / "site" / "site_data.json").read_text(encoding="utf-8")), None)
        self.assertEqual(legacy["meta"]["metrics_window"]["n"], 542)
        self.assertEqual(legacy["meta"]["reporting_metrics"]["n"], 241)
        self.assertEqual(legacy["meta"]["reporting_metrics"]["model"], "G4")

    def test_contract_rejects_missing_key(self):
        v1 = build_v1_payload("539002", self.payloads["539002"])
        broken = dict(v1)
        broken.pop("manager")
        errs = validate_console_payload(broken)
        self.assertTrue(any("manager" in e for e in errs))

    def test_manager_research_payloads(self):
        p39 = self.payloads["539002"]
        self.assertTrue(p39["caps"].get("manager_research"))
        r39 = p39["research"]
        self.assertEqual(r39["schema_version"], "manager_research_console.v1")
        self.assertEqual(len(r39["outlook"]["reports"]), 28)
        self.assertFalse(r39["cohort"]["has_peers"])
        self.assertEqual(r39["manifest"]["modules"]["mr2_cohort"]["status"], "not_applicable")
        self.assertEqual(r39["hk"]["status"], "not_applicable")
        v39 = build_v1_payload("539002", p39)
        self.assertEqual(v39["meta"]["sample"]["public"]["n"], 515)
        self.assertEqual(v39["meta"]["sample"]["public"]["start"], "2024-10-11")

        p89 = self.payloads["002891"]
        r89 = p89["research"]
        self.assertTrue(r89["cohort"]["has_peers"])
        self.assertEqual(len(r89["outlook"]["reports"]), 28)
        mm = r89["cohort"]["mr6"]["metrics"]
        self.assertEqual(mm["n"], 482)
        self.assertFalse(r89["cohort"]["mr6"]["verdict"]["promote_to_challenger"])
        self.assertGreater(mm["dm_stat"], 0)
        self.assertEqual(len(r89["master"]["managers"]), 3)
        v89 = build_v1_payload("002891", p89)
        self.assertEqual(v89["meta"]["sample"]["public"]["n"], 542)

    def test_master_inception_and_security_audit(self):
        for code in ("539002", "002891"):
            m = json.loads((ROOT / "data" / "funds" / code / "manager_master.json").read_text(encoding="utf-8"))
            self.assertEqual(m["schema_version"], "manager_master.v2")
            self.assertTrue(m["checks"]["consistent_with_product"])
        m0 = json.loads((ROOT / "data" / "funds" / "012920" / "manager_master.json").read_text(encoding="utf-8"))
        self.assertEqual(m0["schema_version"], "manager_master.v2")
        self.assertEqual(m0["checks"]["fixed_from"], "2021-01-28")
        sm = pd.read_csv(ROOT / "data" / "common" / "security_master.csv")
        self.assertEqual(len(sm), 1189)
        audit = json.loads((ROOT / "output" / "r5_audit.json").read_text(encoding="utf-8"))
        self.assertEqual(audit["security_master"]["before"], 810)
        self.assertEqual(audit["security_master"]["added"], 379)
        self.assertEqual(audit["security_master"]["after"], 1189)

    def test_replay_ledger_matches_model_panel(self):
        for code in ("539002", "002891"):
            led = pd.read_csv(ROOT / "output" / "funds" / code / "predictions_ledger.csv", dtype=str)
            pan = pd.read_csv(ROOT / "data" / "funds" / code / "model_panel.csv", dtype=str).set_index("date")
            rep = led[led.get("record_kind").fillna("") == "replay"]
            self.assertGreater(len(rep), 600)
            mx = 0.0
            for _, r in rep.iterrows():
                p = pan.loc[r["valuation_date"]]
                for lk, pk in (("m2_hold", "m2_pct"), ("m3_factor", "m3_pct"), ("g4_calib", "g4_pct"),
                               ("m4_aug", "m4_pct"), ("m5_ensemble", "m5_pct"), ("pred_main", "pred_main_pct")):
                    if pd.notna(r.get(lk)) and pd.notna(p.get(pk)):
                        mx = max(mx, abs(float(r[lk]) - float(p[pk])))
            self.assertLessEqual(mx, 0.002, code)

    def test_site_includes_core_and_contract(self):
        html = (ROOT / "valuation-console.html").read_text(encoding="utf-8")
        for token in ("window.FV", "managerPanels", "console_payload.v1", "fv-wrap-table"):
            self.assertTrue(token in html, token)


if __name__ == "__main__":
    unittest.main()
