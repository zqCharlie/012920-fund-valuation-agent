# -*- coding: utf-8 -*-
"""V3.3.2：按最新 model_panel 重算 539002/002891 回放台账（保留 live_freeze 等真实记录）。"""
from __future__ import annotations
import json
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def fmt(v, n):
    if v is None or pd.isna(v):
        return ""
    return f"{float(v):.{n}f}"


def refresh(code: str):
    lp = ROOT / "output" / "funds" / code / "predictions_ledger.csv"
    pp = ROOT / "data" / "funds" / code / "model_panel.csv"
    led = pd.read_csv(lp, dtype=str)
    pan = pd.read_csv(pp, dtype=str).set_index("date")
    champ = "M2" if code == "539002" else "G4"
    cols = list(led.columns)
    rep_mask = led.get("record_kind").fillna("") == "replay"
    template = led[rep_mask].iloc[0].to_dict() if rep_mask.any() else {}
    new_rows = []
    for _, old in led[rep_mask].iterrows():
        d = str(old["valuation_date"])
        if d not in pan.index:
            new_rows.append(old.to_dict()); continue
        p = pan.loc[d]
        g = lambda k: pd.to_numeric(p.get(k), errors="coerce")
        y = g("ret_pct")
        m1, m2, m3, m4, m5 = g("m1_pct"), g("m2_pct"), g("m3_pct"), g("m4_pct"), g("m5_pct")
        g3, g4, g5 = g("g3_pct"), g("g4_pct"), g("g5_pct")
        pm = g("pred_main_pct")
        row = dict(template)
        row.update({
            "prediction_id": f"REPLAY-{d}", "valuation_date": d, "created_at": d, "cutoff_at": d,
            "snapshot_id": "REPLAY", "source": "replay",
            "anchor_nav": "" if pd.isna(g("anchor_nav")) else str(p.get("anchor_nav")),
            "anchor_nav_date": str(p.get("anchor_date")) if pd.notna(p.get("anchor_date")) else "",
            "m1_bench": fmt(m1, 3), "m2_hold": fmt(m2, 3), "m3_factor": fmt(m3, 3),
            "m4_aug": fmt(m4, 3), "m5_ensemble": fmt(m5, 3),
            "status": "backfilled", "actual_ret_pct": fmt(y, 3),
            "actual_nav": "" if pd.isna(g("nav")) else str(p.get("nav")),
            "label_available_at": d,
            "err_m1_pct": fmt(m1 - y, 3), "err_m2_pct": fmt(m2 - y, 3),
            "err_m4_pct": fmt(m4 - y, 3), "err_m5_pct": fmt(m5 - y, 3),
            "note": "V3 历史回放（model_panel），用于展示台账结构与误差；非实时记录",
            "champion_model": champ, "model_version": f"V3-{champ}", "engine_version": "V3.0.0",
            "g3_core": fmt(g3, 3), "g4_calib": fmt(g4, 3), "g5_ridge": fmt(g5, 3), "pred_main": fmt(pm, 3),
            "snapshot_asof": str(p.get("snapshot_asof")) if pd.notna(p.get("snapshot_asof")) else "",
            "weights_covered": fmt(g("covered_weight_pct") if pd.notna(g("covered_weight_pct")) else g("weights_sum_pct"), 2),
            "fee_pct": fmt(g("fee_pct"), 4),
            "g4_alpha": fmt(g("g4_alpha"), 4), "g4_beta_core": fmt(g("g4_beta_core") if "g4_beta_core" in p else g("g4_beta"), 4),
            "err_g3_pct": fmt(g3 - y, 3), "err_g4_pct": fmt(g4 - y, 3), "err_g5_pct": fmt(g5 - y, 3),
            "err_main_pct": fmt(pm - y, 3), "record_kind": "replay",
        })
        new_rows.append(row)
    new_df = pd.DataFrame(new_rows, columns=cols)
    live = led[~rep_mask].copy()
    out = pd.concat([new_df, live], ignore_index=True)[cols]
    out.to_csv(lp, index=False)
    # 校验
    diffs = []
    for _, r in new_df.iterrows():
        p = pan.loc[r["valuation_date"]]
        for lk, pk in (("m1_bench","m1_pct"),("m2_hold","m2_pct"),("m3_factor","m3_pct"),("m4_aug","m4_pct"),
                       ("m5_ensemble","m5_pct"),("g3_core","g3_pct"),("g4_calib","g4_pct"),("g5_ridge","g5_pct"),("pred_main","pred_main_pct")):
            if r[lk] != "" and pd.notna(p.get(pk)):
                diffs.append(abs(float(r[lk]) - float(p[pk])))
    print(code, "replay", len(new_df), "live", len(live), "max_diff", round(max(diffs) if diffs else 0, 4))
    return len(new_df), len(live)


if __name__ == "__main__":
    for c in ("539002", "002891"):
        refresh(c)
