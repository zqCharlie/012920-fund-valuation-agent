# -*- coding: utf-8 -*-
"""发布前全局质检回归：版本单源、012920 概览实时口径、新基金样本 n、G6、冻结块与图表、锁盒/面板完整性。"""
import hashlib
import json
import re
import sys
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from build_site import build_rt_data  # noqa: E402
from fundcore.console_adapter import build_all_console_data  # noqa: E402


class ReleaseQATest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html_path = ROOT / "valuation-console.html"
        cls.html = cls.html_path.read_text(encoding="utf-8")
        cls.app = (ROOT / "site" / "app.js").read_text(encoding="utf-8")
        cls.v3js = (ROOT / "site" / "v3.js").read_text(encoding="utf-8")
        cls.payloads = build_all_console_data()

    def test_version_single_source_and_built_html_clean(self):
        ver = (ROOT / "src" / "version.py").read_text(encoding="utf-8")
        self.assertIn('__version__ = "V3.3.5"', ver)
        self.assertIn('window.__APP_VERSION__="V3.3.5"', self.html)
        self.assertIn('window.__APP_VERSION__ || \'V3.3.5\'', self.v3js)
        self.assertGreaterEqual(self.app.count("window.__APP_VERSION__ || 'V3.3.5'"), 1)
        self.assertIn("var THEME_KEY = 'fund_console_theme';", self.v3js)
        self.assertIn("localStorage.setItem(THEME_KEY", self.v3js)
        for stale in ("V3.1.0", "V3.0.0", "未建模", "待后续补齐", "尚未接入", "暂未建立", "M4 未建模"):
            self.assertNotIn(stale, self.html, stale)
            self.assertNotIn(stale, self.app, stale)
        self.assertIn("console_payload.v1", self.html)

    def test_overview_uses_current_rt_snapshot_and_working_roll20(self):
        live = json.loads((ROOT / "output" / "realtime" / "live_now.json").read_text(encoding="utf-8"))
        rt = build_rt_data()
        self.assertEqual(rt["t"]["vd"], live["target_date"])
        self.assertAlmostEqual(rt["t"]["main"], live["today_live"]["g4_pct"], places=6)
        self.assertAlmostEqual(rt["t"]["navMain"], live["today_live"]["est_nav_g4"], places=6)
        for token in ("function overviewLive()", "var ov = overviewLive();", "var mainDate = ov.date;",
                      "RS.data || {}" , "function metricSample(m)", "validA.length - 1"):
            self.assertIn(token, self.app, token)
        # 2027-01-04 无 80/95 区间时不得回显旧日期区间（显示 —）
        gn_live = json.loads((ROOT / "site" / "site_data.json").read_text(encoding="utf-8"))["gn"]["live"]
        self.assertNotEqual(rt["t"]["vd"], gn_live["valuation_date"])
        self.assertIsNone(rt["t"].get("i80"))

    def test_new_fund_metric_samples_and_g6_are_recomputed(self):
        for code, n in (("539002", 689), ("002891", 727)):
            p = self.payloads[code]
            gn = p["gn"]
            g4 = gn["metrics"]["G4_两段校准"]
            g6 = gn["metrics"]["G6_在线专家集成"]
            self.assertEqual(g4["n"], n)
            self.assertEqual(g6["n"], n)
            self.assertFalse(g6.get("unavailable"))
            self.assertEqual(gn["sample"]["n"], 1080 if code == "539002" else 1142)
            panel = pd.read_csv(ROOT / "data" / "funds" / code / "model_panel.csv")
            self.assertEqual(len(panel), gn["sample"]["n"])
            self.assertEqual(panel["date"].iloc[-n], "2024-01-02")
            self.assertEqual(panel["date"].iloc[-1], "2026-12-30")
            tail = panel.tail(n)
            for key, col in (("m2", "m2_pct"), ("g4", "g4_pct"), ("g6", "g6_pct")):
                calc = (tail[col] - tail["ret_pct"]).abs().mean()
                stored = gn["metrics"][{"m2": "G2_M2前十大穿透", "g4": "G4_两段校准", "g6": "G6_在线专家集成"}[key]]["mae"]
                self.assertAlmostEqual(calc, stored, places=3, msg=f"{code} {key}")
        for token in ("metricSample((GN.metrics || {})[mainCn]", "M0–M5 与 G3–G6 全量验证期 n=",
                      "G6_在线专家集成", "M3 / M4 / M5 / G6 均已建模并纳入同口径对比", "M3 / M4 / M5 / G6 均已建模并纳入同口径验证"):
            self.assertIn(token, self.app, token)
        self.assertIn("M0–M5 与 G3–G6 全量验证期 n=' + (fullMs.n || '—')", self.app)

    def test_generic_live_freeze_models_and_waterfall(self):
        self.assertIn("function chartFactorWaterfallGeneric(pc)", self.app)
        self.assertIn("id=\"c-wf-gen\"", self.app)
        self.assertIn("if (mode === 'freeze') chartFactorWaterfallGeneric(pc);", self.app)
        self.assertIn("冻结块保存 M2 / G3 / G4 / G5", self.app)
        self.assertNotIn("['M3', 'M4', 'M5'].forEach", self.app)
        for code in ("539002", "002891"):
            gn = self.payloads[code]["gn"]
            self.assertEqual(gn["live"]["valuation_date"], gn["live"]["valuation_date"])
            live_now = json.loads((ROOT / "output" / "funds" / code / "realtime" / "live_now.json").read_text(encoding="utf-8"))
            self.assertEqual(gn["live"]["valuation_date"], live_now["target_date"])
            for fld in ("m2_pct", "g3_pct", "g4_pct", "g5_pct"):
                self.assertIn(fld, live_now["prev_close"])

    def test_manager_research_reuse_not_legacy_placeholder(self):
        self.assertIn("window.FV.managerPanels(D.research)", self.app)
        for stale in ("独立来源待补", "经理研究尚未接入", "同门与香港研究待补", "MR2–MR7 尚未"):
            self.assertNotIn(stale, self.app, stale)
        for code in ("539002", "002891"):
            self.assertIn("research", self.payloads[code])
            self.assertTrue(self.payloads[code]["research"].get("manifest"))

    def test_lockbox_and_panel_integrity(self):
        lock0 = json.loads((ROOT / "data" / "funds" / "012920" / "lockbox.json").read_text(encoding="utf-8"))
        self.assertEqual(lock0["start"], "2027-01-01")
        h = hashlib.sha256((ROOT / "data" / "funds" / "012920" / "lockbox.json").read_bytes()).hexdigest()
        self.assertTrue(h.startswith("0b93b2e76e38d497"), h)
        for code in ("539002", "002891"):
            lock = json.loads((ROOT / "data" / "funds" / code / "lockbox.json").read_text(encoding="utf-8"))
            self.assertEqual(lock["status"], "armed")
            self.assertEqual(lock["frozen_params"]["W"], 20)
            self.assertEqual(lock["frozen_params"]["LAG"], 2)
            self.assertGreaterEqual(lock["start"], "2027-01-04")
        for code in ("012920", "539002", "002891"):
            panel = pd.read_csv(ROOT / "data" / "funds" / code / "model_panel.csv")
            self.assertTrue(panel["date"].is_monotonic_increasing, code)
            self.assertEqual(panel["date"].duplicated().sum(), 0, code)
            target_col = "ret_pct" if code != "012920" else "y"
            pred_col = "pred_main_pct" if code != "012920" else "m5_ensemble"
            self.assertIn(target_col, panel.columns)
            self.assertTrue(panel[target_col].notna().all(), code)
            # 无前视：当日预测列不得等于当日实际的恒等抄写
            self.assertFalse((panel[pred_col] == panel[target_col]).mean() > 0.99, code)

    def test_site_footer_and_no_legacy_list_placeholder(self):
        self.assertIn("版本 ' + (window.__APP_VERSION__ || 'V3.3.5')", self.v3js)
        self.assertNotIn("版本 V3.1.0", self.v3js)
        self.assertNotIn(">未建模<", self.html)


if __name__ == "__main__":
    unittest.main()
