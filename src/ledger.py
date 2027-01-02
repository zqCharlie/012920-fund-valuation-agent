# -*- coding: utf-8 -*-
"""
ledger.py — 预测台账（prediction ledger）与按目标日学习（D1，V0.1.0→V0.6.0 升级）

设计要点：
  * 每一笔预测按 (prediction_id, valuation_date) 唯一登记，记录输入快照、模型版本、冻结时间；
  * 列：M1–M5 + G3/G4/G5、主推 G4 的 80/95% 区间与置信等级、模型版本/引擎版本；
  * 官方 NAV 到达后按 valuation_date 精确回填（非读 panel 末行）；幂等；更正写 revisions；
  * 历史回放 source=replay 与实时 source=live 区分；历史回放从 model_g_panel + G7 conformal 回填。

用法：
  python src/ledger.py init | learn | status
"""
from __future__ import annotations

import argparse
import json
import math
import uuid
from datetime import datetime
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = ROOT / "output"
OUT.mkdir(exist_ok=True)

LEDGER = OUT / "predictions_ledger.csv"
REVISIONS = OUT / "ledger_revisions.csv"
LIVE_LOG = OUT / "live_predictions.jsonl"

LEGACY_COLS = [
    "prediction_id", "valuation_date", "created_at", "cutoff_at", "snapshot_id", "source",
    "anchor_nav", "anchor_nav_date",
    "m1_bench", "m2_hold", "m3_factor", "m4_aug", "m5_ensemble",
    "status", "actual_ret_pct", "actual_nav", "label_available_at",
    "err_m1_pct", "err_m2_pct", "err_m4_pct", "err_m5_pct",
    "note",
]
NEW_COLS = [
    "champion_model", "model_version", "engine_version",
    "g3_core", "g4_calib", "g5_ridge", "pred_main",
    "main_lo80", "main_hi80", "main_lo95", "main_hi95",
    "conf_level", "conf_score", "interval_method",
    "snapshot_asof", "weights_covered", "fee_pct",
    "g4_alpha", "g4_beta_core",
    "err_g3_pct", "err_g4_pct", "err_g5_pct", "err_main_pct",
]
COLS = LEGACY_COLS + NEW_COLS
REPLAY_DAYS = 30
CONF_K = 120


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _empty() -> pd.DataFrame:
    return pd.DataFrame(columns=COLS)


def load() -> pd.DataFrame:
    if not LEDGER.exists():
        return _empty()
    df = pd.read_csv(LEDGER, dtype={"prediction_id": str, "snapshot_id": str, "source": str, "note": str})
    for c in COLS:
        if c not in df.columns:
            df[c] = np.nan
    return df[COLS]


def save(df: pd.DataFrame) -> None:
    df = df.copy()
    df["valuation_date"] = pd.to_datetime(df["valuation_date"]).dt.strftime("%Y-%m-%d")
    df = df.drop_duplicates(subset=["prediction_id"], keep="last")
    df = df.sort_values(["valuation_date", "source", "created_at"]).reset_index(drop=True)
    df[COLS].to_csv(LEDGER, index=False)


def _nav_series() -> pd.Series:
    nav = pd.read_csv(DATA / "nav.csv", parse_dates=["date"]).sort_values("date")
    return nav.set_index("date")["nav"].astype(float)


def _actual_for(date: pd.Timestamp, nav: pd.Series):
    d = pd.Timestamp(date).normalize()
    if d not in nav.index:
        return None, None
    pos = nav.index.get_loc(d)
    if pos == 0:
        return None, float(nav.iloc[pos])
    prev = float(nav.iloc[pos - 1])
    cur = float(nav.iloc[pos])
    if prev <= 0:
        return None, cur
    return (cur / prev - 1.0) * 100.0, cur


def _conformal_halves(pred, y, K=CONF_K, lag=2):
    """与 gn_governance.conformal_intervals 同式：截至 t−lag 的最近 K 个绝对残差分位。"""
    pred = np.asarray(pred, float); y = np.asarray(y, float)
    n = len(pred)
    abs_e = np.abs(pred - y)
    h80 = np.full(n, np.nan); h95 = np.full(n, np.nan)
    for i in range(n):
        hi = i - lag + 1  # slice stop：最后可用残差 index = i-lag
        if hi <= 0:
            continue
        lo = max(0, hi - K)
        hist = abs_e[lo:hi]
        hist = hist[np.isfinite(hist)]
        if len(hist) < 20:
            continue
        s = np.sort(hist)
        h80[i] = s[min(len(s), int(math.ceil((len(s) + 1) * 0.8))) - 1]
        h95[i] = s[min(len(s), int(math.ceil((len(s) + 1) * 0.95))) - 1]
    return h80, h95


