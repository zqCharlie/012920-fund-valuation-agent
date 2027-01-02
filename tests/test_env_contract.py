# -*- coding: utf-8 -*-
"""环境与构建可复现契约测试（第 1/4 条）：锁文件、版本 pin、ECharts 本地化。"""
import hashlib
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))


def _locked_packages(path: Path):
    text = path.read_text(encoding="utf-8")
    blocks = re.split(r"\n(?=[A-Za-z0-9_.-]+==)", text)
    out = {}
    for b in blocks:
        m = re.match(r"([A-Za-z0-9_.-]+)==([^\s\\]+)", b)
        if m:
            out[m.group(1).lower().replace("_", "-")] = {"version": m.group(2), "hashes": len(re.findall(r"--hash=sha256:", b))}
    return out


class EnvContractTest(unittest.TestCase):
    def test_python_versions_and_lockfiles(self):
        self.assertEqual((ROOT / ".python-version").read_text(encoding="utf-8").strip(), "3.11.9")
        self.assertEqual((ROOT / ".nvmrc").read_text(encoding="utf-8").strip(), "22")
        for name, must in (("requirements.lock", ["akshare", "pandas", "numpy", "scipy", "scikit-learn", "matplotlib",
                                                  "pdfplumber", "python-docx", "requests", "lxml", "pydantic", "pandera"]),
                           ("requirements-e2e.lock", ["playwright"])):
            p = ROOT / name
            self.assertTrue(p.exists(), name)
            pk = _locked_packages(p)
            for m in must:
                self.assertIn(m, pk, f"{name} missing {m}")
                self.assertGreater(pk[m]["hashes"], 0, f"{name} {m} has no hash")
        # 关键直接依赖版本必须与 requirements.txt 对齐
        req = (ROOT / "requirements.txt").read_text(encoding="utf-8")
        locked = _locked_packages(ROOT / "requirements.lock")
        for line in req.splitlines():
            m = re.match(r"^([A-Za-z0-9_.-]+)==([^\s]+)", line.strip())
            if m:
                self.assertEqual(locked[m.group(1).lower().replace("_", "-")]["version"], m.group(2), line)

    def test_ci_docker_use_locks_and_versions(self):
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        docker = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn('python-version: "3.11.9"', ci)
        self.assertIn("--require-hashes -r requirements.lock -r requirements-e2e.lock", ci)
        self.assertIn("scripts/check_env.py --strict", ci)
        self.assertIn("npm run build:echarts", ci)
        self.assertIn("FROM python:3.11.9-slim", docker)
        self.assertIn("--require-hashes -r requirements.lock", docker)
        pkg = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(pkg.get("engines", {}).get("node"), ">=22 <23")
        self.assertIn("echarts", pkg.get("devDependencies", {}))
        self.assertIn("esbuild", pkg.get("devDependencies", {}))

    def test_echarts_is_local_inline(self):
        tpl = (ROOT / "site" / "template.html").read_text(encoding="utf-8")
        self.assertIn("__ECHARTS_JS__", tpl)
        self.assertNotIn("fastly.jsdelivr.net", tpl)
        self.assertNotIn("cdnjs.cloudflare.com", tpl)
        vendor = ROOT / "site" / "vendor" / "echarts.custom.min.js"
        self.assertTrue(vendor.exists())
        raw = vendor.read_text(encoding="utf-8")
        self.assertIn("Apache-2.0", raw[:300])
        self.assertGreater(len(raw), 100000)
        script = (ROOT / "scripts" / "build_echarts.mjs").read_text(encoding="utf-8")
        for tok in ("echarts/core", "LineChart", "BarChart", "ScatterChart", "CanvasRenderer"):
            self.assertIn(tok, script)
        rep = ROOT / "output" / "build_report.json"
        if rep.exists():
            r = json.loads(rep.read_text(encoding="utf-8"))
            b = r.get("budget") or {}
            self.assertEqual(r.get("echarts_mode"), "local-inline")
            self.assertLessEqual(r.get("echarts_gzip_bytes", 10 ** 9), b.get("chart_gzip_bytes_max", 0))
            self.assertLessEqual(r.get("shell_gzip_bytes", 10 ** 9), b.get("shell_gzip_bytes_max", 0))
            self.assertLessEqual(r["html_gzip_bytes"], b["html_gzip_bytes_max"])
            self.assertEqual(r.get("echarts_sha256"), hashlib.sha256(raw.encode("utf-8")).hexdigest())


if __name__ == "__main__":
    unittest.main()
