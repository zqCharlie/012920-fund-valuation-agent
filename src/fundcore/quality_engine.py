# -*- coding: utf-8 -*-
"""V3.3.1/V3.3.4 统一持仓质量引擎（today / prev_close / EOD / backtest / console 共用）。

单一入口 `build_quality` 输出 canonical `quality.v1` 字段，并保留旧字段别名：
- 实时链路传入逐持仓 `positions`（含 quality 桶），得到 good/warning/poor；
- 面板/console 传入权重口径（weights_sum/proxy/covered），`classify_quality` 再补
  high/medium/warning 分级（兼容旧页面与测试）。
所有同输入调用确定性一致，`input_hash` 可复现。
"""
from __future__ import annotations
import hashlib
import json
from datetime import date
from typing import Any, Dict, List, Optional

METHOD_VERSION = "quality.v1"
_BUCKETS = ("ok", "proxy", "missing", "closed_zero", "stale", "prev_close")


def _round(v: Any, n: int = 2) -> Optional[float]:
    try:
        if v is None:
            return None
        x = float(v)
        if x != x:
            return None
        return round(x, n)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return None


def _age_days(snapshot_asof: str, quality_asof: str) -> Optional[int]:
    try:
        a = date.fromisoformat(str(snapshot_asof)[:10])
        b = date.fromisoformat(str(quality_asof)[:10])
        return max(0, (b - a).days)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return None


def _level_from_weights(proxy_nav: float, missing_nav: float, ok_local: float, closed_zero: float) -> str:
    if proxy_nav <= 25.0 and missing_nav <= 5.0:
        level = "good"
    elif proxy_nav <= 55.0 and missing_nav <= 12.0:
        level = "warning"
    else:
        level = "poor"
    if ok_local + proxy_nav + closed_zero < 70.0:
        level = "poor"
    return level


def _grade(proxy: float, missing: float, age: int) -> tuple[str, str]:
    if missing > 15 or proxy > 45:
        return "warning", "需关注"
    if missing > 5 or proxy > 30 or age > 120:
        return "medium", "一般"
    return "high", "较好"


