# -*- coding: utf-8 -*-
"""S1-05 台账三态 与 S1-07 前瞻评估协议。"""
import csv
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.forward_eval import build_report, evaluate_fund

ROOT = Path(__file__).resolve().parents[1]
ALLOWED = {"replay", "shadow", "live_freeze"}


class TestLedgerEvidence(unittest.TestCase):
    def test_new_fund_csv_evidence(self):
        for code, replay_n, live_n in (("539002", 634, 1), ("002891", 669, 1)):
            p = ROOT / "output" / "funds" / code / "predictions_ledger.csv"
            with p.open(encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), replay_n + live_n)
            evs = [r.get("evidence") for r in rows]
            self.assertTrue(set(evs) <= ALLOWED)
            self.assertEqual(evs.count("replay"), replay_n)
            self.assertEqual(evs.count("live_freeze"), live_n)
            self.assertEqual(evs.count("shadow"), 0)

    def test_012920_ledger_untouched_r2(self):
        p = ROOT / "output" / "funds" / "012920" / "predictions_ledger.csv"
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        self.assertTrue(h.startswith("6f34e41c"), h)
        with p.open(encoding="utf-8-sig", newline="") as f:
            hdr = next(csv.reader(f))
        self.assertNotIn("evidence", hdr)  # 012920 历史输出不重写，由适配层推断

    def test_payload_adapter_012920_three_state(self):
        from fundcore.payload.v1_builder import build_v1_payload
        raw = json.loads((ROOT / "site" / "site_data.json").read_text(encoding="utf-8"))
        p = build_v1_payload("012920", raw, {})
        s = p["ledger"]["summary"]
        self.assertEqual(s, {"replay": 31, "shadow": 1, "live": 1})
        ls = p["live"]["ledger_summary"]
        self.assertEqual(ls["n"], 33)
        self.assertEqual(ls["forward_start"], "2026-12-31")
        rows = p["live"]["ledger"]
        self.assertEqual(sum(1 for r in rows if r["evidence"] == "live_freeze"), 1)
        self.assertEqual(sum(1 for r in rows if r["evidence"] == "shadow"), 1)


class TestForwardEval(unittest.TestCase):
    def test_cli_insufficient_sample(self):
        r = subprocess.run([sys.executable, "scripts/forward_eval.py", "--code", "012920"],
                           cwd=str(ROOT), capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        d = json.loads(r.stdout)
        self.assertEqual(d["status"], "insufficient_sample")
        self.assertEqual(d["n"], 1)
        self.assertEqual(d["funds"]["012920"]["status"], "insufficient_sample")
        self.assertEqual(d["funds"]["012920"]["n_labeled"], 0)

    def test_complete_synthetic_60_days(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            od = root / "output" / "funds" / "012920"
            od.mkdir(parents=True)
            cols = ["prediction_id", "valuation_date", "created_at", "cutoff_at", "snapshot_id", "source",
                    "m1_bench", "m2_hold", "m3_factor", "m4_aug", "m5_ensemble", "status", "actual_ret_pct",
                    "actual_nav", "pred_main", "main_lo80", "main_hi80", "main_lo95", "main_hi95",
                    "champion_model", "record_kind", "evidence"]
            with (od / "predictions_ledger.csv").open("w", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, fieldnames=cols); w.writeheader()
                for i in range(60):
                    d = f"2027-{1 + (i // 20):02d}-{4 + (i % 20):02d}"
                    w.writerow({"prediction_id": f"LIVE-{d}", "valuation_date": d, "source": "live",
                                "status": "backfilled", "actual_ret_pct": "0.0", "pred_main": "2.0",
                                "main_lo80": "-1.0", "main_hi80": "1.0", "main_lo95": "-2.0", "main_hi95": "2.0",
                                "record_kind": "live_freeze", "evidence": "live_freeze"})
            (root / "output" / "eval_protocol_012920.json").write_text(
                json.dumps({"ranking": {"champion_mae": 1.0}}), encoding="utf-8")
            res = evaluate_fund("012920", root=root)
            self.assertEqual(res["status"], "complete")
            self.assertEqual(res["n_labeled"], 60)
            self.assertAlmostEqual(res["mae"], 2.0, places=3)
            self.assertEqual(res["coverage"]["0.8"], 1.0)
            self.assertEqual(res["coverage"]["0.95"], 1.0)
            self.assertEqual(res["walk_forward_mae"], 1.0)
            self.assertAlmostEqual(res["mae_ratio_vs_walk_forward"], 2.0, places=3)
            self.assertTrue(res["trigger_model_review"])
            self.assertEqual(res["action"], "model_review")


if __name__ == "__main__":
    unittest.main()
