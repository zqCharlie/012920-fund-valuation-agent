"""V3 多基金统一观测台数据适配器。

把新基金（539002 / 002891 及其他 registry 中 active 基金）的原始数据文件，
适配成与 012920 观测台共用的 console 数据契约（site_data.json 结构），
供单一前端引擎（site/app.js）渲染同一套 8 视图。
"""
from __future__ import annotations
import logging

import json
import math
import re
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from .data_contracts import load_fee_schedule, load_model_panel, load_nav
from .quality_engine import build_quality, classify_quality
from .model_engine import fee_annual as _model_fee_annual
LOG = logging.getLogger(__name__)

BJ = timezone(timedelta(hours=8))
ROOT = Path(__file__).resolve().parents[2]

METRIC_KEYS = [
    ("m1", "G1_M1合同基准代理"),
    ("m2", "G2_M2前十大穿透"),
    ("m3", "M3_纯因子"),
    ("m4", "M4_因子+信号"),
    ("m5", "M5_在线集成"),
    ("g3", "G3_全持仓核心"),
    ("g4", "G4_两段校准"),
    ("g5", "G5_标准化岭"),
    ("g6", "G6_在线专家集成"),
]
KEY2CN = {k: cn for k, cn in METRIC_KEYS}
AVAILABLE = ["m1", "m2", "m3", "m4", "m5", "g3", "g4", "g5"]

NAME_FIX = {
    "限公司康宁公司": "康宁公司",
    "Alphab 股份有限公司": "Alphabet（谷歌母公司）",
    "Alphabet 股份有限公司": "Alphabet（谷歌母公司）",
    "成都新易盛通信技术股份有": "新易盛",
    "闪迪公司/特拉华州": "闪迪（SanDisk）",
    "US:QQQ": "纳指100ETF（QQQ）",
    "US:EWT": "台湾ETF（EWT）",
    "US:SKHY": "SK海力士 ADR",
    "SKHY": "SK海力士 ADR",
    "台积电": "台积电",
}


def clean_name(v: Any) -> str:
    s = "" if v is None else str(v)
    s = s.replace("\u3000", " ").strip()
    if s in NAME_FIX:
        return NAME_FIX[s]
    # 去掉中文之间被 PDF 抽取插入的空格，保留英文词间空格
    s = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", s)
    # PDF 常见断行/脏后缀
    s = re.sub(r"^限公司", "", s)
    s = s.replace("股份有 限公司", "股份有限公司")
    s = re.sub(r"(技术股份有)$", lambda m: m.group(1) + "限公司", s)
    return s.strip()


def clean_obj(v: Any) -> Any:
    """递归清洗 NaN / numpy 类型；名称字段去脏。"""
    if isinstance(v, dict):
        out = {}
        for k, x in v.items():
            if k in ("name", "nm", "fund_name", "short_name") and isinstance(x, str):
                out[k] = clean_name(x)
            else:
                out[k] = clean_obj(x)
        return out
    if isinstance(v, (list, tuple)):
        return [clean_obj(x) for x in v]
    if isinstance(v, float):
        return None if (math.isnan(v) or math.isinf(v)) else v
    try:
        import numpy as np  # type: ignore
        if isinstance(v, np.generic):
            v = v.item()
            if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
                return None
            if isinstance(v, (int, float, str, bool)) or v is None:
                return v
            return str(v)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as _e:
        LOG.debug("suppressed exception: %s", _e)
    if isinstance(v, (pd.Timestamp, datetime)):
        return v.isoformat()
    return v


def _num(v: Any) -> Optional[float]:
    try:
        x = float(v)
        return None if (math.isnan(x) or math.isinf(x)) else x
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return None


def _r(v: Any, n: int = 4) -> Optional[float]:
    x = _num(v)
    return None if x is None else round(x, n)


def _read_json(p: Path, default: Any = None) -> Any:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return default


def _read_csv(p: Path) -> pd.DataFrame:
    try:
        return pd.read_csv(p)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return pd.DataFrame()


def _zs(x: float, q: float) -> float:
    import math as _m
    # Acklam 近似：常用分位点足够（0.8→1.2816, 0.95→1.6449）
    table = {0.80: 1.2815515655446004, 0.90: 1.2815515655446004, 0.95: 1.6448536269514722}
    for k, v in table.items():
        if abs(q - k) < 1e-6:
            return v
    # bisection on erf
    lo, hi = -8.0, 8.0
    for _ in range(80):
        mid = (lo + hi) / 2
        cdf = 0.5 * (1 + _m.erf(mid / _m.sqrt(2)))
        if cdf < q:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def _interval_from_resid(resid: List[float], pred: float) -> Dict[str, Any]:
    if not resid:
        return {"interval_80": None, "interval_95": None, "lo80": None, "hi80": None, "lo95": None, "hi95": None}
    ae = sorted(abs(x) for x in resid if x is not None)
    n = len(ae)
    def qv(p: float) -> Optional[float]:
        if not n:
            return None
        idx = min(n - 1, max(0, int(math.ceil(p * n)) - 1))
        return ae[idx]
    q80 = qv(0.80); q95 = qv(0.95)
    lo80 = round(pred - q80, 4) if q80 is not None else None
    hi80 = round(pred + q80, 4) if q80 is not None else None
    lo95 = round(pred - q95, 4) if q95 is not None else None
    hi95 = round(pred + q95, 4) if q95 is not None else None
    return {
        "interval_80": [lo80, hi80], "interval_95": [lo95, hi95],
        "interval80": round(q80, 4) if q80 is not None else None,
        "interval95": round(q95, 4) if q95 is not None else None,
        "lo80": lo80, "hi80": hi80, "lo95": lo95, "hi95": hi95,
        "interval_n": n,
        "interval_method": "历史滚动残差绝对值的 80% / 95% 分位（研究估算，非官方）",
    }


