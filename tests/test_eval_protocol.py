# -*- coding: utf-8 -*-
"""S1-01 评估协议：选型窗口与汇报窗口硬隔离 + 输出一致性。"""
import copy
import json
import unittest
from pathlib import Path

from fundcore.evaluation import assert_windows_disjoint, load_protocol

ROOT = Path(__file__).resolve().parents[1]


class EvalProtocolTest(unittest.TestCase):
    def test_windows_disjoint(self):
        proto = load_protocol(ROOT)
        res = assert_windows_disjoint(proto)
        self.assertTrue(res["passed"])
        self.assertLess(proto["selection"]["end"], proto["reporting"]["start"])

    def test_overlap_rejected(self):
        proto = copy.deepcopy(load_protocol(ROOT))
        proto["reporting"]["start"] = proto["selection"]["end"]
        with self.assertRaises(AssertionError):
            assert_windows_disjoint(proto)

    def test_outputs_match_protocol(self):
        proto = load_protocol(ROOT)
        for code in ("012920", "539002", "002891"):
            d = json.loads((ROOT / "output" / f"eval_protocol_{code}.json").read_text(encoding="utf-8"))
            self.assertFalse(d["overlap_with_selection"], code)
            self.assertTrue(d["window_assertion"]["passed"], code)
            self.assertGreaterEqual(d["reporting_window"][0], proto["reporting"]["start"], code)
            rk = d["ranking"]
            self.assertEqual(rk["reporting_window"], d["reporting_window"], code)
            self.assertGreaterEqual(rk["reporting_window"][0], proto["reporting"]["start"], code)
            self.assertLessEqual(rk["reporting_window"][1], proto["reporting"]["end"], code)
            self.assertGreaterEqual(rk["champion_rank"], 1, code)
            self.assertLessEqual(rk["champion_rank"], rk["n_candidates"], code)
            cand = {c["key"]: c for c in rk["candidates"]}
            self.assertIn(rk["champion"], cand, code)
            self.assertAlmostEqual(rk["champion_mae"], cand[rk["champion"]]["mae"], places=4)
            if rk["best"] != rk["champion"]:
                self.assertEqual(rk["significance"]["status"], "ok", code)
                self.assertIn("dm_p_value", rk["significance"], code)


    def test_ranking_window_and_metric_fields(self):
        from fundcore.evaluation import compute_ranking
        for code, champ in (("012920", "G4"), ("539002", "M2"), ("002891", "G4")):
            pk = json.loads((ROOT / "output" / "funds" / code / "gn_pk_metrics.json").read_text(encoding="utf-8"))
            rk = compute_ranking(code, pk, root=ROOT, champion=champ)
            self.assertEqual(rk["window"]["start"], "2026-01-05", code)
            self.assertEqual(rk["window"]["end"], "2026-12-30", code)
            self.assertEqual(rk["window"]["n"], rk["n_days"], code)
            self.assertIn("汇报窗口", rk["window"]["short_label"], code)
            cand = {c["key"]: c for c in rk["candidates"]}[rk["champion"]]
            for field in ("mae", "rmse", "hit", "corr", "within_0.5pp", "within_1pp", "p95_abs", "max_abs"):
                self.assertIn(field, cand, code)


if __name__ == "__main__":
    unittest.main()
