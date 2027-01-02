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

import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from .adapters import Legacy012920Adapter, V3FundAdapter
from .logging_setup import record_failure
import logging

LOG = logging.getLogger(__name__)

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
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return None


def _num(v) -> Optional[float]:
    try:
        f = float(v)
        return None if (math.isnan(f) or math.isinf(f)) else f
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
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
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return None


def _rel(root: Path, path: Path) -> str:
    try:
        return str(path.relative_to(root))
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return str(path)


# ------------------------------------------------------------------ 刷新范围
def active_funds(root: Optional[Path] = None) -> List[dict]:
    """返回刷新目标：012920 固定在前，其后为 active 新产品（按注册表 UI 顺序）。"""
    root = Path(root or ROOT)
    a0 = Legacy012920Adapter(root=root)
    out: List[dict] = [{
        "code": a0.code, "name": a0.name,
        "kind": a0.kind,
        "adapter": a0, "champion_default": "G4",
    }]
    try:
        from .registry import get_registry
        reg = get_registry(root=root)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return out
    for ctx in reg.values():
        if ctx.code == "012920":
            continue
        if ctx.spec.get("lifecycle", {}).get("status") != "active":
            continue
        adapter = V3FundAdapter(ctx, root)
        out.append({
            "code": ctx.code, "name": ctx.short_name,
            "kind": adapter.kind,
            "adapter": adapter, "ctx": ctx, "champion_default": None,
        })
    return out


def _adapter(fund: dict, root: Optional[Path] = None):
    a = fund.get("adapter")
    if a is not None:
        return a
    r = Path(root or ROOT)
    if str(fund.get("code")) == "012920":
        a = Legacy012920Adapter(root=r)
    elif fund.get("ctx") is not None:
        a = V3FundAdapter(fund["ctx"], r)
    else:
        raise KeyError("fund adapter missing")
    fund["adapter"] = a
    return a


def fund_live_path(root: Path, fund: dict) -> Path:
    return Path(_adapter(fund, root).live_path(Path(root)))


def fund_eod_path(root: Path, fund: dict, target_date: str) -> Path:
    return Path(_adapter(fund, root).eod_path(target_date, Path(root)))


# ------------------------------------------------------------------ 预期状态 / 校验
def expected_state(fund: dict, now: datetime) -> dict:
    """当前时点该基金的预期目标日/phase（由各自适配器提供，上层不识别引擎实现）。"""
    return _adapter(fund).expected_state(now)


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
                 expected: Optional[dict] = None,
                 structural_only: bool = False) -> dict:
    root = Path(root)
    p = fund_live_path(root, fund)
    data = _read_json(p)
    cal_error = None
    if structural_only:
        # 结构校验模式：不依赖交易日历、市场时段或新鲜度（CI / 离线构建门禁用）
        exp = {}
        ok, reason = validate_snapshot(data, None)
    elif expected is not None:
        exp = expected
        ok, reason = validate_snapshot(data, exp)
    else:
        try:
            exp = expected_state(fund, now)
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
            try:
                from .realtime_engine import CalendarUnavailable
                is_cal = isinstance(e, CalendarUnavailable)
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
                is_cal = False
            if not is_cal:
                raise
            cal_error = str(e)
            exp = {"target_date": None, "ref_date": None, "phase": None, "is_live": False,
                   "active_markets": [], "us_ext_post": False, "calendar_source": "missing",
                   "error": "calendar_unavailable", "detail": cal_error}
        if cal_error:
            ok, reason = False, "calendar_unavailable"
        else:
            ok, reason = validate_snapshot(data, exp)
    facts = snapshot_facts(data)
    gen = parse_iso(facts.get("generated_at"))
    age = None
    if gen is not None:
        try:
            age = max(0.0, (now - gen).total_seconds())
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            age = None
    item = {
        "code": fund["code"], "name": fund.get("name") or fund["code"],
        "kind": _adapter(fund, root).kind,
        "live_path": _rel(root, p), "exists": p.exists(), "valid": bool(ok), "reason": reason,
        "age_sec": round(age, 1) if age is not None else None,
        "expected": {k: exp.get(k) for k in ("target_date", "ref_date", "phase", "is_live",
                                               "active_markets", "calendar_source", "error", "detail") if k in exp},
        "structural_only": bool(structural_only),
    }
    if cal_error:
        item["calendar_error"] = cal_error
    item.update(facts)
    item["_data"] = data
    return item


def inspect_all(root: Optional[Path] = None, now: Optional[datetime] = None,
                structural_only: bool = False) -> dict:
    root = Path(root or ROOT)
    now = now or now_bj()
    funds = active_funds(root)
    items = {}
    for fund in funds:
        item = inspect_fund(root, fund, now, structural_only=structural_only)
        item.pop("_data", None)
        items[fund["code"]] = item
    legacy = items.get("012920") or {}
    exp = legacy.get("expected") or {}
    return {
        "schema_version": 1, "checked_at": now.astimezone(BJ).isoformat(timespec="seconds"),
        "mode": "structural" if structural_only else "freshness",
        "phase": legacy.get("phase") or exp.get("phase"),
        "target_date": legacy.get("target_date") or exp.get("target_date"),
        "fund_codes": [f["code"] for f in funds],
        "all_valid": all(v.get("valid") for v in items.values()),
        "ok_count": sum(1 for v in items.values() if v.get("valid")),
        "total": len(items),
        "funds": items,
    }


# ------------------------------------------------------------------ 刷新执行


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
    for fund in funds:
        code = fund["code"]
        _adapter(fund, root)
        pre = inspect_fund(root, fund, now)
        err = None
        refreshed_flag = False
        try:
            adapter = fund["adapter"]
            if code == "012920" and legacy_refresher is not None:
                legacy_refresher()
            elif code != "012920" and v3_refresher is not None:
                v3_refresher(fund)
            else:
                adapter.run_fund(fetch=fetch, now=now)
            refreshed_flag = True
        except Exception as e:
            # 单基金失败隔离边界：保留上次成功快照，继续刷新其他基金
            LOG.exception("refresh %s failed", code)
            record_failure("live_refresh", e, root=root, fund_code=code)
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
    def _v3_eod_default(fund: dict) -> dict:
        return fund["adapter"].freeze_eod(target_date, now=now)
    results: Dict[str, dict] = {}
    for fund in funds:
        code = fund["code"]
        _adapter(fund, root)
        p = fund_eod_path(root, fund, target_date)
        existed = p.exists()
        err = None
        if not existed:
            try:
                if code == "012920":
                    if legacy_refresher is not None:
                        legacy_refresher()
                    else:
                        fund["adapter"].run_fund(fetch=True, now=now)
                else:
                    if eod_refresher is not None:
                        eod_refresher(fund)
                    else:
                        _v3_eod_default(fund)
            except Exception as e:
                LOG.exception("freeze eod %s %s failed", code, target_date)
                record_failure("freeze_eod", e, root=root, fund_code=code, target_date=target_date)
                err = f"{type(e).__name__}: {e}"
        data = _read_json(p)
        valid = bool(isinstance(data, dict) and str(data.get("valuation_date") or "") == target_date)
        facts = snapshot_facts(data) if data else {}
        item = {
            "code": code, "name": fund.get("name") or code, "kind": fund["adapter"].kind,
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
