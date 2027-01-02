#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""refresh_all_realtime.py — 多基金实时刷新统一入口（012920 + active 新产品）。

用法：
  python3 src/refresh_all_realtime.py --once        # 刷新全部基金实时快照，写统一摘要
  python3 src/refresh_all_realtime.py --check       # 只读检查全部基金实时快照（供巡检）
  python3 src/refresh_all_realtime.py --eod 2026-12-31  # 全基金冻结指定日 EOD（已存在不覆盖）

摘要：
  output/common/realtime_refresh_summary.json（--once）
  output/common/eod_refresh_summary.json（--eod）
约束：不修改模型参数 / 2027 lockbox；不写 0 回填；单基金失败保留上次成功快照。
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from fundcore import realtime_refresh as RR  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="多基金实时刷新统一入口")
    ap.add_argument("--once", action="store_true", help="刷新全部基金实时快照（默认动作）")
    ap.add_argument("--check", action="store_true", help="只读检查全部基金快照，不刷新")
    ap.add_argument("--eod", default="", help="全基金冻结指定日期 EOD（YYYY-MM-DD）")
    ap.add_argument("--now", default="", help="调试用：指定 ISO 时间（默认当前北京时间）")
    ap.add_argument("--json", action="store_true", help="输出完整 JSON（默认也输出摘要 JSON）")
    args = ap.parse_args(argv)

    now = RR.parse_iso(args.now) if args.now else RR.now_bj()
    if now is None:
        print(json.dumps({"ok": False, "error": f"invalid --now: {args.now}"}, ensure_ascii=False))
        return 2

    if args.check:
        res = RR.inspect_all(ROOT, now)
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res.get("all_valid") else 1

    if args.eod:
        try:
            res = RR.refresh_eod_all(ROOT, args.eod, now=now)
        except Exception as e:
            print(json.dumps({"ok": False, "error": f"{type(e).__name__}: {e}"}, ensure_ascii=False))
            return 1
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res.get("all_ok") else 1

    res = RR.refresh_all(ROOT, now=now, fetch=True)
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res.get("all_ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
