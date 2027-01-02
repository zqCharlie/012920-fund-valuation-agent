#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""多基金 V3 日更入口（非 012920 产品）：增量数据 → 独立模型面板/lockbox → 实时/EOD → V3 数据包 → 站点。

约束：
  * 只处理 lifecycle.status=active 的新基金；绝不触碰 012920 模型参数、台账与 2027 lockbox。
  * 已 armed 的 lockbox 不可被日更重选参数（model_engine.fit_fund 遵循冻结参数）。
  * 网络抓取/实时失败不阻断：保留上次成功快照并写 state；不伪造官方净值、不写 0 回填。
用法：
  python3 src/run_multifund_daily.py                 # 增量抓取 + 模型 + 实时 + 构建站点
  python3 src/run_multifund_daily.py --skip-fetch    # 仅用本地数据重算模型/数据包/站点
  python3 src/run_multifund_daily.py --codes 539002 --no-build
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
    ap.add_argument("--skip-fetch", action="store_true", help="跳过网络抓取与实时行情，仅用本地数据重算")
    ap.add_argument("--codes", default="", help="逗号分隔基金代码；默认全部 active 新基金")
    ap.add_argument("--no-build", action="store_true", help="不重建单文件站点")
    args = ap.parse_args()

    from fundcore.registry import get_registry
    from fundcore.model_engine import fit_fund
    from fundcore import realtime_engine as RT

    reg = get_registry(root=ROOT)
    wanted = [c.strip() for c in args.codes.split(",") if c.strip()]
    state_path = ROOT / "output" / "common" / "multifund_state.json"
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state = {"version": "V3.3.4", "started_at": now_iso(), "codes": {}, "ok": True}
    if state_path.exists():
        try:
            state["last_run"] = json.loads(state_path.read_text(encoding="utf-8")).get("started_at")
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            pass
    targets = []
    for ctx in reg.values():
        if ctx.code == "012920":
            continue
        if ctx.spec.get("lifecycle", {}).get("status") != "active":
            continue
        if wanted and ctx.code not in wanted:
            continue
        targets.append(ctx)

    for ctx in targets:
        t0 = time.time()
        item = {"name": ctx.short_name, "fetch": {"ran": False}, "model": None, "realtime": None, "error": None}
        ctx.ensure_dirs()
        try:
            if not args.skip_fetch:
                from fundcore.ingest import ingest_fund
                cur_year = datetime.now(tz=CST).year
                ingest_fund(ctx, years=[cur_year - 1, cur_year])
                item["fetch"] = {"ran": True, "ok": True, "years": [cur_year - 1, cur_year]}
            else:
                item["fetch"] = {"ran": False, "skipped": True}
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
            item["fetch"] = {"ran": True, "ok": False, "error": f"{type(e).__name__}: {e}"}
        try:
            r = fit_fund(ctx, write=True)
            m = r["metrics"]
            item["model"] = {"ok": True, "champion": r["champion"], "factors": r["factors"],
                             "main_mae": (m.get("metrics", {}).get("main") or {}).get("mae")}
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
            item["model"] = {"ok": False, "error": f"{type(e).__name__}: {e}"}
            item["error"] = traceback.format_exc(limit=4)
            state["ok"] = False
        if not args.skip_fetch and item["model"] and item["model"].get("ok"):
            try:
                live = RT.run_fund(ctx)
                item["realtime"] = {"ok": True, "valuation_date": live.get("valuation_date"),
                                    "phase": live.get("phase"),
                                    "g4_pct": (live.get("today_live") or {}).get("g4_pct")}
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
                item["realtime"] = {"ok": False, "error": f"{type(e).__name__}: {e}"}
                # 实时失败不阻断模型与站点（保留上次成功 live_now）
        else:
            item["realtime"] = {"ran": False, "skipped": True}
        item["seconds"] = round(time.time() - t0, 2)
        state["codes"][ctx.code] = item
        print(f"[v3-daily] {ctx.code} fetch_ok={item['fetch'].get('ok')} model={item['model'] and item['model'].get('ok')} "
              f"rt={item['realtime'] and item['realtime'].get('ok')} ({item['seconds']}s)", flush=True)

    try:
        from fundcore.v3_console import build_all_payloads
        payloads = build_all_payloads(root=ROOT)
        out = ROOT / "output" / "common" / "v3_console_data.json"
        out.write_text(json.dumps(payloads, ensure_ascii=False, indent=2), encoding="utf-8")
        state["v3_funds"] = list(payloads.keys())
        state["v3_console_data"] = str(out.relative_to(ROOT))
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
        state["ok"] = False
        state["console_error"] = f"{type(e).__name__}: {e}"

    if not args.no_build and state["ok"]:
        try:
            import build_site
            build_site.main()
            state["build_site"] = "ok"
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
            state["ok"] = False
            state["build_site_error"] = f"{type(e).__name__}: {e}"

    state["finished_at"] = now_iso()
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if state["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
