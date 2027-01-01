#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""多基金日更入口（非 012920 产品）：公开净值/持仓增量 → 影子模型 → 多基金观测台数据包。

设计约束：
  * 只处理 lifecycle.status=shadow 的新基金；不触碰 012920 模型参数、台账与 2027 lockbox。
  * 网络抓取失败不阻断：保留本地最新数据继续生成影子输出；所有错误写入 state。
  * 不伪造官方净值、不用 0 回填；影子估算统一标注 shadow。
用法：
  python3 src/run_multifund_daily.py                 # 抓取并更新两只新基金
  python3 src/run_multifund_daily.py --skip-fetch    # 仅用本地数据重算影子与观测台数据包
  python3 src/run_multifund_daily.py --codes 539002
"""
from __future__ import annotations
import argparse
import json
import sys
import time
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

CST = timezone(timedelta(hours=8))


def now_iso() -> str:
    return datetime.now(tz=CST).isoformat(timespec="seconds")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-fetch", action="store_true", help="跳过网络抓取，仅用本地数据重算")
    ap.add_argument("--codes", default="", help="逗号分隔基金代码；默认全部 shadow 基金")
    args = ap.parse_args()

    from fundcore.registry import get_registry
    from fundcore.pipeline import run_shadow
    from fundcore.console_data import build_multifund_data

    reg = get_registry(root=ROOT)
    wanted = [c.strip() for c in args.codes.split(",") if c.strip()]
    state_path = ROOT / "output" / "common" / "multifund_state.json"
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state = {"started_at": now_iso(), "codes": {}, "ok": True}
    if state_path.exists():
        try:
            old = json.loads(state_path.read_text(encoding="utf-8"))
            state["last_run"] = old.get("started_at")
        except Exception:
            pass

    targets = []
    for ctx in reg.values():
        if ctx.code == "012920":
            continue
        if ctx.spec.get("lifecycle", {}).get("status") != "shadow":
            continue
        if wanted and ctx.code not in wanted:
            continue
        targets.append(ctx)

    for ctx in targets:
        t0 = time.time()
        item = {"name": ctx.short_name, "fetch": {"ran": False}, "shadow": None, "error": None}
        ctx.ensure_dirs()
        try:
            if not args.skip_fetch:
                from fundcore.ingest import ingest_fund
                cur_year = datetime.now(tz=CST).year
                # 增量以近两个年度为主；不拉 2011 年起全历史，控制请求量
                ingest_fund(ctx, years=[cur_year - 1, cur_year])
                item["fetch"] = {"ran": True, "ok": True, "years": [cur_year - 1, cur_year]}
            else:
                item["fetch"] = {"ran": False, "skipped": True}
        except Exception as e:
            item["fetch"] = {"ran": True, "ok": False, "error": f"{type(e).__name__}: {e}"}
            # 抓取失败继续用本地数据；若本地缺 nav 则后面会明确失败
        try:
            r = run_shadow(ctx)
            item["shadow"] = {"ok": True, "rows": r.get("rows"), "metrics": r.get("metrics")}
        except Exception as e:
            item["shadow"] = {"ok": False, "error": f"{type(e).__name__}: {e}"}
            item["error"] = traceback.format_exc(limit=3)
            state["ok"] = False
        item["seconds"] = round(time.time() - t0, 2)
        state["codes"][ctx.code] = item
        print(f"[multifund] {ctx.code} fetch_ok={item['fetch'].get('ok')} shadow_ok={item['shadow'] and item['shadow'].get('ok')} ({item['seconds']}s)", flush=True)

    try:
        data = build_multifund_data(root=ROOT)
        out = ROOT / "output" / "common" / "multifund_data.json"
        out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        state["multifund_funds"] = [f["code"] for f in data.get("funds", [])]
        state["multifund_data"] = str(out.relative_to(ROOT))
    except Exception as e:
        state["ok"] = False
        state["console_error"] = f"{type(e).__name__}: {e}"

    state["finished_at"] = now_iso()
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    # 对新基金影子失败返回非 0；抓取失败但影子成功只警告，便于可选步骤不阻断主 DAG
    return 0 if state["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
