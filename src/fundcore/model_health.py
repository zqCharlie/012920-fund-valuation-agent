# -*- coding: utf-8 -*-
"""主推模型健康度检查（只读治理层，不改变冻结主推与 lockbox）。

输出：output/funds/<code>/model_health.json
状态：
- review_required：最近两个完整自然月主推排名均处于后 1/3，且两月合并窗口 DM p < 0.01；
- watch：任一月排名后 1/3、当前汇报窗口排名后 1/3 且 DM p < 0.05、或 G7 覆盖未通过；
- healthy：以上均未触发；
- insufficient_data：主推在当前汇报窗口无可用排名。

默认 auto_switch=false；本模块只生成证据与建议，不修改 champion、冻结参数或 lockbox。
"""
from __future__ import annotations

import csv
import json
import logging
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from .evaluation import (candidates_from_metrics, champion_key, compute_ranking,
                         dm_bootstrap, load_protocol, panel_model_frame, _window_metrics)

LOG = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]
CODES = ("012920", "539002", "002891")
STATUS_LABELS = {
    "healthy": "主推健康",
    "watch": "主推观察",
    "review_required": "主推需复核",
    "insufficient_data": "主推健康数据不足",
}


def load_policy(root: Optional[Path] = None) -> dict:
    root = Path(root or ROOT)
    p = root / "config" / "champion_policy.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return {"auto_switch": False, "window_months": 2, "min_month_n": 10,
                "review_dm_p_max": 0.01, "watch_dm_p_max": 0.05,
                "dm_bootstrap_n": 1000, "dm_seed": 20270102}


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def _prev_months(end_date: str, count: int) -> List[str]:
    """返回以 end_date 所在月为末月的连续 count 个 YYYY-MM（升序）。"""
    s = str(end_date or "")[:10]
    try:
        y, m = int(s[:4]), int(s[5:7])
    except (ValueError, TypeError):
        today = date.today()
        y, m = today.year, today.month
    out: List[str] = []
    for _ in range(max(1, int(count))):
        out.append("%04d-%02d" % (y, m))
        m -= 1
        if m <= 0:
            y -= 1
            m = 12
    return list(reversed(out))


def _rank_frame(wf: pd.DataFrame, pk: dict, champion: str) -> dict:
    """在给定日线子集内重算候选 MAE 排名（只读）。"""
    if wf is None or len(wf) == 0:
        return {"n": 0, "champion_rank": None, "n_candidates": 0,
                "best": None, "champion_mae": None, "best_mae": None, "bottom_third": False}
    cands = candidates_from_metrics(pk, exclude_main=True)
    rows = []
    for x in cands:
        k = x["key"]
        if k == champion or k not in wf.columns:
            continue
        m = _window_metrics(wf[k], wf["y"])
        if m and m.get("mae") is not None:
            rows.append((k, float(m["mae"]), m))
    # 主推自身也要参与排名（不能只排挑战者）
    if champion in wf.columns:
        cm = _window_metrics(wf[champion], wf["y"])
        if cm and cm.get("mae") is not None:
            rows.append((champion, float(cm["mae"]), cm))
    rows.sort(key=lambda t: (t[1], t[0]))
    keys = [r[0] for r in rows]
    n = len(rows)
    rank = (keys.index(champion) + 1) if champion in keys else None
    best = rows[0] if rows else None
    cmae = next((r[1] for r in rows if r[0] == champion), None)
    return {
        "n": int(len(wf)), "champion_rank": rank, "n_candidates": n,
        "best": best[0] if best else None, "best_mae": round(best[1], 4) if best else None,
        "champion_mae": round(cmae, 4) if cmae is not None else None,
        "bottom_third": bool(rank is not None and n > 0 and rank * 3 > 2 * n),
        "top": [{"key": r[0], "mae": round(r[1], 4)} for r in rows[:5]],
    }


def _ledger_live_freeze_samples(code: str, root: Path) -> int:
    p = root / "output" / "funds" / code / "predictions_ledger.csv"
    try:
        with p.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        return sum(1 for r in rows if str(r.get("evidence") or "") == "live_freeze")
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return 0


def classify_status(signals: dict, policy: Optional[dict] = None) -> str:
    """纯函数：由信号字典判定健康状态，便于单测阈值边界。"""
    s = signals or {}
    if not s.get("has_ranking"):
        return "insufficient_data"
    if s.get("bottom_third_two_months") and s.get("combined_dm_significant_1pct"):
        return "review_required"
    if (s.get("bottom_third_two_months") or s.get("combined_dm_significant_1pct")
            or s.get("any_month_bottom_third") or s.get("current_bottom_third")
            or s.get("g7_coverage_pass") is False):
        return "watch"
    return "healthy"


