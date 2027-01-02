# -*- coding: utf-8 -*-
"""V3.3.0–V3.3.5：lockbox.v2/G7、模型补齐、质量引擎、台账与统一数据包回归。"""
import hashlib
import json
import unittest
from pathlib import Path
import sys
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fundcore.registry import get_registry  # noqa: E402
from fundcore.quality_engine import position_quality, classify_quality  # noqa: E402
from fundcore.console_adapter import build_console_data  # noqa: E402


class V33Test(unittest.TestCase):
    def test_lockbox_v2_g7_metadata_and_champion_preserved(self):
        reg = get_registry(root=ROOT)
        expected = {"539002": ("M2", ["SMH", "EEM"]), "002891": ("G4", ["SMH", "HSTECH", "QQQ"])}
        for code, (champ, factors) in expected.items():
            lock = json.loads((reg.get(code).data_dir / "lockbox.json").read_text(encoding="utf-8"))
            self.assertEqual(lock["schema_version"], "lockbox.v2")
            self.assertEqual(lock["effective_from"], "2027-01-01")
            self.assertEqual(lock["first_valuation_date"], "2027-01-04")
            self.assertEqual(lock["frozen"]["champion"], champ)
            self.assertEqual(lock["frozen"]["g7"], {"model": "conformal", "based_on": champ, "K": 120, "LAG": 2})
            self.assertEqual(lock["frozen_params"]["champion"], champ)
            self.assertEqual(lock["frozen_params"]["W"], 20)
            self.assertEqual(lock["frozen_params"]["LAG"], 2)
            self.assertEqual(lock["frozen_params"]["factors"], factors)
            self.assertEqual(lock["frozen_params"]["fee_annual"], 0.014)
            self.assertEqual(lock["frozen_params"]["g5_alpha"], 5.0)
        # 012920 lockbox 不动
        p = ROOT / "data/funds/012920/lockbox.json"
        self.assertTrue(hashlib.sha256(p.read_bytes()).hexdigest().startswith("0b93b2e76e38d497"))

    def test_model_suite_outputs_and_metrics(self):
        for code in ("539002", "002891"):
            panel = pd.read_csv(ROOT / f"data/funds/{code}/model_panel.csv")
            for c in ("m3_pct", "m4_w30_pct", "m4_w60_pct", "m4_w120_pct", "m5_pct", "g6_pct",
                      "g7_lo80_pct", "g7_hi80_pct", "g7_lo95_pct", "g7_hi95_pct"):
                self.assertIn(c, panel.columns)
                self.assertTrue(panel[c].notna().any(), f"{code} {c} all null")
            m = json.loads((ROOT / f"output/funds/{code}/gn_pk_metrics.json").read_text(encoding="utf-8"))
            for k in ("m3", "m4", "m4_w30", "m4_w60", "m4_w120", "m5", "g6"):
                self.assertGreater(m["metrics"][k]["n"], 250, f"{code} {k}")
                self.assertIsNotNone(m["metrics"][k]["mae"])
            self.assertEqual(m["validation"]["g4"]["n"] > 0, True)
            # 模型产物文件存在
            for f in ("m3_betas.csv", "m4_betas.csv", "m5_expert_weights.csv", "g6_expert_weights.csv", "g7_intervals.csv"):
                self.assertTrue((ROOT / f"data/funds/{code}/model/{f}").exists(), f"{code} {f}")
            # M5 权重有效行合计接近 100
            w = pd.read_csv(ROOT / f"data/funds/{code}/model/m5_expert_weights.csv")
            sums = w[["e_m2", "e_aug30", "e_aug60", "e_aug120"]].sum(axis=1).dropna()
            self.assertTrue(((sums - 100).abs() < 0.5).any())
            gov = json.loads((ROOT / f"output/funds/{code}/gn_governance.json").read_text(encoding="utf-8"))
            self.assertIn("g6", gov)
            self.assertIn("g7", gov)
            self.assertTrue(gov["g6"]["metrics"]["n"] > 250)

    def test_quality_engine_002891_annual_check(self):
        q = position_quality(40.84, proxy_weight_pct=0.0, covered_weight_pct=40.84,
                             snapshot_asof="2024-12-31", quality_asof="2024-12-31", ref_eq_nav=40.87)
        self.assertEqual(q["report_check"], "match")
        self.assertEqual(q["vs_report_eq_nav_pp"], -0.03)
        q2 = classify_quality(q)
        self.assertIn(q2["level"], ("high", "medium", "warning"))
        self.assertIn("input_hash", q2)
        # 确定性
        self.assertEqual(q["input_hash"], position_quality(40.84, 0.0, 40.84, "2024-12-31", "2024-12-31", 40.87)["input_hash"])
        chk = json.loads((ROOT / "output/funds/002891/annual_2024_asset_check.json").read_text(encoding="utf-8"))
        self.assertEqual(chk["report_equity_pct_of_nav"], 40.87)
        self.assertEqual(chk["holdings_full_weight_pct"], 40.84)
        # 002891 全持仓快照不再因 40.84% 标解析异常
        pay = build_console_data("002891")
        snaps = {s["date"]: s for s in pay["fund"]["holdings_snapshots"]}
        self.assertEqual(snaps["2024-12-31"]["flag"], "")
        self.assertEqual(snaps["2024-12-31"]["report_check"]["status"], "match")
        self.assertFalse(any(a.get("date") == "2024-12-31" and a.get("type") == "holdings_parse" for a in pay["fund"]["anomalies"]))

    def test_ledger_record_kind_and_real_model_columns(self):
        for code in ("539002", "002891"):
            led = pd.read_csv(ROOT / f"output/funds/{code}/predictions_ledger.csv", dtype=str)
            self.assertIn("record_kind", led.columns)
            self.assertTrue(set(led["record_kind"]) <= {"replay", "live_freeze", "official_backfill"})
            self.assertTrue((led["record_kind"] == "replay").any())
            self.assertTrue((led["record_kind"] == "live_freeze").any())
            # 回放行 m3/m4/m5 为真实模型而非 g3/g4/g5 别名占位
            r = led[led["record_kind"] == "replay"].iloc[-1]
            self.assertNotEqual(r["m3_factor"], r["g3_core"])
            self.assertTrue(pd.notna(pd.to_numeric(r["m4_aug"], errors="coerce")))

    def test_console_payload_exposes_new_models(self):
        for code in ("539002", "002891"):
            p = build_console_data(code)
            self.assertEqual(p["schema"], "console-v3.1")
            for k in ("m3", "m4", "m5"):
                self.assertIn(k, p["panel"]["order"])
                self.assertTrue(any(x is not None for x in p["panel"]["models"][k]))
            self.assertEqual(len(p["panel"]["windows"]["w60"]), len(p["panel"]["dates"]))
            self.assertTrue(p["caps"]["m3"] and p["caps"]["m4"] and p["caps"]["m5"] and p["caps"]["g6"])
            self.assertGreater(len(p["betas"]["cols"]), 0)
            self.assertEqual(len(p["weights"]["e_m2"]), len(p["panel"]["dates"]))
            self.assertIsNotNone(p["weights"]["e_m2"][-1])
            self.assertIn("g6", p["gn"]["gov"])
            self.assertTrue(p["quality"].get("input_hash"))


if __name__ == "__main__":
    unittest.main()
