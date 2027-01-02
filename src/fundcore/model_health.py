# -*- coding: utf-8 -*-
"""主推模型健康度检查（只读治理层，不改变冻结主推与 lockbox）。

输出：output/funds/<code>/model_health.json（schema v2）
状态：
- review_required：最近两个完整自然月主推排名均处于后 1/3，且两月合并窗口 DM p < 0.01；
- watch：任一月排名后 1/3、当前汇报窗口排名后 1/3 且 DM p < 0.05、或 G7 覆盖未通过；
- healthy：以上均未触发；
- insufficient_data：主推在当前汇报窗口无可用排名。

v2 在只读检查基础上补充候选模型明细（排名、指标、月度趋势、相对主推的 DM 检验）、
规则检查清单、近 6 个月主推排名趋势、lockbox 上下文与 decision_log 摘要，供观测台完整展示与切换查看。
默认 auto_switch=false；本模块只生成证据与建议，不修改 champion、冻结参数或 lockbox。
"""
from __future__ import annotations

import csv
import json
import logging
import math
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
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
CANDIDATE_LABELS = {
    "M1": "M1 合同基准代理",
    "M2": "M2 持仓穿透",
    "M3": "M3 纯因子",
    "M4": "M4 因子+信号",
    "M4_W30": "M4 · 30日窗口",
    "M4_W60": "M4 · 60日窗口",
    "M4_W120": "M4 · 120日窗口",
    "M5": "M5 在线集成",
    "G3": "G3 全持仓核心",
    "G4": "G4 两段校准",
    "G5": "G5 标准化岭",
    "G6": "G6 在线专家集成",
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


def _label(key: str) -> str:
    return CANDIDATE_LABELS.get(str(key), str(key))


def _short(key: str) -> str:
    k = str(key)
    if k.startswith("M4_W"):
        return "M4·" + k.split("W", 1)[1]
    if k.startswith("G") and "M" in k and k.startswith("G1_M"):
        return k.split("_", 1)[1]
    return k


def _p(v: Any, nd: int = 4) -> Optional[float]:
    try:
        if v is None:
            return None
        return round(float(v), nd)
    except (TypeError, ValueError):
        return None


def _p_text(v: Any, nd: int = 4) -> str:
    if v is None:
        return "—"
    s = ("%." + str(nd) + "f") % float(v)
    return s.rstrip("0").rstrip(".") if "." in s else s


def _rank_frame(wf: pd.DataFrame, pk: dict, champion: str) -> dict:
    """在给定日线子集内重算候选 MAE 排名（只读），并返回全部候选明细。"""
    if wf is None or len(wf) == 0:
        return {"n": 0, "champion_rank": None, "n_candidates": 0,
                "best": None, "champion_mae": None, "best_mae": None,
                "bottom_third": False, "rows": []}
    cands = candidates_from_metrics(pk, exclude_main=True)
    rows = []
    seen = set()
    for x in cands:
        k = x["key"]
        if k in seen or k not in wf.columns:
            continue
        seen.add(k)
        m = _window_metrics(wf[k], wf["y"])
        if m and m.get("mae") is not None:
            rows.append((k, float(m["mae"]), m))
    # 兜底：若 metrics_doc 未覆盖主推，仍将其纳入排名
    if champion not in seen and champion in wf.columns:
        cm = _window_metrics(wf[champion], wf["y"])
        if cm and cm.get("mae") is not None:
            rows.append((champion, float(cm["mae"]), cm))
    rows.sort(key=lambda t: (t[1], t[0]))
    all_rows = []
    for i, (k, mae_, m) in enumerate(rows, 1):
        all_rows.append({
            "key": k, "label": _label(k), "short": _short(k), "rank": i,
            "mae": _p(mae_), "rmse": _p(m.get("rmse")), "bias": _p(m.get("bias")),
            "hit": _p(m.get("hit")), "corr": _p(m.get("corr")),
            "n": int(m.get("n") or 0),
            "within_0.5pp": _p(m.get("within_0.5pp")), "within_1pp": _p(m.get("within_1pp")),
        })
    keys = [r["key"] for r in all_rows]
    n = len(all_rows)
    rank = (keys.index(champion) + 1) if champion in keys else None
    best = rows[0] if rows else None
    cmae = next((r[1] for r in rows if r[0] == champion), None)
    return {
        "n": int(len(wf)), "champion_rank": rank, "n_candidates": n,
        "best": best[0] if best else None,
        "best_label": _label(best[0]) if best else None,
        "best_mae": round(best[1], 4) if best else None,
        "champion_mae": round(cmae, 4) if cmae is not None else None,
        "bottom_third": bool(rank is not None and n > 0 and rank * 3 > 2 * n),
        "top": [{"key": r[0], "label": _label(r[0]), "mae": round(r[1], 4)} for r in rows[:5]],
        "rows": all_rows,
    }


def _month_public(r: dict) -> dict:
    return {k: r.get(k) for k in ("month", "n", "champion_rank", "n_candidates", "best",
                                  "best_label", "best_mae", "champion_mae", "bottom_third",
                                  "insufficient")}


def _nw_var(d: np.ndarray, lag: int) -> float:
    n = len(d)
    if n < 3:
        return float(np.var(d, ddof=1)) if n > 1 else 0.0
    lag = max(1, min(lag, n - 2))
    dc = d - d.mean()
    gamma0 = float(np.dot(dc, dc) / n)
    v = gamma0
    for l in range(1, lag + 1):
        w = 1.0 - l / (lag + 1.0)
        gl = float(np.dot(dc[l:], dc[:-l]) / n)
        v += 2.0 * w * gl
    return max(v, 1e-18)


def _dm_vs_champion(wf: pd.DataFrame, champion: str, other: str) -> Optional[dict]:
    """相对主推的 Newey-West HAC DM 检验（不 bootstrap，供候选明细表使用）。
    差值 d = |主推误差| - |候选误差|；d>0 表示候选更优。
    """
    if wf is None or len(wf) == 0 or champion not in wf.columns or other not in wf.columns:
        return None
    d0 = wf[[champion, other, "y"]].dropna()
    n = int(len(d0))
    if n < 20:
        return None
    p = d0[champion].to_numpy(float)
    q = d0[other].to_numpy(float)
    a = d0["y"].to_numpy(float)
    diff = np.abs(p - a) - np.abs(q - a)
    mean_d = float(diff.mean())
    lag = max(1, int(math.floor(4.0 * (n / 100.0) ** (2.0 / 9.0))))
    se = math.sqrt(_nw_var(diff, lag) / n)
    stat = mean_d / se if se > 0 else 0.0
    pval = float(min(1.0, math.erfc(abs(stat) / math.sqrt(2.0))))
    return {
        "n": n,
        "mean_loss_diff_pp": _p(mean_d),
        "dm_stat": _p(stat),
        "dm_p_value": round(pval, 6),
        "significant_5pct": bool(pval < 0.05),
        "candidate_significantly_better": bool(pval < 0.05 and mean_d > 0),
        "interpretation": ("候选显著优于主推" if (pval < 0.05 and mean_d > 0)
                           else ("候选显著劣于主推" if (pval < 0.05 and mean_d < 0)
                                 else "与主推差异不显著")),
    }


def _ledger_live_freeze_samples(code: str, root: Path) -> int:
    p = root / "output" / "funds" / code / "predictions_ledger.csv"
    try:
        with p.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        return sum(1 for r in rows if str(r.get("evidence") or "") == "live_freeze")
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return 0


def _load_json(path: Path) -> dict:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return {}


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
        "best_label": _label(ranking.get("best")) if ranking.get("best") else None,
        "champion_mae": ranking.get("champion_mae"),
        "best_mae": ranking.get("best_mae"),
        "delta_mae_pp": ranking.get("delta_mae_pp"),
        "dm_p_value": (ranking.get("significance") or {}).get("dm_p_value"),
        "bootstrap_ci95": (ranking.get("significance") or {}).get("bootstrap_ci95"),
        "bootstrap_p_value": (ranking.get("significance") or {}).get("bootstrap_p_value"),
        "dm_stat": (ranking.get("significance") or {}).get("dm_stat"),
        "significant_5pct": bool((ranking.get("significance") or {}).get("significant_5pct")),
        "bottom_third": bool(ranking.get("champion_rank") and ranking.get("n_candidates")
                             and int(ranking["champion_rank"]) * 3 > 2 * int(ranking["n_candidates"])),
    }
    panel = panel_model_frame(code, root)
    win_panel = panel[(panel["date"] >= rs) & (panel["date"] <= re_)].copy() if len(panel) else panel
    cur_wf = win_panel.copy() if len(win_panel) else win_panel
    window_n = int(pol.get("window_months") or 2)
    min_n = int(pol.get("min_month_n") or 10)
    policy_months = _prev_months(rend, window_n)
    trend_n = max(6, window_n)
    trend_months = _prev_months(rend, trend_n)
    month_frames: Dict[str, dict] = {}
    for mk in trend_months:
        wf = win_panel[win_panel["date"].astype(str).str.startswith(mk)] if len(win_panel) else win_panel
        if len(wf) < min_n:
            month_frames[mk] = {"month": mk, "n": int(len(wf)), "champion_rank": None,
                                "n_candidates": 0, "best": None, "best_mae": None,
                                "champion_mae": None, "bottom_third": False,
                                "insufficient": True, "rows": []}
            continue
        r = _rank_frame(wf, pk, champion)
        r["month"] = mk
        r["insufficient"] = False
        month_frames[mk] = r
    month_rows = [month_frames[mk] for mk in policy_months]
    trend_rows = [month_frames[mk] for mk in trend_months]
    comb_wf = win_panel[win_panel["date"].astype(str).str[:7].isin(set(policy_months))] if len(win_panel) else win_panel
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
    both_bottom = bool(len(month_rows) == len(policy_months) and all(m.get("bottom_third") for m in month_rows))
    p_cut = float(pol.get("review_dm_p_max") or 0.01)
    watch_p_cut = float(pol.get("watch_dm_p_max") or 0.05)
    any_month_bottom = any(m.get("bottom_third") for m in month_rows)
    combined_sig = bool(comb_dm_p is not None and comb_dm_p < p_cut)
    g7_path = root / "output" / "funds" / code / "gn_governance.json"
    g7_doc = _load_json(g7_path)
    g7 = (g7_doc.get("g7") or {})
    g7_pass = (g7.get("coverage") or {}).get("pass_overall")
    lock_doc = _load_json(root / "data" / "funds" / code / "lockbox.json")
    if not lock_doc:
        lock_doc = (g7_doc.get("lockbox") or {})
    lockbox = {
        "start": lock_doc.get("start") or lock_doc.get("effective_from"),
        "status": lock_doc.get("status") or "armed",
        "frozen_version": lock_doc.get("frozen_version"),
        "champion": ((lock_doc.get("frozen_params") or {}).get("champion")
                     or (lock_doc.get("frozen") or {}).get("champion") or champion),
        "first_valuation_date": lock_doc.get("first_valuation_date"),
    }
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
                             "、".join(policy_months),
                             "、".join("%s/%s" % (m.get("champion_rank") or "—", m.get("n_candidates") or "—")
                                       for m in month_rows))})
    if combined_sig:
        triggers.append({"id": "combined_dm_significant_1pct", "severity": "review", "met": True,
                         "text": "两月合并窗口主推显著落后最佳 %s（DM p=%s < %s）" % (
                             _label(comb.get("best")) if comb.get("best") else "—", _p_text(comb_dm_p), _p_text(p_cut, 2))})
    if any_month_bottom and not both_bottom:
        triggers.append({"id": "one_month_bottom_third", "severity": "watch", "met": True,
                         "text": "最近两个完整月中至少一个月主推排名处于后 1/3"})
    if cur.get("bottom_third") and cur.get("significant_5pct"):
        triggers.append({"id": "current_window_significant", "severity": "watch", "met": True,
                         "text": "当前汇报窗口主推处于后 1/3 且 DM 显著（p=%s）" % (
                             _p_text(cur["dm_p_value"]) if cur.get("dm_p_value") is not None else "—")})
    if g7_pass is False:
        triggers.append({"id": "g7_coverage_watch", "severity": "watch", "met": True,
                         "text": "G7 区间覆盖率整体检查未通过，需持续观察"})
    status_label = STATUS_LABELS.get(status, status)
    if status == "review_required":
        action = "启动主推复核：保持冻结主推不变，复核挑战者样本外稳定性与切换门槛；如需切换，须人工审批并记录 decision_log。"
        summary = "连续两个完整月排名处于后 1/3，且两月合并窗口显著落后最佳候选；建议启动人工复核，不自动切换。"
    elif status == "watch":
        action = "继续观察并按月复核；不自动切换主推。"
        summary = "存在观察项，暂不触发复核，但需持续跟踪月度排名与覆盖率。"
    elif status == "insufficient_data":
        action = "当前窗口不足以评估主推健康度，保持主推不变并等待样本积累。"
        summary = "当前汇报窗口缺少足够的排名样本，无法判定健康状态。"
    else:
        action = "无需动作；保持主推与 lockbox 不变。"
        summary = "未触发复核或观察阈值，当前主推在汇报窗口内表现正常。"

    # ---- 候选明细（当前汇报窗口 + 月度趋势 + 相对主推 DM）
    champ_mae = cur.get("champion_mae")
    cur_rows_map = {r["key"]: r for r in comb.get("rows", [])}
    # 当前汇报窗口的完整指标以 compute_ranking 的 candidates 为准（与排名同源、含 fallback）
    rank_cands = ranking.get("candidates") or []
    cands_out: List[dict] = []
    for c in rank_cands:
        key = c.get("key")
        if not key:
            continue
        cm = float(c.get("mae")) if c.get("mae") is not None else None
        item = {
            "key": key,
            "label": _label(key),
            "short": _short(key),
            "name": c.get("label") or _label(key),
            "rank": c.get("rank"),
            "mae": _p(cm),
            "rmse": _p(c.get("rmse")),
            "bias": _p(c.get("bias")),
            "hit": _p(c.get("hit")),
            "corr": _p(c.get("corr")),
            "within_0.5pp": _p(c.get("within_0.5pp")),
            "within_1pp": _p(c.get("within_1pp")),
            "n": int(c.get("n") or 0),
            "source": c.get("source"),
            "is_champion": bool(key == champion),
            "is_best": bool(key == cur.get("best")),
            "role": ("champion" if key == champion else ("challenger" if key == "G6" else "candidate")),
            "mae_vs_champion_pp": (_p(cm - champ_mae) if (cm is not None and champ_mae is not None) else None),
            "beats_champion": bool(cm is not None and champ_mae is not None and cm < champ_mae),
            "dm_vs_champion": _dm_vs_champion(cur_wf, champion, key) if key != champion else None,
            "monthly": [],
        }
        for mk in trend_months:
            fr = month_frames.get(mk) or {}
            row = next((r for r in (fr.get("rows") or []) if r.get("key") == key), None)
            item["monthly"].append({
                "month": mk,
                "rank": row.get("rank") if row else None,
                "n": row.get("n") if row else 0,
                "mae": row.get("mae") if row else None,
                "insufficient": bool(fr.get("insufficient")) or row is None,
            })
        cr = cur_rows_map.get(key)
        item["combined"] = ({"rank": cr.get("rank"), "n": cr.get("n"), "mae": cr.get("mae"),
                             "rmse": cr.get("rmse"), "bias": cr.get("bias"), "hit": cr.get("hit")}
                            if cr else {"rank": None, "n": 0, "mae": None, "rmse": None, "bias": None, "hit": None})
        cands_out.append(item)

    # ---- 规则检查清单（让页面直观展示“为什么是这个结论”）
    actual_rank_text = ("%s/%s" % (cur.get("champion_rank") or "—", cur.get("n_candidates") or "—"))
    month_rank_text = "；".join("%s %s/%s" % (m.get("month"), m.get("champion_rank") or "—", m.get("n_candidates") or "—") for m in month_rows)
    checks = [
        {"id": "two_months_bottom_third", "group": "需复核", "label": "最近两个完整月主推排名均处后 1/3",
         "threshold": "排名 > 2/3 × 候选数", "actual": month_rank_text or "—",
         "met": bool(both_bottom), "state": "triggered" if both_bottom else "clear"},
        {"id": "combined_dm_significant", "group": "需复核", "label": "两月合并窗口显著落后最佳候选",
         "threshold": "DM p < %s" % _p_text(p_cut, 2),
         "actual": ("p=%s" % _p_text(comb_dm_p)) if comb_dm_p is not None else "—",
         "met": bool(combined_sig), "state": "triggered" if combined_sig else "clear"},
        {"id": "current_bottom_third", "group": "观察", "label": "当前汇报窗口主推排名处后 1/3",
         "threshold": "排名 > 2/3 × 候选数", "actual": actual_rank_text,
         "met": bool(cur.get("bottom_third")), "state": "triggered" if cur.get("bottom_third") else "clear"},
        {"id": "current_dm_significant", "group": "观察", "label": "当前汇报窗口与最佳候选差异显著",
         "threshold": "DM p < %s" % _p_text(watch_p_cut, 2),
         "actual": ("p=%s" % _p_text(cur.get("dm_p_value"))) if cur.get("dm_p_value") is not None else "—",
         "met": bool(cur.get("significant_5pct")), "state": "triggered" if cur.get("significant_5pct") else "clear"},
        {"id": "g7_coverage", "group": "观察", "label": "G7 区间覆盖率整体检查",
         "threshold": "pass_overall = true",
         "actual": ("通过" if g7_pass is True else ("未通过" if g7_pass is False else "未知")),
         "met": (g7_pass is True) if g7_pass is not None else None,
         "state": ("clear" if g7_pass is True else ("triggered" if g7_pass is False else "unknown"))},
        {"id": "auto_switch", "group": "保护", "label": "自动切换主推",
         "threshold": "关闭，需人工审批", "actual": ("关闭" if not pol.get("auto_switch") else "开启"),
         "met": True, "state": "guard"},
        {"id": "lockbox", "group": "保护", "label": "2027 lockbox 冻结状态",
         "threshold": "armed / 不改冻结参数", "actual": (str(lockbox.get("status") or "—") + (" · " + str(lockbox.get("start")) if lockbox.get("start") else "")),
         "met": True, "state": "guard"},
        {"id": "live_freeze", "group": "前瞻", "label": "真实前瞻冻结样本数",
         "threshold": "独立披露，不纳入历史回放", "actual": str(signals.get("live_freeze_samples") or 0) + " 条",
         "met": None, "state": "info"},
    ]

    # ---- decision_log 摘要（可能为空；不伪造人工决策）
    dl_path = root / "output" / "funds" / code / "decision_log.json"
    dl_doc = _load_json(dl_path)
    dl_items = dl_doc.get("decisions") if isinstance(dl_doc.get("decisions"), list) else []
    decision_summary = {
        "path": "output/funds/%s/decision_log.json" % code,
        "count": len(dl_items),
        "latest": dl_items[-5:][::-1],
    }

    return {
        "schema": "model_health.v2",
        "fund_code": code,
        "generated_for": "governance",
        "as_of": str(panel["date"].iloc[-1])[:10] if len(panel) else None,
        "champion": champion,
        "champion_label": _label(champion),
        "status": status,
        "status_label": status_label,
        "summary": summary,
        "auto_switch": bool(pol.get("auto_switch", False)),
        "champion_changed": False,
        "policy": {k: pol.get(k) for k in ("version", "auto_switch", "require_explicit_approval",
                                          "window_months", "min_month_n", "review_dm_p_max",
                                          "watch_dm_p_max", "dm_bootstrap_n", "dm_seed", "bottom_third")},
        "policy_text": {
            "review": "连续两个完整自然月主推排名均处后 1/3，且两月合并窗口 DM p < %s" % _p_text(p_cut, 2),
            "watch": "任一完整月排名后 1/3；或当前汇报窗口后 1/3 且 DM p < %s；或 G7 覆盖率未通过" % _p_text(watch_p_cut, 2),
            "healthy": "以上均未触发",
            "switch": "不自动切换主推；人工切换需满足 ≥60 个有效前瞻/影子交易日、DM p<0.05 且 bootstrap 95% CI 不跨 0，并完成人工审批与 decision_log 记录。",
        },
        "current": cur,
        "monthly": {"months": [_month_public(r) for r in month_rows], "trend": [_month_public(r) for r in trend_rows], "both_bottom_third": both_bottom,
                    "combined": {k: comb.get(k) for k in ("n", "champion_rank", "n_candidates", "best",
                                                           "best_label", "champion_mae", "best_mae", "bottom_third")},
                    "combined_dm": {"p_value": comb_dm_p, "significant_1pct": combined_sig,
                                    "status": comb_sig.get("status")}},
        "candidates": cands_out,
        "signals": signals,
        "checks": checks,
        "triggers": triggers,
        "lockbox": lockbox,
        "decision_summary": decision_summary,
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
        LOG.info("model_health %s status=%s rank=%s/%s triggers=%d candidates=%d", code, doc["status"],
                 (doc["current"].get("champion_rank")), (doc["current"].get("n_candidates")),
                 len(doc["triggers"]), len(doc.get("candidates") or []))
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
