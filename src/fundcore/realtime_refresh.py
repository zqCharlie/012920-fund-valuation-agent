# -*- coding: utf-8 -*-
"""多基金实时刷新统一编排（012920 legacy + 所有 active 产品）。

职责：
  * 枚举刷新范围：012920（legacy 路径）+ funds/<code>/product.json 中 lifecycle.status=active 的基金；
  * 逐个刷新：012920 调 realtime_estimator（保持原模型/校验/台账），新产品调 realtime_engine.run_fund；
  * 逐基金校验（字段完整、目标日/phase 匹配、质量非 bad、刷新后时间戳更新）；
  * 输出统一摘要 output/common/realtime_refresh_summary.json，供 schedule_tick / 每小时巡检读取；
  * 单基金失败不覆盖上次成功快照，不写 0、不伪造净值；部分成功也保留逐基金状态；
  * EOD 冻结同样按全基金执行（已存在的 eod 文件不覆盖）。

约束：模型参数与 2027 lockbox 只读，本模块不改参数、不改模型输出面板。
"""
from __future__ import annotations

import contextlib
import io
import json
import math
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
BJ = timezone(timedelta(hours=8))
SUMMARY_REL = Path("output") / "common" / "realtime_refresh_summary.json"
EOD_SUMMARY_REL = Path("output") / "common" / "eod_refresh_summary.json"
FRESH_TOLERANCE_SEC = 180


def now_bj() -> datetime:
    return datetime.now(tz=BJ)


def parse_iso(s: object) -> Optional[datetime]:
    try:
        dt = datetime.fromisoformat(str(s))
        return dt.astimezone(BJ) if dt.tzinfo else dt.replace(tzinfo=BJ)
    except Exception:
        return None


def _num(v) -> Optional[float]:
    try:
        f = float(v)
        return None if (math.isnan(f) or math.isinf(f)) else f
    except Exception:
        return None


