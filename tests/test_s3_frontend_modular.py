# -*- coding: utf-8 -*-
"""S3-05：app.js 模块化拆分与确定性单文件打包一致性。"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))


class S3FrontendModularTest(unittest.TestCase):
    def test_module_dirs_and_manifest(self):
        site = ROOT / "site"
        for d in ("core", "data", "charts", "views"):
            self.assertTrue((site / "src" / d).is_dir(), d)
            self.assertTrue(list((site / "src" / d).glob("*.js")), d)
        man = json.loads((site / "modules.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(man["order"]), 10)
        self.assertTrue((site / "src" / "views" / "40_overview.js").exists())

    def test_bundle_equals_app_js(self):
        from bundle_site_js import bundle_app_js
        text = bundle_app_js(ROOT / "site", check=True)
        self.assertEqual(text, (ROOT / "site" / "app.js").read_text(encoding="utf-8"))
        # 单份 IIFE 边界保持
        self.assertIn("(function () {", text[:400])
        self.assertTrue(text.rstrip().endswith("})();"))

    def test_build_site_uses_bundler(self):
        src = (ROOT / "src" / "build_site.py").read_text(encoding="utf-8")
        self.assertIn("bundle_app_js(SITE", src)


if __name__ == "__main__":
    unittest.main()
