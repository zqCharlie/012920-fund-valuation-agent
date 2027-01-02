# -*- coding: utf-8 -*-
"""S2 前端/移动端静态验收：断点、视口、字号、语义色、CDN、manifest、四态。"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
ALLOWED_BP = {"1023", "640", "380"}


class S2FrontendTest(unittest.TestCase):
    def test_breakpoints_three(self):
        css = "\n".join(p.read_text(encoding="utf-8") for p in SITE.glob("*.css"))
        found = set(re.findall(r"@media\s*\(\s*max-width:\s*(\d+)px\s*\)", css))
        self.assertTrue(found.issubset(ALLOWED_BP), found)
        self.assertEqual(found, ALLOWED_BP)
        self.assertNotIn("900", found)
        self.assertEqual(re.findall(r"@media\s*\(\s*max-width:\s*900px\s*\)", css), [])
        js = "\n".join(p.read_text(encoding="utf-8") for p in SITE.glob("*.js"))
        self.assertNotIn("1020", js)
        self.assertIn("BP_TABLET = 1023", js)
        self.assertIn("BP_MOBILE = 640", js)

    def test_viewport_safe_area(self):
        css = "\n".join(p.read_text(encoding="utf-8") for p in SITE.glob("*.css"))
        self.assertNotIn("100vh", css)
        self.assertGreaterEqual(css.count("100svh"), 1)
        self.assertGreaterEqual(css.count("100dvh"), 1)
        self.assertGreaterEqual(css.count("env(safe-area-inset"), 3)
        self.assertIn("overscroll-behavior", css)

    def test_font_scale_no_px_and_min_12(self):
        css = "\n".join(p.read_text(encoding="utf-8") for p in SITE.glob("*.css"))
        self.assertEqual(re.findall(r"font-size:\s*[0-9.]+px", css), [])
        self.assertEqual(re.findall(r"font:\s*[^;{}]*[0-9.]+px", css), [])
        sizes = [float(x) for x in re.findall(r"font-size:\s*\.?([0-9.]+)rem", css)]
        self.assertTrue(sizes)
        self.assertGreaterEqual(min(sizes), 0.75)
        self.assertGreaterEqual(css.count("env(safe-area-inset"), 3)

    def test_semantic_tokens_all_themes(self):
        css = (SITE / "v3.css").read_text(encoding="utf-8")
        keys = ["bg", "surface", "ink", "ink2", "ink3", "line", "green-2", "up", "down", "flat",
                "ok", "warn", "bad", "ok-bg", "warn-bg", "bad-bg"]
        for name in ("forest", "midnight", "glacier", "ember", "aurora", "obsidian", "swiss"):
            blocks = re.findall(r'html\[data-theme="' + name + r'"\]\s*\{([^}]*)\}', css)
            self.assertTrue(blocks, name)
            blk = " ".join(blocks)
            miss = [k for k in keys if f"--{k}:" not in blk]
            self.assertEqual(miss, [], f"{name} missing {miss}")
        self.assertIsNone(re.search(r"--up[^\n]*q-(?:poor|good|warn)|q-(?:poor|good|warn)[^\n]*--up", css))

    def test_template_offline_manifest_pako(self):
        tpl = (SITE / "template.html").read_text(encoding="utf-8")
        self.assertNotIn("miaoda.feishu.cn", tpl)
        self.assertIn('rel="manifest"', tpl)
        self.assertIn("apple-touch-icon", tpl)
        self.assertIn("__PAKO_JS__", tpl)
        self.assertIn("boot-skeleton", tpl)
        self.assertIn("prefers-color-scheme: dark", tpl)
        pako = (SITE / "vendor" / "pako.min.js").read_text(encoding="utf-8")
        self.assertIn("ungzip", pako)
        build = (ROOT / "src" / "build_site.py").read_text(encoding="utf-8")
        self.assertIn("pako.ungzip", build)
        self.assertIn("__PAKO_JS__", build)

    def test_manifest_icons_exist(self):
        man = json.loads((ROOT / "manifest.webmanifest").read_text(encoding="utf-8"))
        for k in ("name", "short_name", "start_url", "display", "icons"):
            self.assertIn(k, man)
        sizes = {i["sizes"] for i in man["icons"]}
        self.assertTrue({"192x192", "512x512"}.issubset(sizes), sizes)
        for i in man["icons"]:
            self.assertTrue((ROOT / i["src"]).exists(), i["src"])
        self.assertTrue((ROOT / "icons" / "apple-touch-icon-180.png").exists())

    def test_keyboard_focus_esc_code_present(self):
        js = (SITE / "v3.js").read_text(encoding="utf-8")
        self.assertIn("trapTab", js)
        self.assertIn("aria-modal", js)
        self.assertIn("gn-full", js)
        self.assertIn("requestIdleCallback", js)
        self.assertIn("decodeOne", js)
        self.assertIn("pako.ungzip", js)

    def test_build_report_budget_if_present(self):
        p = ROOT / "output" / "build_report.json"
        if not p.exists():
            self.skipTest("build_report missing")
        r = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(r.get("budget", {}).get("terser_max"), 425000)
        self.assertEqual(r.get("budget", {}).get("light_max"), 440000)
        self.assertIn(r.get("minifier"), ("terser", "light"))
        self.assertEqual(r["budget"]["path"], r["minifier"])
        self.assertLessEqual(r["html_gzip_bytes"], r["budget"]["html_gzip_bytes_max"])
        self.assertGreater(r.get("pako_inline_bytes", 0), 40000)


if __name__ == "__main__":
    unittest.main()
