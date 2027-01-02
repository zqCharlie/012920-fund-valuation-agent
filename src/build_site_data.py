# -*- coding: utf-8 -*-
"""
build_site_data.py — 从 data/ output/ knowledge/ 汇总站点所需的全部数据 → site/site_data.json

用法：python src/build_site_data.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from fundcore.data_contracts import load_fee_schedule, load_model_panel, load_nav, load_security_master

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from models import (DATA, FEE_ANNUAL, FACTORS, load_all, market_of, price_panel)  # noqa: E402
from daily_agent import build_live_feature_row  # noqa: E402

ROOT = HERE.parent
OUT = ROOT / "output"
SITE = ROOT / "site"
SITE.mkdir(exist_ok=True)


def atomic_write_text(path: Path, text: str) -> None:
    """V0.9.0：站点数据原子写，避免发布/定时任务读到半截 JSON。"""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


FACT_NAMES = ["SOX", "NDX", "HSTECH", "CSI800", "CYB", "USD", "HKD", "CBOND"]
FACT_COLS = ["r_SOX", "r_NDX", "r_HSTECH", "r_CSI800", "r_CYB", "fx_usd", "fx_hkd", "r_CBOND"]
BETA_COLS = FACT_COLS + ["m2_signal"]


def rnd(x, n=3):
    if x is None:
        return None
    try:
        v = float(x)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return None
    if not np.isfinite(v):
        return None
    return round(v, n)


def m2_details(feat_ext: pd.DataFrame, ev: pd.DataFrame, top: pd.DataFrame):
    """逐日计算 M2 前十大持仓明细（权重/收益/贡献），返回 dict:date -> detail。"""
    dates = pd.DatetimeIndex(feat_ext["date"])
    n = len(dates)
    nav = feat_ext["nav"].to_numpy(float)
    codes = sorted(top["code"].str.strip().unique())
    px = price_panel(dates, codes)
    fx = pd.read_csv(DATA / "fx_mid.csv", parse_dates=["date"]).sort_values("date")
    fx_al = pd.merge_asof(pd.DataFrame({"date": dates}), fx, on="date", direction="backward")
    fx_usd = fx_al["usd"].to_numpy(float)
    fx_hkd = fx_al["hkd"].to_numpy(float)
    bench = feat_ext["bench_ret"].to_numpy(float)
    cb = feat_ext["r_CBOND"].to_numpy(float)
    eqbench = (bench - 0.15 * cb) / 0.85
    days = np.r_[np.nan, np.diff(dates.values).astype("timedelta64[D]").astype(float)]
    fee = FEE_ANNUAL * days / 365.0

    ev = ev.dropna(subset=["pub_date"]).sort_values("pub_date").reset_index(drop=True)
    out = {}
    for k, row in ev.iterrows():
        pub = row["pub_date"]
        start = int(np.searchsorted(dates.values, np.datetime64(pub), side="right"))
        end = n if k + 1 >= len(ev) else int(np.searchsorted(dates.values, np.datetime64(ev.loc[k + 1, "pub_date"]), side="right"))
        if start >= end or start == 0:
            continue
        T = row["report_date"]
        iT = int(np.searchsorted(dates.values, np.datetime64(T), side="right")) - 1
        eq = float(row["equity_pct"])
        if iT < 0 or not np.isfinite(eq):
            continue
        snap = top[top["report_date"] == T].head(10)
        series = []
        for _, h in snap.iterrows():
            code = str(h["code"]).strip()
            if code not in px:
                continue
            fxs = np.ones(n) if market_of(code) == "A" else (fx_hkd if market_of(code) == "HK" else fx_usd)
            p = px[code] * fxs
            if not np.isfinite(p[iT]) or p[iT] <= 0:
                continue
            series.append((code, str(h["name"]), float(h["weight"]), p / p[iT]))
        if not series:
            continue
        for i in range(max(start, 1), end):
            nav_ratio_prev = nav[i - 1] / nav[iT] if nav[iT] > 0 else np.nan
            if not np.isfinite(nav_ratio_prev) or nav_ratio_prev <= 0:
                continue
            wts, wsum = [], 0.0
            for code, name, w0, rel in series:
                rp = rel[i - 1]
                if not np.isfinite(rp):
                    wts.append(0.0)
                    continue
                w = w0 * rp / nav_ratio_prev
                wts.append(w); wsum += w
            if wsum <= 0:
                continue
            scale = eq / wsum if wsum > eq else 1.0
            wsum_scaled = wsum * scale
            resid = max(eq - wsum_scaled, 0.0)
            top_rows = []
            for (code, name, w0, rel), w in zip(series, wts):
                if w <= 0 or not np.isfinite(rel[i]) or not np.isfinite(rel[i - 1]) or rel[i - 1] <= 0:
                    continue
                rr = rel[i] / rel[i - 1] - 1.0
                top_rows.append({"code": code, "name": name, "w": rnd(w * scale * 100, 2), "r": rnd(rr * 100, 2), "c": rnd(w * scale * rr * 100, 3)})
            out[dates[i]] = {"top": top_rows, "resid_w": rnd(resid * 100, 2), "resid_r": rnd(eqbench[i] * 100, 2),
                             "resid_c": rnd(resid * eqbench[i] * 100, 3), "fee": rnd(fee[i] * 100, 4)}
    return out


def rolling_alpha(f2: pd.DataFrame, i: int, beta: np.ndarray, m2sig: np.ndarray, window: int = 60):
    """复现 M4 在 i 日的截距 α（窗口 [i-60, i-1]，去均值后 β）。"""
    X = f2[FACTORS].to_numpy(float)
    y = f2["ret"].to_numpy(float)
    Xa = np.column_stack([X, m2sig])
    lo = max(0, i - window)
    xs, ys = Xa[lo:i], y[lo:i]
    ok = np.isfinite(ys) & np.isfinite(xs).all(axis=1)
    xm = xs[ok].mean(0); ym = ys[ok].mean()
    return float(ym - xm @ beta)


def main():
    feat, ev, top = load_all()
    panel = load_model_panel(DATA / "model_panel.csv", parse_dates=True).set_index("date")
    weights = pd.read_csv(DATA / "m5_expert_weights.csv", parse_dates=["date"]).set_index("date")
    betas4 = pd.read_csv(DATA / "m4_betas.csv", parse_dates=["date"]).set_index("date")
    live_rec = json.loads((OUT / "live_predictions.jsonl").read_text(encoding="utf-8").strip().splitlines()[-1])
    fresh = json.loads((OUT / "data_freshness.json").read_text(encoding="utf-8")) if (OUT / "data_freshness.json").exists() else {}
    led = pd.read_csv(OUT / "predictions_ledger.csv", dtype={"prediction_id": str, "snapshot_id": str}) if (OUT / "predictions_ledger.csv").exists() else pd.DataFrame()
    disc = pd.read_csv(DATA / "disclosure_events.csv") if (DATA / "disclosure_events.csv").exists() else pd.DataFrame()
    nav_status = json.loads((OUT / "nav_status.json").read_text(encoding="utf-8")) if (OUT / "nav_status.json").exists() else {}
    # D1 台账最新 live 行：净值回填状态/实际值/误差的单一事实源（页面所有“待验证/已回填”都据此渲染）
    _live_status = "pending"; _live_actual = _live_actual_nav = _live_err_g4 = _live_err_main = None; _live_label_at = ""
    if len(led):
        _ll = led[led["source"] == "live"].copy()
        if len(_ll):
            _ll["valuation_date"] = pd.to_datetime(_ll["valuation_date"]).dt.strftime("%Y-%m-%d")
            _lr = _ll.sort_values("valuation_date").iloc[-1]
            if str(_lr["valuation_date"]) == str(live_rec["target_nav_date"]):
                _live_status = str(_lr.get("status", "pending"))
                if _live_status == "backfilled":
                    _live_actual = rnd(_lr.get("actual_ret_pct"), 3)
                    _live_actual_nav = rnd(_lr.get("actual_nav"), 4)
                    _live_err_g4 = rnd(_lr.get("err_g4_pct"), 3)
                    _live_err_main = rnd(_lr.get("err_main_pct"), 3)
                    _live_label_at = "" if pd.isna(_lr.get("label_available_at")) else str(_lr.get("label_available_at"))
    profile = json.loads((ROOT / "knowledge" / "fund_profile.json").read_text(encoding="utf-8"))
    events = pd.read_csv(ROOT / "knowledge" / "events.csv", dtype=str)

    # ---------- 1) 净值 / 基准
    nav = feat["nav"].to_numpy(float)
    ret = feat["ret"].to_numpy(float) * 100
    bench_cum = (1 + feat["bench_ret"].fillna(0)).cumprod().to_numpy(float)
    series = {
        "dates": feat["date"].dt.strftime("%Y-%m-%d").tolist(),
        "nav": [rnd(v, 4) for v in nav],
        "ret": [rnd(v, 2) for v in ret],
        "bench": [rnd(v, 3) for v in bench_cum],
        "benchRet": [rnd(v * 100 if np.isfinite(v) else None, 2) for v in feat["bench_ret"].to_numpy(float)],
    }

    # ---------- 2) 模型面板（公共样本）
    need = ["y", "m1_bench", "m2_hold", "m3_factor", "m4_aug", "m5_ensemble"]
    p = panel.dropna(subset=need).copy()
    p = p.join(weights, how="left")
    p = p.join(betas4, how="left", rsuffix="_b")
    p[["e_m2", "e_aug30", "e_aug60", "e_aug120"]] = p[["e_m2", "e_aug30", "e_aug60", "e_aug120"]].ffill()
    for c in BETA_COLS:
        p[c] = p[c].ffill()
    p = p.dropna(subset=["e_m2"])
    weights_start = int(np.argmax((p["e_m2"].to_numpy() < 95) & (p["e_aug30"].notna().to_numpy())))
    panel_out = {
        "dates": p.index.strftime("%Y-%m-%d").tolist(),
        "y": [rnd(v, 2) for v in p["y"]],
        "models": {
            "m1": [rnd(v, 2) for v in p["m1_bench"]],
            "m2": [rnd(v, 2) for v in p["m2_hold"]],
            "m3": [rnd(v, 2) for v in p["m3_factor"]],
            "m4": [rnd(v, 2) for v in p["m4_aug"]],
            "m5": [rnd(v, 2) for v in p["m5_ensemble"]],
        },
        "windows": {
            "w30": [rnd(v, 2) for v in p["m4_aug_w30"]],
            "w60": [rnd(v, 2) for v in p["m4_aug_w60"]],
            "w120": [rnd(v, 2) for v in p["m4_aug_w120"]],
        },
        "topW": [rnd(v * 100, 1) for v in p["m2_top_w"]],
        "residW": [rnd(v * 100, 1) for v in p["m2_resid_w"]],
    }
    weights_out = {
        "start": weights_start,
        "e_m2": [rnd(v * 100, 1) for v in p["e_m2"]],
        "e_aug30": [rnd(v * 100, 1) for v in p["e_aug30"]],
        "e_aug60": [rnd(v * 100, 1) for v in p["e_aug60"]],
        "e_aug120": [rnd(v * 100, 1) for v in p["e_aug120"]],
    }
    betas_out = {
        "cols": BETA_COLS,
        "rows": [[rnd(p[c].iloc[i], 2) for c in BETA_COLS] for i in range(len(p))],
    }

    # ---------- 3) 因子序列（全量，供分位数/20日累计）
    factors_out = {
        "names": FACT_NAMES,
        "rows": [[rnd(feat[c].iloc[i] * 100, 2) for c in FACT_COLS] for i in range(len(feat))],
        "dates": feat["date"].dt.strftime("%Y-%m-%d").tolist(),
    }

    # ---------- 4) 扩展一行（实时 12-30）并计算归因明细
    _tgt_live = pd.Timestamp(live_rec["target_nav_date"])
    _live_in_feat = _tgt_live <= feat["date"].max()
    if _live_in_feat:
        live_row = feat.loc[feat["date"] == _tgt_live].iloc[-1]
        f2 = feat.copy()
    else:
        live_row = build_live_feature_row(live_rec["target_nav_date"])
        f2 = pd.concat([feat, pd.DataFrame([live_row])], ignore_index=True)
    f2["date"] = pd.to_datetime(f2["date"])
    for c in [c for c in feat.columns if c != "date"]:
        f2[c] = pd.to_numeric(f2[c], errors="coerce")
    # 用扩展数据重算一遍专家（M4 M5）预测，供 live 的 m4w/权重
    from models import build_model_panel  # 局部导入避免循环
    ext = build_model_panel(f2, ev, top)
    ext_panel = ext["panel"]  # last row = live date
    live_row_panel = ext_panel.iloc[-1]
    live_beta = ext["m4_beta"].iloc[-1].to_numpy(float)
    live_w = ext["m5_weights"].iloc[-1].to_numpy(float)

    m2d = m2_details(f2, ev, top)
    dates_ext = pd.DatetimeIndex(f2["date"])
    m2_sig = np.full(len(f2), np.nan)
    # M2 序列（含 live）：由 m2_details 汇总
    for i, d in enumerate(dates_ext):
        if d in m2d:
            det = m2d[d]
            tot = sum(t["c"] for t in det["top"]) + det["resid_c"] - det["fee"]
            m2_sig[i] = tot / 100.0

    # 归因区间：最近 60 个交易日 + live
    attr_dates = list(p.index[-60:]) + ([] if _live_in_feat else [dates_ext[-1]])
    attr_items = []
    X2 = f2[FACTORS].to_numpy(float)
    for d in attr_dates:
        i = dates_ext.get_loc(d)
        d = pd.Timestamp(d)
        det = m2d.get(d)
        if det is None:
            continue
        beta = (ext["m4_beta"].loc[d] if d in ext["m4_beta"].index else None)
        if beta is None:
            beta = betas4.loc[d]
        beta = np.asarray(beta, dtype=float)
        alpha = rolling_alpha(f2, i, beta, m2_sig)
        x = X2[i]
        contrib = {FACT_NAMES[k]: rnd(beta[k] * x[k] * 100, 3) for k in range(8)}
        contrib["m2sig"] = rnd(beta[8] * m2_sig[i] * 100, 3)
        contrib["alpha"] = rnd(alpha * 100, 3)
        if d == dates_ext[-1]:
            # 目标日官方净值已回填时，归因区直接显示实际收益（不要把已回填日再标成未披露）
            y = _live_actual if (_live_status == "backfilled" and str(live_rec["target_nav_date"]) == d.strftime("%Y-%m-%d")) else None
            m = {"m1": live_row_panel["m1_bench"], "m2": live_row_panel["m2_hold"], "m3": live_row_panel["m3_factor"],
                 "m4": live_row_panel["m4_aug"], "w30": live_row_panel["m4_aug_w30"], "w60": live_row_panel["m4_aug_w60"],
                 "w120": live_row_panel["m4_aug_w120"], "m5": live_row_panel["m5_ensemble"]}
            wrow = np.asarray(live_w, dtype=float) * 100
        else:
            y = float(panel.loc[d, "y"]) if d in panel.index else None
            m = {"m1": panel.loc[d, "m1_bench"], "m2": panel.loc[d, "m2_hold"], "m3": panel.loc[d, "m3_factor"],
                 "m4": panel.loc[d, "m4_aug"], "w30": panel.loc[d, "m4_aug_w30"], "w60": panel.loc[d, "m4_aug_w60"],
                 "w120": panel.loc[d, "m4_aug_w120"], "m5": panel.loc[d, "m5_ensemble"]}
            wrow = p.loc[d, ["e_m2", "e_aug30", "e_aug60", "e_aug120"]].to_numpy(float) * 100
        attr_items.append({
            "d": d.strftime("%Y-%m-%d"),
            "y": rnd(y, 3),
            "m": {k: rnd(v, 2) for k, v in m.items()},
            "x": [rnd(v * 100, 2) for v in x],
            "c": {k: rnd(v, 2) for k, v in contrib.items()},
            "top": det["top"],
            "resid": {"w": det["resid_w"], "r": det["resid_r"], "c": det["resid_c"]},
            "fee": det["fee"],
            "w": [rnd(v, 1) for v in wrow],
            "beta": [rnd(v, 2) for v in beta],
        })

    # ---------- 5) 基金档案
    q = pd.read_csv(DATA / "report_events.csv", parse_dates=["report_date", "pub_date"])
    nav_s = pd.Series(nav, index=feat["date"])
    quarters = []
    for _, row in q.iterrows():
        rd = row["report_date"]
        qrec = {
            "q": f"{rd.year}Q{(rd.month - 1) // 3 + 1}",
            "report_date": rd.strftime("%Y-%m-%d"),
            "pub_date": row["pub_date"].strftime("%Y-%m-%d"),
            "equity": rnd(row["equity_pct"] * 100 if pd.notna(row["equity_pct"]) else None, 1),
            "top10": rnd(row["top10_weight"] * 100 if pd.notna(row["top10_weight"]) else None, 1),
            "assets": rnd(row["net_assets_yi"], 2),
            "nav": rnd(nav_s.loc[:rd].iloc[-1], 4) if len(nav_s.loc[:rd]) else None,
        }
        if rd == pd.Timestamp("2026-09-30"):
            # 以 2026Q3 报告正文口径为准（前十大含港股 03308 0.22%）
            qrec.update({"equity": 88.32, "top10": 45.02, "assets": 96.44, "pub_date": "2026-10-27"})
        quarters.append(qrec)
    t10 = top[top["report_date"] == pd.Timestamp("2026-09-30")].head(10)
    top10_q3 = [{"code": str(r["code"]).strip(), "name": str(r["name"]), "w": rnd(r["weight"] * 100, 2),
                 "market": {"A": "深/沪", "HK": "港", "US": "美"}[market_of(str(r["code"]))]} for _, r in t10.iterrows()]

    q3 = profile["q3_2026"]
    alloc = {
        "assets": [{"name": k, "v": v} for k, v in [
            ("普通股", q3["allocation_of_total_assets"]["common_stock"]),
            ("存托凭证", q3["allocation_of_total_assets"]["depositary_receipts"]),
            ("基金投资", q3["allocation_of_total_assets"]["fund_investment"]),
            ("银行存款及备付金", q3["allocation_of_total_assets"]["cash_and_settlement"]),
            ("其他", q3["allocation_of_total_assets"]["other"]),
        ]],
        "region": [{"name": k, "v": v} for k, v in q3["region_of_nav"].items()],
        "industry": [{"name": k, "v": v} for k, v in q3["industry_of_nav"].items()],
        "nav_pct": q3["allocation_of_nav"]["equity_total"],
    }

    fund = {
        "profile": profile,
        "quarters": quarters,
        "top10_q3": top10_q3,
        "alloc": alloc,
        "events": events.fillna("").to_dict(orient="records"),
    }
    # V0.6.0：七类资产桥（14 期，缺失项轧差估计标注）+ 行业表
    if (DATA / "asset_bridge.csv").exists():
        ab = pd.read_csv(DATA / "asset_bridge.csv")
        ab_out = []
        for d, g in ab.groupby("report_date"):
            ab_out.append({"d": str(d), "items": [[str(r["item"]), rnd(r["pct_total"], 2),
                                                     bool(r["is_estimate"]) if not pd.isna(r["is_estimate"]) else False]
                                                    for _, r in g.iterrows()],
                           "total": rnd(float(g["pct_total"].sum()), 2),
                           "src": str(g["source"].iloc[0]) if "source" in g else ""})
        fund["asset_bridge"] = ab_out
    if (DATA / "holdings_sector.csv").exists():
        hs = pd.read_csv(DATA / "holdings_sector.csv")
        fund["holdings_sector"] = hs.to_dict(orient="records")

    learn = pd.read_csv(OUT / "agent_learning_log.csv")
    learn_out = [{"date": str(r["date"]), "nav": rnd(r["nav"], 4), "y": rnd(r["y_actual_pct"], 3), "m5": rnd(r["m5_pred_pct"], 3),
                  "err": rnd(r["m5_err_pct"], 3), "m4err": rnd(r["m4_err_pct"], 3), "m2err": rnd(r["m2_err_pct"], 3),
                  "ewma": rnd(r["err_ewma_m5"], 3), "note": str(r["note"])} for _, r in learn.iterrows()]

    # D1 预测台账（按日期倒序，供 W6 台账表展示）
    ledger_out = []
    if len(led):
        ld = led.copy()
        ld["valuation_date"] = pd.to_datetime(ld["valuation_date"]).dt.strftime("%Y-%m-%d")
        ld = ld.sort_values(["valuation_date", "source"], ascending=[False, True])
        for _, r in ld.iterrows():
            ledger_out.append({
                "id": str(r.get("prediction_id", "")), "d": str(r["valuation_date"]), "src": str(r.get("source", "")),
                "created": "" if pd.isna(r.get("created_at")) else str(r.get("created_at")),
                "snap": "" if pd.isna(r.get("snapshot_id")) else str(r.get("snapshot_id")),
                "anchor": rnd(r.get("anchor_nav"), 4), "anchor_d": "" if pd.isna(r.get("anchor_nav_date")) else str(r.get("anchor_nav_date")),
                "m1": rnd(r.get("m1_bench"), 3), "m2": rnd(r.get("m2_hold"), 3), "m3": rnd(r.get("m3_factor"), 3),
                "m4": rnd(r.get("m4_aug"), 3), "m5": rnd(r.get("m5_ensemble"), 3),
                "status": str(r.get("status", "")), "actual": rnd(r.get("actual_ret_pct"), 3),
                "nav": rnd(r.get("actual_nav"), 4), "label_at": "" if pd.isna(r.get("label_available_at")) else str(r.get("label_available_at")),
                "err5": rnd(r.get("err_m5_pct"), 3), "note": "" if pd.isna(r.get("note")) else str(r.get("note")),
                # V0.6.0 新口径列（45 列台账）
                "ver": "" if pd.isna(r.get("model_version")) else str(r.get("model_version")),
                "g3": rnd(r.get("g3_core"), 3), "g4": rnd(r.get("g4_calib"), 3), "g5": rnd(r.get("g5_ridge"), 3),
                "pred": rnd(r.get("pred_main"), 3),
                "lo80": rnd(r.get("main_lo80"), 3), "hi80": rnd(r.get("main_hi80"), 3),
                "lo95": rnd(r.get("main_lo95"), 3), "hi95": rnd(r.get("main_hi95"), 3),
                "conf": "" if pd.isna(r.get("conf_level")) else str(r.get("conf_level")),
                "asof": "" if pd.isna(r.get("snapshot_asof")) else str(r.get("snapshot_asof")),
                "wcov": rnd(r.get("weights_covered"), 2),
                "alpha": rnd(r.get("g4_alpha"), 4), "beta": rnd(r.get("g4_beta_core"), 4),
                "errg4": rnd(r.get("err_g4_pct"), 3), "errg3": rnd(r.get("err_g3_pct"), 3), "errg5": rnd(r.get("err_g5_pct"), 3),
            })
    n_pend = int(sum(1 for x in ledger_out if x["status"] == "pending"))
    n_bf = int(sum(1 for x in ledger_out if x["status"] == "backfilled"))
    pend_dates = [x["d"] for x in ledger_out if x["status"] == "pending"]
    live_out = {
        "learning": learn_out,
        "target": live_rec["target_nav_date"],
        "valuation_date": live_rec["target_nav_date"],
        "status": _live_status,
        "verified": _live_status == "backfilled",
        "actual_ret_pct": _live_actual,
        "actual_nav": _live_actual_nav,
        "err_g4_pct": _live_err_g4,
        "err_main_pct": _live_err_main,
        "label_available_at": _live_label_at,
        "generated_at": live_rec.get("generated_at"),
        "predictions": live_rec["predictions_pct"],
        "weights": live_rec["m5_expert_weights_used"],
        "snapshot_id": live_rec.get("snapshot_id") or fresh.get("snapshot_id"),
        "generated_note": (
            f"{str(live_rec.get('generated_at',''))[5:16].replace('T',' ')} 生成（{live_rec['target_nav_date'][5:]} 因子已齐；官方净值已回填 {_live_actual_nav} / {_live_actual:+.2f}%）"
            if (_live_status == "backfilled" and _live_actual is not None)
            else f"{str(live_rec.get('generated_at',''))[5:16].replace('T',' ')} 生成（{live_rec['target_nav_date'][5:]} 因子已齐，官方净值未披露）"
        ),
        "ledger": ledger_out,
        "ledger_summary": {"n": len(ledger_out), "backfilled": n_bf, "pending": n_pend, "pending_dates": pend_dates},
    }
    # V0.6.0：主推 G4 实时输出（闭合归因、区间/置信、版本、持仓贡献、数据门控）
    _g4 = live_rec.get("g4_calib_pct", live_rec.get("g4_calib"))
    live_out.update({
        "champion": "G4 两段式滚动校准（W=20, LAG=2）",
        "model_version": live_rec.get("model_version", "G4-v1"),
        "engine_version": live_rec.get("engine_version", "v2-V0.6.0"),
        "anchor": {"nav_date": live_rec.get("anchor_nav_date"), "nav": live_rec.get("anchor_nav")},
        "g_series": {"g3": live_rec.get("g3_core_pct"), "g4": _g4, "g5": live_rec.get("g5_ridge_pct")},
        "g4_coef": live_rec.get("g4_coef"),
        "g4_contrib_pct": live_rec.get("g4_contrib_pct"),
        "g4_closure_check": live_rec.get("g4_closure_check"),
        "g4_contrib_sum": live_rec.get("g4_contrib_sum"),
        "comps_pct": live_rec.get("comps_pct"),
        "top_contrib": live_rec.get("top_contrib"),
        "fee_pct": live_rec.get("fee_pct"),
        "snapshot_asof": live_rec.get("snapshot_asof"),
        "weights_covered": live_rec.get("weights_covered"),
        "g7": live_rec.get("g7") or {"interval_80": live_rec.get("interval_80"), "interval_95": live_rec.get("interval_95"),
                                     "confidence": live_rec.get("confidence"), "method": live_rec.get("g7_method")},
        "signal_legend": "研究口径估算，非官方净值。G3=全持仓核心；G4=滚动校准（主推）；G5=标准化岭（影子参照）。",
    })

    src_map = {x["key"]: x for x in fresh.get("sources", [])}
    meta = {
        "fund_code": "012920",
        "fund_short": "易方达全球成长精选混合（QDII）A",
        "nav_last_date": feat["date"].iloc[-1].strftime("%Y-%m-%d"),
        "nav_last": rnd(nav[-1], 4),
        "nav_last_ret": rnd(ret[-1], 2),
        "quotes_date": fresh.get("calendar_date", feat["date"].iloc[-1].strftime("%Y-%m-%d")),
        "live_date": live_rec["target_nav_date"],
        "benchmark_change": "2026-06-01",
        "dev_end": "2023-12-31",
        "oos_start": "2024-01-01",
        "oos_n": int(len(panel_out["dates"])),
        "oos_label": "历史滚动验证期",
        "snapshot": fresh.get("generated_at", "—"),
        "snapshot_id": fresh.get("snapshot_id", ""),
        "freshness_overall": fresh.get("overall", "info"),
        "live_status": _live_status,
        "freshness": fresh,
    }

    # 披露事件（D3）
    disc_out = []
    if len(disc):
        for _, r in disc.iterrows():
            disc_out.append({k: ("" if pd.isna(r.get(k)) else (bool(r.get(k)) if k == "has_stock_detail" else str(r.get(k))))
                             for k in ["event_id", "event_type", "report_period", "report_date", "pub_date", "effective_date", "has_stock_detail", "note"]})

    # ---------- 6) G 系列模型 / 公共样本 PK（V0.2.0）
    gn = {}
    gn_meta_path = OUT / "gn_pk_metrics.json"
    if gn_meta_path.exists():
        gm = json.loads(gn_meta_path.read_text(encoding="utf-8"))
        gn = {"sample": gm["sample"], "metrics": gm["metrics"], "by_year": gm["by_year"],
              "significance": gm["significance"], "sensitivity": gm["sensitivity"], "g5_factors": gm["g5_factors"]}
        pkd = pd.read_csv(OUT / "gn_pk_daily.csv")
        cols = {"m1_bench": "m1", "m2_hold": "m2", "m3_factor": "m3", "m4_aug": "m4", "m5_ensemble": "m5",
                "g3_core": "g3", "g4_calib": "g4", "g5_ridge": "g5"}
        gn["dates"] = pkd["date"].astype(str).tolist()
        gn["y"] = [rnd(v, 2) for v in pkd["y"]]
        gn["pred"] = {v: [rnd(x, 2) for x in pkd[k]] for k, v in cols.items()}
        # V0.8.0：若日更 live 预测已推进到新估值日（如美股收盘后 T+1 早间预测），
        # 以当日 live_prediction + EOD 桥接结果作为 GN.live，保证「上日收盘」主推卡/头部徽标
        # 与当天待披露行口径一致，而不是停留在上一交易日的 gn_pk live。
        _gl = dict(gm["live"])
        _lt = str(live_rec.get("target_nav_date") or "")
        if _lt and live_rec.get("g4_calib_pct") is not None and _lt != str(_gl.get("valuation_date") or ""):
            _gl.update({
                "valuation_date": _lt,
                "anchor_nav_date": live_rec.get("anchor_nav_date"), "anchor_nav": live_rec.get("anchor_nav"),
                "snapshot_asof": live_rec.get("snapshot_asof"), "snapshot_src": live_rec.get("snapshot_src"),
                "snapshot_published": live_rec.get("snapshot_published"),
                "snapshot_age_days": live_rec.get("snapshot_age_days"),
                "weights_covered": live_rec.get("weights_covered"),
                "g3_core_pct": live_rec.get("g3_core_pct"), "g4_calib_pct": live_rec.get("g4_calib_pct"),
                "g5_ridge_pct": live_rec.get("g5_ridge_pct"),
                "factor_returns_pct": live_rec.get("factor_returns_pct"),
                "fee_pct": live_rec.get("fee_pct"), "g4_coef": live_rec.get("g4_coef"),
                "g4_contrib_pct": live_rec.get("g4_contrib_pct"),
                "g4_contrib_sum": live_rec.get("g4_contrib_sum"),
                "g4_closure_check": live_rec.get("g4_closure_check"),
                "g5_coef_std": live_rec.get("g5_coef_std"),
                "comps_pct": live_rec.get("comps_pct"), "top_contrib": live_rec.get("top_contrib"),
                "est_nav_g4": live_rec.get("est_nav_g4"), "est_nav_g5": live_rec.get("est_nav_g5"),
            })
        # 无论目标日是否推进，都以最新 live 记录的 G7 块为唯一区间/置信来源；缺失不伪造
        _g7 = live_rec.get("g7") if (live_rec.get("g7") or {}).get("valuation_date") == _lt else None
        if _g7 and _g7.get("interval_80"):
            _gl.update({
                "g7": _g7,
                "interval_80": _g7.get("interval_80"), "interval_95": _g7.get("interval_95"),
                "interval80": round((_g7["interval_80"][1] - _g7["interval_80"][0]) / 2, 3),
                "interval95": round((_g7["interval_95"][1] - _g7["interval_95"][0]) / 2, 3) if _g7.get("interval_95") else None,
                "est_nav_80": _g7.get("est_nav_80"), "est_nav_95": _g7.get("est_nav_95"),
                "confidence": _g7.get("confidence"), "g7_method": _g7.get("method"),
            })
        else:
            for _k in ["confidence", "interval_80", "interval_95", "interval80", "interval95",
                       "est_nav_80", "est_nav_95", "g7"]:
                _gl.pop(_k, None)
            _gl["g7_method"] = "G7 未覆盖该估值日，区间不可用"
        gn["live"] = _gl
        gn["live"].update({"status": _live_status, "verified": _live_status == "backfilled",
                           "actual_ret_pct": _live_actual, "actual_nav": _live_actual_nav,
                           "err_g4_pct": _live_err_g4, "label_available_at": _live_label_at})
        # 最近 120 个交易日 |残差| 分位仅作诊断，不冒充 G7 主口径区间
        e = (pkd["g4_calib"] - pkd["y"]).abs().dropna()
        gn["live"]["resid_q80_120d"] = round(float(e.tail(120).quantile(0.80)), 3) if len(e) else None
        gn["live"]["est_nav"] = _gl.get("est_nav_g4") if _gl.get("est_nav_g4") is not None else gm["live"].get("est_nav_g4")
        # 与 WorkBuddy 独立复现差异（同方法复现核对）
        gn["repro"] = {"note": f"我方 G3/G4 按同一方法独立复现，{gm['sample']['start']}→{gm['sample']['end']} 共 {gm['sample']['n']} 日，与参考实现核心序列 MAE≈0.01pp"}

    # 经理研究层（MR1/MR4/MR5）
    mgr = {}
    for k, fn in [("master", "manager_master.json"), ("outlook", "manager_outlook.json"), ("style", "manager_style.json")]:
        if (DATA / fn).exists():
            mgr[k] = json.loads((DATA / fn).read_text(encoding="utf-8"))
    if "master" in mgr and "metadata_hashes" in mgr["master"]:
        mgr["master"]["metadata_hash_count"] = len(mgr["master"].pop("metadata_hashes"))
    # 全持仓 9 期：仅内联最新一期明细（2026-06-30），其余期只给汇总（W7 体积控制）
    hf = pd.read_csv(DATA / "holdings_full.csv", dtype={"code": str, "code_norm": str})
    hf = hf[hf["pct_nav"] > 0]
    hcs = pd.read_csv(DATA / "holdings_full_country.csv", dtype={"code": str}) if (DATA / "holdings_full_country.csv").exists() else pd.DataFrame()
    snaps = []
    for d, g in hf.groupby("report_date"):
        sub = g.sort_values("pct_nav", ascending=False)
        cty = sub.groupby("market")["pct_nav"].sum().round(2).to_dict()
        pc = sub["page_confirmed"].astype(str).str.lower().isin(["true", "1"]) if "page_confirmed" in sub.columns else pd.Series(False, index=sub.index)
        cf = sub["parse_confidence"].fillna("low").astype(str) if "parse_confidence" in sub.columns else pd.Series("low", index=sub.index)
        rec = {"asof": d, "n": int(len(sub)), "top5": [[str(r["code"]), str(r["name_cn"]), rnd(r["pct_nav"], 2)] for _, r in sub.head(5).iterrows()],
               "country": {str(k): float(v) for k, v in cty.items()},
               "page_confirmed": int(pc.sum()), "conf_high": int((cf == "high").sum()),
               "conf_medium": int((cf == "medium").sum()), "conf_low": int((cf == "low").sum()),
               "rows": ([[str(r["code"]), str(r["name_cn"]), str(r["country"]), rnd(r["pct_nav"], 2)] for _, r in sub.iterrows()]
                        if d == "2026-06-30" else None),
               "row_pages": ([[int(r["source_page"]) if pd.notna(r["source_page"]) else None,
                               (r["parse_confidence"] if pd.notna(r["parse_confidence"]) else "low"),
                               ("1" if str(r["page_confirmed"]).lower() in ("true", "1") else "0")]
                              for _, r in sub.iterrows()] if d == "2026-06-30" else None)}
        snaps.append(rec)
    snaps.sort(key=lambda x: x["asof"])
    fees = load_fee_schedule(DATA / "fee_schedule.csv").to_dict(orient="records") if (DATA / "fee_schedule.csv").exists() else []
    shares = pd.read_csv(DATA / "share_classes.csv").to_dict(orient="records") if (DATA / "share_classes.csv").exists() else []
    gn["snapshots"] = snaps
    gn["fees"] = fees
    gn["shares"] = shares
    gn["events"] = [{"asof": e["asof"], "src": e["src"], "published": e["published"], "eff": e["eff"], "n": len(e["weights"])}
                    for e in __import__("gn_models").EVENTS]
    gn["manager"] = mgr

    # ---------- 7) 治理层（V0.3.0）：G6/G7、监控告警、模型登记、lockbox、关键人事件、周度复盘
    gov = {}
    gp = OUT / "gn_governance.json"
    if gp.exists():
        gj = json.loads(gp.read_text(encoding="utf-8"))
        gov = {"g6": {k: gj["g6"][k] for k in ["metrics", "significance", "weights_last"] if k in gj["g6"]},
               "g7": gj["g7"],
               "monitor": {k: v for k, v in gj["monitor"].items() if k != "roll20_mae_hist"},
               "registry": gj["registry"], "lockbox": gj["lockbox"], "key_events": gj["key_events"]}
        if isinstance(gov.get("key_events"), dict):
            gov["key_events"]["events"] = sorted(gov["key_events"].get("events", []), key=lambda e: str(e.get("date", "")))
        # V0.6.0：公告检查/告警设置/审批与登记历史
        try:
            gov["alert_config"] = json.loads((DATA / "alert_config.json").read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            gov["alert_config"] = gj.get("alert_config")
        for fn, key, n in [("alert_log.csv", "alert_log", 10), ("approval_log.csv", "approval_log", 20),
                           ("model_registry_history.csv", "registry_history", 10)]:
            fp = OUT / fn
            if fp.exists():
                dfx = pd.read_csv(fp).fillna("")
                gov[key] = dfx.tail(n).to_dict(orient="records")
        # 合并到 gn.live 方便主推卡直接使用；仅在治理层 G7 明确覆盖同估值日时采用，否则不伪造区间
        g7l = gj["g7"]["live"]
        if str(g7l.get("valuation_date")) == str(gn["live"].get("valuation_date")) and g7l.get("interval_80"):
            gn["live"]["interval80"] = round(g7l["half_width_80"], 3)
            gn["live"]["interval95"] = round(g7l["half_width_95"], 3)
            gn["live"]["interval_80"] = g7l["interval_80"]
            gn["live"]["interval_95"] = g7l["interval_95"]
            gn["live"]["est_nav_80"] = g7l.get("est_nav_80")
            gn["live"]["est_nav_95"] = g7l.get("est_nav_95")
            gn["live"]["confidence"] = g7l["confidence"]
            gn["live"]["g7_method"] = g7l["method"]
            gn["live"]["g7"] = g7l
        else:
            for _k in ("interval80", "interval95", "interval_80", "interval_95", "est_nav_80", "est_nav_95", "confidence"):
                gn["live"].pop(_k, None)
            gn["live"]["g7_method"] = "G7 未覆盖该估值日，区间不可用"
        gn["gov"] = gov
        wr = OUT / "weekly_review_20261231.md"
        if wr.exists():
            gov["weekly_review"] = wr.read_text(encoding="utf-8")


    # ---------- 8) V0.4.0：MR2 同门风格 / MR3 同门协同 / MR4 香港影子 / MR6 消融
    r4p = OUT / "r4_cohort_mr6.json"
    if r4p.exists():
        r4j = json.loads(r4p.read_text(encoding="utf-8"))
        mr2 = r4j["mr2_manager_style"]; mr3 = r4j["mr3_cohort"]; mr4 = r4j["mr4_hk_shadow"]; mr6 = r4j["mr6_ablation"]
        ovdf = pd.read_csv(DATA / "cohort_overlap.csv", dtype={"fund_code": str, "report_date": str})
        ov_series = []
        for rd, g in ovdf.groupby("report_date"):
            row = {"d": rd}
            for _, x in g.iterrows():
                row[x["fund_code"]] = {"n": int(x["shared_n"]), "w": float(x["shared_w_target"])}
            ov_series.append(row)
        ch = pd.read_csv(DATA / "cohort_holdings.csv", dtype={"fund_code": str, "code": str})
        latest_rd = ch["report_date"].max()
        chl = ch[ch["report_date"] == latest_rd]
        conv = {}
        for _, x in chl.iterrows():
            if x["norm"] not in conv:
                conv[x["norm"]] = {"code": x["code"], "name": x["name"], "funds": {}, "n": 0}
            conv[x["norm"]]["funds"][x["fund_code"]] = float(x["pct_nav"]); conv[x["norm"]]["n"] += 1
        conv_list = sorted([{"code": v["code"], "name": v["name"], "n": v["n"], "funds": v["funds"],
                             "avg_w": round(sum(v["funds"].values()) / len(v["funds"]), 2)} for v in conv.values()],
                           key=lambda z: (-z["n"], -z["avg_w"]))
        # 同门/香港表现对比（各份额本币，未换算）
        def _ret(path, start, end):
            d = pd.read_csv(path, dtype={"date": str}); d = d.dropna(subset=["nav"]).sort_values("date")
            e = d[d["date"] <= end]; b = d[d["date"] >= start]
            if not len(e) or not len(b):
                return None
            e0 = e.iloc[-1]; b0 = b.iloc[0]
            if e0["date"] <= b0["date"]:
                return None
            if (pd.Timestamp(b0["date"]) - pd.Timestamp(start)).days > 12:
                return None  # 成立晚于区间起点：不给跨期收益，避免把「成立以来」误标为「年初至今」
            return round((float(e0["nav"]) / float(b0["nav"]) - 1) * 100, 2)
        series_defs = [("012920", "易方达全球成长精选A（人民币）", DATA / "nav.csv"),
                       ("001513", "易方达信息产业混合A", DATA / "siblings" / "nav_001513.csv"),
                       ("010013", "易方达信息行业精选A", DATA / "siblings" / "nav_010013.csv"),
                       ("506002", "易方达科创板两年定开", DATA / "siblings" / "nav_506002.csv")]
        hk_rows = []
        hkf = sorted((DATA / "siblings").glob("nav_hk_61_USD_*.csv"))
        if hkf:
            hk_rows.append(("HK-M", "香港主基金 A 类累积(美元)", hkf[0]))
        ff = sorted((DATA / "siblings").glob("nav_hk_65_HKD_*.csv"))
        if ff and len(pd.read_csv(ff[0])) > 5:
            hk_rows.append(("HK-F", "香港联接基金 A 类累积(港元)", ff[0]))
        _nav_d = load_nav(DATA / "nav.csv").dropna(subset=["nav"])
        _perf_end = _nav_d["date"].max()
        _ytd_start = _perf_end[:4] + "-01-01"
        _one_year_start = (pd.Timestamp(_perf_end) - pd.DateOffset(years=1)).strftime("%Y-%m-%d")
        _hk_starts = []
        for _hfp in list((DATA / "siblings").glob("nav_hk_61_USD_*.csv")):
            try:
                _hd = pd.read_csv(_hfp, dtype={"date": str}).dropna(subset=["nav"])
                if len(_hd):
                    _hk_starts.append(_hd["date"].min())
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
                pass
        _hk_start = min(_hk_starts) if _hk_starts else "2026-08-03"
        perf_periods = [["ytd", f"{_perf_end[:4]} 年初至今"], ["1y", "近 1 年"], ["hk", f"{_hk_start} 起"]]
        perf_rows = []
        for code, nm, fp in series_defs + hk_rows:
            if not fp.exists():
                continue
            perf_rows.append({"code": code, "name": nm, "ytd": _ret(fp, _ytd_start, _perf_end),
                              "1y": _ret(fp, _one_year_start, _perf_end), "hk": _ret(fp, _hk_start, _perf_end)})
        hks = mr4["hk_shadow"]
        gn["r4"] = {
            "asof": r4j.get("generated_at"),
            "mr2": {"per_fund": [{"code": k, **{**v, "top_theme": v["top_theme"][:5]}} for k, v in mr2["per_fund"].items()],
                    "pairwise": mr2["pairwise_overlap"], "overlap_by_fund": mr2["overlap_with_012920"]["by_fund"],
                    "overlap_latest": [{"code": x["fund_code"], "n": x["shared_n"], "w": x["shared_w_target"],
                                        "names": ("" if not isinstance(x.get("shared_names"), str) else x["shared_names"].replace(";", "、"))}
                                       for x in mr2["overlap_with_012920"]["latest"]],
                    "periods": mr2["overlap_with_012920"]["periods"]},
            "mr3": {"latest_report": mr3["latest_report"], "conviction": conv_list[:12],
                    "coheld": [[x["code"], x["name"], round(x["weight"] * 100, 2), int(x["cohort_funds"])] for x in mr3["012920_top10_coheld"]],
                    "coheld_n": mr3["coheld_n"], "coheld_w": round(mr3["coheld_weight_share"] * 100, 1),
                    "overlap_series": ov_series},
            "mr4": {"fund": hks["fund"], "top10": hks["top10"], "region": hks["region"], "sector": hks["sector_top"],
                    "commentary": hks["commentary"], "overlap": hks["overlap"], "source": hks["source"],
                    "feeder": hks["feeder"], "performance": mr4["performance"], "feeder_perf": mr4.get("feeder")},
            "mr6": {"sample": mr6["sample"], "metrics": mr6["metrics"], "significance": mr6["significance"],
                    "by_year": mr6["by_year"], "sensitivity_W": mr6["sensitivity_W"], "verdict": mr6["verdict"],
                    "timing_note": mr6.get("timing_note", "")},
            "perf": {"periods": perf_periods, "rows": perf_rows},
        }

    # ---------- 9) V0.5.0：公告日 / 全持仓重叠 / 汇率折算 / 披露频率 / 剩余消融
    r5p = OUT / "r5_audit.json"
    if r5p.exists():
        r5j = json.loads(r5p.read_text(encoding="utf-8"))
        full26 = {}
        for fc, v in (r5j.get("cohort_full_overlap", {}).get("2026-06-30") or {}).items():
            full26[fc] = {k: v.get(k) for k in ["full_n", "shared_n", "shared_weight_in_012920_pct", "top10_shared_n", "top10_recall_of_full_overlap"]}
        trans = {}
        for fc, v in (r5j.get("transitions") or {}).items():
            trans[fc] = {"latest": v.get("latest"), "mean_turnover": v.get("mean_turnover")}
        cbias = {}
        for fc, v in (r5j.get("country_bias") or {}).items():
            cbias[fc] = {"latest": v.get("latest")}
        mr6r = {k: v for k, v in (r5j.get("mr6_r5") or {}).items() if k != "g3_dynamic_lambda"}
        if "g3_dynamic_lambda" in (r5j.get("mr6_r5") or {}):
            mr6r["g3_dynamic_lambda"] = {k: v for k, v in r5j["mr6_r5"]["g3_dynamic_lambda"].items() if k != "formula"}
        gn["r5"] = {"pit": r5j.get("pit"), "cohort_full_overlap": {"2026-06-30": full26},
                    "transitions": trans, "country_bias": cbias, "mr4_fx": r5j.get("mr4_fx"),
                    "disclosure_frequency": r5j.get("disclosure_frequency"), "mr6_r5": mr6r,
                    "mr7": {"share_class_ids": (r5j.get("mr7") or {}).get("share_class_ids")},
                    "freshness": r5j.get("freshness"), "pending": r5j.get("pending")}
        # 香港月报评论并入展望时间线（放在最后，页面按时间倒序展示）
        hk_item = (r5j.get("mr5") or {}).get("hk_item")
        if hk_item and "manager" in gn and "outlook" in gn["manager"]:
            reps = gn["manager"]["outlook"].get("reports", [])
            if not any(x.get("id") == hk_item["id"] for x in reps):
                reps.append(hk_item)

    # ---------- 10) V0.6.0：遗漏遗留项补齐汇总（数据质量/主数据/行情/交易成本/审计）
    r6 = {}
    try:
        sm = load_security_master(DATA / "security_master.csv").astype(str)
        r6["security_master"] = {
            "n": int(len(sm)), "by_market": sm["market"].value_counts().to_dict(),
            "by_exchange": sm["exchange"].value_counts().to_dict(),
            "updated_at": str(sm["updated_at"].max()) if "updated_at" in sm else "",
            "fields": list(sm.columns),
            "note": "多源合并（旧主数据/前十大/全持仓/同门/stocks/prices_v2/人工校正 285A）；无 UNKNOWN；交易所与币种规范化。"}
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        r6["security_master"] = {}
    try:
        ab = pd.read_csv(DATA / "asset_bridge.csv")
        hc = pd.read_csv(DATA / "holdings_full_checks.csv")
        r6["holdings"] = {
            "full_rows": int(len(hf)), "full_periods": int(hf["report_date"].nunique()),
            "page_confirmed": int(sum(x.get("page_confirmed", 0) for x in snaps)),
            "checks": hc.to_dict(orient="records"),
            "note": "页码仅 2025 年报/2026 中报有原文 txt 可定位；其余期如实标注为 medium/low（无原文页码）。"}
        r6["asset_bridge"] = {"periods": int(ab["report_date"].nunique()), "rows": int(len(ab)),
                              "estimated_cells": int(ab["is_estimate"].astype(str).str.lower().isin(["true", "1"]).sum()),
                              "note": "七类资产口径；季报缺失项以未解析差额轧差闭合并标记 is_estimate；含月末滚动估计表。"}
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        pass
    try:
        pa = pd.read_csv(DATA / "price_adjustments.csv")
        an = pd.read_csv(DATA / "price_anomalies.csv")
        fr = pd.read_csv(DATA / "price_freshness.csv", dtype=str)
        pm = pd.read_csv(DATA / "proxy_map.csv")
        cal = pd.read_csv(DATA / "market_calendar.csv", dtype=str)
        fx = json.loads((DATA / "fx_meta.json").read_text(encoding="utf-8"))
        r6["price"] = {
            "splits_n": int(len(pa)),
            "anomalies_n": int(len(an)),
            "freshness_n": int(len(fr)), "freshness_ok": int((fr["status"].astype(str).str.lower() == "ok").sum()),
            "calendar_start": str(cal["date"].min()), "calendar_end": str(cal["date"].max()),
            "fx_meta": fx, "proxy_map": pm.to_dict(orient="records")}
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        r6["price"] = {}
    r6["pending"] = (r5j.get("pending") if "r5j" in locals() else [])
    gn["r6"] = r6

    data = {"meta": meta, "series": series, "panel": panel_out, "weights": weights_out, "betas": betas_out,
            "factors": factors_out, "attr": attr_items, "fund": fund, "live": live_out, "disclosure": disc_out,
            "gn": gn, "nav_status": nav_status}

    json_str = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    atomic_write_text(SITE / "site_data.json", json_str)
    print("site_data.json:", f"{len(json_str)/1024:.0f} KB")
    print("panel dates:", panel_out["dates"][0], "→", panel_out["dates"][-1], "n=", len(panel_out["dates"]))
    print("attr dates:", attr_items[0]["d"], "→", attr_items[-1]["d"], "n=", len(attr_items))
    print("live:", attr_items[-1]["m"], "weights", attr_items[-1]["w"])


if __name__ == "__main__":
    main()