def _g_history():
    """返回 (g_panel DataFrame indexed by date, half-width DataFrame indexed by date)。"""
    gp = pd.read_csv(DATA / "model_g_panel.csv")
    gp["date"] = pd.to_datetime(gp["date"])
    gp = gp.set_index("date").sort_index()
    # 与治理层一致：在 PK 样本（含 G 预测的日期）上计算 conformal 半宽
    gp = gp.dropna(subset=["g3_core", "g4_calib", "g5_ridge"])
    yy = gp["y"].to_numpy(float)
    # 用已实现 y 的 G 面板计算（仅用于历史回放/实时兜底；实时正式区间以 G7 live 为准）
    g4 = gp["g4_calib"].to_numpy(float)
    h80, h95 = _conformal_halves(g4, yy, K=CONF_K)
    hw = pd.DataFrame({"h80": h80, "h95": h95}, index=gp.index)
    return gp, hw


def _latest_g7():
    p = OUT / "gn_governance.json"
    if not p.exists():
        return None
    try:
        g = json.loads(p.read_text(encoding="utf-8"))
        return g.get("g7", {}).get("live")
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return None


def _live_estimate():
    cands = [OUT / "live_estimate_g_latest.json"] + sorted(OUT.glob("live_estimate_g_*.json"))
    seen = set()
    for p in cands:
        if p in seen or not p.exists() or p.name == "live_estimate_g_latest.json" and not p.exists():
            continue
        seen.add(p)
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            continue
    return {}


def _fill_g_columns(row: dict, g: dict, g7: dict | None):
    """把 G3/G4/G5、区间、置信写入台账行；缺失保持 NaN，不伪造。"""
    row["champion_model"] = "G4"
    row["model_version"] = "G4-v1"
    row["engine_version"] = "v2-V0.6.0"
    if g:
        row["g3_core"] = g.get("g3_core_pct")
        row["g4_calib"] = g.get("g4_calib_pct")
        row["g5_ridge"] = g.get("g5_ridge_pct")
        main = g.get("g4_calib_pct")
        row["pred_main"] = main
        row["snapshot_asof"] = g.get("snapshot_asof")
        row["weights_covered"] = g.get("weights_covered")
        row["fee_pct"] = g.get("fee_pct")
        coef = g.get("g4_coef") or {}
        row["g4_alpha"] = coef.get("alpha_pct")
        row["g4_beta_core"] = coef.get("beta_core")
        if g7 and g7.get("valuation_date") == g.get("valuation_date"):
            row["main_lo80"], row["main_hi80"] = g7["interval_80"]
            row["main_lo95"], row["main_hi95"] = g7["interval_95"]
            row["interval_method"] = g7.get("method", "")
            conf = g7.get("confidence") or {}
            row["conf_level"] = conf.get("level")
            row["conf_score"] = conf.get("score")
            return
    if row.get("pred_main") is not None and np.isfinite(row.get("pred_main", np.nan)):
        # 兜底：用历史 G7 半宽（K=120）计算，标注方法
        gp, hw = _g_history()
        if len(hw) and np.isfinite(hw["h80"].iloc[-1]):
            h80 = float(hw["h80"].iloc[-1]); h95 = float(hw["h95"].iloc[-1])
            m = float(row["pred_main"])
            row["main_lo80"] = round(m - h80, 3); row["main_hi80"] = round(m + h80, 3)
            row["main_lo95"] = round(m - h95, 3); row["main_hi95"] = round(m + h95, 3)
            row["interval_method"] = f"G7 兜底：最近可用 K={CONF_K} conformal 半宽（非 G7 live 生成）"


def _snapshot_fill():
    p = OUT / "data_freshness.json"
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8")).get("snapshot_id") or ""
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            pass
    return ""