def load_registry(root: Path = ROOT) -> Dict[str, dict]:
    reg_p = root / "funds" / "registry.json"
    if reg_p.exists():
        try:
            d = json.loads(reg_p.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                if "funds" in d and isinstance(d["funds"], (list, dict)):
                    fs = d["funds"]
                    if isinstance(fs, list):
                        return {str(x["code"]): x for x in fs if x.get("code")}
                    return {str(k): v for k, v in fs.items()}
                return {str(k): v for k, v in d.items() if isinstance(v, dict)}
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as _e:
            LOG.debug("suppressed exception: %s", _e)
    out = {}
    for d in (root / "funds").glob("*/product.json"):
        p = _read_json(d, {})
        if p.get("code"):
            out[p["code"]] = p
    return out


def _build_series(nav: pd.DataFrame, panel: pd.DataFrame) -> Dict[str, Any]:
    dates = [str(x)[:10] for x in nav["date"].tolist()]
    navs = [_r(x, 4) for x in nav["nav"].tolist()]
    rets = [_r(x, 4) for x in nav.get("pct_chg", pd.Series([None] * len(nav))).tolist()]
    pm = {str(r["date"])[:10]: r for _, r in panel.iterrows()}
    bench = []; bret = []; lvl = 1.0; started = False
    for d in dates:
        r = pm.get(d)
        br = _num(r.get("m1_pct")) if r is not None else None
        if br is not None and not started:
            started = True
            # 首个基准收益日前，基准与净值同起点
            lvl = navs[dates.index(d)] if navs[dates.index(d)] else 1.0
        if started and br is not None:
            lvl *= (1 + br / 100.0)
        bench.append(round(lvl, 4)); bret.append(br)
    return {"dates": dates, "nav": navs, "ret": rets, "bench": bench, "benchRet": bret}



def load_manager_research(ddir: Path) -> Dict[str, Any]:
    """读取 V3.3.2 经理研究文件，压缩成前端五标签所需 payload。"""
    manifest = _read_json(ddir / "research_manifest.json", {}) or {}
    master = _read_json(ddir / "manager_master.json", {}) or {}
    style = _read_json(ddir / "manager_style.json", {}) or {}
    outlook = _read_json(ddir / "manager_outlook.json", {}) or {}
    hk = _read_json(ddir / "hk_shadow.json", {}) or {}
    events = _read_json(ddir / "key_events.json", {}) or {}
    mr6 = _read_json(ddir / "r4_cohort_mr6.json", {}) or {}
    if not (manifest or master or style or outlook):
        return {}
    reps = []
    for r in (outlook.get("reports") or []):
        reps.append({
            "id": r.get("id"), "label": r.get("label"), "published": r.get("published"),
            "type": r.get("type"), "sections": r.get("sections") or [],
            "themes": (r.get("themes") or [])[:8],
            "excerpts": (r.get("excerpts") or [])[:2],
            "len": r.get("len"), "source_pdf": r.get("source_pdf"),
        })
    ov = _read_csv(ddir / "cohort_overlap.csv")
    overlap = []
    if len(ov):
        for _, r in ov.tail(30).iterrows():
            overlap.append({k: (None if pd.isna(r.get(k)) else (r.get(k).item() if hasattr(r.get(k), "item") else r.get(k))) for k in ov.columns})
    sig = _read_csv(ddir / "cohort_signal.csv")
    signal = []
    if len(sig):
        tail = sig.dropna(subset=["r_cohort"]).tail(60)
        for _, r in tail.iterrows():
            signal.append({"d": str(r.get("date"))[:10], "r": _r(r.get("r_cohort"), 4), "n": int(r.get("n_peers") or 0)})
    cohort = {
        "overlap": overlap,
        "signal": signal,
        "signal_days": int(len(sig)) if len(sig) else 0,
        "mr6": mr6,
        "peers": mr6.get("peers") or [],
        "has_peers": bool(mr6.get("peers")),
        "overlap_rows": int(len(ov)),
    }
    return {
        "schema_version": "manager_research_console.v1",
        "manifest": manifest,
        "master": {
            "schema_version": master.get("schema_version"), "fund_code": master.get("fund_code"),
            "as_of": master.get("as_of"), "managers": master.get("managers") or [],
            "products": master.get("products") or [], "checks": master.get("checks") or {},
            "notes": master.get("notes") or [],
        },
        "style": style,
        "outlook": {"reports": reps, "caveat": outlook.get("caveat") or "",
                    "themes_source": outlook.get("themes_source") or "src/fundcore/research/themes.py"},
        "cohort": cohort,
        "hk": hk,
        "events": events,
    }


def build_console_data(code: str, root: Path = ROOT) -> Dict[str, Any]:
    root = Path(root)
    ddir = root / "data" / "funds" / code
    odir = root / "output" / "funds" / code
    product = _read_json(root / "funds" / code / "product.json", {}) or {}
    profile = _read_json(root / "funds" / code / "profile.json", {}) or {}
    lockbox = _read_json(ddir / "lockbox.json", {}) or {}
    metrics_doc = _read_json(odir / "gn_pk_metrics.json", {}) or {}
    live_now = _read_json(odir / "realtime" / "live_now.json", {}) or {}
    eod = _read_json(odir / "realtime" / "eod_20261231.json", {}) or {}
    nav_status = _read_json(odir / "nav_status.json", {}) or {}
    freshness = _read_json(odir / "data_freshness.json", {}) or {}

    nav = load_nav(ddir / "nav.csv")
    panel = load_model_panel(ddir / "model_panel.csv")
    if panel.empty:
        raise RuntimeError(f"{code}: model_panel.csv 为空")
    for c in ("date", "d0"):
        panel[c] = panel[c].astype(str).str[:10]
    panel = panel.sort_values("date").reset_index(drop=True)

    dates = panel["date"].tolist()
    n = len(dates)
    y = [_r(x, 4) for x in panel["ret_pct"].tolist()]

    models: Dict[str, List[Any]] = {}
    for k in ("m1", "m2"):
        col = f"{k}_pct"
        models[k] = [_r(x, 4) for x in panel.get(col, pd.Series([None] * n)).tolist()]
    for k in ("g3", "g4", "g5"):
        col = f"{k}_pct"
        models[k] = [_r(x, 4) for x in panel.get(col, pd.Series([None] * n)).tolist()]
    def _col(c):
        return [_r(x, 4) for x in panel.get(c, pd.Series([None] * n)).tolist()]
    models["m0"] = _col("m0_zero_pct")
    models["m3"] = _col("m3_pct")
    models["m4"] = _col("m4_w60_pct") if "m4_w60_pct" in panel.columns else _col("m4_pct")
    models["m5"] = _col("m5_pct")
    models["g6"] = _col("g6_pct")
    order = [k for k in AVAILABLE if any(v is not None for v in models[k])]
    windows = {f"w{w}": (_col(f"m4_w{w}_pct") if f"m4_w{w}_pct" in panel.columns else [None] * n) for w in (30, 60, 120)}

    coef_cols = [c for c in panel.columns if c.startswith("g4_") and c not in ("g4_pct",)]
    coef_series = {}
    for c in coef_cols:
        coef_series[c] = [_r(x, 6) for x in panel[c].tolist()]
    top_w = []
    for _, row in panel.iterrows():
        tw = None
        try:
            tw = float(row.get("weights_sum_pct")) if not pd.isna(row.get("weights_sum_pct")) else None
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as _e:
            LOG.debug("suppressed exception: %s", _e)
        top_w.append(round(tw, 2) if tw is not None else None)

    series = _build_series(nav, panel)

    # --- 指标 ---
    raw_metrics = metrics_doc.get("metrics") or {}
    gm: Dict[str, Any] = {}
    for key, cn in METRIC_KEYS:
        m = raw_metrics.get(key)
        if not m:
            gm[cn] = {"n": 0, "mae": None, "rmse": None, "bias": None, "hit": None, "corr": None,
                      "within_0.5pp": None, "within_1pp": None, "p95_abs": None, "max_abs": None,
                      "unavailable": True,
                      "note": "当前数据未提供该模型指标（不展示占位值）"}
        else:
            gm[cn] = {
                "n": m.get("n"), "mae": m.get("mae"), "rmse": m.get("rmse"), "bias": m.get("bias"),
                "hit": m.get("hit"), "corr": m.get("corr"),
                "within_0.5pp": m.get("within_0.5pp"), "within_1pp": m.get("within_1pp"),
                "p95_abs": m.get("p95_abs"), "max_abs": m.get("max_abs"),
            }
    # 公共验证期（与 m2 全量样本一致）
    valid_idx = [i for i, v in enumerate(models["m2"]) if v is not None and y[i] is not None]
    if not valid_idx:
        valid_idx = [i for i in range(n) if y[i] is not None]
    v0, v1 = valid_idx[0], valid_idx[-1]
    sample = {"start": dates[v0], "end": dates[v1], "n": len(valid_idx), "label": "全量验证期"}

    by_year_raw = metrics_doc.get("by_year") or {}
    by_year: Dict[str, Any] = {}
    for yr, mm in by_year_raw.items():
        row = {"n": None}
        for k, cn in METRIC_KEYS:
            x = mm.get(k) if isinstance(mm, dict) else None
            if x:
                row[cn] = x.get("mae")
                if row["n"] is None and x.get("n"):
                    row["n"] = x.get("n")
        by_year[str(yr)] = row

    champion = str(lockbox.get("frozen_params", {}).get("champion") or metrics_doc.get("champion") or product.get("model_profile", {}).get("champion") or "G4").upper()
    champ_key = champion.lower()
    champ_cn = KEY2CN.get(champ_key, "G4_两段校准")
    main_label = {"m2": "M2 持仓穿透", "g4": "G4 两段校准", "g5": "G5 标准化岭", "g3": "G3 全持仓核心", "m1": "M1 基准代理"}.get(champ_key, champ_cn)

    # --- 实时块整理 ---
    tl = live_now.get("today_live") or {}
    pc = live_now.get("prev_close") or {}
    anchor = tl.get("anchor") or {}
    official_nav = _num(anchor.get("official_nav"))
    official_date = anchor.get("official_nav_date") or tl.get("ref_date")
    val_date = tl.get("target_date") or live_now.get("target_date") or tl.get("valuation_date")
    ref_date = live_now.get("ref_date") or tl.get("ref_date")

    def _block_to_live_block(b: dict, is_live: bool = False) -> Dict[str, Any]:
        if not b:
            return {}
        p_main = _num(b.get("pred_main_pct"))
        if p_main is None:
            p_main = _num(b.get(champ_key + "_pct"))
        if p_main is None:
            p_main = _num(b.get("g4_pct"))
        anch = _num(b.get("anchor_nav")) or official_nav
        est_main = _num(b.get("est_nav_main"))
        if est_main is None and anch is not None and p_main is not None:
            est_main = round(anch * (1 + p_main / 100.0), 4)
        out = {
            "valuation_date": b.get("valuation_date"), "target_date": b.get("target_date"), "ref_date": b.get("ref_date"),
            "mode": b.get("mode"), "phase": b.get("phase"), "calc_basis": b.get("calc_basis"),
            "anchor_nav_date": official_date, "anchor_nav": official_nav,
            "snapshot_asof": (b.get("snapshot") or {}).get("asof") if isinstance(b.get("snapshot"), dict) else b.get("snapshot"),
            "g3_core_pct": b.get("g3_pct"), "g4_calib_pct": b.get("g4_pct"), "g5_ridge_pct": b.get("g5_pct"),
            "m2_pct": b.get("m2_pct"), "main_pct": p_main, "est_nav_main": est_main,
            "est_nav_g4": b.get("est_nav_g4"), "est_nav_g3": b.get("est_nav_g3"), "est_nav_g5": b.get("est_nav_g5"),
            "factor_returns_pct": b.get("factor_returns_pct") or {},
            "fee_pct": b.get("fee_pct"), "g4_coef": b.get("g4_coef") or {},
            "g4_contrib_pct": b.get("g4_contrib_pct") or {},
            "g4_closure_check": b.get("g4_closure_pct"), "g4_contrib_sum": b.get("g4_closure_pct"),
            "comps_pct": b.get("comps_pct") or {}, "top_contrib": b.get("top_contrib") or [],
            "status": "backfilled" if b.get("official") else ("pending" if is_live else "pending"),
            "verified": bool(b.get("official")), "actual_ret_pct": (b.get("official") or {}).get("ret_pct") if isinstance(b.get("official"), dict) else None,
            "actual_nav": (b.get("official") or {}).get("nav") if isinstance(b.get("official"), dict) else None,
            "quality": b.get("quality") or {},
        }
        if is_live:
            out["fx_only"] = bool(b.get("fx_only"))
            out["quality"] = b.get("quality") or {}
            out["champion"] = champion
        return out

    live_block = _block_to_live_block(tl, True)
    # 区间：以主推模型历史残差估计
    pred_arr = models.get(champ_key) or models.get("g4") or []
    resid = [pred_arr[i] - y[i] for i in range(n) if pred_arr[i] is not None and y[i] is not None]
    # 近期 120 日残差更贴近当前状态
    recent_resid = resid[-120:] if len(resid) > 120 else resid
    p_now = _num(live_block.get("main_pct"))
    iv = _interval_from_resid(recent_resid, p_now if p_now is not None else 0.0)
    live_block.update(iv)
    if p_now is not None:
        live_block["lo80_pct"] = iv.get("lo80"); live_block["hi80_pct"] = iv.get("hi80")
        live_block["lo95_pct"] = iv.get("lo95"); live_block["hi95_pct"] = iv.get("hi95")

    # --- 学习/台账 ---
    ledger_df = _read_csv(odir / "predictions_ledger.csv")
    learning = []
    if not ledger_df.empty:
        for _, r in ledger_df.tail(30).iterrows():
            learning.append({
                "date": str(r.get("valuation_date"))[:10], "nav": _r(r.get("actual_nav"), 4),
                "y": _r(r.get("actual_ret_pct"), 3), "main": _r(r.get("pred_main"), 3),
                "err": _r(r.get("err_main_pct"), 3), "m2": _r(r.get("m2_hold"), 3),
                "m2err": _r(r.get("err_m2_pct"), 3), "g4": _r(r.get("g4_calib"), 3),
                "g4err": _r(r.get("err_g4_pct"), 3),
                "note": "历史回放（model_panel），用于展示台账结构与误差" if str(r.get("source")) == "replay" else "",
            })
    def _evidence(r):
        # S1-05：replay / shadow / live_freeze 三态；旧记录（无 evidence/record_kind）按来源与准入日推断
        v = str(r.get("evidence") or r.get("record_kind") or "").strip()
        if v in ("replay", "shadow", "live_freeze"):
            return v
        src = str(r.get("source") or "").strip()
        if src == "replay":
            return "replay"
        if src == "live":
            return "live_freeze" if str(r.get("valuation_date") or "")[:10] >= "2026-12-31" else "shadow"
        return "shadow"
    ledger_rows = []
    evidence_counts = {"replay": 0, "shadow": 0, "live_freeze": 0}
    forward_dates = []
    if not ledger_df.empty:
        ledger_df["_evidence"] = [_evidence(r) for _, r in ledger_df.iterrows()]
        for _, r in ledger_df.iterrows():
            ev = str(r.get("_evidence"))
            evidence_counts[ev] = evidence_counts.get(ev, 0) + 1
            if ev == "live_freeze":
                forward_dates.append(str(r.get("valuation_date") or "")[:10])
        for _, r in ledger_df.tail(40).iterrows():
            ledger_rows.append({
                "id": str(r.get("prediction_id") or ""), "d": str(r.get("valuation_date"))[:10],
                "src": str(r.get("source") or ""), "created": str(r.get("created_at") or ""),
                "record_kind": ("live_freeze" if str(r.get("source") or "") == "live" else ("replay" if str(r.get("source") or "") == "replay" else "official_backfill")),
                "evidence": str(r.get("_evidence")),
                "anchor": _r(r.get("anchor_nav"), 4), "anchor_d": str(r.get("anchor_nav_date") or "")[:10],
                "main": _r(r.get("pred_main"), 3), "g3": _r(r.get("g3_core"), 3),
                "g4": _r(r.get("g4_calib"), 3), "g5": _r(r.get("g5_ridge"), 3),
                "y": _r(r.get("actual_ret_pct"), 3), "err": _r(r.get("err_main_pct"), 3),
                "status": str(r.get("status") or "pending"), "champ": str(r.get("champion_model") or champion),
                "snap": str(r.get("snapshot_id") or ""), "conf": str(r.get("conf_level") or ""),
                "note": str(r.get("note") or ""),
            })
    pending_n = int((ledger_df["status"] == "pending").sum()) if not ledger_df.empty else 0
    back_n = int((ledger_df["status"] == "backfilled").sum()) if not ledger_df.empty else 0
    pending_dates_full = [str(x)[:10] for x in ledger_df.loc[ledger_df["status"] == "pending", "valuation_date"].tolist()][:5] if not ledger_df.empty else []
    main_weights = (live_block.get("weights") or {}) if isinstance(live_block, dict) else {}

    # --- 基金档案 ---
    managers = profile.get("managers") or []
    m0 = managers[0] if managers else {}
    fees = profile.get("fees") or product.get("fees") or {}
    benchmark = profile.get("benchmark") or product.get("benchmark") or {}
    try:
        fee_annual, fee_source = _model_fee_annual(type("FeeCtx", (), {"data_dir": ddir, "code": code})())
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        fee_annual, fee_source = (0.014, "fallback")
    mgmt = _num(fees.get("management_fee") or fees.get("management_annual"))
    custody = _num(fees.get("custody_fee") or fees.get("custody_annual"))
    share_classes = product.get("share_classes") or []
    prof = {
        "fund_code": code, "fund_name": profile.get("fund_name") or product.get("name"),
        "short_name": profile.get("short_name") or product.get("short_name"),
        "fund_type": profile.get("fund_type") or product.get("fund_type"),
        "inception_date": profile.get("inception_date") or product.get("inception_date"),
        "net_assets": profile.get("net_assets"), "shares_scale": profile.get("shares_scale"),
        "manager": {"name": m0.get("name"), "since": m0.get("tenure_start") or (m0.get("tenure") or {}).get("start"),
                    "company": m0.get("company") or profile.get("manager_company"), "bio": m0.get("bio") or m0.get("desc")},
        "managers": managers,
        "manager_company": profile.get("manager_company") or product.get("manager_company"),
        "custodian": profile.get("custodian") or product.get("custodian"),
        "share_classes": share_classes,
        "fees": {
            "management_fee_A": (f"{mgmt*100:.2f}%/年" if mgmt is not None else "—"),
            "custodian_fee": (f"{custody*100:.2f}%/年" if custody is not None else "—"),
            "fee_annual": fee_annual,
            "fee_source": fee_source,
            "fee_note": "管理费+托管费合计约 " + f"{fee_annual*100:.2f}%" + "/年；模型回测按自然日/365逐日计提，未计申赎费。",
        },
        "benchmark": benchmark,
        "sources": profile.get("sources") or [],
        "as_of": profile.get("as_of"),
        "investment_limits": {},
        "valuation_rules_summary": {},
        "q3_2026": {},
    }

    # 季报
    qref = _read_json(ddir / "quarterly_ref.json", {}) or {}
    top10 = _read_csv(ddir / "holdings_top10.csv")
    top10_by_date = {}
    if not top10.empty:
        top10["report_date"] = top10["report_date"].astype(str).str[:10]
        for dt, g in top10.groupby("report_date"):
            top10_by_date[dt] = g
    nav_by_date = {str(r["date"])[:10]: _r(r.get("nav"), 4) for _, r in nav.iterrows()}
    hub = None
    # hub：本地净值日历缓存（若有）
    hub_p = ddir / "nav_calendar.csv"
    quarters = []
    for dt in sorted(qref.keys()):
        e = qref[dt] or {}
        g = top10_by_date.get(dt)
        t10 = round(float(g["weight"].sum()) * 100.0, 2) if g is not None and "weight" in g else None
        quarters.append({
            "q": dt[:4] + "Q" + str((int(dt[5:7]) - 1) // 3 + 1), "report_date": dt,
            "pub_date": e.get("full_pub_date") or e.get("disclosed"), "equity": _r(e.get("eq_nav"), 2),
            "top10": t10, "assets": None, "nav": nav_by_date.get(dt),
        })
    if quarters:
        na = profile.get("net_assets") or ""
        mm = re.search(r"([\d.]+)\s*亿", na)
        if mm:
            quarters[-1]["assets"] = _r(mm.group(1), 2)
    top10_latest = []
    if top10_by_date:
        latest_dt = max(top10_by_date.keys())
        g = top10_by_date[latest_dt].sort_values("seq") if "seq" in top10_by_date[latest_dt] else top10_by_date[latest_dt]
        mkmap = {"US": "美", "HK": "港", "CN": "内地", "KR": "韩", "TW": "台", "JP": "日"}
        for _, r in g.iterrows():
            wv = _num(r.get("weight"))
            if wv is not None and wv <= 1.0:
                wv = wv * 100.0
            top10_latest.append({"code": str(r.get("code") or ""), "name": clean_name(r.get("name")),
                                 "w": _r(wv, 2), "market": mkmap.get(str(r.get("market") or "").upper(), str(r.get("market") or ""))})
    latest_q = qref.get(sorted(qref.keys())[-1], {}) if qref else {}
    eq = _num(latest_q.get("eq_nav"))
    alloc_assets = []
    if eq is not None:
        alloc_assets = [{"name": "股票及存托凭证", "v": round(eq, 2)}, {"name": "现金及其他", "v": round(max(0.0, 100 - eq), 2)}]
    alloc_region = [{"name": k, "v": _num(v)} for k, v in (latest_q.get("country") or {}).items()]
    alloc = {"assets": alloc_assets, "region": alloc_region, "industry": [], "nav_pct": eq}

    disc_df = _read_csv(ddir / "disclosure_events.csv")
    disclosure = []
    if not disc_df.empty:
        disc_df = disc_df.sort_values("pub_date")
        for _, r in disc_df.iterrows():
            rd = str(r.get("report_date"))[:10]; pd_ = str(r.get("pub_date"))[:10]
            try:
                eff = (datetime.fromisoformat(pd_) + timedelta(days=1)).date().isoformat()
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
                eff = pd_
            disclosure.append({
                "event_id": str(r.get("event_id")), "event_type": str(r.get("event_type")),
                "report_period": str(r.get("report_period")), "report_date": rd, "pub_date": pd_,
                "effective_date": eff, "has_stock_detail": ("季" not in str(r.get("event_type"))),
                "note": clean_name(r.get("title") or ""),
            })
    events = [{
        "date": prof.get("inception_date"), "event_type": "成立", "title": "基金合同生效",
        "detail": f"成立日期 {prof.get('inception_date')}；基金经理 {m0.get('name') or '—'}；"
                  f"最新规模 {profile.get('net_assets') or '—'}",
        "source": "基金合同/招募说明书",
    }]
    for x in disclosure[-8:]:
        events.append({"date": x["pub_date"], "event_type": x["event_type"],
                       "title": f"{x['report_period']} {x['event_type']}披露",
                       "detail": f"报告期末 {x['report_date']}，公告日 {x['pub_date']}，模型生效日 {x['effective_date']}",
                       "source": "定期报告公告"})

    # 全持仓快照表 + 数据异常标记（V3.3.1：与报告/参考权益占净值勾稽，不再用固定权重阈值误判低仓位）
    hf = _read_csv(ddir / "holdings_full.csv")
    hold_snaps = []
    anomalies = []
    try:
        href = json.loads((ddir / "holdings_ref.json").read_text(encoding="utf-8")) if (ddir / "holdings_ref.json").exists() else {}
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        href = {}
    anomalies_clean = []
    qref = href if isinstance(href, dict) else {}
    for a in anomalies:
        anomalies_clean.append(a) if a.get("type") not in ("holdings_parse", "holdings_coverage") else None
    if not hf.empty and "pct_nav" in hf:
        hf["report_date"] = hf["report_date"].astype(str).str[:10]
        for dt, g in hf.groupby("report_date"):
            w = round(float(g["pct_nav"].sum()), 2)
            flag = ""
            ref = (qref.get(str(dt)) or {}).get("eq_nav") if isinstance(qref, dict) else None
            checked = None
            if ref is not None:
                try:
                    ref = float(ref); delta = round(w - ref, 2)
                    checked = {"ref_eq_nav": round(ref, 2), "delta_pp": delta, "status": "match" if abs(delta) <= 0.5 else "mismatch"}
                except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
                    ref = None; checked = None
            if checked is not None:
                if checked["status"] != "match":
                    # 与报告口径一致（低仓位真实存在），不加异常
                    flag = f"与报告权益占净值差 {checked['delta_pp']}pp，需回查 PDF"
                    anomalies.append({"date": dt, "type": "holdings_parse", "level": "warn", "value": w, "ref_eq_nav": checked["ref_eq_nav"],
                                      "note": f"全持仓 {len(g)} 行，权重合计 {w}%，报告权益占净值 {checked['ref_eq_nav']}%；差 {checked['delta_pp']}pp，超过 0.5pp 勾稽阈值"})
            else:
                if w < 55:
                    flag = "PDF 解析疑似漏行，权重合计偏低，已标黄"
                    anomalies.append({"date": dt, "type": "holdings_parse", "level": "warn", "value": w,
                                      "note": f"全持仓 {len(g)} 行，权重合计 {w}%，低于 55% 且无可勾稽参考；需回查定期报告 PDF"})
                elif w < 75:
                    flag = "权重合计偏低，需核验现金/其他资产占比"
                    anomalies.append({"date": dt, "type": "holdings_coverage", "level": "info", "value": w,
                                      "note": f"全持仓 {len(g)} 行，权重合计 {w}%；需结合季报股票仓位核验"})
            hold_snaps.append({"date": dt, "pub_date": str(g["pub_date"].iloc[0])[:10] if "pub_date" in g else "",
                               "n": int(len(g)), "weight": w, "flag": flag, "report_check": checked})
    # proxy/anomaly note for latest snapshot weight from panel
    if len(panel):
        last = panel.iloc[-1]
        anomalies.append({"date": str(last.get("snapshot_asof") or "")[:10], "type": "proxy",
                          "level": "info", "value": _r(last.get("proxy_weight_pct"), 2),
                          "note": f"最新持仓快照 {last.get('snapshot_asof')}：权重合计 {_r(last.get('weights_sum_pct'),2)}%，其中代理行情占净值 {_r(last.get('proxy_weight_pct'),2)}%"})

    # --- live / forecast 当前视图 ---
    cur_p = {"m1_bench": None, "m2_hold": None, "m3_factor": None, "m4_aug": None, "m5_ensemble": None,
             "g3_core": None, "g4_calib": None, "g5_ridge": None, "main": None}
    if len(panel):
        last = panel.iloc[-1]
        cur_p = {"m1_bench": _r(last.get("m1_pct"), 3), "m2_hold": _r(last.get("m2_pct"), 3),
                 "m3_factor": None, "m4_aug": None, "m5_ensemble": None,
                 "g3_core": _r(last.get("g3_pct"), 3), "g4_calib": _r(last.get("g4_pct"), 3),
                 "g5_ridge": _r(last.get("g5_pct"), 3), "main": _r(last.get("pred_main_pct"), 3)}
    live_payload = {
        "learning": learning, "target": val_date, "valuation_date": val_date,
        "status": "pending" if not live_block.get("verified") else "backfilled",
        "verified": bool(live_block.get("verified")), "actual_ret_pct": live_block.get("actual_ret_pct"),
        "actual_nav": live_block.get("actual_nav"), "err_g4_pct": None, "err_main_pct": None,
        "label_available_at": nav_status.get("expected_disclosure_date") or "",
        "generated_at": live_now.get("generated_at") or "",
        "predictions": cur_p, "weights": main_weights, "snapshot_id": (live_block.get("quality") or {}).get("snapshot_id") or "",
        "generated_note": f"{live_now.get('generated_at', '')[:16].replace('T', ' ')} 生成",
        "ledger": ledger_rows,
        "ledger_summary": {"n": int(len(ledger_df)), "backfilled": back_n, "pending": pending_n,
                           "pending_dates": pending_dates_full,
                           "replay": int(evidence_counts.get("replay", 0)),
                           "shadow": int(evidence_counts.get("shadow", 0)),
                           "live": int(evidence_counts.get("live_freeze", 0)),
                           "forward_start": (sorted(forward_dates)[0] if forward_dates else None)},
        "champion": main_label, "champion_key": champ_key, "champion_short": champion,
        "model_version": f"V3-{champion}", "engine_version": "v3-realtime_engine",
        "anchor": {"nav_date": official_date, "nav": official_nav},
        "g_series": {"g3": live_block.get("g3_core_pct"), "g4": live_block.get("g4_calib_pct"), "g5": live_block.get("g5_ridge_pct")},
        "g4_coef": live_block.get("g4_coef") or {}, "g4_contrib_pct": live_block.get("g4_contrib_pct") or {},
        "g4_closure_check": live_block.get("g4_closure_check"), "g4_contrib_sum": live_block.get("g4_contrib_sum"),
        "comps_pct": live_block.get("comps_pct") or {}, "top_contrib": clean_obj(live_block.get("top_contrib") or []),
        "fee_pct": live_block.get("fee_pct"), "snapshot_asof": live_block.get("snapshot_asof"),
    }

    # --- 实时 rt（原样交给前端 rtNormalize）---
    rt = clean_obj(live_now)
    rt["champion"] = champion
    rt["champion_label"] = main_label
    rt["champion_key"] = champ_key
    if isinstance(rt.get("today_live"), dict):
        rt["today_live"]["champion"] = champion
        rt["today_live"]["champion_label"] = main_label
        rt["today_live"]["champion_key"] = champ_key
        rt["today_live"]["main_pct"] = live_block.get("main_pct")
        rt["today_live"]["est_nav_main"] = live_block.get("est_nav_main")
        rt["today_live"]["interval_80"] = iv.get("interval_80")
        rt["today_live"]["interval_95"] = iv.get("interval_95")
    if isinstance(rt.get("prev_close"), dict):
        rt["prev_close"]["champion"] = champion
        rt["prev_close"]["champion_label"] = main_label
        rt["prev_close"]["champion_key"] = champ_key
        rt["prev_close"]["main_pct"] = _num(rt["prev_close"].get("pred_main_pct"))
        rt["prev_close"]["interval_80"] = iv.get("interval_80")
        rt["prev_close"]["interval_95"] = iv.get("interval_95")

    # --- 规则/方法配置 ---
    factors = list(product.get("factors", {}).get("proxies", {}).keys()) or []
    rules_cfg = {
        "factors": factors or ["SMH"],
        "markets": product.get("markets") or [],
        "champion": champion, "champion_label": main_label,
        "lockbox_start": lockbox.get("start") or product.get("model_profile", {}).get("lockbox_start"),
        "lockbox_version": lockbox.get("frozen_version"),
        "fee_annual": fee_annual,
        "fee_source": fee_source,
        "benchmark": benchmark,
        "model_profile": product.get("model_profile") or {},
        "proxy_rule": "美/韩等有本地行情的市场优先本地行情；缺失本地行情的市场使用代理 ETF/指数并在持仓明细标明“代理”，不伪装为实时本地行情。",
    }

    freshness_view = {"sources": freshness.get("sources") or [], "issues": freshness.get("issues") or [],
                      "degraded_reasons": freshness.get("degraded_reasons") or [], "gate": freshness.get("gate") or "ok",
                      "domains": freshness.get("domains") or []}

    # meta
    nav_last_row = nav.iloc[-1] if len(nav) else {}
    nav_last = _r(nav_last_row.get("nav"), 4)
    nav_last_ret = _r(nav_last_row.get("pct_chg"), 4)
    snap_time = str(live_now.get("generated_at") or datetime.now(BJ).isoformat(timespec="seconds")).replace("T", " ")[:16]
    snap_id = "SNAP-" + code + "-" + str(ref_date or "").replace("-", "")[-4:]
    meta = {
        "fund_code": code, "fund_short": prof.get("short_name") or product.get("short_name") or code,
        "fund_name": prof.get("fund_name") or product.get("name"),
        "nav_last_date": str(nav_last_row.get("date") or "")[:10], "nav_last": nav_last, "nav_last_ret": nav_last_ret,
        "quotes_date": ref_date, "live_date": val_date,
        "benchmark_change": "2026-06-01",
        "dev_end": "2023-12-31",
        "oos_start": "2024-01-01",
        "oos_n": len([d for d in dates if d >= "2024-01-01"]),
        "oos_label": "历史滚动验证期",
        "snapshot": snap_time, "snapshot_id": snap_id,
        "freshness_overall": freshness.get("freshness_overall") or freshness.get("overall") or "info",
        "live_status": nav_status.get("status") or "pending",
        "freshness": freshness_view,
        "proxy_weight_nav_pct": (tl.get("quality") or {}).get("proxy_weight_nav_pct"),
        "positions_weight_pct": (tl.get("quality") or {}).get("positions_weight_pct"),
        "coverage_note": (tl.get("quality") or {}).get("note"),
    }

    # --- GN ---
    preds = {k: models[k] for k in ("m1", "m2", "m3", "m4", "m5", "g3", "g4", "g5", "g6") if k in models}
    snapshots = [{"asof": dt, "report_date": dt, "src": "q", "published": None,
                  "note": "季报前十大" if dt.endswith(("03-31", "09-30")) else "中报/年报全持仓"}
                 for dt in sorted(qref.keys())]
    fees_rows = []
    fee_df = load_fee_schedule(ddir / "fee_schedule.csv")
    if not fee_df.empty:
        for _, r in fee_df.iterrows():
            fees_rows.append({"date": str(r.get("effective_from"))[:10], "mgmt": _num(r.get("management_fee")),
                              "custody": _num(r.get("custody_fee")), "sales": _num(r.get("sales_service_fee")),
                              "annual": _num(r.get("fee_annual")), "source": str(r.get("source") or "")})
    gov_file = _read_json(odir / "gn_governance.json", {}) or {}
    gov = dict(gov_file) if isinstance(gov_file, dict) else {}
    gov.update({
        "rules_version": "V3.3",
        "champion": champion, "champion_label": main_label,
        "lockbox": gov.get("lockbox") or {"start": rules_cfg["lockbox_start"], "status": lockbox.get("status"), "version": lockbox.get("frozen_version")},
    })
    gn = {
        "sample": sample,
        "metrics": gm,
        "by_year": by_year,
        "significance": {},
        "sensitivity": {},
        "g5_factors": [],
        "dates": dates, "y": y, "pred": preds,
        "live": live_block,
        "repro": {"generated_at": datetime.now(BJ).isoformat(timespec="seconds")},
        "snapshots": snapshots, "fees": fees_rows, "shares": [],
        "events": disclosure,
        "manager": {"name": m0.get("name"), "company": prof.get("manager_company"),
                    "managers": managers, "profile": m0, "current_funds": m0.get("current_funds") or []},
        "gov": gov,
        "r4": None, "r5": None, "r6": {},
        "champion": champion, "champion_key": champ_key, "champion_cn": champ_cn,
        "champion_label": main_label, "interval": iv,
        "roles": metrics_doc.get("model_roles") or {},
        "validation": metrics_doc.get("validation") or {},
        "recent": metrics_doc.get("recent") or {},
        "coverage": metrics_doc.get("coverage") or {},
    }

    # 近 61 个交易日归因行（与 012920 attr 同构，供总览「近 6 日核对」「最新已核对偏差」与回测点选使用）
    attr_rows = []
    for i in range(max(0, n - 61), n):
        mm = {}
        for k in ("m1", "m2", "m3", "m4", "m5", "g3", "g4", "g5", "g6"):
            if models.get(k) and models[k][i] is not None:
                mm[k] = models[k][i]
        attr_rows.append({"d": dates[i], "y": y[i], "m": mm})

    # M5 专家权重（按日期对齐；未预热日期保留 null）
    dts = panel["date"].astype(str).tolist()
    idx = {d: i for i, d in enumerate(dts)}
    wobj = {"start": "0", "e_m2": [None] * n, "e_aug30": [None] * n, "e_aug60": [None] * n, "e_aug120": [None] * n}
    wpath = ddir / "model" / "m5_expert_weights.csv"
    if wpath.exists():
        try:
            wdf = pd.read_csv(wpath).tail(180)
            for _, r in wdf.iterrows():
                i = idx.get(str(r.get("date"))[:10])
                if i is None:
                    continue
                for ck in ("e_m2", "e_aug30", "e_aug60", "e_aug120"):
                    if ck in wdf.columns and pd.notna(r.get(ck)):
                        wobj[ck][i] = round(float(r.get(ck)), 2)
            first = next((i for i, v in enumerate(wobj["e_aug60"]) if v is not None), 0)
            wobj["start"] = str(first)
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as _e:
            LOG.debug("suppressed exception: %s", _e)
    # M4 β 演化（W=60 九变量）
    bobj = {"cols": [], "rows": []}
    bpath = ddir / "model" / "m4_betas.csv"
    if bpath.exists():
        try:
            bdf = pd.read_csv(bpath)
            bdf = bdf[bdf.get("window") == 60] if "window" in bdf.columns else bdf
            if not bdf.empty:
                bdict = {str(r.get("date"))[:10]: r for _, r in bdf.iterrows()}
                cols = ["b_r_sox", "b_r_ndx", "b_r_hstech", "b_r_csi800", "b_r_cyb", "b_fx_usd", "b_fx_hkd", "b_r_cbond", "b_m2_signal"]
                bobj["cols"] = [c for c in cols if c in bdf.columns]
                # 仅保留最近 160 个有效 beta 点，前面用 null 对齐日期，控制单文件体积
                valid_dts = [dt for dt in dts if dt in bdict][-80:]
                vset = set(valid_dts)
                for dt in dts:
                    r = bdict.get(dt) if dt in vset else None
                    if r is None:
                        bobj["rows"].append([None] * len(bobj["cols"]))
                    else:
                        bobj["rows"].append([_r(r.get(c), 6) if pd.notna(r.get(c)) else None for c in bobj["cols"]])
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as _e:
            LOG.debug("suppressed exception: %s", _e)
    # V3.3.1 统一持仓质量块（与 today / EOD / backtest 共用同一字段与 input_hash）
    quality_v2 = {}
    if len(panel):
        lr = panel.iloc[-1]
        snap = str(lr.get("snapshot_asof") or "")[:10]
        ref_eq = None
        try:
            full_dates = set(hf["report_date"].astype(str).str[:10].tolist()) if not hf.empty and "report_date" in hf else set()
            if snap in full_dates:
                ref_eq = (qref.get(snap) or {}).get("eq_nav") if isinstance(qref, dict) else None
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            ref_eq = None
        quality_v2 = build_quality(
            weights_sum_pct=float(lr.get("weights_sum_pct") or 0.0),
            proxy_weight_pct=float(lr.get("proxy_weight_pct") or 0.0),
            covered_weight_pct=float(lr.get("covered_weight_pct") or lr.get("weights_sum_pct") or 0.0),
            snapshot_asof=snap, quality_asof=str(lr.get("date") or ""),
            ref_eq_nav=float(ref_eq) if ref_eq is not None else None,
            source="console_panel",
        )
    research = load_manager_research(ddir)
    data = {
        "schema": "console-v3.1",
        "code": code,
        "caps": {"legacy": False, "m0": True, "m3": True, "m4": True, "m5": True, "g6": True, "g7": True,
                 "manager_research": bool(research), "full_history": True, "intervals": True},
        "meta": meta,
        "series": series,
        "panel": {"dates": dates, "y": y, "models": models, "windows": windows, "topW": top_w,
                  "order": order, "champion_key": champ_key, "coef": coef_series},
        "weights": wobj,
        "betas": bobj,
        "factors": {"names": [], "dates": [], "rows": []},
        "attr": attr_rows,
        "fund": {"profile": prof, "quarters": quarters, "top10_q3": top10_latest, "alloc": alloc,
                 "events": events, "asset_bridge": [], "holdings_sector": [],
                 "holdings_snapshots": hold_snaps, "anomalies": anomalies,
                 "facts": {"latest_snapshot": str(panel.iloc[-1].get("snapshot_asof") or "")[:10] if len(panel) else "",
                           "net_assets": profile.get("net_assets"), "shares_scale": profile.get("shares_scale")}},
        "live": live_payload,
        "disclosure": disclosure,
        "gn": gn,
        "nav_status": nav_status,
        "rules": rules_cfg,
        "rt": rt,
        "quality": quality_v2,
        "research": research,
    }
    return clean_obj(data)


def build_all_console_data(root: Path = ROOT, codes: Optional[List[str]] = None) -> Dict[str, dict]:
    reg = load_registry(root)
    out = {}
    for code, spec in reg.items():
        if code == "012920":
            continue
        if codes and code not in codes:
            continue
        st = (spec.get("lifecycle") or {}).get("status") if isinstance(spec, dict) else None
        if st and st != "active":
            continue
        try:
            out[code] = build_console_data(code, root)
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
            out[code] = {"error": f"{type(e).__name__}: {e}", "code": code}
    return out


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--code", default="")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    codes = [a.code] if a.code else None
    res = build_all_console_data(codes=codes)
    if a.out:
        Path(a.out).write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    for k, v in res.items():
        if "error" in v:
            LOG.error("%s ERROR %s", k, v["error"])
        else:
            LOG.info("%s ok panel=%s series=%s quarters=%s metrics=%s", k, len(v["panel"]["dates"]),
                     len(v["series"]["dates"]), len(v["fund"]["quarters"]), list(v["gn"]["metrics"].keys())[:2])