def build_quality(weights_sum_pct: Optional[float] = None, proxy_weight_pct: float = 0.0,
                  covered_weight_pct: Optional[float] = None,
                  snapshot_asof: str = "", quality_asof: str = "",
                  ref_eq_nav: Optional[float] = None,
                  closed_zero_weight_pct: float = 0.0,
                  positions: Optional[List[dict]] = None,
                  source: str = "aggregate") -> Dict[str, Any]:
    """统一质量块。positions 优先于权重口径；两者都产出同一套 canonical + 兼容字段。"""
    buckets = {"ok": 0.0, "proxy": 0.0, "missing": 0.0, "closed_zero": 0.0, "stale": 0.0, "prev_close": 0.0}
    stale_nav = 0.0
    if positions:
        for p in positions:
            q = p.get("quality") or "missing"
            if q not in buckets:
                q = "missing"
            w = float(p.get("w_pct") or p.get("w0_pct") or 0.0)
            buckets[q] += w
        pos_w = sum(buckets.values())
        missing_nav = buckets["missing"]
        proxy_nav = buckets["proxy"]
        local_nav = buckets["ok"]
        closed_nav = buckets["closed_zero"]
        stale_nav = buckets["stale"]
        covered = max(0.0, pos_w - missing_nav)
        cash_other = max(0.0, 100.0 - pos_w)
        qcov = (covered / pos_w * 100.0) if pos_w > 1e-9 else 0.0
        local_pos = (local_nav / pos_w * 100.0) if pos_w > 1e-9 else 0.0
        proxy_pos = (proxy_nav / pos_w * 100.0) if pos_w > 1e-9 else 0.0
        missing_pos = (missing_nav / pos_w * 100.0) if pos_w > 1e-9 else 0.0
        missing_weight = missing_nav
        if weights_sum_pct is not None and abs(float(weights_sum_pct) - pos_w) > 0.01:
            pos_w = float(weights_sum_pct)
            cash_other = max(0.0, 100.0 - pos_w)
        level = _level_from_weights(proxy_nav, missing_nav, local_nav, closed_nav)
        mode = "positions"
    else:
        pos_w = _round(weights_sum_pct, 2) or 0.0
        proxy_nav = _round(proxy_weight_pct, 2) or 0.0
        covered = _round(covered_weight_pct, 2)
        if covered is None:
            covered = pos_w
        local_nav = max(0.0, round(covered - proxy_nav, 2))
        missing_nav = max(0.0, round(covered - local_nav - proxy_nav, 2)) if covered > pos_w else 0.0
        missing_weight = max(0.0, round(100.0 - covered, 2))
        closed_nav = _round(closed_zero_weight_pct, 2) or 0.0
        stale_nav = 0.0
        cash_other = max(0.0, round(100.0 - pos_w, 2))
        qcov = round(covered / pos_w * 100.0, 2) if pos_w > 1e-9 else 0.0
        local_pos = round(local_nav / pos_w * 100.0, 2) if pos_w > 1e-9 else 0.0
        proxy_pos = round(proxy_nav / pos_w * 100.0, 2) if pos_w > 1e-9 else 0.0
        missing_pos = round(missing_nav / pos_w * 100.0, 2) if pos_w > 1e-9 else 0.0
        level = _level_from_weights(proxy_nav, missing_nav, local_nav, closed_nav)
        mode = "aggregate"

    q_asof = str(quality_asof or snapshot_asof or "")[:10]
    age = _age_days(snapshot_asof, q_asof)
    delta = None
    if ref_eq_nav is not None:
        delta = round(pos_w - float(ref_eq_nav), 2)
    report_check = "match" if delta is not None and abs(delta) <= 0.5 else ("mismatch" if delta is not None else "unavailable")
    hash_payload = {
        "mode": mode, "w": round(pos_w, 2), "proxy": round(proxy_nav, 2), "covered": round(covered, 2),
        "missing": round(missing_weight, 2), "closed": round(closed_nav, 2), "stale": round(stale_nav, 2),
        "snap": str(snapshot_asof or "")[:10], "q": q_asof, "buckets": {k: round(v, 2) for k, v in buckets.items()},
    }
    input_hash = hashlib.sha256(json.dumps(hash_payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
    grade, label = _grade(proxy_pos if mode == "positions" else (proxy_nav / pos_w * 100.0 if pos_w > 0 else 0.0),
                          missing_weight, age or 0)
    reasons = []
    if age is not None:
        reasons.append(f"快照年龄 {age} 天")
    reasons.append(f"权重合计 {round(pos_w, 2)}%")
    reasons.append(f"proxy 占持仓 {round(proxy_pos, 2)}%")
    reasons.append(f"未覆盖净值 {round(missing_weight, 2)}%")
    if report_check == "match":
        reasons.append(f"与报告权益占净值差 {delta}pp（≤0.5pp 判一致）")
    note = (f"持仓覆盖 {pos_w:.1f}% 净值（其余 {cash_other:.1f}% 为现金/其他或未披露）；"
            f"已覆盖持仓行情 {qcov:.1f}%，其中代理 {proxy_pos:.1f}%（占净值 {proxy_nav:.1f}%）、"
            f"缺失 {missing_weight:.1f}%")
    return {
        # canonical quality.v1
        "method_version": METHOD_VERSION, "source": source, "input_hash": input_hash,
        "quality_asof": q_asof, "snapshot_asof": str(snapshot_asof or "")[:10], "snapshot_age_days": age,
        "positions_weight_pct": round(pos_w, 2), "cash_or_other_pct": round(cash_other, 2),
        "usable_weight_pct": round(covered, 2),
        "local_quote_weight_pct": round(local_nav, 2),
        "proxy_weight_pct": round(proxy_nav, 2),
        "proxy_of_positions_pct": round(proxy_pos, 2),
        "quote_coverage_of_positions_pct": round(qcov, 2),
        "missing_weight_pct": round(missing_weight, 2),
        "missing_of_positions_pct": round(missing_pos, 2),
        "closed_zero_weight_pct": round(closed_nav, 2),
        "stale_weight_pct": round(stale_nav, 2),
        "ref_eq_nav_pct": _round(ref_eq_nav, 2), "vs_report_eq_nav_pp": delta, "report_check": report_check,
        # 展示分级（good/warning/poor 兼容实时；grade/label 为研究分级）
        "level": level, "grade": grade, "label": label, "reasons": reasons, "note": note,
        # 实时旧字段别名
        "local_quote_pct_of_positions": round(local_pos, 2),
        "proxy_pct_of_positions": round(proxy_pos, 2),
        "proxy_weight_nav_pct": round(proxy_nav, 2),
        "missing_weight_nav_pct": round(missing_weight, 2),
        "missing_pct_of_positions": round(missing_pos, 2),
        "stale_weight_nav_pct": round(stale_nav, 2),
        "closed_zero_weight_nav_pct": round(closed_nav, 2),
        "quote_quality_weight_pct": {k: round(v, 2) for k, v in buckets.items()},
    }


def position_quality(weights_sum_pct: float, proxy_weight_pct: float = 0.0,
                     covered_weight_pct: Optional[float] = None,
                     snapshot_asof: str = "", quality_asof: str = "",
                     ref_eq_nav: Optional[float] = None,
                     closed_zero_weight_pct: float = 0.0) -> Dict[str, Any]:
    """兼容旧调用：返回 canonical quality.v1（不含 classify 的 high/medium/warning 覆盖）。"""
    return build_quality(weights_sum_pct=weights_sum_pct, proxy_weight_pct=proxy_weight_pct,
                         covered_weight_pct=covered_weight_pct, snapshot_asof=snapshot_asof,
                         quality_asof=quality_asof, ref_eq_nav=ref_eq_nav,
                         closed_zero_weight_pct=closed_zero_weight_pct, source="position_quality")


def classify_quality(q: Dict[str, Any]) -> Dict[str, Any]:
    """兼容旧调用：在 canonical 质量块上补 high/medium/warning 的 level（旧页面/测试口径）。"""
    out = dict(q)
    proxy = out.get("proxy_of_positions_pct")
    if proxy is None:
        proxy = out.get("proxy_pct_of_positions") or 0.0
    miss = out.get("missing_weight_pct") or 0.0
    age = out.get("snapshot_age_days") or 0
    if miss > 15 or proxy > 45:
        level, label = "warning", "需关注"
    elif miss > 5 or proxy > 30 or age > 120:
        level, label = "medium", "一般"
    else:
        level, label = "high", "较好"
    out["level"] = level; out["label"] = label
    return out
