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
import os
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from fundcore import realtime_refresh as RR  # noqa: E402
from fundcore.logging_setup import configure_logging, record_failure  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="多基金实时刷新统一入口")
    ap.add_argument("--once", action="store_true", help="刷新全部基金实时快照（默认动作）")
    ap.add_argument("--check", action="store_true", help="只读检查全部基金快照，不刷新")
    ap.add_argument("--structural-only", action="store_true", help="仅校验快照结构（不走交易日历/新鲜度，CI 门禁用）")
    ap.add_argument("--eod", default="", help="全基金冻结指定日期 EOD（YYYY-MM-DD）")
    ap.add_argument("--now", default="", help="调试用：指定 ISO 时间（默认当前北京时间）")
    ap.add_argument("--json", action="store_true", help="输出完整 JSON（默认也输出摘要 JSON）")
    ap.add_argument("--no-fetch", action="store_true", help="不抓取行情，仅用缓存/历史数据验证链路（测试用）")
    ap.add_argument("--root", default="", help="项目根（测试用；默认当前项目）")
    args = ap.parse_args(argv)

    root = Path(args.root).resolve() if args.root else ROOT
    phase = "eod" if args.eod else ("check" if args.check else "live")
    logger, run_id, log_path = configure_logging(root, phase)
    os.environ["FV_RUN_ID"] = run_id
    now = RR.parse_iso(args.now) if args.now else RR.now_bj()
    if now is None:
        record_failure(phase, f"invalid --now: {args.now}", root=root, run_id=run_id)
        print(json.dumps({"ok": False, "error": f"invalid --now: {args.now}"}, ensure_ascii=False))
        return 2
    try:
        if args.check:
            res = RR.inspect_all(root, now, structural_only=args.structural_only)
            logger.info("check done all_valid=%s run_id=%s", res.get("all_valid"), run_id)
            res["run_id"] = run_id
            print(json.dumps(res, ensure_ascii=False))
            return 0 if res.get("all_valid") else 1

        if args.eod:
            res = RR.refresh_eod_all(root, args.eod, now=now)
            res["run_id"] = run_id
            logger.info("eod done all_ok=%s target=%s run_id=%s", res.get("all_ok"), args.eod, run_id)
            print(json.dumps(res, ensure_ascii=False))
            return 0 if res.get("all_ok") else 1

        res = RR.refresh_all(root, now=now, fetch=not args.no_fetch)
        res["run_id"] = run_id
        logger.info("live done all_ok=%s run_id=%s log=%s", res.get("all_ok"), run_id, log_path)
        if not res.get("all_ok"):
            record_failure("live_refresh", "not all funds ok", root=root, run_id=run_id)
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res.get("all_ok") else 1
    except (Exception, SystemExit) as exc:
        record_failure(phase, exc, root=root, run_id=run_id)
        logger.exception("refresh failed run_id=%s", run_id)
        print(json.dumps({"ok": False, "run_id": run_id, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
