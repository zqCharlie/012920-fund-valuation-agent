# -*- coding: utf-8 -*-
"""日更 DAG 可选步骤：同门/香港公开数据刷新。
- 同门净值与基金元数据缓存 <20h 则跳过；
- 任何网络失败只记录警告、退出码 0，不阻断主流程；
- 成功后 gn_r5_audit.py 会把最新日期写入 output/r5_audit.json 的 freshness。
"""
from __future__ import annotations
import json, subprocess, sys, time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIB = ROOT / "data" / "siblings"
LOG = ROOT / "output" / "siblings_fetch.log"
NEED = [SIB / "fund_meta.json", SIB / "announcements.json", ROOT / "data" / "cohort_full_holdings.csv"]


def fresh(p):
    return p.exists() and (time.time() - p.stat().st_mtime) < 20 * 3600


def main():
    lines = [f"[{datetime.now().isoformat(timespec='seconds')}] start"]
    tasks = [(ROOT / "src" / "fetch_siblings.py", SIB / "fund_meta.json"), (ROOT / "src" / "fetch_siblings_r5.py", SIB / "announcements.json")]
    for script, marker in tasks:
        if fresh(marker):
            lines.append(f"skip {script.name}: cache {marker.name} <20h")
            continue
        try:
            p = subprocess.run([sys.executable, str(script)], cwd=str(ROOT), capture_output=True, text=True, timeout=420)
            ok = p.returncode == 0
            lines.append(f"{'ok' if ok else 'fail'} {script.name} rc={p.returncode} {(p.stdout or p.stderr).strip().splitlines()[-1:]}")
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
            lines.append(f"fail {script.name}: {e}")
    LOG.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(lines[-1])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
