# -*- coding: utf-8 -*-
"""仓库卫生：断链 / 绝对路径 / 关键数据齐备 / 产物同源 / 无个人环境路径。"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

KEY_FILES = [
    "nav.csv", "model_panel.csv", "fee_schedule.csv", "lockbox.json",
    "official_nav_calendar.csv",
]
SCAN_DIRS = ("src", "site", "config", "bin", "scripts", "output")


class RepoHygieneTest(unittest.TestCase):
    def test_no_broken_symlinks(self):
        broken = [str(p.relative_to(ROOT)) for p in ROOT.rglob("*")
                  if p.is_symlink() and not p.exists()]
        self.assertEqual(broken, [], f"断链: {broken[:5]}")

    def test_no_absolute_symlinks(self):
        absl = [str(p.relative_to(ROOT)) for p in ROOT.rglob("*")
                if p.is_symlink() and str(p.readlink()).startswith("/")]
        self.assertEqual(absl, [], f"绝对路径链接: {absl[:5]}")

    def test_key_files_present(self):
        self.assertTrue((ROOT / "data" / "common" / "security_master.csv").exists(), "common/security_master.csv 缺失")
        for code in ("012920", "539002", "002891"):
            d = ROOT / "data" / "funds" / code
            for f in KEY_FILES:
                self.assertTrue((d / f).exists(), f"{code}/{f} 缺失")
            # 行情：012920 用仓库公共行情，新基金各自落盘
            p = d / "prices_adjusted.json"
            if not p.exists():
                p = ROOT / "data" / "common" / "prices_adjusted.json"
            self.assertTrue(p.exists(), f"{code} prices_adjusted.json 缺失")

    def test_no_personal_paths_in_project(self):
        hits = []
        for base in SCAN_DIRS:
            d = ROOT / base
            if not d.exists():
                continue
            for p in d.rglob("*"):
                if not p.is_file() or p.suffix not in (".py", ".json", ".jsonl", ".sh", ".js", ".css", ".html"):
                    continue
                try:
                    needle = "/home/" + "user"
                    if needle in p.read_text(encoding="utf-8", errors="ignore"):
                        hits.append(str(p.relative_to(ROOT)))
                except OSError:
                    pass
        self.assertEqual(hits, [], f"代码/配置/产物泄漏个人路径: {hits[:5]}")

    def test_site_hash_is_reproducible(self):
        """语义哈希必须与时间戳/抓取时间/曲线无关：同输入不同时间 → 同 hash。"""
        from build_site import compute_site_hash
        a = compute_site_hash(
            {"meta": {"generated_at": "2027-01-01T00:00:00", "x": 1}},
            {"gen": "t1", "q": {"fetched": "t1"}, "curve": [[1, 2]]},
        )
        b = compute_site_hash(
            {"meta": {"generated_at": "2027-01-02T00:00:00", "x": 1}},
            {"gen": "t2", "q": {"fetched": "t2"}, "curve": [[3, 4]]},
        )
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()