def seed_from_live_log() -> int:
    """迁移/升级 output/live_predictions.jsonl 中的实时预测：补齐 G 系列、区间、版本与快照。幂等。"""
    if not LIVE_LOG.exists():
        return 0
    df = load()
    nav = _nav_series()
    g = _live_estimate()
    g7 = _latest_g7()
    added = 0
    for line in LIVE_LOG.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            continue
        vd = str(rec.get("target_nav_date"))
        if not vd:
            continue
        pr = rec.get("predictions_pct", {})
        same = df[(df["source"] == "live") & (df["valuation_date"] == vd)]
        target = same.iloc[-1] if len(same) else None
        if target is not None:
            # 同值已存在：只做 G 列/快照的幂等补齐
            i = target.name
            changed = False
            if pd.isna(df.at[i, "g4_calib"]) and g.get("valuation_date") == vd:
                _fill_g_columns({}, g, g7)  # warm; actual assignment below
                df.at[i, "g3_core"] = g.get("g3_core_pct")
                df.at[i, "g4_calib"] = g.get("g4_calib_pct")
                df.at[i, "g5_ridge"] = g.get("g5_ridge_pct")
                df.at[i, "pred_main"] = g.get("g4_calib_pct")
                df.at[i, "champion_model"] = "G4"; df.at[i, "model_version"] = "G4-v1"; df.at[i, "engine_version"] = "v2-V0.6.0"
                df.at[i, "snapshot_asof"] = g.get("snapshot_asof"); df.at[i, "weights_covered"] = g.get("weights_covered")
                df.at[i, "fee_pct"] = g.get("fee_pct")
                coef = g.get("g4_coef") or {}
                df.at[i, "g4_alpha"] = coef.get("alpha_pct"); df.at[i, "g4_beta_core"] = coef.get("beta_core")
                if g7 and g7.get("valuation_date") == vd:
                    df.at[i, "main_lo80"], df.at[i, "main_hi80"] = g7["interval_80"]
                    df.at[i, "main_lo95"], df.at[i, "main_hi95"] = g7["interval_95"]
                    df.at[i, "interval_method"] = g7.get("method", "")
                    conf = g7.get("confidence") or {}
                    df.at[i, "conf_level"] = conf.get("level"); df.at[i, "conf_score"] = conf.get("score")
                changed = True
            if g7 and g7.get("valuation_date") == vd:
                conf = g7.get("confidence") or {}
                if df.at[i, "conf_level"] != conf.get("level") or df.at[i, "conf_score"] != conf.get("score"):
                    df.at[i, "conf_level"] = conf.get("level"); df.at[i, "conf_score"] = conf.get("score")
                    df.at[i, "main_lo80"], df.at[i, "main_hi80"] = g7["interval_80"]
                    df.at[i, "main_lo95"], df.at[i, "main_hi95"] = g7["interval_95"]
                    df.at[i, "interval_method"] = g7.get("method", "")
                    changed = True
            if pd.isna(df.at[i, "snapshot_id"]) or str(df.at[i, "snapshot_id"]).strip() == "":
                sid = _snapshot_fill()
                if sid:
                    df.at[i, "snapshot_id"] = sid
                    df.at[i, "note"] = "已按目标日回填（官方 NAV）；snapshot_id 由 2026-12-31 D2 体检按同一数据状态补记（原日志未记录）"
                    changed = True
            if changed:
                save(df)
            continue
        anchor_date = nav.index[-1].strftime("%Y-%m-%d") if len(nav) else ""
        anchor_nav = float(nav.iloc[-1]) if len(nav) else np.nan
        pid = "LIVE-" + vd + "-" + str(rec.get("generated_at", ""))[-8:].replace(":", "")
        row = {c: np.nan for c in COLS}
        row.update({
            "prediction_id": pid, "valuation_date": vd,
            "created_at": rec.get("generated_at"), "cutoff_at": rec.get("generated_at"),
            "snapshot_id": rec.get("snapshot_id") or _snapshot_fill(),
            "source": "live", "anchor_nav": anchor_nav, "anchor_nav_date": anchor_date,
            **{k: pr.get(k) for k in ["m1_bench", "m2_hold", "m3_factor", "m4_aug", "m5_ensemble"]},
            "status": "pending", "note": "实时预测，等待官方 NAV 按目标日回填",
        })
        if g.get("valuation_date") == vd:
            _fill_g_columns(row, g, g7)
        else:
            _fill_g_columns(row, {}, None)
        df = pd.concat([df, pd.DataFrame([row])], ignore_index=True)
        added += 1
    if added:
        save(df)
    return added


