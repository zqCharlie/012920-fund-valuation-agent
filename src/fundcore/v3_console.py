# -*- coding: utf-8 -*-
"""V3 新基金观测台数据包构建（供单文件 HTML 内嵌，压缩前控制在可读规模）。"""
from __future__ import annotations
import logging

import json
import math
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Optional

import numpy as np
import pandas as pd

from .data_contracts import load_model_panel, load_nav

from .registry import FundContext, get_registry
from .model_engine import FundData, W_DEF, LAG_DEF, fee_annual as _fee_annual
LOG = logging.getLogger(__name__)

BJ = timezone(timedelta(hours=8))


def _clean(o):
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, (np.floating, float)):
        v = float(o)
        return None if (math.isnan(v) or math.isinf(v)) else v
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, pd.Timestamp):
        return o.isoformat()
    return o


def _arr(series, nd=3):
    out = []
    for v in series:
        try:
            f = float(v)
            out.append(None if math.isnan(f) or math.isinf(f) else round(f, nd))
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            out.append(None)
    return out


def _round(o, nd=3):
    if isinstance(o, dict):
        return {k: _round(v, nd) for k, v in o.items()}
    if isinstance(o, list):
        return [_round(v, nd) for v in o]
    if isinstance(o, (np.floating, float)):
        v = float(o)
        return None if (math.isnan(v) or math.isinf(v)) else round(v, nd)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    return o


