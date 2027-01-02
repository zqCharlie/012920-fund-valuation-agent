# -*- coding: utf-8 -*-
"""多基金观测台统一数据包：012920 摘要 + 新基金影子数据（由 build_site 内嵌为 window.__MULTIFUND__）。"""
from __future__ import annotations
import logging
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

from .data_contracts import load_nav

from .registry import FundContext, get_registry
LOG = logging.getLogger(__name__)

CST = timezone(timedelta(hours=8))


def _latest_nav(ctx: FundContext) -> Dict:
    p = ctx.path("nav.csv")
    if not p.exists():
        return {"date": None, "nav": None, "pct_chg": None}
    d = load_nav(p)
    if d.empty:
        return {"date": None, "nav": None, "pct_chg": None}
    r = d.iloc[-1]
    return {"date": str(r["date"]), "nav": round(float(r["nav"]), 4), "pct_chg": (None if pd.isna(r.get("pct_chg")) else round(float(r["pct_chg"]), 4))}


def _legacy_summary(ctx: FundContext) -> Dict:
    nav = _latest_nav(ctx)
    live = None
    lp = ctx.out("realtime", "live_now.json")
    if lp.exists():
        try:
            l = json.loads(lp.read_text(encoding="utf-8"))
            tl = l.get("today_live") or {}
            q = tl.get("quality") or {}
            live = {
                "generated_at": l.get("generated_at"),
                "valuation_date": l.get("valuation_date") or tl.get("valuation_date"),
                "target_date": l.get("target_date") or tl.get("target_date"),
                "phase": l.get("phase") or tl.get("phase"),
                "phase_label": l.get("phase_label") or tl.get("phase_label"),
                "is_live": bool(l.get("is_live")),
                "g4_pct": tl.get("g4_pct"),
                "est_nav_g4": tl.get("est_nav_g4"),
                "quality_level": q.get("level"),
                "quote_kind": "sina" if (q.get("level") or "") else None,
                "quality_note": q.get("note"),
            }
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
            live = {"error": str(e)}
    return {
        "code": ctx.code, "short_name": ctx.short_name, "name": ctx.name,
        "fund_type": ctx.spec.get("fund_type", "混合型 QDII"),
        "state": "active", "state_label": "已接入 · 实时 + 模型",
        "accent": ctx.spec.get("ui", {}).get("accent", "#1E5D4A"),
        "order": ctx.spec.get("ui", {}).get("order", 1),
        "href": "#/overview", "legacy": True,
        "nav": nav, "live": live,
        "shadow": None, "holdings": None, "series": None,
        "profile": {"managers": [], "fees": {}, "benchmark": {"formula": ctx.spec.get("benchmark", {}).get("formula", "")}},
        "product": ctx.spec,
    }


def _new_summary(ctx: FundContext) -> Dict:
    nav = _latest_nav(ctx)
    shadow = None
    shp = ctx.out("shadow_latest.json")
    if shp.exists():
        try:
            sh = json.loads(shp.read_text(encoding="utf-8"))
            shadow = {
                "generated_at": sh.get("generated_at"),
                "latest": sh.get("latest"),
                "metrics": sh.get("metrics"),
                "holdings": sh.get("holdings"),
            }
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
            shadow = {"error": str(e)}
    # profile & product
    prof = {}
    pp = ctx.config_dir / "profile.json"
    if pp.exists():
        try:
            prof = json.loads(pp.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            prof = {}
    if not prof:
        prof = {"managers": []}
    # series tail
    series = None
    bp = ctx.path("shadow_backtest.csv")
    if bp.exists():
        try:
            d = pd.read_csv(bp).tail(260)
            series = {
                "dates": [str(x) for x in d["date"].tolist()],
                "nav": [round(float(x), 4) for x in d["nav"].tolist()],
                "ret": [round(float(x) * 100.0, 4) if pd.notna(x) else None for x in d["ret"].tolist()],
                "pred_g4": [round(float(x), 4) if pd.notna(x) else None for x in d.get("pred_g4", pd.Series([None]*len(d))).tolist()],
                "pred_port": [round(float(x), 4) if pd.notna(x) else None for x in d.get("pred_port", pd.Series([None]*len(d))).tolist()],
                "bench_ret": [round(float(x) * 100.0, 4) if pd.notna(x) else None for x in d.get("bench_ret", pd.Series([None]*len(d))).tolist()],
            }
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
            series = {"error": str(e)}
    return {
        "code": ctx.code, "short_name": ctx.short_name, "name": ctx.name,
        "fund_type": ctx.spec.get("fund_type", "混合型 QDII"),
        "state": "shadow", "state_label": "影子期 · L2",
        "accent": ctx.spec.get("ui", {}).get("accent", "#5B6470"),
        "order": ctx.spec.get("ui", {}).get("order", 9),
        "href": f"#/fund/{ctx.code}", "legacy": False,
        "nav": nav, "live": None, "shadow": shadow, "series": series,
        "holdings": (shadow or {}).get("holdings") if shadow else None,
        "profile": {k: prof.get(k) for k in ("fund_name", "short_name", "fund_type", "inception_date", "net_assets", "shares_scale", "manager_company", "custodian", "managers", "fees", "benchmark", "sources", "as_of")},
        "product": ctx.spec,
    }


def build_multifund_data(root: Optional[Path] = None) -> Dict:
    reg = get_registry(root=root)
    funds = []
    for ctx in reg.values():
        if ctx.code == "012920":
            funds.append(_legacy_summary(ctx))
        else:
            if ctx.spec.get("lifecycle", {}).get("status") == "shadow":
                funds.append(_new_summary(ctx))
    return {
        "schema_version": 1,
        "built_at": datetime.now(tz=CST).isoformat(timespec="seconds"),
        "funds": funds,
        "notes": [
            "公共内核 src/fundcore 负责路径、注册、公开数据接入、特征与影子模型；产品差异放 funds/<code>/ 与 src/funds/<code>/adapter.py。",
            "新基金为 shadow 影子期：使用公开季报前十大 + 公共因子/ETF代理估算，非官方净值，不构成投资建议。",
            "012920 保留原有实时估值、模型参数与 2027 lockbox；新基金不复用 012920 参数与 lockbox。",
        ],
    }


if __name__ == "__main__":
    d = build_multifund_data()
    out = Path(__file__).resolve().parents[2] / "output" / "common" / "multifund_data.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    LOG.info("wrote %s: funds=%s", out, [f["code"] for f in d["funds"]])