def seed_replay(n: int = REPLAY_DAYS) -> int:
    """最近 n 个交易日历史回放（source=replay），含 G3/G4/G5 与 conformal 区间。已有行也补齐 G 列。"""
    p = pd.read_csv(DATA / "model_panel.csv", parse_dates=["date"]).set_index("date")
    p = p.dropna(subset=["y", "m1_bench", "m2_hold", "m3_factor", "m4_aug", "m5_ensemble"]).tail(n)
    gp, hw = _g_history()
    df = load()
    nav = _nav_series()
    existing = {str(r["valuation_date"]): i for i, r in df.iterrows() if r["source"] == "replay"}
    rows = []
    # 先补齐已有 replay 行的 G 字段；若 conformal 实现修正后区间变化，同步刷新回放重建值
    changed_existing = False
    for vd, i in existing.items():
        d = pd.Timestamp(vd)
        if d in gp.index and d in hw.index and np.isfinite(hw.loc[d, "h80"]) and not pd.isna(df.at[i, "g4_calib"]):
            m0 = float(gp.loc[d, "g4_calib"]); h80_0 = float(hw.loc[d, "h80"]); h95_0 = float(hw.loc[d, "h95"])
            want = [round(m0 - h80_0, 3), round(m0 + h80_0, 3), round(m0 - h95_0, 3), round(m0 + h95_0, 3)]
            cur = [df.at[i, c] for c in ["main_lo80", "main_hi80", "main_lo95", "main_hi95"]]
            if any(pd.isna(c) or abs(float(c) - w) > 1e-9 for c, w in zip(cur, want)):
                df.at[i, "main_lo80"], df.at[i, "main_hi80"], df.at[i, "main_lo95"], df.at[i, "main_hi95"] = want
                df.at[i, "interval_method"] = f"历史回放：对称绝对残差分位（conformal 修正，K={CONF_K}，LAG=2，无前视）"
                changed_existing = True
        if d in gp.index and (pd.isna(df.at[i, "g4_calib"]) or pd.isna(df.at[i, "main_lo80"])):
            r = gp.loc[d]
            df.at[i, "g3_core"] = round(float(r["g3_core"]), 3)
            df.at[i, "g4_calib"] = round(float(r["g4_calib"]), 3)
            df.at[i, "g5_ridge"] = round(float(r["g5_ridge"]), 3)
            df.at[i, "pred_main"] = round(float(r["g4_calib"]), 3)
            df.at[i, "champion_model"] = "G4"; df.at[i, "model_version"] = "G4-v1→replay"; df.at[i, "engine_version"] = "v2-V0.6.0"
            df.at[i, "snapshot_asof"] = str(r.get("asof", "")) if pd.notna(r.get("asof", np.nan)) else ""
            df.at[i, "weights_covered"] = round(float(r["sumw"]) * 100, 2) if pd.notna(r.get("sumw")) else np.nan
            df.at[i, "fee_pct"] = round(float(r["fee"]) * 100, 4) if pd.notna(r.get("fee")) else np.nan
            if d in hw.index and np.isfinite(hw.loc[d, "h80"]):
                m = float(r["g4_calib"])
                df.at[i, "main_lo80"] = round(m - float(hw.loc[d, "h80"]), 3)
                df.at[i, "main_hi80"] = round(m + float(hw.loc[d, "h80"]), 3)
                df.at[i, "main_lo95"] = round(m - float(hw.loc[d, "h95"]), 3)
                df.at[i, "main_hi95"] = round(m + float(hw.loc[d, "h95"]), 3)
                df.at[i, "interval_method"] = f"历史回放：K={CONF_K} conformal（LAG=2，无前视）"
            if pd.notna(r.get("y")):
                y = float(r["y"])
                df.at[i, "err_g3_pct"] = round(float(r["g3_core"]) - y, 3)
                df.at[i, "err_g4_pct"] = round(float(r["g4_calib"]) - y, 3)
                df.at[i, "err_g5_pct"] = round(float(r["g5_ridge"]) - y, 3)
                df.at[i, "err_main_pct"] = round(float(r["g4_calib"]) - y, 3)
            changed_existing = True
    for d, r in p.iterrows():
        vd = d.strftime("%Y-%m-%d")
        if vd in existing:
            continue
        actual, actual_nav = _actual_for(d, nav)
        row = {c: np.nan for c in COLS}
        row.update({
            "prediction_id": "REPLAY-" + vd, "valuation_date": vd,
            "created_at": "回放", "cutoff_at": "回放", "snapshot_id": "REPLAY",
            "source": "replay", "anchor_nav": np.nan, "anchor_nav_date": "",
            "m1_bench": round(float(r["m1_bench"]), 3), "m2_hold": round(float(r["m2_hold"]), 3),
            "m3_factor": round(float(r["m3_factor"]), 3), "m4_aug": round(float(r["m4_aug"]), 3),
            "m5_ensemble": round(float(r["m5_ensemble"]), 3),
            "status": "backfilled" if actual is not None else "pending",
            "actual_ret_pct": round(actual, 3) if actual is not None else np.nan,
            "actual_nav": round(actual_nav, 4) if actual_nav is not None else np.nan,
            "label_available_at": vd if actual is not None else "",
            "note": "历史回放（model_panel + model_g_panel），用于展示台账结构与误差；非实时记录",
            "champion_model": "G4", "model_version": "G4-v1→replay", "engine_version": "v2-V0.6.0",
        })
        if d in gp.index:
            gr = gp.loc[d]
            row["g3_core"] = round(float(gr["g3_core"]), 3)
            row["g4_calib"] = round(float(gr["g4_calib"]), 3)
            row["g5_ridge"] = round(float(gr["g5_ridge"]), 3)
            row["pred_main"] = round(float(gr["g4_calib"]), 3)
            row["snapshot_asof"] = str(gr.get("asof", "")) if pd.notna(gr.get("asof", np.nan)) else ""
            row["weights_covered"] = round(float(gr["sumw"]) * 100, 2) if pd.notna(gr.get("sumw")) else np.nan
            row["fee_pct"] = round(float(gr["fee"]) * 100, 4) if pd.notna(gr.get("fee")) else np.nan
            if d in hw.index and np.isfinite(hw.loc[d, "h80"]):
                m = float(gr["g4_calib"])
                row["main_lo80"] = round(m - float(hw.loc[d, "h80"]), 3)
                row["main_hi80"] = round(m + float(hw.loc[d, "h80"]), 3)
                row["main_lo95"] = round(m - float(hw.loc[d, "h95"]), 3)
                row["main_hi95"] = round(m + float(hw.loc[d, "h95"]), 3)
                row["interval_method"] = f"历史回放：K={CONF_K} conformal（LAG=2，无前视）"
        if actual is not None:
            row["err_m1_pct"] = round(row["m1_bench"] - actual, 3)
            row["err_m2_pct"] = round(row["m2_hold"] - actual, 3)
            row["err_m4_pct"] = round(row["m4_aug"] - actual, 3)
            row["err_m5_pct"] = round(row["m5_ensemble"] - actual, 3)
            if row.get("g3_core") is not None and np.isfinite(row.get("g3_core", np.nan)):
                row["err_g3_pct"] = round(row["g3_core"] - actual, 3)
                row["err_g4_pct"] = round(row["g4_calib"] - actual, 3)
                row["err_g5_pct"] = round(row["g5_ridge"] - actual, 3)
                row["err_main_pct"] = round(row["g4_calib"] - actual, 3)
        rows.append(row)
    if rows:
        df = pd.concat([df, pd.DataFrame(rows)], ignore_index=True)
        save(df)
    elif changed_existing:
        save(df)
    return len(rows)


