#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""运行环境契约检查（CI / Docker 发布前门禁）。

用法：
  python3 scripts/check_env.py --strict --expect-python 3.11.9
  python3 scripts/check_env.py                 # 仅打印当前环境，不阻断本地 3.12 开发
"""
import argparse
import json
import platform
import shutil
import subprocess
import sys


def _node_version():
    exe = shutil.which("node")
    if not exe:
        return None
    try:
        return subprocess.check_output([exe, "--version"], text=True, timeout=10).strip().lstrip("v")
    except (OSError, subprocess.SubprocessError):
        return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--strict", action="store_true", help="不满足环境契约时返回非 0")
    ap.add_argument("--expect-python", default="3.11.9")
    ap.add_argument("--expect-node", default="22")
    args = ap.parse_args(argv)
    py = platform.python_version()
    py_ok = py == args.expect_python
    try:
        py_min_ok = sys.version_info >= (3, 11, 5)
    except Exception:
        py_min_ok = False
    node = _node_version()
    node_ok = bool(node and node.split(".")[0] == str(args.expect_node)) if node else False
    rep = {
        "python": py, "expect_python": args.expect_python,
        "python_ok": py_ok, "python_min_3_11_5_ok": py_min_ok,
        "node": node, "expect_node_major": args.expect_node, "node_ok": node_ok,
        "lock_runtime_exists": __import__("pathlib").Path("requirements.lock").exists(),
        "lock_e2e_exists": __import__("pathlib").Path("requirements-e2e.lock").exists(),
    }
    print(json.dumps(rep, ensure_ascii=False))
    bad = []
    if not py_ok:
        bad.append("python %s != %s" % (py, args.expect_python))
    if not rep["lock_runtime_exists"] or not rep["lock_e2e_exists"]:
        bad.append("lockfile missing")
    if node is not None and not node_ok:
        bad.append("node %s major != %s" % (node, args.expect_node))
    if bad and args.strict:
        print("ENV CONTRACT FAILED: " + "; ".join(bad), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
