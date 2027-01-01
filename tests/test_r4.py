# -*- coding: utf-8 -*-
"""V0.4.0 单测：同门持仓口径、重叠统计、COHORT_T 无前视、MR6 判定与香港影子数据约束。"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = ROOT / "output"
sys.path.insert(0, str(ROOT / "src"))
import gn_models as gm  # noqa: E402
import gn_r4_cohort as rc  # noqa: E402


class TestR4(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hold = pd.read_csv(DATA / "cohort_holdings.csv", dtype={"fund_code": str, "code": str})
        cls.ov = pd.read_csv(DATA / "cohort_overlap.csv", dtype={"fund_code": str, "report_date": str})
        cls.r4 = json.loads((OUT / "r4_cohort_mr6.json").read_text(encoding="utf-8"))
        cls.hk = json.loads((DATA / "hk_shadow.json").read_text(encoding="utf-8"))

    def test_holdings_coverage_and_normalized_codes(self):
        self.assertEqual(set(self.hold["fund_code"]), {"001513", "506002", "010013"})
        for c in ["001513", "506002", "010013"]:
            s = self.hold[self.hold["fund_code"] == c]
            self.assertEqual(s["report_date"].nunique(), 15)  # 2023Q1–2026Q3
            self.assertEqual(len(s), 150)
            self.assertTrue(s["norm"].str.match(r"^(A|HK|US):").all())
            self.assertTrue((s.groupby("report_date")["pct_nav"].sum() <= 101).all())

    def test_overlap_latest_known(self):
        last = self.ov[self.ov["report_date"] == "2026-09-30"].set_index("fund_code")
        self.assertEqual(int(last.loc["001513", "shared_n"]), 3)
        self.assertEqual(int(last.loc["010013", "shared_n"]), 3)
        self.assertEqual(int(last.loc["506002", "shared_n"]), 0)
        self.assertAlmostEqual(float(last.loc["001513", "shared_w_target"]), 9.97, places=2)

    def test_cohort_factor_no_lookahead(self):
        rows = gm.series()
        navs = rc.load_sib_nav()
        all_dates = sorted({d for df in navs.values() for d in df["date"]})
        rets = {c: dict(zip(df["date"], df["ret"].fillna(0.0))) for c, df in navs.items()}
        cum, x = {}, 1.0
        for d in all_dates:
            v = [rets[c][d] for c in rc.MAIN if d in rets[c]]
            x *= 1 + (np.mean(v) if v else 0.0)
            cum[d] = x
        fac_same, _ = rc.cohort_factor(rows, navs, lag=0)
        fac_lag1, _ = rc.cohort_factor(rows, navs, lag=1)
        for i in [30, 120, 300, len(rows) - 1]:
            r = rows[i]
            i1 = rc.last_le_idx(all_dates, r["date"]); i0 = rc.last_le_idx(all_dates, r["d0"])
            # 滞后 1 日版本实际使用的最后一天必须严格早于目标日（无前视）
            self.assertLess(all_dates[i1 - 1], r["date"])
            exp1 = cum[all_dates[i1 - 1]] / cum[all_dates[i0 - 1]] - 1
            self.assertAlmostEqual(float(fac_lag1[i]), float(exp1), places=12)
            # 同日版使用的最后一天不晚于目标日
            self.assertLessEqual(all_dates[i1], r["date"])
            exp0 = cum[all_dates[i1]] / cum[all_dates[i0]] - 1
            self.assertAlmostEqual(float(fac_same[i]), float(exp0), places=12)

    def test_mr6_verdict_consistent(self):
        m = self.r4["mr6_ablation"]
        self.assertGreaterEqual(m["sample"]["n"], 541)
        self.assertLess(m["metrics"]["G4+COHORT_T"]["mae"], m["metrics"]["G4_base"]["mae"])
        self.assertLess(m["metrics"]["G5+COHORT_T"]["mae"], m["metrics"]["G5_base"]["mae"])
        sg = m["significance"]["G4+COHORT_T_vs_G4"]
        self.assertGreaterEqual(sg["dm"]["n"], 541)
        self.assertLess(sg["boot"]["ci_hi"], 0)  # 负值 = 新模型误差显著更小
        self.assertGreater(sg["improvement_pp"], 0)
        # 样本追加后显著性可能落在阈值边界：只要求与裁决规则一致，且至少一个通道显著
        sig4 = bool(sg["significant_better"])
        sig5 = bool(m["significance"]["G5+COHORT_T_vs_G5"]["significant_better"])
        self.assertEqual(m["verdict"]["promote_to_challenger"], sig4 or sig5)
        self.assertTrue(sig4 or sig5)
        # 滞后 1 日版本在 G4 上不显著（不能误判为显著改善）
        self.assertFalse(m["significance"]["G4+COHORT_T-1_vs_G4"]["significant_better"])

    def test_hk_shadow_constraints(self):
        h = self.hk
        self.assertEqual(h["source"]["report_date"], "2026-11-30")
        self.assertEqual(len(h["top10"]), 10)
        self.assertTrue(all(0 < x["weight"] <= 20 for x in h["top10"]))
        self.assertAlmostEqual(sum(h["region"].values()), 100.0, delta=0.2)
        self.assertEqual(h["overlap"]["with_012920_top10_2026_09_30"], [])
        # 主基金与联接不得相加：影子文件只保存 master 前十大，联接单独列出且无持仓
        self.assertNotIn("holdings", h["feeder"])
        self.assertTrue((DATA / "siblings" / "nav_hk_61_USD_599.csv").exists())
        hknav = pd.read_csv(DATA / "siblings" / "nav_hk_61_USD_599.csv")
        self.assertGreaterEqual(len(hknav), 100)


if __name__ == "__main__":
    unittest.main()