def _latest_eod(ctx: FundContext) -> Optional[dict]:
    rd = ctx.out("realtime")
    if not rd.exists():
        return None
    fs = sorted(rd.glob("eod_*.json"))
    if not fs:
        return None
    try:
        return json.loads(fs[-1].read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return None


def _clean_name(v) -> str:
    s = str(v or '').strip()
    if s in ('-', '—', 'None', 'nan'):
        return ''
    return re.sub(r'(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])', '', s)


def _name_en_map(fd: FundData) -> Dict[str, str]:
    mp: Dict[str, str] = {}
    hf = getattr(fd, 'hf', None)
    if hf is not None and 'name_en' in hf.columns:
        for r in hf.itertuples(index=False):
            nm = _clean_name(getattr(r, 'name_en', ''))
            if not nm:
                continue
            for k in (getattr(r, 'code_norm', ''), getattr(r, 'code', '')):
                k = str(k or '').strip()
                if k and k not in mp:
                    mp[k] = nm
    return mp


def _fix_block_names(block: Optional[dict], name_map: Dict[str, str]) -> Optional[dict]:
    if not isinstance(block, dict):
        return block
    out = dict(block)
    for key in ('positions', 'top_contrib'):
        if isinstance(out.get(key), list):
            rows = []
            for x in out[key]:
                if not isinstance(x, dict):
                    rows.append(x)
                    continue
                y = dict(x)
                nm = _clean_name(y.get('name'))
                if not nm:
                    nm = name_map.get(str(y.get('code') or '').strip()) or name_map.get(str(y.get('key') or '').strip()) or str(y.get('code') or y.get('key') or '—')
                y['name'] = nm
                rows.append(y)
            out[key] = rows
    return out


def _compact_block(b: dict, name_map: Optional[Dict[str, str]] = None) -> dict:
    if not b:
        return {}
    if name_map:
        b = _fix_block_names(b, name_map) or b
    keep = ["display_name", "display_role", "valuation_date", "target_date", "ref_date", "window_days",
            "calc_basis", "as_of", "mode", "phase", "phase_label", "is_live", "active_markets", "anchor",
            "snapshot", "weights_covered_pct", "g3_pct", "m2_pct", "g4_pct", "g5_pct", "pred_main_pct",
            "est_nav_g3", "est_nav_g4", "est_nav_g5", "est_nav_main", "fee_pct", "fee_days",
            "factor_returns_pct", "factor_detail", "g4_coef", "g4_contrib_pct", "g4_closure_pct",
            "train_window", "fx", "comps_pct", "top_contrib", "quality", "by_market", "note", "champion",
            "frozen_at", "source", "official", "date"]
    out = {k: b.get(k) for k in keep if k in b}
    raw_positions = b.get("positions") or []
    out["positions_total"] = len(raw_positions)
    out["positions"] = raw_positions[:25]
    out["top_contrib"] = (b.get("top_contrib") or [])[:12]
    out["by_market"] = b.get("by_market") or {}
    out["factor_detail"] = b.get("factor_detail") or {}
    return out


def _holdings_payload(ctx: FundContext, fd: FundData, latest_date: str) -> dict:
    events = fd.build_events()
    ev = fd.snapshot_at(events, latest_date, prefer_full=True)
    qref = fd.qref
    qdates = sorted([k for k, q in qref.items() if str(q.get("disclosed") or "")[:10] <= latest_date])
    q_last = qdates[-1] if qdates else sorted(qref)[-1]
    q = qref.get(q_last, {})
    top = fd._top_rows(q_last)
    enmap = _name_en_map(fd)
    def _nm(x):
        nm = _clean_name(x.get('name'))
        return nm or enmap.get(str(x.get('code') or '').strip()) or enmap.get(str(x.get('key') or '').strip()) or str(x.get('code') or x.get('key') or '—')
    top_list = [{"seq": i + 1, "code": x["code"], "name": _nm(x), "weight_pct": round(x["w"] * 100, 2),
                 "market": x["market"], "country": x["country"], "proxy": bool(x.get("is_proxy")), "key": x["key"]}
                for i, x in enumerate(sorted(top, key=lambda y: -y["w"]))]
    pos = sorted(ev["weights"] if ev else [], key=lambda x: -x["w"])
    pos_list = [{"name": _nm(x), "code": x["code"], "weight_pct": round(x["w"] * 100, 2),
                 "market": x["market"], "country": x["country"], "key": x["key"],
                 "proxy": bool(x.get("is_proxy")), "src": x.get("src")} for x in pos[:25]]
    hf = fd.hf.copy()
    full_summary = []
    for rd, sub in hf.groupby("report_date"):
        full_summary.append({"report_date": rd, "rows": int(len(sub)),
                             "pct_nav_sum": round(float(sub["pct_nav"].sum()), 2),
                             "proxy_pct": round(float(sub.loc[sub["is_proxy"] == 1, "pct_nav"].sum()), 2),
                             "top10_pct": round(float(sub.sort_values("pct_nav", ascending=False).head(10)["pct_nav"].sum()), 2),
                             "disclosed": next((e["pub_date"] for e in (qref.get(rd) or {}).get("events", []) if e.get("event_type") in ("中报", "年报")), None)
                             or (qref.get(rd) or {}).get("full_pub_date")})
    # fix disclosed via disclosure_events csv
    evp = ctx.path("disclosure_events.csv")
    disc_map = {}
    if evp.exists():
        evd = pd.read_csv(evp, dtype=str)
        for r in evd[evd["event_type"].isin(["中报", "年报"])].itertuples(index=False):
            rd = str(r.report_date)[:10]
            if rd not in disc_map or str(r.pub_date)[:10] < disc_map[rd]:
                disc_map[rd] = str(r.pub_date)[:10]
    for x in full_summary:
        x["disclosed"] = disc_map.get(x["report_date"]) or x.get("disclosed")
    country_src = q.get("country") or {}
    total_eq = sum(float(v) for v in country_src.values()) or 1.0
    country = [{"name": k, "pct": round(float(v), 2), "share": round(float(v) / total_eq * 100, 2)}
               for k, v in sorted(country_src.items(), key=lambda kv: -float(kv[1]))]
    events = []
    if evp.exists():
        evd = pd.read_csv(evp, dtype=str)
        evd = evd.sort_values("pub_date", ascending=False).head(8)
        events = [{"pub_date": str(r.pub_date)[:10], "report_date": str(r.report_date)[:10], "event_type": r.event_type,
                   "report_period": getattr(r, "report_period", ""), "title": r.title} for r in evd.itertuples(index=False)]
    # full holdings summary for list
    full_reports = [{"report_date": rd, "rows": int(len(sub)),
                     "pct": round(float(sub["pct_nav"].sum()), 2),
                     "proxy": round(float(sub.loc[sub["is_proxy"] == 1, "pct_nav"].sum()), 2)} for rd, sub in hf.groupby("report_date")]
    last_full = max(full_summary, key=lambda x: str(x.get("report_date") or "")) if full_summary else None
    return {"snapshot_asof": ev["asof"] if ev else q_last, "snapshot_src": ev["src"] if ev else "top",
            "snapshot_kind": ("季报前十大 + 国别/残差代理" if (ev["src"] if ev else "top") == "q" else "中报/年报全持仓"),
            "snapshot_published": ev["published"] if ev else q.get("disclosed"),
            "last_full": last_full,
            "weights_n": len(ev["weights"]) if ev else 0,
            "weights_sum_pct": round(sum(x["w"] for x in (ev["weights"] if ev else [])) * 100, 2),
            "proxy_weight_pct": round(sum(x["w"] for x in (ev["weights"] if ev else []) if x.get("is_proxy")) * 100, 2),
            "portfolio": pos_list, "portfolio_total": len(pos), "top10": top_list, "q_asof": q_last,
            "q_disclosed": q.get("disclosed"), "q_eq_nav": q.get("eq_nav"),
            "country": country, "full_summary": full_summary, "full_reports": full_reports,
            "events": events, "qref": {k: {"disclosed": v.get("disclosed"), "eq_nav": v.get("eq_nav"),
                                             "country": v.get("country")} for k, v in qref.items()}}


def build_payload(ctx: FundContext, now: Optional[datetime] = None) -> dict:
    now = now or datetime.now(tz=BJ)
    fd = FundData(ctx)
    panel = load_model_panel(ctx.path("model_panel.csv"))
    metrics = json.loads(ctx.out("gn_pk_metrics.json").read_text(encoding="utf-8"))
    lock = json.loads((ctx.data_dir / "lockbox.json").read_text(encoding="utf-8"))
    latest_path = ctx.out("live_estimate_g_latest.json")
    live_latest = json.loads(latest_path.read_text(encoding="utf-8")) if latest_path.exists() else {}
    live_p = ctx.out("realtime", "live_now.json")
    live_now = json.loads(live_p.read_text(encoding="utf-8")) if live_p.exists() else {}
    eod = _latest_eod(ctx)
    nav = load_nav(ctx.path("nav.csv"))
    nav["date"] = nav["date"].astype(str).str.slice(0, 10)
    nav_last = nav.iloc[-1]
    nav_prev = nav.iloc[-2] if len(nav) > 1 else nav_last
    profile = json.loads((ctx.root / "funds" / ctx.code / "profile.json").read_text(encoding="utf-8"))
    product = json.loads((ctx.root / "funds" / ctx.code / "product.json").read_text(encoding="utf-8"))
    ledger = pd.read_csv(ctx.out("predictions_ledger.csv"), dtype=str).fillna("")
    ledger_rows = ledger.tail(40).to_dict("records")
    # M1 只作合同基准对照，旧 lockbox 文件未存其验证指标；从同口径验证窗口补算，不改 lockbox
    val_blk = metrics.setdefault("validation", {})
    val_metrics = val_blk if "g4" in val_blk or "m2" in val_blk else val_blk.setdefault("metrics", {})
    if "m1" not in val_metrics:
        lock_val = lock.get("validation") or {}
        v0 = str(val_blk.get("start") or lock_val.get("start") or "")
        v1 = str(val_blk.get("end") or lock_val.get("end") or "")
        sub = panel[(panel["date"].astype(str) >= v0) & (panel["date"].astype(str) <= v1)]
        pred = pd.to_numeric(sub.get("m1_pct"), errors="coerce")
        act = pd.to_numeric(sub.get("ret_pct"), errors="coerce")
        ok = pred.notna() & act.notna()
        if ok.any():
            pv, av = pred[ok].astype(float), act[ok].astype(float)
            err = pv - av
            val_metrics["m1"] = {
                "n": int(ok.sum()), "mae": round(float(err.abs().mean()), 3),
                "rmse": round(float(math.sqrt(float((err ** 2).mean()))), 3),
                "bias": round(float(err.mean()), 3),
                "hit": round(float((pv * av >= 0).mean()), 4),
                "corr": round(float(pv.corr(av)), 4) if float(pv.std()) > 0 and float(av.std()) > 0 else None,
                "within_0.5pp": round(float((err.abs() <= 0.5).mean()), 4),
                "within_1pp": round(float((err.abs() <= 1.0).mean()), 4),
                "p95_abs": round(float(err.abs().quantile(0.95)), 3),
                "max_abs": round(float(err.abs().max()), 3),
            }
    # panel payload (last ~560 rows)
    p2 = panel.tail(560).copy()
    dates = p2["date"].astype(str).tolist()
    latest_date = str(live_now.get("valuation_date") or (eod or {}).get("valuation_date") or panel["date"].iloc[-1])
    h = _holdings_payload(ctx, fd, latest_date)
    lr = panel.tail(1).iloc[0]
    factors = lock.get("frozen_params", {}).get("factors", [])
    coef_hist = panel.tail(160)
    beta = {"dates": coef_hist["date"].astype(str).tolist(),
            "alpha": _arr(coef_hist.get("g4_alpha", pd.Series(dtype=float)), 4),
            "beta": _arr(coef_hist.get("g4_beta", pd.Series(dtype=float)), 4),
            "factors": {f: _arr(coef_hist.get(f"g4_gamma_{f}", pd.Series(dtype=float)), 4) for f in factors}}
    # recent eod records
    eod_recent = []
    rd = ctx.out("realtime")
    if rd.exists():
        for f in sorted(rd.glob("eod_*.json"))[-10:]:
            try:
                b = json.loads(f.read_text(encoding="utf-8"))
                eod_recent.append({"valuation_date": b.get("valuation_date"), "ref_date": b.get("ref_date"),
                                   "g3_pct": b.get("g3_pct"), "m2_pct": b.get("m2_pct"), "g4_pct": b.get("g4_pct"),
                                   "g5_pct": b.get("g5_pct"), "pred_main_pct": b.get("pred_main_pct"),
                                   "est_nav_g4": b.get("est_nav_g4"), "est_nav_main": b.get("est_nav_main"),
                                   "quality": (b.get("quality") or {}).get("level"), "frozen_at": b.get("frozen_at")})
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as _e:
                LOG.debug("suppressed exception: %s", _e)
    # source freshness
    fresh = {}
    fp = ctx.out("data_freshness.json")
    if fp.exists():
        try: fresh = json.loads(fp.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as _e:
            LOG.debug("suppressed exception: %s", _e)
    navstat = {}
    np_ = ctx.out("nav_status.json")
    if np_.exists():
        try: navstat = json.loads(np_.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as _e:
            LOG.debug("suppressed exception: %s", _e)
    # lockbox + rules
    fees = profile.get("fees") or {}
    summary = {
        "fund_code": ctx.code, "name": profile.get("short_name") or profile.get("fund_name") or ctx.code,
        "short_name": profile.get("short_name") or ctx.code, "accent": (product.get("ui") or {}).get("accent") or "#2F5D4A",
        "nav": round(float(nav_last["nav"]), 4), "nav_date": str(nav_last["date"]),
        "nav_ret_pct": round((float(nav_last["nav"]) / float(nav_prev["nav"]) - 1.0) * 100, 2) if len(nav) > 1 else 0.0,
        "nav_ret_date": str(nav_last["date"]), "champion": lock.get("frozen_params", {}).get("champion", metrics.get("champion")),
        "factors": factors, "snapshot_asof": h.get("snapshot_asof"), "snapshot_src": h.get("snapshot_src"),
        "weights_sum_pct": h.get("weights_sum_pct"), "proxy_weight_pct": h.get("proxy_weight_pct"),
        "lockbox_start": lock.get("start"), "lockbox_status": lock.get("status"),
        "live": {
            "valuation_date": live_now.get("valuation_date"), "ref_date": live_now.get("ref_date"),
            "phase": live_now.get("phase"), "phase_label": live_now.get("phase_label"),
            "generated_at": live_now.get("generated_at"),
            "g4_pct": (live_now.get("today_live") or {}).get("g4_pct"),
            "est_nav_g4": (live_now.get("today_live") or {}).get("est_nav_g4"),
            "pred_main_pct": (live_now.get("today_live") or {}).get("pred_main_pct"),
            "est_nav_main": (live_now.get("today_live") or {}).get("est_nav_main"),
            "quality": ((live_now.get("today_live") or {}).get("quality") or {}).get("level"),
            "quality_note": ((live_now.get("today_live") or {}).get("quality") or {}).get("note"),
            "usable_weight_pct": ((live_now.get("today_live") or {}).get("quality") or {}).get("usable_weight_pct"),
            "proxy_weight_live_pct": ((live_now.get("today_live") or {}).get("quality") or {}).get("proxy_weight_pct"),
            "missing_weight_pct": ((live_now.get("today_live") or {}).get("quality") or {}).get("missing_weight_pct"),
        },
        "eod": eod_recent[-1] if eod_recent else None,
        "freshness": fresh.get("freshness_overall"), "nav_status": navstat.get("status"),
    }
    enmap_all = _name_en_map(fd)
    rt = {
        "generated_at": live_now.get("generated_at"), "valuation_date": live_now.get("valuation_date"),
        "ref_date": live_now.get("ref_date"), "phase": live_now.get("phase"),
        "phase_label": live_now.get("phase_label"), "is_live": live_now.get("is_live"),
        "today_live": _compact_block(live_now.get("today_live") or {}, enmap_all),
        "prev_close": _compact_block(eod or live_now.get("prev_close") or {}, enmap_all),
        "curve_24h": live_now.get("curve_24h") or {"points": []},
        "quote_summary": live_now.get("quote_summary") or {},
        "eod_recent": eod_recent,
        "source": "fund_valuation_agent/V3.3.5",
    }
    r4_path = ctx.out("r4_ablation.json")
    r4_info = None
    if r4_path.exists():
        try:
            r4 = json.loads(r4_path.read_text(encoding="utf-8"))
            r4_info = {"verdict": r4.get("verdict"), "delta_mae_pp": (r4.get("delta") or {}).get("delta_mae_pp"),
                       "p_value": (r4.get("delta") or {}).get("p_value"),
                       "bootstrap_ci95": (r4.get("delta") or {}).get("bootstrap_ci95"),
                       "g4_role": "reference" if r4.get("verdict") != "gain_established" and summary["champion"] != "G4" else "champion_or_raw",
                       "note": r4.get("reason")}
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            r4_info = None
    fee_val, fee_src = _fee_annual(ctx)
    rules = {
        "champion": summary["champion"], "factors": factors, "W": W_DEF, "LAG": LAG_DEF, "fee_annual": fee_val, "fee_source": fee_src,
        "g4_role": (r4_info or {}).get("g4_role") or ("champion" if summary["champion"] == "G4" else "reference"),
        "r4_ablation": r4_info,
        "lockbox_start": lock.get("start"), "lockbox_status": lock.get("status"),
        "validation": lock.get("validation", {}),
        "frozen_rule": lock.get("rule"),
        "method_steps": [
            "PIT 持仓合成：季报前十大 + 国别残差 + 中报/年报全持仓；按披露日次一官方净值日生效，权重随行情漂移。",
            "M1 为合同基准因子代理；M2 为前十大穿透 + 残差代理；G3 为全持仓核心并扣管理托管费。",
            f"G4 为 W={W_DEF}、LAG={LAG_DEF} 的滚动 OLS 校准，候选因子 {'/'.join(factors)}；G5 为标准化正约束岭回归挑战者。",
            f"主推模型为 {summary['champion']}；{lock.get('start')} 起进入独立 lockbox，不改窗口/因子/阈值。",
            "实时估算复用共享行情与状态机：今日实时、上日收盘 EOD 冻结、24h 曲线、质量分级（proxy 权重单列）。",
            "新基金全持仓中无直接行情的标的按国别/板块指数代理，proxy 权重在页面逐项披露；不写 0、不伪造官方净值。",
        ],
        "limitations": [
            "新基金全持仓来自定期报告；季报仅披露前十大，残差部分为代理估算，误差高于 012920。",
            "proxy 权重较高（约 30%–45%），行情质量通常为 warning；无直接行情标的按指数代理，缺口单列，不写 0。",
            "实时预测是研究估算，不构成投资建议；官方净值以基金公司披露为准。",
        ],
        "proxy_rule": "无直接行情的美国/日本/台湾标的用 SMH（或 SOXX）代理，韩国用 EWY、台湾用 EWT、港股用 HSTECH、A股用创业板/沪深300代理。",
    }
    payload = {
        "schema_version": 3, "code": ctx.code, "name": summary["name"], "accent": summary["accent"],
        "built_at": now.astimezone(BJ).isoformat(timespec="seconds"), "latest_date": latest_date,
        "summary": summary, "product": product, "profile": profile, "fees": fees,
        "benchmark": profile.get("benchmark", {}), "managers": profile.get("managers", []),
        "panel": {"dates": dates, "nav": _arr(p2["nav"], 4), "ret": _arr(p2["ret_pct"], 3),
                  "m1": _arr(p2["m1_pct"], 3), "m2": _arr(p2["m2_pct"], 3), "g3": _arr(p2["g3_pct"], 3),
                  "g4": _arr(p2["g4_pct"], 3), "g5": _arr(p2["g5_pct"], 3),
                  "main": _arr(p2["pred_main_pct"], 3), "champion": summary["champion"]},
        "metrics": _round(metrics, 3), "lockbox": _round(lock, 4),
        "ledger": {"columns": list(ledger.columns), "rows": ledger_rows},
        "holdings": _round(h, 2), "betas": _round(beta, 4),
        "rt": _round(rt, 4), "rules": rules, "freshness": fresh, "nav_status": navstat,
        "latest_panel": {"date": str(lr.get("date")), "m1_pct": _round(lr.get("m1_pct"), 3),
                         "m2_pct": _round(lr.get("m2_pct"), 3), "g3_pct": _round(lr.get("g3_pct"), 3),
                         "g4_pct": _round(lr.get("g4_pct"), 3), "g5_pct": _round(lr.get("g5_pct"), 3),
                         "pred_main_pct": _round(lr.get("pred_main_pct"), 3),
                         "ret_pct": _round(lr.get("ret_pct"), 3)},
    }
    return _clean(payload)


def build_all_payloads(root: Optional[Path] = None, now: Optional[datetime] = None) -> dict:
    reg = get_registry(root=root)
    out = {}
    for ctx in reg.values():
        if ctx.code == "012920":
            continue
        if ctx.spec.get("lifecycle", {}).get("status") != "active":
            continue
        out[ctx.code] = build_payload(ctx, now=now)
    return out


if __name__ == "__main__":
    ps = build_all_payloads()
    for code, p in ps.items():
        s = json.dumps(p, ensure_ascii=False, separators=(",", ":"))
        LOG.info("%s payload chars=%s summary=%s/%s", code, len(s), p["summary"]["name"], p["summary"]["champion"])