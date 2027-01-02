#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""V3 active 基金实时补刷 tick：交易/延长时段超龄或快照非法时刷新，再构建站点；可选发布。

不触碰 012920（012920 仍由原 schedule_tick.py 独立调度）。
用法：
  python3 src/v3_tick.py --once [--no-fetch] [--publish]
"""
from __future__ import annotations
import argparse, json, os, subprocess, sys, time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
CST = timezone(timedelta(hours=8))


def _parse(s):
    try:
        dt = datetime.fromisoformat(str(s))
        return dt.astimezone(CST) if dt.tzinfo else dt.replace(tzinfo=CST)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--no-fetch", action="store_true")
    ap.add_argument("--publish", action="store_true")
    ap.add_argument("--now", default="")
    args = ap.parse_args(argv)
    from fundcore.registry import get_registry
    from fundcore import realtime_engine as RT
    from fundcore.v3_console import build_all_payloads
    now = datetime.fromisoformat(args.now).astimezone(CST) if args.now else datetime.now(tz=CST)
    reg = get_registry(root=ROOT)
    state_p = ROOT / "output" / "common" / "v3_tick_state.json"
    old = {}
    if state_p.exists():
        try: old = json.loads(state_p.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration): old = {}
    res = {"checked_at": now.isoformat(timespec="seconds"), "funds": {}, "updated": [], "errors": []}
    for ctx in reg.values():
        if ctx.code == "012920" or ctx.spec.get("lifecycle", {}).get("status") != "active":
            continue
        try:
            ph = RT.resolve_phase(ctx, now)
            st = RT.resolve_target(ctx, now)
            lp = ctx.out("realtime", "live_now.json")
            live = json.loads(lp.read_text(encoding="utf-8")) if lp.exists() else {}
            gen = _parse(live.get("generated_at"))
            age = (now - gen).total_seconds() / 60.0 if gen else 9999.0
            valid = all([live.get("valuation_date"), live.get("phase"), live.get("generated_at"),
                         ((live.get("today_live") or {}).get("g4_pct") is not None),
                         ((live.get("today_live") or {}).get("est_nav_g4") is not None)])
            mismatch = bool(live.get("phase") != ph["phase"] or live.get("valuation_date") != st["target_date"])
            limit = 30 if ph.get("us_ext_post") else 15
            need = bool(ph["is_live"] and (not valid or mismatch or age > limit))
            if not ph["is_live"] and (not valid or live.get("valuation_date") != st["target_date"]):
                need = True  # 休市仅校验日历一致性，不一致才补刷
            item = {"phase": ph["phase"], "valuation_date": st["target_date"], "age_min": round(age, 1),
                    "valid": valid, "need_refresh": need, "refreshed": False}
            if need and args.no_fetch:
                item["skipped"] = "no_fetch"
            elif need:
                try:
                    data = RT.run_fund(ctx, now=now, fetch=True)
                    item["refreshed"] = True
                    res["updated"].append(ctx.code)
                    item["g4_pct"] = (data.get("today_live") or {}).get("g4_pct")
                    item["quality"] = (data.get("today_live") or {}).get("quality", {}).get("level")
                except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
                    res["errors"].append({"fund": ctx.code, "error": f"{type(e).__name__}: {e}"})
            res["funds"][ctx.code] = item
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
            res["errors"].append({"fund": ctx.code, "error": f"{type(e).__name__}: {e}"})
    build_ok = True
    if res["updated"] or not (ROOT / "valuation-console.html").exists():
        try:
            import build_site
            build_site.main()
            res["build_site"] = "ok"
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
            res["build_site"] = f"failed: {type(e).__name__}: {e}"
            build_ok = False
    if args.publish and build_ok:
        publisher = os.environ.get("FV_PUBLISHER", "auto").strip().lower()
        if publisher == "none":
            res["publish"] = {"ok": True, "skipped": True, "publisher": "none"}
        else:
            lark = os.environ.get("FV_LARK_CLI", "lark-cli")
            app_id = os.environ.get("FV_APP_ID", "app_17n0gknder1")
            p = subprocess.run([lark, "html", "+publish", "--file-path", str(ROOT / "valuation-console.html"),
                                "--app-id", app_id, "--as", "user"], capture_output=True, text=True,
                               cwd=str(ROOT), timeout=180)
            res["publish"] = {"ok": p.returncode == 0, "publisher": "lark", "tail": (p.stdout or p.stderr or "")[-300:]}
    res["ok"] = build_ok and not res["errors"]
    state_p.parent.mkdir(parents=True, exist_ok=True)
    state_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