def record_live(out: Dict) -> str:
    """登记实时预测；幂等（同估值日+同 M1–M5 预测视为同一条）。"""
    df = load()
    vd = str(out["target_nav_date"])
    pr = out["predictions_pct"]
    same = df[(df["source"] == "live") & (df["valuation_date"] == vd)]
    for _, last in same.iterrows():
        if all(abs(float(last.get(k, np.nan)) - float(pr.get(k, np.nan))) < 1e-9 for k in
               ["m1_bench", "m2_hold", "m3_factor", "m4_aug", "m5_ensemble"]):
            # 幂等命中：补齐 G 列/置信/快照（不改变已有值）
            i = last.name
            g = dict(_live_estimate() if out.get("g4_calib_pct") is None else out)
            if g.get("valuation_date") is None and str(g.get("target_nav_date") or "") == vd:
                g["valuation_date"] = vd
            g7 = out.get("g7") if (out.get("g7") or {}).get("valuation_date") == vd else _latest_g7()
            changed = False
            if pd.isna(last.get("g4_calib")) or pd.isna(last.get("main_lo80")):
                tmp = {c: np.nan for c in COLS}
                _fill_g_columns(tmp, g if g.get("valuation_date") == vd else {}, g7)
                for k in NEW_COLS:
                    if pd.isna(df.at[i, k]) and tmp.get(k) is not None and not (isinstance(tmp.get(k), float) and np.isnan(tmp[k])):
                        df.at[i, k] = tmp[k]
                changed = True
            if pd.isna(df.at[i, "snapshot_id"]) or str(df.at[i, "snapshot_id"]).strip() == "":
                sid = out.get("snapshot_id") or _snapshot_fill()
                if sid:
                    df.at[i, "snapshot_id"] = sid; changed = True
            # 同一估值日、M1–M5 未变但 G 系列主推被上游修订（如美股收盘后 V0.8.0 EOD 冻结块桥接）：
            # 以最新 G 值刷新 G 列并重算区间，避免待披露行保留较早的旧主推。
            if out.get("g4_calib_pct") is not None:
                old_g4 = df.at[i, "g4_calib"]
                new_g4 = out.get("g4_calib_pct")
                if pd.isna(old_g4) or abs(float(old_g4) - float(new_g4)) > 1e-9:
                    g7 = _latest_g7()
                    for c in ["main_lo80", "main_hi80", "main_lo95", "main_hi95", "conf_level", "conf_score",
                              "interval_method"]:
                        if c in df.columns:
                            df.at[i, c] = np.nan
                    tmp = {c: np.nan for c in COLS}
                    tmp.update({c: df.at[i, c] for c in ["prediction_id", "valuation_date", "source"]})
                    _fill_g_columns(tmp, out if out.get("valuation_date") == vd else {**out, "valuation_date": vd}, g7)
                    for k in NEW_COLS:
                        if k in df.columns and k in tmp:
                            df.at[i, k] = tmp[k]
                    changed = True
            # 同一 G4 点位但 G7 实时块已更新（修复旧待披露行停留在 fallback 区间/无置信）
            if g7 and g7.get("valuation_date") == vd and g7.get("interval_80") and g.get("g4_calib_pct") is not None:
                conf = g7.get("confidence") or {}
                want = {
                    "main_lo80": g7["interval_80"][0], "main_hi80": g7["interval_80"][1],
                    "main_lo95": g7["interval_95"][0] if g7.get("interval_95") else np.nan,
                    "main_hi95": g7["interval_95"][1] if g7.get("interval_95") else np.nan,
                    "conf_level": conf.get("level"), "conf_score": conf.get("score"),
                    "interval_method": g7.get("method", ""),
                }
                for k, v in want.items():
                    cur = df.at[i, k]
                    same = (pd.isna(cur) and (pd.isna(v) if not isinstance(v, str) else v == "")) or (not pd.isna(cur) and str(cur) == str(v))
                    if not same:
                        df.at[i, k] = v; changed = True
            if changed:
                save(df)
            return str(last["prediction_id"])
    nav = _nav_series()
    pid = "LIVE-" + vd + "-" + uuid.uuid4().hex[:6]
    row = {c: np.nan for c in COLS}
    row.update({
        "prediction_id": pid, "valuation_date": vd,
        "created_at": out.get("generated_at"), "cutoff_at": out.get("generated_at"),
        "snapshot_id": out.get("snapshot_id") or _snapshot_fill(),
        "source": "live",
        "anchor_nav": round(float(out.get("anchor_nav") or (nav.iloc[-1] if len(nav) else np.nan)), 4) if len(nav) or out.get("anchor_nav") else np.nan,
        "anchor_nav_date": out.get("anchor_nav_date") or (nav.index[-1].strftime("%Y-%m-%d") if len(nav) else ""),
        **{k: pr.get(k) for k in ["m1_bench", "m2_hold", "m3_factor", "m4_aug", "m5_ensemble"]},
        "status": "pending", "note": "实时预测，等待官方 NAV 按目标日回填",
    })
    g = dict(out) if out.get("g4_calib_pct") is not None else (_live_estimate() if _live_estimate().get("valuation_date") == vd else {})
    if g.get("valuation_date") is None and str(g.get("target_nav_date") or "") == vd:
        g["valuation_date"] = vd
    g7 = out.get("g7") if (out.get("g7") or {}).get("valuation_date") == vd else _latest_g7()
    _fill_g_columns(row, g, g7 if g else None)
    df = pd.concat([df, pd.DataFrame([row])], ignore_index=True)
    save(df)
    return pid


