# -*- coding: utf-8 -*-
"""三基金统一 console_payload.v1 产出器。

在不破坏既有渲染字段的前提下，为 012920（legacy site_data）与新基金（console-v3.1）
补齐统一契约块：fund/meta/overview/realtime/backtest/adjust/fund_detail/rules/manager/governance/quality。
原字段继续保留（兼容块），构建期经 contracts.validate_console_payload 校验。
"""
from __future__ import annotations

import logging
import copy
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict
from zoneinfo import ZoneInfo

from ..contracts import assert_valid
LOG = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[3]
BJ = ZoneInfo("Asia/Shanghai")


def _rj(p: Path, default=None):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return default


def _block(avail: bool, data=None, status: str | None = None, reason: str | None = None) -> Dict[str, Any]:
    st = status or ("available" if avail else "not_configured")
    return {"available": bool(avail), "status": st, "reason": reason, "data": data if data is not None else {}}


def _compact_metrics(metrics: Dict[str, Any]) -> Dict[str, Any]:
    out = {}
    for k, v in (metrics or {}).items():
        if isinstance(v, dict):
            out[k] = {kk: v.get(kk) for kk in ("n", "mae", "rmse", "hit", "bias", "corr") if kk in v}
    return out


def build_v1_payload(code: str, raw: Dict[str, Any], rt: Dict[str, Any] | None = None, root: Path | None = None) -> Dict[str, Any]:
    root = root or ROOT
    p = copy.deepcopy(raw or {})
    p["schema_version"] = "console_payload.v1"
    prod = _rj(root / "funds" / code / "product.json", {}) or {}
    prof = _rj(root / "funds" / code / "profile.json", {}) or {}
    master = _rj(root / "data" / "funds" / code / "manager_master.json", {}) or {}
    manifest = _rj(root / "data" / "funds" / code / "research_manifest.json", {}) or {}
    research = p.get("research") if isinstance(p.get("research"), dict) else None

    # ---- fund
    pcodes = []
    for sc in (prod.get("share_classes") or []):
        c = sc.get("code") or sc.get("share_code")
        if c:
            pcodes.append(str(c))
    # 用经理主数据/档案补充其他份额（C/T/美元等）
    for pr in (master.get("products") or []):
        if pr.get("in_target_fund") or str(pr.get("product_code")) == code:
            for scode in (pr.get("share_classes") or []):
                pcodes.append(str(scode).strip())
    if prof.get("share_classes") and isinstance(prof["share_classes"], dict):
        pcodes += [str(v) for v in prof["share_classes"].values()]
    seen = []
    for c in pcodes:
        if c and c not in seen:
            seen.append(c)
    mgr_names = [m.get("name") for m in (master.get("managers") or prof.get("managers") or []) if m.get("name")]
    if not mgr_names:
        for m in ((p.get("gn") or {}).get("manager") or {}).get("managers") or []:
            if m.get("name"):
                mgr_names.append(m.get("name"))
    if not mgr_names and (prof.get("manager") or {}).get("name"):
        mgr_names.append(prof["manager"]["name"])
    fund_meta = {
        "code": code,
        "name": prod.get("name") or prof.get("fund_name") or (p.get("meta") or {}).get("fund_short") or code,
        "short_name": prod.get("short_name") or prof.get("short_name") or (p.get("meta") or {}).get("fund_short") or code,
        "share_classes": seen,
        "inception_date": str(prod.get("inception_date") or prof.get("inception_date") or "")[:10],
        "company": prod.get("manager_company") or prof.get("manager_company") or "",
        "managers": mgr_names,
    }
    fund_obj = p.get("fund") if isinstance(p.get("fund"), dict) else {}
    fund_obj.update(fund_meta)
    p["fund"] = fund_obj

    # ---- meta
    gn = p.get("gn") or {}
    panels = p.get("panel") or {}
    dates = panels.get("dates") or []
    sample = gn.get("sample") or {}
    pk = _rj(root / "output" / "funds" / code / "gn_pk_metrics.json", {}) or {}
    suite_sample = ((pk.get("suite") or {}).get("sample") or {})
    pub = {"start": suite_sample.get("start") or sample.get("start"),
           "end": suite_sample.get("end") or sample.get("end"),
           "n": suite_sample.get("n") if suite_sample.get("n") is not None else sample.get("n")}
    full = {"start": dates[0] if dates else None, "end": dates[-1] if dates else None, "n": len(dates)}
    vw = pk.get("validation_window") or ["2024-04-01", "2025-12-31"]
    vd = pk.get("validation") or {}
    vn = max([v.get("n") for v in vd.values() if isinstance(v, dict) and v.get("n")] or [0]) or None
    val = {"start": vw[0], "end": vw[1], "n": vn or sum(1 for d in dates if vw[0] <= str(d) <= vw[1])}
    lock = ((gn.get("gov") or {}).get("lockbox") or {})
    champ = gn.get("champion") or gn.get("champion_key") or panels.get("champion_key") or "G4"
    caps_models = sorted(set(list((panels.get("models") or {}).keys()) + ["main", "g7"]))
    mods = (manifest.get("modules") or {})
    research_caps = {k.split("_")[0]: (v or {}).get("status") for k, v in mods.items()}
    meta = p.get("meta") if isinstance(p.get("meta"), dict) else {}
    meta.update({
        "generated_at": datetime.now(tz=BJ).isoformat(timespec="seconds"),
        "data_asof": full.get("end") or meta.get("nav_last_date"),
        "valuation_date": (rt or {}).get("valuation_date") or (rt or {}).get("vd") or meta.get("live_date"),
        "champion": str(champ).upper(),
        "lockbox": {"effective_from": lock.get("start") or (p.get("rules") or {}).get("lockbox_start") or "2027-01-01",
                    "first_valuation_date": "2027-01-04", "status": lock.get("status") or "armed"},
        "sample": {"public": pub, "full": full, "validation": val},
        "capabilities": {"models": caps_models, "research": research_caps},
    })
    # ---- 评估协议、候选排名与显著性（S1-01/S1-02；只读，不改变已锁定主推）
    # 统一口径：主指标/排名展示使用独立汇报窗口（2026）；模型 PK 明细仍保留全量验证窗口。
    _g_metrics = gn.get("metrics") or {}
    _mn = None
    for _mv in _g_metrics.values():
        if isinstance(_mv, dict) and _mv.get("n"):
            _mn = int(_mv["n"]); break
    if not _mn and dates:
        _mn = len(dates)
    _mstart = dates[-_mn] if (_mn and 0 < _mn <= len(dates)) else full.get("start")
    metrics_window = {
        "start": _mstart,
        "end": full.get("end"),
        "n": _mn,
        "label": "全量验证窗口",
        "short_label": "全量窗口",
    }
    for _mk, _mv in _g_metrics.items():
        if not isinstance(_mv, dict) or not _mv.get("n"):
            continue
        _n = int(_mv["n"])
        _st = dates[-_n] if 0 < _n <= len(dates) else full.get("start")
        _mv["window"] = {"start": _st, "end": full.get("end"), "n": _n, "label": "全量验证窗口"}
    meta["metrics_window"] = metrics_window
    try:
        from ..evaluation import compute_ranking
        eval_doc = _rj(root / "output" / f"eval_protocol_{code}.json", {}) or {}
        rstart = (eval_doc.get("reporting_window") or [None])[0] or "2024-01-02"
        rk = compute_ranking(code, pk, root=root, champion=str(champ), reporting_start=str(rstart))
        if eval_doc.get("reporting_window"):
            rk["reporting_window"] = eval_doc["reporting_window"]
        _rwin = rk.get("reporting_window") or [rstart, full.get("end")]
        _rwin_start, _rwin_end = str(_rwin[0] or ""), str(_rwin[1] or "")
        _ryear = _rwin_start[:4] if len(_rwin_start) >= 4 else ""
        _rlabel = ((_ryear + " 独立汇报窗口") if _ryear else "独立汇报窗口") + "（walk-forward）"
        rk["window"] = {
            "start": _rwin_start or None,
            "end": _rwin_end or None,
            "n": rk.get("n_days"),
            "label": _rlabel,
            "short_label": ((_ryear + " 汇报窗口") if _ryear else "汇报窗口"),
            "source": "evaluation_protocol",
        }
        meta["ranking"] = rk
        try:
            from ..model_health import load_model_health
            _mh = load_model_health(code, root=root)
            if _mh:
                meta["model_health"] = _mh
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as _mh_e:
            meta["model_health"] = {"status": "unavailable", "reason": f"{type(_mh_e).__name__}: {_mh_e}"}
        meta["evaluation_protocol"] = {
            "version": eval_doc.get("protocol_version") or "1.0",
            "selection_window": eval_doc.get("selection_window") or ["2024-04-01", "2025-12-31"],
            "reporting_window": eval_doc.get("reporting_window") or [rstart, full.get("end")],
            "reporting_label": eval_doc.get("reporting_label") or _rlabel,
            "overlap_with_selection": eval_doc.get("overlap_with_selection", True),
        }
        _cand = next((c for c in (rk.get("candidates") or []) if c.get("key") == rk.get("champion")), None)
        if _cand:
            _rm = {kk: _cand.get(kk) for kk in ("mae", "rmse", "bias", "hit", "corr", "within_0.5pp", "within_1pp", "p95_abs", "max_abs", "n", "rank", "source") if kk in _cand}
            _rm.update({"model": rk.get("champion"), "window": rk["window"], "source": "evaluation_protocol.ranking"})
            meta["reporting_metrics"] = _rm
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:  # 评估附加信息不得阻断页面构建
        meta["ranking"] = {"status": "unavailable", "reason": f"{type(e).__name__}: {e}"}
    p["meta"] = meta

    # ---- overview
    glive = gn.get("live") or {}
    p["overview"] = {
        "hero": {"champion": str(champ).upper(), "champion_label": gn.get("champion_label") or str(champ).upper(),
                 "main_pct": glive.get("main_pct") if glive.get("main_pct") is not None else glive.get("g4_pct"),
                 "valuation_date": glive.get("valuation_date") or meta.get("valuation_date")},
        "metrics": _compact_metrics(gn.get("metrics") or {}),
        "model_rows": [{"key": k, "name": k, "mae": (v or {}).get("mae"), "n": (v or {}).get("n")}
                       for k, v in (gn.get("metrics") or {}).items() if isinstance(v, dict)],
        "series": {"start": full.get("start"), "end": full.get("end"), "n": len(dates),
                   "nav_last": meta.get("nav_last"), "nav_last_date": meta.get("nav_last_date")},
        "recent": {"_ref": "attr", "n": len(p.get("attr") or []),
                   "last_date": ((p.get("attr") or [{}])[-1] or {}).get("date") if p.get("attr") else None},
    }

    # ---- realtime & quality
    rt_obj = rt if rt is not None else (p.get("rt") or {})
    tl = rt_obj.get("today_live") or {}
    pc = rt_obj.get("prev_close") or {}
    raw_q = p.get("quality") if isinstance(p.get("quality"), dict) else {}
    def _merge_q(q):
        if not isinstance(q, dict):
            return raw_q
        m = dict(raw_q); m.update(q)
        return m
    q_today = _merge_q(tl.get("quality"))
    q_prev = _merge_q(pc.get("quality"))
    p["realtime"] = {
        "today_live": _block(bool(tl), {"valuation_date": tl.get("valuation_date") or tl.get("vd"),
                                        "main_pct": tl.get("main_pct") if tl.get("main_pct") is not None else tl.get("g4_pct"),
                                        "quality": q_today},
                             status="available" if tl else "pending", reason=None if tl else "无今日实时快照"),
        "prev_close": _block(bool(pc), {"valuation_date": pc.get("valuation_date") or pc.get("vd"),
                                        "main_pct": pc.get("main_pct") if pc.get("main_pct") is not None else pc.get("g4_pct"),
                                        "quality": q_prev},
                             status="available" if pc else "pending", reason=None if pc else "无上日收盘快照"),
        "ledger": {"columns": [], "rows": []},
        "eod_history": [],
    }
    # ---- S1-05：台账三态 evidence∈{replay,shadow,live_freeze}；012920 不改 CSV，在适配层推断
    lv = p.get("live") if isinstance(p.get("live"), dict) else {}
    lrows = lv.get("ledger") if isinstance(lv.get("ledger"), list) else []
    lin = lv.get("ledger_summary") if isinstance(lv.get("ledger_summary"), dict) else {}
    def _ledger_evidence(row):
        v = str(row.get("evidence") or row.get("record_kind") or "").strip()
        if v in ("replay", "shadow", "live_freeze"):
            return v
        src = str(row.get("src") or row.get("source") or "").strip()
        if src == "replay":
            return "replay"
        if src == "live":
            return "live_freeze" if str(row.get("d") or row.get("valuation_date") or "")[:10] >= "2026-12-31" else "shadow"
        return "shadow"
    for r in lrows:
        if isinstance(r, dict):
            r["evidence"] = _ledger_evidence(r)
    fwd_dates = sorted(str((r.get("d") or r.get("valuation_date") or ""))[:10] for r in lrows
                       if isinstance(r, dict) and r.get("evidence") == "live_freeze")
    if all(k in lin for k in ("replay", "shadow", "live")) and lin.get("n") is not None:
        lsum = {"n": int(lin.get("n") or len(lrows)), "backfilled": int(lin.get("backfilled") or 0),
                "pending": int(lin.get("pending") or 0),
                "pending_dates": list(lin.get("pending_dates") or []),
                "replay": int(lin.get("replay") or 0), "shadow": int(lin.get("shadow") or 0),
                "live": int(lin.get("live") or 0),
                "forward_start": lin.get("forward_start") or (fwd_dates[0] if fwd_dates else None)}
    else:
        cnt = {"replay": 0, "shadow": 0, "live_freeze": 0}
        for r in lrows:
            if isinstance(r, dict):
                cnt[r["evidence"]] = cnt.get(r["evidence"], 0) + 1
        lsum = {"n": int(lin.get("n") or len(lrows)), "backfilled": int(lin.get("backfilled") or 0),
                "pending": int(lin.get("pending") or 0),
                "pending_dates": list(lin.get("pending_dates") or []),
                "replay": cnt["replay"], "shadow": cnt["shadow"], "live": cnt["live_freeze"],
                "forward_start": fwd_dates[0] if fwd_dates else None}
    lv["ledger"] = lrows
    lv["ledger_summary"] = lsum
    p["live"] = lv
    p["ledger"] = {"summary": {k: lsum[k] for k in ("replay", "shadow", "live")},
                   "evidence_definitions": {"replay": "历史 model_panel 回放，非实时记录",
                                            "shadow": "影子/非预注册实时记录，不纳入前瞻评估",
                                            "live_freeze": "按预注册协议冻结的真实前瞻样本"}}
    p["realtime"]["ledger"] = {"columns": [], "rows": [], "summary": lsum}
    q_out = dict(raw_q)
    def _qsum(q):
        q = q or {}
        return {"level": q.get("level"), "grade": q.get("grade"), "label": q.get("label")}
    q_out.update({
        "blocks": [
            {"name": "today_live", "available": bool(tl), "status": "available" if tl else "pending", **_qsum(q_today)},
            {"name": "prev_close", "available": bool(pc), "status": "available" if pc else "pending", **_qsum(q_prev)},
        ],
        "gate": "pass",
        "reasons": raw_q.get("reasons") or [],
    })
    p["quality"] = q_out

    # ---- backtest
    rules_cfg = p.get("rules") if isinstance(p.get("rules"), dict) else {}
    p["backtest"] = {
        "windows": {"policy": rules_cfg.get("policy") or rules_cfg.get("model_profile") or {}},
        "models": sorted(list((panels.get("models") or {}).keys()) + list((gn.get("metrics") or {}).keys())),
        "metric_names": ["mae", "rmse", "hit", "bias"],
        "sample": pub,
        "metrics": _compact_metrics(gn.get("metrics") or {}),
        "daily": {"n": len(dates)},
        "export": {"format": "csv", "note": "由前端按当前区间导出"},
    }

    # ---- adjust
    weights = p.get("weights") if isinstance(p.get("weights"), dict) else {}
    betas = p.get("betas") if isinstance(p.get("betas"), dict) else {}
    gov = gn.get("gov") if isinstance(gn.get("gov"), dict) else {}
    p["adjust"] = {
        "weights": {"start": weights.get("start"), "keys": [k for k in weights.keys() if k != "start"], "has_m5": "e_aug60" in weights},
        "betas": {"cols": betas.get("cols") or [], "n_rows": len(betas.get("rows") or [])},
        "experts": {"m2": "e_m2", "aug30": "e_aug30", "aug60": "e_aug60", "aug120": "e_aug120"},
        "governance": {"keys": list(gov.keys())},
        "alerts": {"n": len(gov.get("alert_log") or []), "last": (gov.get("alert_log") or [])[-1:]},
        "weekly": {"available": bool(gov.get("weekly_review")),
                   "type": type(gov.get("weekly_review")).__name__ if gov.get("weekly_review") is not None else None},
    }

    # ---- fund_detail
    fobj = p.get("fund") or {}
    prof_src = fobj.get("profile") or prof
    # 兼容包内已含明细，canonical 仅放引用与计数，避免单文件重复膨胀
    p["fund_detail"] = {
        "profile": {"_ref": "fund.profile", "keys": sorted((prof_src or {}).keys())},
        "quarters": {"_ref": "fund.quarters", "n": len(fobj.get("quarters") or [])},
        "alloc": {"_ref": "fund.alloc", "n": len(fobj.get("alloc") or [])},
        "holdings": {"top10_q3_ref": "fund.top10_q3", "snapshots": len(fobj.get("holdings_snapshots") or [])},
        "events": {"_ref": "disclosure", "n": len(p.get("disclosure") or fobj.get("events") or [])},
        "sources": {"_ref": "fund.profile.sources", "n": len((prof_src or {}).get("sources") or [])},
    }

    # ---- rules (merge，保留 legacy 字段给页面)
    rules = dict(rules_cfg)
    factors = rules.get("factors") or prod.get("factors") or []
    rules.update({
        "pipeline": ["数据抓取/公告与持仓入库", "特征与因子构建（无前视 PIT）", "模型估计与滚动回测", "实时估值/收盘估值", "回写与归档"],
        "formulas": [
            {"name": str(champ).upper(), "expr": "按产品 model_profile 定义的主推估算（具体参数见 model_profile/lockbox）"},
            {"name": "区间", "expr": "以滚动残差经验分位数给出 80% / 95% 区间"},
        ],
        "factor_sources": factors if isinstance(factors, list) else [str(factors)],
        "regulatory": ["中国证监会基金信息披露与估值相关规定", "基金合同/招募说明书约定", "QDII 净值披露时滞按各市场交易日历处理"],
        "limitations": ["研究估算，不是官方净值；不构成投资建议", "代理行情与缺失权重在质量块中披露，不用 0 替代缺失"],
        "reproduce": [f"PYTHONPATH=src python3 -m fundcore.model_engine --code {code}",
                      "PYTHONPATH=src python3 src/build_site.py"],
        "model_profile": rules.get("model_profile") or (prod.get("model_profile") or {}),
    })
    p["rules"] = rules

    # ---- manager
    mgr = {}
    if research:
        mgr = {
            "managers": [{"name": m.get("name"), "tenure_start": m.get("tenure_start"), "tenure_end": m.get("tenure_end")}
                         for m in ((research.get("master") or {}).get("managers") or [])],
            "tabs": {
                "profile_style": {"status": ((mods.get("mr1_profile") or {}).get("status") or "available")},
                "cohort": {"status": (mods.get("mr2_cohort") or {}).get("status"), "has_peers": bool((research.get("cohort") or {}).get("has_peers"))},
                "hk": {"status": (mods.get("mr4_hk") or {}).get("status")},
                "theme": {"status": (mods.get("mr3_outlook") or {}).get("status"), "reports": len((research.get("outlook") or {}).get("reports") or [])},
                "research": {"status": "available"},
            },
            "manifest": manifest,
        }
    else:
        gman = (p.get("gn") or {}).get("manager") or {}
        mgr = {
            "managers": [{"name": m.get("name"), "tenure_start": m.get("tenure_start"), "tenure_end": m.get("tenure_end")}
                         for m in (gman.get("managers") or ([gman.get("profile")] if gman.get("profile") else []))],
            "tabs": {k: {"status": "available"} for k in ("profile_style", "cohort", "hk", "theme", "research")},
            "manifest": manifest,
        }
    p["manager"] = mgr

    # ---- governance
    reg = gov.get("registry") or []
    p["governance"] = {
        "model_registry": {"n": len(reg), "keys": [r.get("key") or r.get("model") for r in reg if isinstance(r, dict)][:12]},
        "approvals": {"n": len(gov.get("approval_log") or [])},
        "alerts": {"n": len(gov.get("alert_log") or [])},
        "weekly_review": {"available": bool(gov.get("weekly_review"))},
        "lockbox": lock,
    }

    assert_valid(p)
    return p