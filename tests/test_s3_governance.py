"""S3-06 / S3-04 治理回归：文档数量、归档、外部大文件清单。"""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class S3GovernanceTest(unittest.TestCase):
    def test_docs_slimmed_to_twelve(self):
        docs = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "docs").rglob("*.md"))
        self.assertEqual(len(docs), 12, docs)
        names = " ".join(docs)
        for must in ("RPT-005", "RPT-004", "CHANGELOG.md", "ARCHIVE.md", "DES-000", "ARC-001", "MOD-001", "MOD-002", "DATA-001", "OPS-001", "DOCUMENT_REGISTER.md", "README.md"):
            self.assertIn(must, names)
        archive_size = (ROOT / "docs/99_archive/ARCHIVE.md").stat().st_size
        self.assertGreater(archive_size, 100_000)

    def test_rpt005_records_s3_results(self):
        text = (ROOT / "docs/05_reports/RPT-005_S3工程治理整改验收报告_20270102.md").read_text(encoding="utf-8")
        for key in ("S3-01", "S3-02", "S3-03", "S3-04", "S3-05", "S3-06", "S3-07", "S3-08", "已知限制"):
            self.assertIn(key, text)
        h = (ROOT / "output" / "site_hash.txt").read_text(encoding="utf-8").strip()
        self.assertIn(h, text)

    def test_large_pdf_assets_externalized_with_manifest(self):
        manifest = json.loads((ROOT / "data_assets_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["schema"], "fv_data_assets.v1")
        assets = manifest["assets"]
        self.assertEqual(len(assets), 57)
        self.assertEqual(manifest["count"], 57)
        self.assertTrue(all(a["path"].endswith(".pdf") for a in assets))
        self.assertTrue(all(re.fullmatch(r"[0-9a-f]{64}", a["sha256"]) for a in assets))
        self.assertGreater(manifest["total_bytes"], 40_000_000)
        ignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("data/funds/*/knowledge/reports/*.pdf", ignore)
        self.assertIn("funds/*/knowledge/hk_docs/*.pdf", ignore)
        self.assertIn("output/logs/", ignore)
        self.assertTrue((ROOT / "scripts/hydrate_data.py").exists())

    def test_duplicate_new_fund_data_are_relative_symlinks(self):
        for code in ("539002", "002891"):
            for name in ("prices_v2.json", "prices_adjusted.json", "security_master.csv", "fx_mid.csv", "trade_calendar_us.csv"):
                p = ROOT / "data/funds" / code / name
                self.assertTrue(p.is_symlink(), p)
                self.assertFalse(Path(p.readlink()).is_absolute())
                self.assertTrue(p.resolve().exists(), p)


if __name__ == "__main__":
    unittest.main()