def learn_labels(verbose: bool = False) -> List[Dict]:
    """按 valuation_date 回填官方 NAV；幂等、可重复执行、更正留痕。"""
    df = load()
    if df.empty:
        return []
    nav = _nav_series()
    now = _now()
    filled: List[Dict] = []
    revisions: List[Dict] = []
    err_map = [("err_m1_pct", "m1_bench"), ("err_m2_pct", "m2_hold"), ("err_m4_pct", "m4_aug"),
               ("err_m5_pct", "m5_ensemble"), ("err_g3_pct", "g3_core"), ("err_g4_pct", "g4_calib"),
               ("err_g5_pct", "g5_ridge"), ("err_main_pct", "pred_main")]
    for i, r in df.iterrows():
        vd = pd.Timestamp(r["valuation_date"])
        actual, actual_nav = _actual_for(vd, nav)
        if actual is None:
            continue
        prec = r.get("actual_ret_pct")
        actual_r = round(float(actual), 3)
        if r["status"] == "backfilled" and pd.notna(prec) and abs(float(prec) - actual_r) < 1e-9:
            continue
        if r["status"] == "backfilled" and pd.notna(prec) and abs(float(prec) - actual_r) >= 1e-9:
            revisions.append({"changed_at": now, "prediction_id": r["prediction_id"], "valuation_date": r["valuation_date"],
                              "field": "actual_ret_pct", "old": prec, "new": actual_r,
                              "reason": "官方净值更正或数据源更新"})
        df.at[i, "status"] = "backfilled"
        df.at[i, "actual_ret_pct"] = actual_r
        df.at[i, "actual_nav"] = round(actual_nav, 4) if actual_nav is not None else np.nan
        df.at[i, "label_available_at"] = r.get("label_available_at") if (isinstance(r.get("label_available_at"), str) and r.get("label_available_at")) else now
        for col, src in err_map:
            if pd.notna(r.get(src)):
                df.at[i, col] = round(float(r[src]) - actual, 3)
        if r["source"] == "live":
            df.at[i, "note"] = "已按目标日回填（官方 NAV）"
        filled.append({"valuation_date": r["valuation_date"], "prediction_id": r["prediction_id"],
                       "actual": actual_r, "m5_ensemble": r.get("m5_ensemble"),
                       "g4_calib": r.get("g4_calib"), "err_m5": df.at[i, "err_m5_pct"],
                       "err_g4": df.at[i, "err_g4_pct"]})
    if filled or revisions:
        save(df)
    if revisions:
        rev = pd.DataFrame(revisions)
        if REVISIONS.exists():
            rev = pd.concat([pd.read_csv(REVISIONS), rev], ignore_index=True)
        rev.to_csv(REVISIONS, index=False)
    if verbose:
        pend = df[df["status"] == "pending"]
        print(f"[ledger] 回填 {len(filled)} 条；待回填 {len(pend)} 条" + (f"：{','.join(pend['valuation_date'].astype(str))}" if len(pend) else ""))
    return filled


def init(verbose: bool = True) -> Dict:
    n_live = seed_from_live_log()
    n_rep = seed_replay()
    filled = learn_labels(verbose=False)
    if verbose:
        df = load()
        print(f"[ledger] init 完成：新增 live {n_live} 条、replay {n_rep} 条、回填 {len(filled)} 条；共 {len(df)} 条，待回填 {int((df['status']=='pending').sum())} 条")
    return {"live_added": n_live, "replay_added": n_rep, "filled": len(filled)}


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    sub.add_parser("learn")
    sub.add_parser("status")
    a = ap.parse_args()
    if a.cmd == "init":
        init()
    elif a.cmd == "learn":
        learn_labels(verbose=True)
    else:
        df = load()
        if df.empty:
            print("ledger empty")
            return
        print(df.groupby(["source", "status"]).size().to_string())
        cols = [c for c in ["valuation_date", "source", "m5_ensemble", "pred_main", "conf_level", "actual_ret_pct", "err_m5_pct", "err_main_pct", "status"] if c in df.columns]
        print("\n最近 5 条：")
        print(df.tail(5)[cols].to_string(index=False))


if __name__ == "__main__":
    main()
