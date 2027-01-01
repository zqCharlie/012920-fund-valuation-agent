# -*- coding: utf-8 -*-
"""V0.6.0：遗漏遗留项补齐后的数据/模型/治理回归测试。"""
import json, sys, unittest
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
DATA, OUT = ROOT / "data", ROOT / "output"


class TestR6(unittest.TestCase):
    def test_security_master_upgraded(self):
        sm = pd.read_csv(DATA / "security_master.csv", dtype=str)
        self.assertGreaterEqual(len(sm), 750)
        for col in ["security_id", "code_norm", "name_cn", "name_en", "timezone", "asset_type", "aliases", "updated_at"]:
            self.assertIn(col, sm.columns)
        self.assertNotIn("UNKNOWN", set(sm["market"].dropna()))
        self.assertNotIn("UNKNOWN", set(sm["currency"].dropna()))
        r = sm[sm["code"] == "285A"].iloc[0]
        self.assertEqual(r["market"], "JP")
        self.assertEqual(r["exchange"], "TSE")
        self.assertEqual(r["currency"], "JPY")
        self.assertEqual(r["timezone"], "Asia/Tokyo")
        self.assertTrue((sm["security_id"].str.contains(":", regex=False)).all())
        self.assertFalse(sm["code_norm"].str.contains(":", regex=False).any())
        self.assertFalse(sm["source"].map(lambda s: len(str(s).split("|")) != len(set(str(s).split("|")))).any())
        self.assertFalse(sm["security_id"].duplicated().any())
        import models
        self.assertEqual(models.market_of("AAPL"), "US")
        self.assertEqual(models.market_of("285A"), "JP")
        self.assertEqual(models.market_of("BADCODE"), "US")  # 字母代码默认美股
        self.assertEqual(models.market_of("???"), "UNKNOWN")

    def test_holdings_full_traceability(self):
        h = pd.read_csv(DATA / "holdings_full.csv", dtype=str)
        self.assertEqual(len(h), 855)
        self.assertEqual(h["report_date"].nunique(), 9)
        for c in ["source_page", "page_confirmed", "parse_confidence", "parser_version", "notes"]:
            self.assertIn(c, h.columns)
        self.assertTrue((h["parser_version"] == "D5-v2").all())
        pc = h["page_confirmed"].astype(str).str.lower() == "true"
        self.assertGreater(pc.sum(), 150)
        # 仅 2025 年报与 2026 中报有原文页码
        self.assertEqual(set(h.loc[pc, "report_date"]), {"2025-12-31", "2026-06-30"})
        self.assertTrue(pd.notna(h.loc[pc, "source_page"]).all())
        self.assertTrue(h.loc[pc, "parse_confidence"].isin(["high", "medium", "low"]).all())
        self.assertGreaterEqual((h.loc[pc, "parse_confidence"] == "high").sum(), 200)
        sec = pd.read_csv(DATA / "holdings_sector.csv")
        self.assertGreater(len(sec), 0)
        chk = pd.read_csv(DATA / "holdings_full_checks.csv")
        self.assertIn("diff_pp", chk.columns)
        self.assertLessEqual(chk["diff_pp"].abs().max(), 0.6)

    def test_asset_bridge_and_fee_segments(self):
        ab = pd.read_csv(DATA / "asset_bridge.csv")
        self.assertGreaterEqual(ab["report_date"].nunique(), 14)
        for d, g in ab.groupby("report_date"):
            self.assertAlmostEqual(float(g["pct_total"].sum()), 100.0, delta=0.2, msg=str(d))
        for c in ["is_estimate", "source", "note"]:
            self.assertIn(c, ab.columns)
        est = pd.read_csv(DATA / "asset_bridge_estimated.csv")
        self.assertGreater(len(est), 10)
        self.assertTrue(est["is_estimate"].astype(str).str.lower().eq("true").any())
        sc = pd.read_csv(DATA / "share_classes.csv", dtype=str)
        t = sc[sc["share_class"] == "T"].iloc[0]
        self.assertEqual(t["code"], "030425")
        self.assertEqual(t["effective_from"], "2026-11-30")

    def test_price_data_adjustments(self):
        for f in ["prices_raw.json", "prices_adjusted.json", "fx_meta.json"]:
            self.assertTrue((DATA / f).exists(), f)
        adj = pd.read_csv(DATA / "price_adjustments.csv")
        self.assertEqual(len(adj), 18)
        self.assertIn("NVDA", set(adj["code"].astype(str)))
        an = pd.read_csv(DATA / "price_anomalies.csv")
        self.assertEqual(len(an), 10)
        self.assertFalse(an["security_key"].astype(str).str.contains("NVDA").any())
        fr = pd.read_csv(DATA / "price_freshness.csv", dtype=str)
        self.assertGreater(len(fr), 250)
        fx = json.loads((DATA / "fx_meta.json").read_text(encoding="utf-8"))
        self.assertIn("TWD", " ".join(fx.keys()) + str(fx))
        pm = pd.read_csv(DATA / "proxy_map.csv")
        self.assertEqual(len(pm), 8)
        self.assertAlmostEqual(float(pm["weight_pct_nav"].sum()), 8.91, delta=0.05)
        cal = pd.read_csv(DATA / "market_calendar.csv")
        self.assertGreater(len(cal), 600)
        self.assertIn("US", cal.columns)

    def test_data_quality_gate(self):
        q = json.loads((OUT / "data_freshness.json").read_text(encoding="utf-8"))
        self.assertIn(q["gate"], ["pass", "degraded", "blocked"])
        self.assertIn(q["gate"], ["pass", "degraded"])
        self.assertTrue(any("JP" in x for x in q.get("degraded_reasons", [])))
        dom = {d["market"]: d for d in q["domains"]}
        self.assertEqual(set(dom) >= {"US", "HK", "A", "KR", "JP", "TW", "DE"}, True)
        self.assertFalse(dom["JP"]["has_local_price"])
        self.assertAlmostEqual(dom["JP"]["proxy_only_weight_pct"], 8.53, delta=0.3)
        self.assertIn("generated_at", q)
        self.assertTrue(q["snapshot_id"].startswith("SNAP-"))

    def test_ledger_upgraded_and_consistent(self):
        l = pd.read_csv(OUT / "predictions_ledger.csv")
        for c in ["champion_model", "model_version", "g3_core", "g4_calib", "g5_ridge", "pred_main",
                  "main_lo80", "main_hi80", "main_lo95", "main_hi95", "conf_level", "snapshot_id",
                  "snapshot_asof", "weights_covered", "fee_pct", "g4_alpha", "g4_beta_core"]:
            self.assertIn(c, l.columns)
        lr = l[l["source"] == "live"].iloc[-1]
        self.assertEqual(lr["champion_model"], "G4")
        self.assertIn(lr["status"], ["pending", "backfilled"])
        self.assertTrue(pd.notna(lr["pred_main"]))
        if lr["status"] == "backfilled":
            self.assertAlmostEqual(float(lr["actual_ret_pct"]), 0.503, delta=0.01)
            self.assertAlmostEqual(float(lr["actual_nav"]), 3.1786, delta=0.0005)
            self.assertAlmostEqual(float(lr["err_main_pct"]), -0.59, delta=0.02)
        self.assertLess(lr["main_lo80"], lr["pred_main"])
        self.assertGreater(lr["main_hi80"], lr["pred_main"])
        self.assertLess(lr["main_lo95"], lr["main_lo80"])
        self.assertGreater(lr["main_hi95"], lr["main_hi80"])
        self.assertTrue(str(lr["snapshot_id"]).startswith("SNAP-"))
        self.assertEqual(lr["snapshot_asof"], "2026-09-30")
        self.assertAlmostEqual(float(lr["weights_covered"]), 88.32, delta=0.5)
        l["valuation_date"] = l["valuation_date"].astype(str)
        self.assertFalse(l[l["source"] == "live"]["valuation_date"].duplicated().any())

    def test_site_nav_status_consistent(self):
        site = json.loads((ROOT / "site" / "site_data.json").read_text(encoding="utf-8"))
        ns = json.loads((OUT / "nav_status.json").read_text(encoding="utf-8"))
        self.assertIn(ns["status"], ["published", "not_published_yet", "fetch_error", "overnight_wait", "stale_anchor", "blocked"])
        gl = site["gn"]["live"]
        lr = site["live"]["ledger"]
        live_rows = [x for x in lr if x["src"] == "live"]
        self.assertTrue(live_rows)
        ll = live_rows[0]  # 站点台账按估值日倒序，首条为最新 live 预测
        self.assertEqual(gl["status"], ll["status"])
        self.assertEqual(site["live"]["status"], ll["status"])
        if ll["status"] == "backfilled":
            self.assertAlmostEqual(float(gl["actual_ret_pct"]), float(ll["actual"]), delta=0.002)
            self.assertAlmostEqual(float(site["attr"][-1]["y"]), float(ll["actual"]), delta=0.002)
            self.assertEqual(ns["status"], "published")
        self.assertIn("nav_status", site)

    def test_governance_upgraded(self):
        g = json.loads((OUT / "gn_governance.json").read_text(encoding="utf-8"))
        conf = g["g7"]["live"]["confidence"]
        self.assertIn("data_staleness_weight", conf["factors"])
        self.assertIn("data_gate", conf["factors"])
        self.assertIn("inputs", g["g7"]["live"])
        reg = pd.DataFrame(g["registry"]) if isinstance(g["registry"], list) else pd.DataFrame(g["registry"])
        for c in ["version", "approval_status", "approved_by", "evidence"]:
            self.assertIn(c, reg.columns)
        champ = reg[reg["status"].astype(str).str.contains("champion（主推）", na=False)].iloc[0]
        self.assertEqual(champ["model"], "G4")
        self.assertTrue("人工签署" in str(champ["approval_status"]))
        for f in ["approval_log.csv", "model_registry_history.csv", "alert_log.csv", "alerts.jsonl"]:
            self.assertTrue((OUT / f).exists(), f)
        cfg = json.loads((DATA / "alert_config.json").read_text(encoding="utf-8"))
        self.assertIn("channels", cfg)
        al = pd.read_csv(OUT / "alert_log.csv")
        self.assertGreaterEqual(len(al), 1)
        self.assertIn("external_delivery", al.columns)

    def test_daily_dag_contains_r6_steps(self):
        import run_daily
        names = [s[0] for s in run_daily.STEPS]
        for s in ["security_master", "price_data", "asset_bridge", "data_quality", "daily_predict", "ledger_learn"]:
            self.assertIn(s, names)
        self.assertGreaterEqual(len(names), 20)

    def test_manager_metadata_and_style_history(self):
        m = json.loads((DATA / "manager_master.json").read_text(encoding="utf-8"))
        self.assertIn("metadata_hashes", m)
        self.assertGreaterEqual(len(m["metadata_hashes"]), 5)
        for v in m["metadata_hashes"].values():
            self.assertEqual(len(v["sha256"]), 64)
        s = json.loads((DATA / "manager_style.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(s.get("industry", [])), 5)
        self.assertGreaterEqual(len(s.get("factor_history", [])), 10)
        self.assertGreater(s.get("factor_history_n", 0), 100)

    def test_predict_blocks_on_data_gate(self):
        import tempfile, json as _json
        from unittest import mock
        import daily_agent
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "data_freshness.json"
            fp.write_text(_json.dumps({"gate": "blocked", "blocked_reasons": ["nav missing"]}), encoding="utf-8")
            with mock.patch.object(daily_agent, "OUT", Path(td)):
                with self.assertRaises(RuntimeError):
                    daily_agent.predict_for_date("2026-12-30", verbose=False)

    def test_live_estimate_closure_and_holdings_contrib(self):
        le = json.loads((OUT / "live_estimate_g_20261230.json").read_text(encoding="utf-8"))
        self.assertAlmostEqual(sum(le["g4_contrib_pct"].values()), le["g4_contrib_sum"], delta=0.002)
        self.assertAlmostEqual(le["g4_contrib_sum"], le["g4_calib_pct"], delta=0.01)
        self.assertIn("top_contrib", le)
        self.assertGreaterEqual(len(le["top_contrib"]), 3)
        comps = le["comps_pct"]
        self.assertAlmostEqual(sum(comps.values()), le["g3_core_pct"], delta=0.02)
        m = json.loads((OUT / "gn_pk_metrics.json").read_text(encoding="utf-8"))
        self.assertIn("kioxia_proxy", m["sensitivity"])
        self.assertIn("drift", m["sensitivity"])
        cf = pd.read_csv(OUT / "g4_coef_history.csv")
        self.assertGreaterEqual(len(cf), 500)
        self.assertIn("beta_core", cf.columns)


if __name__ == "__main__":
    unittest.main()
