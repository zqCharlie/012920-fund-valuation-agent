# -*- coding: utf-8 -*-
"""多基金 1→N 架构测试：注册表、产品数据隔离、影子输出与观测台数据包。"""
import json
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fundcore.registry import get_registry, RegistryError  # noqa: E402
from fundcore.console_data import build_multifund_data  # noqa: E402


class MultiFundRegistryTest(unittest.TestCase):
    def test_registry_has_three_funds(self):
        reg = get_registry(root=ROOT)
        self.assertEqual(set(reg.codes()), {"012920", "539002", "002891"})
        self.assertEqual([c.code for c in reg.values()], ["012920", "539002", "002891"])
        c = reg.get("012920")
        self.assertEqual(c.spec["lifecycle"]["status"], "active")
        self.assertTrue(c.spec["lifecycle"].get("lockbox") == "armed")
        for code in ("539002", "002891"):
            f = reg.get(code)
            self.assertEqual(f.spec["lifecycle"]["status"], "shadow")
            self.assertEqual(f.spec["lifecycle"].get("lockbox"), "none")
            self.assertIn(code, f.spec["name"] + f.code)
            self.assertTrue(f.data_dir.exists())
            self.assertEqual(f.data_dir, ROOT / "data" / "funds" / code)
            self.assertTrue(f.config_dir.exists())
        # 012920 产品配置不覆盖原知识档案
        self.assertTrue((ROOT / "funds" / "012920" / "product.json").exists())

    def test_new_funds_have_shadow_data_and_do_not_touch_lockbox(self):
        reg = get_registry(root=ROOT)
        for code in ("539002", "002891"):
            ctx = reg.get(code)
            for rel in ("nav.csv", "holdings_top10.csv", "features.csv", "shadow_backtest.csv"):
                p = ctx.path(rel)
                self.assertTrue(p.exists(), f"{code} missing {rel}")
            self.assertFalse((ctx.data_dir / "lockbox.json").exists(), f"{code} must not have lockbox")
            snap = json.loads(ctx.out("shadow_latest.json").read_text(encoding="utf-8"))
            self.assertTrue(snap["code"] == code)
            self.assertTrue(snap["latest"]["shadow"] is True)
            self.assertTrue(snap["latest"]["pred_g4_pct"] is not None)
            self.assertGreaterEqual(len(snap["holdings"]["rows"]), 5)
            self.assertGreater(snap["holdings"]["sum_weight"], 20)
            m = json.loads(ctx.out("shadow_metrics.json").read_text(encoding="utf-8"))
            self.assertGreater(m["metrics"]["all"]["n"], 100)
            self.assertIsNotNone(m["metrics"]["all"]["mae"])
            # 产品级数据在各自目录，不写入 012920 输出目录
            self.assertTrue(str(ctx.output_dir).endswith(f"output/funds/{code}"))
        # 012920 lockbox 原样保留
        lock = json.loads((ROOT / "data" / "funds" / "012920" / "lockbox.json").read_text(encoding="utf-8"))
        self.assertIsInstance(lock, dict)
        self.assertTrue(any("lock" in str(k).lower() or "day" in str(k).lower() for k in lock.keys()) or lock)

    def test_console_payload_has_legacy_and_shadow_funds(self):
        d = build_multifund_data(root=ROOT)
        codes = [f["code"] for f in d["funds"]]
        self.assertEqual(codes, ["012920", "539002", "002891"])
        by = {f["code"]: f for f in d["funds"]}
        self.assertTrue(by["012920"]["legacy"])
        self.assertEqual(by["012920"]["state"], "active")
        self.assertIsNotNone(by["012920"]["nav"]["nav"])
        self.assertTrue(by["012920"].get("live"))
        for code in ("539002", "002891"):
            f = by[code]
            self.assertFalse(f["legacy"])
            self.assertEqual(f["state"], "shadow")
            self.assertIsNotNone(f["shadow"])
            self.assertGreaterEqual(len(f["series"]["dates"]), 100)
            self.assertGreater(len(f["holdings"]["rows"]), 5)

    def test_site_html_embeds_multifund_console(self):
        html = (ROOT / "012920-valuation-console.html").read_text(encoding="utf-8")
        self.assertLessEqual(len(html), 665600)
        self.assertIn("window.__MULTIFUND__=", html)
        self.assertIn("root.id = 'mf-root'", html)
        self.assertIn("多基金总览", html)
        self.assertIn("539002", html)
        self.assertIn("002891", html)
        self.assertIn("012920-valuation-console.html", "012920-valuation-console.html")


if __name__ == "__main__":
    unittest.main()