def _atomic_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _read_json(path: Path) -> Optional[dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _rel(root: Path, path: Path) -> str:
    try:
        return str(path.relative_to(root))
    except Exception:
        return str(path)


# ------------------------------------------------------------------ 刷新范围
def active_funds(root: Optional[Path] = None) -> List[dict]:
    """返回刷新目标：012920 固定在前，其后为 active 新产品（按注册表 UI 顺序）。"""
    root = Path(root or ROOT)
    out: List[dict] = [{
        "code": "012920", "name": "易方达全球成长精选混合(QDII)A",
        "kind": "legacy", "champion_default": "G4",
    }]
    try:
        from .registry import get_registry
        reg = get_registry(root=root)
    except Exception:
        return out
    for ctx in reg.values():
        if ctx.code == "012920":
            continue
        if ctx.spec.get("lifecycle", {}).get("status") != "active":
            continue
        out.append({
            "code": ctx.code, "name": ctx.short_name, "kind": "v3",
            "ctx": ctx, "champion_default": None,
        })
    return out


def fund_live_path(root: Path, fund: dict) -> Path:
    root = Path(root)
    if fund["kind"] == "legacy":
        return root / "output" / "realtime" / "live_now.json"
    return root / "output" / "funds" / fund["code"] / "realtime" / "live_now.json"


def fund_eod_path(root: Path, fund: dict, target_date: str) -> Path:
    root = Path(root)
    name = f"eod_{target_date.replace('-', '')}.json"
    if fund["kind"] == "legacy":
        return root / "output" / "realtime" / name
    return root / "output" / "funds" / fund["code"] / "realtime" / name


# ------------------------------------------------------------------ 预期状态 / 校验
def expected_state(fund: dict, now: datetime) -> dict:
    """当前时点该基金的预期目标日/phase（与各自引擎同源）。"""
    if fund["kind"] == "legacy":
        import realtime_r8 as R
        st = R.resolve_r8_state(now)
        ph = R.resolve_phase_r8(now, st)
        return {
            "target_date": str(st.get("target_date") or ""),
            "ref_date": str(st.get("ref_date") or ""),
            "phase": str(ph.get("phase") or ""),
            "is_live": bool(ph.get("is_live")),
            "mode": ph.get("mode"),
            "active_markets": list(ph.get("active_markets") or []),
            "us_ext_post": bool(st.get("us_ext_post")),
        }
    from . import realtime_engine as RT
    ctx = fund["ctx"]
    st = RT.resolve_target(ctx, now)
    ph = RT.resolve_phase(ctx, now)
    return {
        "target_date": str(st.get("target_date") or ""),
        "ref_date": str(st.get("ref_date") or ""),
        "phase": str(ph.get("phase") or ""),
        "is_live": bool(ph.get("is_live")),
        "mode": "live" if ph.get("is_live") else "eod",
        "active_markets": list(ph.get("active_markets") or []),
        "us_ext_post": bool(ph.get("us_ext_post")),
    }


def snapshot_facts(data: Optional[dict]) -> dict:
    """提取展示/巡检共用的基金级快照字段（对 legacy 与 v3 结构统一）。"""
    if not isinstance(data, dict):
        return {}
    tl = data.get("today_live") if isinstance(data.get("today_live"), dict) else {}
    blk = tl if tl else data
    q = blk.get("quality")
    qlvl = q.get("level") if isinstance(q, dict) else (q or data.get("overall_quality"))
    main = blk.get("pred_main_pct")
    if main is None:
        main = blk.get("main_pct")
    if main is None:
        main = blk.get("g4_pct")
    est = blk.get("est_nav_main")
    if est is None:
        est = blk.get("est_nav_g4")
    champion = blk.get("champion") or data.get("champion")
    if not champion and (data.get("fund_code") == "012920" or data.get("schema_version") == 2
                         or "legacy_name" in blk or not tl):
        champion = "G4"
    return {
        "generated_at": data.get("generated_at"),
        "valuation_date": data.get("valuation_date") or tl.get("valuation_date"),
        "target_date": data.get("target_date") or tl.get("target_date"),
        "ref_date": data.get("ref_date") or tl.get("ref_date"),
        "phase": data.get("phase") or tl.get("phase"),
        "is_live": bool(data.get("is_live") if data.get("is_live") is not None else tl.get("is_live")),
        "active_markets": list(data.get("active_markets") or []),
        "champion": champion or "G4",
        "main_pct": _num(main),
        "est_nav_main": _num(est),
        "quality": qlvl or data.get("overall_quality"),
    }


def validate_snapshot(data: Optional[dict], expected: Optional[dict] = None,
                      allowed_dates: Optional[set] = None,
                      require_after: Optional[datetime] = None,
                      tolerance_sec: int = FRESH_TOLERANCE_SEC) -> Tuple[bool, str]:
    """校验单基金 live_now 合法性；失败原因可直接写入摘要/巡检状态。"""
    if not isinstance(data, dict):
        return False, "missing"
    for k in ("valuation_date", "target_date", "phase", "generated_at", "today_live"):
        if data.get(k) in (None, ""):
            return False, f"missing_field_{k}"
    tl = data.get("today_live")
    if not isinstance(tl, dict):
        return False, "today_live_not_object"
    has_main = (tl.get("pred_main_pct") is not None or tl.get("main_pct") is not None
                or tl.get("g4_pct") is not None)
    has_nav = (tl.get("est_nav_main") is not None or tl.get("est_nav_g4") is not None)
    if not has_main or not has_nav:
        return False, "today_live_missing_core"
    q = tl.get("quality")
    qlvl = q.get("level") if isinstance(q, dict) else q
    if data.get("overall_quality") == "bad" or qlvl == "bad":
        return False, "quality_bad"
    gen = parse_iso(data.get("generated_at"))
    if gen is None:
        return False, "generated_at_invalid"
    if expected:
        ex_phase = expected.get("phase")
        if ex_phase and str(data.get("phase") or "") != str(ex_phase):
            return False, f"phase_mismatch({data.get('phase')}!={ex_phase})"
        ex_target = expected.get("target_date")
        if ex_target and str(data.get("target_date") or "") != str(ex_target):
            return False, f"target_date_mismatch({data.get('target_date')}!={ex_target})"
        allowed = set(allowed_dates or set())
        if ex_target:
            allowed.add(str(ex_target))
        if expected.get("ref_date"):
            allowed.add(str(expected["ref_date"]))
        if allowed and str(data.get("valuation_date") or "") not in allowed:
            return False, f"valuation_date_mismatch({data.get('valuation_date')})"
    if require_after is not None and gen < (require_after - timedelta(seconds=tolerance_sec)):
        return False, f"not_refreshed({data.get('generated_at')})"
    return True, ""


def inspect_fund(root: Path, fund: dict, now: datetime,
                 expected: Optional[dict] = None) -> dict:
    root = Path(root)
    p = fund_live_path(root, fund)
    data = _read_json(p)
    exp = expected if expected is not None else expected_state(fund, now)
    ok, reason = validate_snapshot(data, exp)
    facts = snapshot_facts(data)
    gen = parse_iso(facts.get("generated_at"))
    age = None
    if gen is not None:
        try:
            age = max(0.0, (now - gen).total_seconds())
        except Exception:
            age = None
    item = {
        "code": fund["code"], "name": fund.get("name") or fund["code"], "kind": fund["kind"],
        "live_path": _rel(root, p), "exists": p.exists(), "valid": bool(ok), "reason": reason,
        "age_sec": round(age, 1) if age is not None else None,
        "expected": {k: exp.get(k) for k in ("target_date", "ref_date", "phase", "is_live", "active_markets")},
    }
    item.update(facts)
    item["_data"] = data
    return item


def inspect_all(root: Optional[Path] = None, now: Optional[datetime] = None) -> dict:
    root = Path(root or ROOT)
    now = now or now_bj()
    funds = active_funds(root)
    items = {}
    for fund in funds:
        item = inspect_fund(root, fund, now)
        item.pop("_data", None)
        items[fund["code"]] = item
    legacy = items.get("012920") or {}
    exp = legacy.get("expected") or {}
    return {
        "schema_version": 1, "checked_at": now.astimezone(BJ).isoformat(timespec="seconds"),
        "phase": legacy.get("phase") or exp.get("phase"),
        "target_date": legacy.get("target_date") or exp.get("target_date"),
        "fund_codes": [f["code"] for f in funds],
        "all_valid": all(v.get("valid") for v in items.values()),
        "ok_count": sum(1 for v in items.values() if v.get("valid")),
        "total": len(items),
        "funds": items,
    }


# ------------------------------------------------------------------ 刷新执行
def _refresh_legacy_default(root: Path, now: Optional[datetime]) -> dict:
    """012920：走既有 realtime_estimator --once（保留其原子写/质量保护/历史/台账行为）。"""
    import realtime_estimator as E
    out = root / "output" / "realtime" / "live_now.json"
    state = root / "output" / "realtime" / "live_state.json"
    argv = ["--once", "--out", str(out), "--state-out", str(state)]
    if now is not None:
        argv += ["--now", now.astimezone(BJ).isoformat(timespec="seconds")]
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = int(E.main(argv))
    if rc != 0:
        raise RuntimeError(f"realtime_estimator rc={rc}: {buf.getvalue().strip()[-300:]}")
    return {"rc": rc, "tail": buf.getvalue().strip()[-300:]}


def _refresh_v3_default(fund: dict, now: Optional[datetime], fetch: bool) -> dict:
    from . import realtime_engine as RT
    return RT.run_fund(fund["ctx"], now=now, fetch=fetch)


def refresh_all(root: Optional[Path] = None, now: Optional[datetime] = None, fetch: bool = True,
                legacy_refresher: Optional[Callable] = None,
                v3_refresher: Optional[Callable] = None) -> dict:
    """刷新全部 active 基金，写统一摘要；单基金失败不阻断其他基金。"""
    root = Path(root or ROOT)
    now = now or now_bj()
    started = now
    funds = active_funds(root)
    results: Dict[str, dict] = {}
    legacy_fn = legacy_refresher or (lambda: _refresh_legacy_default(root, now))
    v3_fn = v3_refresher or (lambda f: _refresh_v3_default(f, now, fetch))

    for fund in funds:
        code = fund["code"]
        pre = inspect_fund(root, fund, now)
        err = None
        refreshed_flag = False
        try:
            if fund["kind"] == "legacy":
                legacy_fn()
            else:
                v3_fn(fund)
            refreshed_flag = True
        except Exception as e:
            err = f"{type(e).__name__}: {e}"
        post = inspect_fund(root, fund, now)
        gen = parse_iso(post.get("generated_at"))
        fresh = bool(gen is not None and gen >= started - timedelta(seconds=FRESH_TOLERANCE_SEC))
        valid = bool(post.get("valid"))
        ok = bool(err is None and valid and fresh)
        item = {k: v for k, v in post.items() if k not in ("_data", "expected")}
        item.update({
            "ok": ok,
            "refresh_ok": bool(err is None and refreshed_flag),
            "refreshed": bool(err is None and fresh),
            "kept_last": bool((not ok) and valid),
            "error": err if err is not None else (None if ok else ("not_refreshed" if valid else post.get("reason") or "invalid")),
            "before": {"valid": pre.get("valid"), "reason": pre.get("reason"),
                       "generated_at": pre.get("generated_at"), "age_sec": pre.get("age_sec")},
        })
        results[code] = item

    ok_count = sum(1 for v in results.values() if v.get("ok"))
    summary = {
        "schema_version": 1,
        "mode": "live",
        "started_at": started.astimezone(BJ).isoformat(timespec="seconds"),
        "finished_at": now_bj().astimezone(BJ).isoformat(timespec="seconds"),
        "all_ok": ok_count == len(results) and len(results) > 0,
        "ok_count": ok_count,
        "refreshed_count": sum(1 for v in results.values() if v.get("refreshed")),
        "total": len(results),
        "fund_codes": [f["code"] for f in funds],
        "funds": results,
        "errors": [{"fund": c, "error": v.get("error")} for c, v in results.items() if not v.get("ok")],
    }
    _atomic_json(root / SUMMARY_REL, summary)
    return summary


def refresh_eod_all(root: Optional[Path] = None, target_date: str = "",
                    now: Optional[datetime] = None,
                    legacy_refresher: Optional[Callable] = None,
                    eod_refresher: Optional[Callable] = None) -> dict:
    """全基金冻结指定目标日 EOD；已存在文件不覆盖。"""
    root = Path(root or ROOT)
    now = now or now_bj()
    funds = active_funds(root)
    if not target_date:
        exp = expected_state(funds[0], now)
        target_date = str(exp.get("ref_date") or "")
    if not target_date:
        raise RuntimeError("无法确定 EOD 目标日")
    legacy_fn = legacy_refresher or (lambda: _refresh_legacy_default(root, now))

    def _v3_eod_default(fund: dict) -> dict:
        from . import realtime_engine as RT
        return RT.freeze_eod(fund["ctx"], target_date, now=now, force=False)

    eod_fn = eod_refresher or _v3_eod_default
    results: Dict[str, dict] = {}
    for fund in funds:
        code = fund["code"]
        p = fund_eod_path(root, fund, target_date)
        existed = p.exists()
        err = None
        if not existed:
            try:
                if fund["kind"] == "legacy":
                    legacy_fn()
                else:
                    eod_fn(fund)
            except Exception as e:
                err = f"{type(e).__name__}: {e}"
        data = _read_json(p)
        valid = bool(isinstance(data, dict) and str(data.get("valuation_date") or "") == target_date)
        facts = snapshot_facts(data) if data else {}
        item = {
            "code": code, "name": fund.get("name") or code, "kind": fund["kind"],
            "eod_path": _rel(root, p), "target_date": target_date,
            "ok": bool(valid and err is None), "existed": existed, "refreshed": bool(not existed and valid and err is None),
            "error": err if err is not None else (None if valid else "eod_missing_or_invalid"),
            "generated_at": facts.get("generated_at") or (data or {}).get("frozen_at"),
            "valuation_date": (data or {}).get("valuation_date"),
            "champion": facts.get("champion"), "main_pct": facts.get("main_pct"),
            "est_nav_main": facts.get("est_nav_main"), "quality": facts.get("quality") or (data or {}).get("quality"),
        }
        results[code] = item
    ok_count = sum(1 for v in results.values() if v.get("ok"))
    summary = {
        "schema_version": 1, "mode": "eod", "target_date": target_date,
        "started_at": now.astimezone(BJ).isoformat(timespec="seconds"),
        "finished_at": now_bj().astimezone(BJ).isoformat(timespec="seconds"),
        "all_ok": ok_count == len(results) and len(results) > 0,
        "ok_count": ok_count, "total": len(results),
        "fund_codes": [f["code"] for f in funds], "funds": results,
        "errors": [{"fund": c, "error": v.get("error")} for c, v in results.items() if not v.get("ok")],
    }
    _atomic_json(root / EOD_SUMMARY_REL, summary)
    return summary