def evaluate_model_health(code: str, root: Optional[Path] = None, policy: Optional[dict] = None) -> dict:
    root = Path(root or ROOT)
    pol = policy or load_policy(root)
    pk_path = root / "output" / "funds" / code / "gn_pk_metrics.json"
    pk = json.loads(pk_path.read_text(encoding="utf-8"))
    champion = champion_key(pk, pk.get("champion") or "G4")
    proto = load_protocol(root)
    rep = proto.get("reporting") or {}
    rs, re_ = str(rep.get("start") or "2026-01-01")[:10], str(rep.get("end") or "2026-12-30")[:10]
    ranking = compute_ranking(code, pk, root=root, champion=champion, reporting_start=rs, reporting_end=re_)
    rwin = ranking.get("reporting_window") or [rs, re_]
    rend = str(rwin[1] or re_)[:10]
    cur = {
        "window": {"start": rwin[0], "end": rwin[1], "n_days": ranking.get("n_days")},
        "champion_rank": ranking.get("champion_rank"),
        "n_candidates": ranking.get("n_candidates"),
        "best": ranking.get("best"),
        "champion_mae": ranking.get("champion_mae"),
        "best_mae": ranking.get("best_mae"),
        "delta_mae_pp": ranking.get("delta_mae_pp"),
        "dm_p_value": (ranking.get("significance") or {}).get("dm_p_value"),
        "bootstrap_ci95": (ranking.get("significance") or {}).get("bootstrap_ci95"),
        "significant_5pct": bool((ranking.get("significance") or {}).get("significant_5pct")),
        "bottom_third": bool(ranking.get("champion_rank") and ranking.get("n_candidates")
                             and int(ranking["champion_rank"]) * 3 > 2 * int(ranking["n_candidates"])),
    }
    panel = panel_model_frame(code, root)
    win_panel = panel[(panel["date"] >= rs) & (panel["date"] <= re_)].copy() if len(panel) else panel
    months = _prev_months(rend, int(pol.get("window_months") or 2))
    min_n = int(pol.get("min_month_n") or 10)
    month_rows = []
    for mk in months:
        wf = win_panel[win_panel["date"].astype(str).str.startswith(mk)] if len(win_panel) else win_panel
        if len(wf) < min_n:
            month_rows.append({"month": mk, "n": int(len(wf)), "champion_rank": None,
                               "n_candidates": 0, "best": None, "best_mae": None,
                               "champion_mae": None, "bottom_third": False,
                               "insufficient": True})
            continue
        r = _rank_frame(wf, pk, champion)
        r["month"] = mk
        r["insufficient"] = False
        month_rows.append(r)
    comb_wf = win_panel[win_panel["date"].astype(str).str[:7].isin(set(months))] if len(win_panel) else win_panel
    comb = _rank_frame(comb_wf, pk, champion)
    comb_dm_p = None
    comb_sig = {"status": "not_applicable", "reason": "champion_is_best_or_missing"}
    if comb.get("best") and comb.get("best") != champion and len(comb_wf):
        if champion in comb_wf.columns and comb["best"] in comb_wf.columns:
            d = comb_wf[[champion, comb["best"], "y", "date"]].dropna()
            if len(d) >= 20:
                sig = dm_bootstrap(d[champion].to_numpy(float), d[comb["best"]].to_numpy(float),
                                   d["y"].to_numpy(float), d["date"].astype(str).tolist(),
                                   seed=int(pol.get("dm_seed") or 20270102),
                                   n_boot=int(pol.get("dm_bootstrap_n") or 1000))
                comb_sig = sig
                comb_dm_p = sig.get("dm_p_value") if sig.get("status") == "ok" else None
    both_bottom = bool(len(month_rows) == len(months) and all(m.get("bottom_third") for m in month_rows))
    p_cut = float(pol.get("review_dm_p_max") or 0.01)
    any_month_bottom = any(m.get("bottom_third") for m in month_rows)
    combined_sig = bool(comb_dm_p is not None and comb_dm_p < p_cut)
    g7_path = root / "output" / "funds" / code / "gn_governance.json"
    g7_pass = None
    try:
        g7 = (json.loads(g7_path.read_text(encoding="utf-8")).get("g7") or {})
        g7_pass = (g7.get("coverage") or {}).get("pass_overall")
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        g7_pass = None
    signals = {
        "has_ranking": bool(cur.get("champion_rank")),
        "current_bottom_third": bool(cur.get("bottom_third")),
        "any_month_bottom_third": bool(any_month_bottom),
        "bottom_third_two_months": both_bottom,
        "combined_dm_significant_1pct": combined_sig,
        "g7_coverage_pass": g7_pass,
        "live_freeze_samples": _ledger_live_freeze_samples(code, root),
    }
    status = classify_status(signals, pol)
    triggers: List[dict] = []
    if both_bottom:
        triggers.append({"id": "bottom_third_two_months", "severity": "review", "met": True,
                         "text": "最近两个完整月（%s）主推均处于后 1/3（%s）" % (
                             "、".join(months),
                             "、".join("%s/%s" % (m.get("champion_rank") or "—", m.get("n_candidates") or "—")
                                       for m in month_rows))})
    if combined_sig:
        triggers.append({"id": "combined_dm_significant_1pct", "severity": "review", "met": True,
                         "text": "两月合并窗口主推显著落后最佳 %s（DM p=%s < %s）" % (
                             comb.get("best") or "—", ("%.4f" % comb_dm_p).rstrip("0").rstrip("."), p_cut)})
    if any_month_bottom and not both_bottom:
        triggers.append({"id": "one_month_bottom_third", "severity": "watch", "met": True,
                         "text": "最近两个完整月中至少一个月主推排名处于后 1/3"})
    if cur.get("bottom_third") and cur.get("significant_5pct"):
        triggers.append({"id": "current_window_significant", "severity": "watch", "met": True,
                         "text": "当前汇报窗口主推处于后 1/3 且 DM 显著（p=%s）" % (
                             ("%.4f" % cur["dm_p_value"]).rstrip("0").rstrip(".") if cur.get("dm_p_value") is not None else "—")})
    if g7_pass is False:
        triggers.append({"id": "g7_coverage_watch", "severity": "watch", "met": True,
                         "text": "G7 区间覆盖率整体检查未通过，需持续观察"})
    status_label = STATUS_LABELS.get(status, status)
    if status == "review_required":
        action = "启动主推复核：保持冻结主推不变，复核挑战者样本外稳定性与切换门槛；如需切换，须人工审批并记录 decision_log。"
    elif status == "watch":
        action = "继续观察并按月复核；不自动切换主推。"
    elif status == "insufficient_data":
        action = "当前窗口不足以评估主推健康度，保持主推不变并等待样本积累。"
    else:
        action = "无需动作；保持主推与 lockbox 不变。"
    log_path = root / "output" / "funds" / code / "decision_log.json"
    return {
        "schema": "model_health.v1",
        "fund_code": code,
        "generated_for": "governance",
        "champion": champion,
        "status": status,
        "status_label": status_label,
        "auto_switch": bool(pol.get("auto_switch", False)),
        "champion_changed": False,
        "policy": {k: pol.get(k) for k in ("version", "auto_switch", "require_explicit_approval",
                                          "window_months", "min_month_n", "review_dm_p_max",
                                          "watch_dm_p_max", "dm_bootstrap_n")},
        "current": cur,
        "monthly": {"months": month_rows, "both_bottom_third": both_bottom,
                    "combined": {k: comb.get(k) for k in ("n", "champion_rank", "n_candidates", "best",
                                                           "champion_mae", "best_mae", "bottom_third")},
                    "combined_dm": {"p_value": comb_dm_p, "significant_1pct": combined_sig,
                                    "status": comb_sig.get("status")}},
        "signals": signals,
        "triggers": triggers,
        "recommended_action": action,
        "decision_log": "output/funds/%s/decision_log.json" % code,
        "note": "只读健康检查；不改变冻结主推、lockbox 或前瞻台账。",
    }


def write_model_health(root: Optional[Path] = None, codes: Optional[List[str]] = None) -> Dict[str, Path]:
    root = Path(root or ROOT)
    out: Dict[str, Path] = {}
    for code in (codes or list(CODES)):
        if not (root / "output" / "funds" / code / "gn_pk_metrics.json").exists():
            continue
        doc = evaluate_model_health(code, root=root)
        p = root / "output" / "funds" / code / "model_health.json"
        _atomic_write(p, json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
        dl = root / "output" / "funds" / code / "decision_log.json"
        if not dl.exists():
            _atomic_write(dl, json.dumps({"schema": "model_decision_log.v1", "fund_code": code,
                                          "decisions": []}, ensure_ascii=False, indent=2) + "\n")
        out[code] = p
        LOG.info("model_health %s status=%s rank=%s/%s triggers=%d", code, doc["status"],
                 (doc["current"].get("champion_rank")), (doc["current"].get("n_candidates")), len(doc["triggers"]))
    return out


def load_model_health(code: str, root: Optional[Path] = None) -> dict:
    root = Path(root or ROOT)
    p = root / "output" / "funds" / code / "model_health.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            return d
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        pass
    return {}

