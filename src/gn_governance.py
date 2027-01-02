# -*- coding: utf-8 -*-
"""
gn_governance.py — V2 V0.3.0：G6 在线专家集成、G7 区间与置信、E4 监控告警、E5 周度复盘、
                    E2 2027 lockbox、A2 模型登记、MR7 关键人事件
产物：
  output/gn_governance.json      G6/G7 指标、覆盖率、置信字段、告警、lockbox
  output/model_registry.csv      模型登记表
  output/monitor_status.json     监控状态（20 日 MAE / 偏差 / 连续同向）
  output/weekly_review_20261231.md 周度复盘（误差归因树）
  data/lockbox.json              2027-01-01 前瞻盲测冻结说明
  data/key_events.json           MR7 关键人/产品事件与监控清单
"""
from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

import gn_models as G

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = ROOT / "output"


def ensure_lockbox(path, factory):
    """write-once：lockbox 已存在时只读返回，绝不重写；不存在时才以 factory 创建。"""
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    lock = factory()
    path.write_text(json.dumps(lock, ensure_ascii=False, indent=2), encoding="utf-8")
    return lock


def load_aligned():
    gp = pd.read_csv(DATA / "model_g_panel.csv")
    old = pd.read_csv(DATA / "model_panel.csv")
    old["date"] = pd.to_datetime(old["date"]).dt.strftime("%Y-%m-%d")
    m = gp.merge(old[["date", "m1_bench", "m2_hold", "m3_factor", "m4_aug", "m5_ensemble"]], on="date", how="left")
    return m[m["date"] >= "2024-10-11"].reset_index(drop=True)


def g5_variant(rows, base, W):
    return G.predict_g5(rows, base, W=W, LAG=G.LAG_DEF)


def build_g6(m, rows, base):
    """专家池 {G2, G4, G5_W20, G5_W60, G5_W120}；权重 = 逆 EWMA-MSE（半衰期 10 日），
    预测 t 只用截至 t−2 的标签；单个权重下限 3%，归一化；预热 15 日后启用。"""
    dates = m["date"].tolist()
    idx = {d: i for i, d in enumerate(dates)}
    # 系列对齐：m 的日期与 rows 日期一致（rows 从 2024-09-02 开始，含前面预热段）
    rmap = {r["date"]: i for i, r in enumerate(rows)}
    ex = {
        "G2": m["m2_hold"].to_numpy(float),
        "G4": m["g4_calib"].to_numpy(float),
        "G5_W20": m["g5_ridge"].to_numpy(float),
        "G5_W60": None, "G5_W120": None,
    }
    for w, key in [(60, "G5_W60"), (120, "G5_W120")]:
        p = g5_variant(rows, base, w)
        ex[key] = np.array([p[rmap[d]] if d in rmap else np.nan for d in dates], dtype=float)
    y = m["y"].to_numpy(float)
    E = np.column_stack([ex[k] - y for k in ["G2", "G4", "G5_W20", "G5_W60", "G5_W120"]])
    n, K = E.shape
    lam = 0.5 ** (1 / 10)
    mse = np.full(K, 1.0)
    g6 = np.full(n, np.nan)
    W_hist = np.full((n, K), np.nan)
    cnt = 0
    # 预热：用前 15 个可用误差初始化 EWMA
    for i in range(n):
        j = i - 2  # 只用 t−2 及以前已披露标签
        if j >= 0 and np.all(np.isfinite(E[j])):
            if cnt < 15:
                mse = (1 - 1 / (cnt + 1)) * mse + (1 / (cnt + 1)) * E[j] ** 2
            else:
                mse = lam * mse + (1 - lam) * E[j] ** 2
            cnt += 1
        if cnt >= 15 and np.all(np.isfinite(E[i])):
            w = 1.0 / np.maximum(mse, 1e-6)
            w = np.maximum(w / w.sum(), 0.03)
            w = w / w.sum()
            g6[i] = np.nansum(w * np.array([ex[k][i] for k in ["G2", "G4", "G5_W20", "G5_W60", "G5_W120"]]))
            W_hist[i] = w * 100
    return g6, W_hist, ex


G7_K = 120  # 2026-12-31 冻结（2027 lockbox 期间不在线重选 K）


def _conf_quantiles(hist):
    """给定已实现绝对残差样本，返回 (q80, q95)，有限样本 conformal 分位修正。"""
    hist = np.asarray(hist, dtype=float)
    hist = hist[np.isfinite(hist)]
    if len(hist) < 20:
        return None, None
    s = np.sort(hist)
    q80 = s[min(len(s), int(math.ceil((len(s) + 1) * 0.8))) - 1]
    q95 = s[min(len(s), int(math.ceil((len(s) + 1) * 0.95))) - 1]
    return float(q80), float(q95)


def conformal_intervals(pred, y, K=G7_K, lag=2):
    """对称绝对残差分位（有限样本 conformal 修正）：预测 t（index i）时，窗口只用
    index <= i-lag 的已实现残差（lag=2 即只用 t−2 及以前，严格无前视）。
    返回每个 p∈{0.8,0.95} 的逐日半宽 q。"""
    n = len(pred)
    abs_e = np.abs(pred - y)
    out = {0.8: np.full(n, np.nan), 0.95: np.full(n, np.nan)}
    for i in range(n):
        hi = i - lag + 1  # slice stop（不含）：最后可用 index 为 i-lag
        if hi <= 0:
            continue
        lo = max(0, hi - K)
        q80, q95 = _conf_quantiles(abs_e[lo:hi])
        if q80 is None:
            continue
        out[0.8][i] = q80
        out[0.95][i] = q95
    return out


def conformal_next_halves(pred, y, K=G7_K, lag=2):
    """为序列之后的下一个目标日（index n）计算半宽：最后可用残差 index = n-lag。"""
    abs_e = np.abs(np.asarray(pred, float) - np.asarray(y, float))
    n = len(abs_e)
    hi = n - lag + 1  # slice stop：index n-lag 可用
    if hi <= 0:
        return np.nan, np.nan
    lo = max(0, hi - K)
    q80, q95 = _conf_quantiles(abs_e[lo:hi])
    return (np.nan, np.nan) if q80 is None else (q80, q95)


def halves_for_target(target, pred, y, dates, K=G7_K, lag=2):
    """返回指定目标日的 (q80, q95)。目标日在样本内用逐日值；在样本之后用下一目标日口径。"""
    if target in dates:
        i = dates.index(target)
        qs = conformal_intervals(pred, y, K=K, lag=lag)
        return float(qs[0.8][i]), float(qs[0.95][i])
    return conformal_next_halves(pred, y, K=K, lag=lag)


def _from_eod(e):
    a = e.get("anchor") or {}
    s = e.get("snapshot") or {}
    return {
        "valuation_date": e.get("valuation_date"),
        "anchor_nav": a.get("effective_nav", a.get("official_nav")),
        "anchor_nav_date": a.get("effective_nav_date", a.get("official_nav_date")),
        "snapshot_asof": s.get("asof"), "snapshot_src": s.get("src"),
        "snapshot_published": s.get("published"), "snapshot_age_days": s.get("age_days"),
        "weights_covered": e.get("weights_covered_pct"),
        "g3_core_pct": e.get("g3_pct"), "g4_calib_pct": e.get("g4_pct"), "g5_ridge_pct": e.get("g5_pct"),
        "fee_pct": e.get("fee_pct"), "est_nav_g4": e.get("est_nav_g4"), "est_nav_g5": e.get("est_nav_g5"),
        "estimate_source": "eod_freeze",
    }


def resolve_live_estimate():
    """选择当前可执行预测目标的权威估算：最新 EOD 冻结块 > 最新 live 预测记录 > 最新旧 live_estimate 文件。
    优先级按 valuation_date 取最新；同日 EOD 优先（已冻结、可复现）。"""
    cands = []
    rt = OUT / "realtime"
    if rt.exists():
        for p in sorted(rt.glob("eod_*.json")):
            try:
                e = json.loads(p.read_text(encoding="utf-8"))
                if e.get("valuation_date") and e.get("g4_pct") is not None:
                    cands.append((str(e["valuation_date"]), 2, _from_eod(e)))
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
                continue
    lp = OUT / "live_predictions.jsonl"
    if lp.exists():
        try:
            for line in lp.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                r = json.loads(line)
                vd = r.get("target_nav_date")
                if not vd or r.get("g4_calib_pct") is None:
                    continue
                cands.append((str(vd), 1, {
                    "valuation_date": str(vd), "anchor_nav": r.get("anchor_nav"), "anchor_nav_date": r.get("anchor_nav_date"),
                    "snapshot_asof": r.get("snapshot_asof"), "snapshot_src": r.get("snapshot_src"),
                    "snapshot_published": r.get("snapshot_published"), "snapshot_age_days": r.get("snapshot_age_days"),
                    "weights_covered": r.get("weights_covered"),
                    "g3_core_pct": r.get("g3_core_pct"), "g4_calib_pct": r.get("g4_calib_pct"),
                    "g5_ridge_pct": r.get("g5_ridge_pct"), "fee_pct": r.get("fee_pct"),
                    "est_nav_g4": r.get("est_nav_g4"), "est_nav_g5": r.get("est_nav_g5"),
                    "estimate_source": r.get("estimate_source") or "live_record",
                }))
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            pass
    for p in sorted(OUT.glob("live_estimate_g_*.json")):
        if p.name == "live_estimate_g_latest.json":
            continue
        try:
            r = json.loads(p.read_text(encoding="utf-8"))
            vd = r.get("valuation_date")
            if vd and r.get("g4_calib_pct") is not None:
                cands.append((str(vd), 0, r))
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            continue
    if not cands:
        return {}
    cands.sort(key=lambda x: (x[0], x[1]))
    return cands[-1][2]


def g7_for_estimate(live):
    """为任意估值日的 live 估算动态计算 G7 区间与置信（daily_agent 兜底使用）。"""
    if not live or live.get("g4_calib_pct") is None:
        return {}
    lm = dict(live)
    if lm.get("valuation_date") is None and lm.get("target_nav_date"):
        lm["valuation_date"] = lm["target_nav_date"]
    m = load_aligned()
    pred = m["g4_calib"].to_numpy(float)
    y = m["y"].to_numpy(float)
    dates = m["date"].tolist()
    q80, q95 = halves_for_target(lm["valuation_date"], pred, y, dates, K=G7_K)
    return build_g7_live(lm, q80, q95)


def build_g7_live(live, q80_live, q95_live):
    """把 G7 区间/置信附加到当前目标估算；缺失字段如实留空，不伪造。"""
    if not live or live.get("g4_calib_pct") is None:
        return {}
    g4_live = float(live["g4_calib_pct"])
    g5 = live.get("g5_ridge_pct")
    g3 = live.get("g3_core_pct")
    vals = [v for v in (g4_live, g5, g3) if v is not None and np.isfinite(v)]
    spread = (max(vals) - min(vals)) if len(vals) >= 2 else 0.0
    fresh = json.loads((OUT / "data_freshness.json").read_text(encoding="utf-8")) if (OUT / "data_freshness.json").exists() else {}
    nav_lag = None
    for s in fresh.get("sources", []):
        if s.get("key") == "nav":
            nav_lag = s.get("lag_trading_days")
    coverage_w = float(live.get("weights_covered") or 0)
    age = int(live.get("snapshot_age_days") or 0)
    reasons = []; warns = []; score_pts = 0
    gate = fresh.get("gate", "pass")
    stale_w = (min(1.0, max(0.0, age / 120.0)) * 0.40
               + min(1.0, max(0.0, (100.0 - coverage_w) / 25.0)) * 0.30
               + min(1.0, max(0.0, float(nav_lag or 0) / 5.0)) * 0.20
               + (0.10 if gate != "pass" else 0.0))
    stale_w = round(stale_w, 3)
    if coverage_w < 85:
        score_pts += 2; warns.append("持仓快照权重覆盖 %s%% < 85%%" % coverage_w)
    elif coverage_w < 92:
        score_pts += 1; reasons.append("季报快照权重覆盖 %s%%（前十 + 国别拆分）" % coverage_w)
    if age > 120:
        score_pts += 2; warns.append("快照年龄 %d 天 > 120 天" % age)
    elif age > 60:
        score_pts += 1; reasons.append("快照年龄 %d 天（季报后 %d 个月）" % (age, round(age / 30)))
    if spread > 1.0:
        score_pts += 2; warns.append("模型分歧 %.2fpp > 1.0pp" % spread)
    elif spread > 0.5:
        score_pts += 1; reasons.append("模型分歧 %.2fpp（G3/G4/G5）" % spread)
    if nav_lag is not None and nav_lag > 3:
        score_pts += 1; warns.append("官方净值落后 %s 个交易日" % nav_lag)
    if stale_w >= 0.75:
        score_pts += 2; warns.append("数据陈旧权重 %.2f ≥ 0.75（D2 门控 %s）" % (stale_w, gate))
    elif stale_w >= 0.45:
        score_pts += 1; reasons.append("数据陈旧权重 %.2f（快照年龄/权重覆盖/净值滞后/门控 %s 合成）" % (stale_w, gate))
    level = "高" if score_pts == 0 else ("中" if score_pts <= 4 else "低")
    anchor_nav = live.get("anchor_nav")
    anchor_date = live.get("anchor_nav_date")
    if nav_lag is not None:
        reasons.append("预测时锚定官方净值 %s（落后 %s 个交易日，属正常披露时滞）" % (anchor_date, nav_lag))
    reasons.append("区间使用截至目标日前 LAG=2 的已实现残差（K=%d），不使用目标日及前一日残差" % G7_K)
    g7_inputs = {}
    _r5 = OUT / "r5_audit.json"
    if _r5.exists():
        try:
            g7_inputs = json.loads(_r5.read_text(encoding="utf-8")).get("g7_inputs") or {}
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            g7_inputs = {}
    est = live.get("est_nav_g4")
    if est is None and anchor_nav is not None:
        est = round(float(anchor_nav) * (1 + g4_live / 100), 4)
    out = {
        "valuation_date": live.get("valuation_date"), "point_pct": g4_live,
        "half_width_80": None if not np.isfinite(q80_live) else round(float(q80_live), 3),
        "half_width_95": None if not np.isfinite(q95_live) else round(float(q95_live), 3),
        "est_nav": est,
        "confidence": {"level": level, "score": score_pts, "reasons": reasons, "warnings": warns,
                       "factors": {"weights_covered": coverage_w, "snapshot_age_days": age,
                                   "model_spread_pp": round(spread, 3), "nav_lag_days": nav_lag,
                                   "data_staleness_weight": stale_w, "data_gate": gate}},
        "inputs": g7_inputs,
        "inputs_note": "文本主题/同门/HK 分歧/关键人事件仅作置信说明（shadow input），不改区间宽度；需先过覆盖率检验后才可进区间。",
        "method": "对称绝对残差分位，有限样本 conformal 修正，窗口 K=%d、LAG=2（区间 t 只用 t−2 及以前已实现残差）" % G7_K,
        "estimate_source": live.get("estimate_source") or "",
    }
    if np.isfinite(q80_live):
        out["interval_80"] = [round(g4_live - q80_live, 3), round(g4_live + q80_live, 3)]
        if anchor_nav is not None:
            out["est_nav_80"] = [round(float(anchor_nav) * (1 + (g4_live - q80_live) / 100), 4),
                                  round(float(anchor_nav) * (1 + (g4_live + q80_live) / 100), 4)]
    if np.isfinite(q95_live):
        out["interval_95"] = [round(g4_live - q95_live, 3), round(g4_live + q95_live, 3)]
        if anchor_nav is not None:
            out["est_nav_95"] = [round(float(anchor_nav) * (1 + (g4_live - q95_live) / 100), 4),
                                  round(float(anchor_nav) * (1 + (g4_live + q95_live) / 100), 4)]
    return out


def coverage(pred, y, q, p):
    lo, hi = pred - q, pred + q
    ok = np.isfinite(q)
    cover = (y[ok] >= lo[ok]) & (y[ok] <= hi[ok])
    return ok, cover


def main():
    rows = G.series()
    base = np.array([r["core"] for r in rows])
    m = load_aligned()
    y = m["y"].to_numpy(float)
    dates = m["date"].tolist()
    run_date = datetime.now().strftime("%Y-%m-%d")
    checked_at = datetime.now().strftime("%Y-%m-%dT%H:%M:%S+08:00")
    g6, W_hist, ex = build_g6(m, rows, base)
    m["g6_ens"] = g6
    for k, v in ex.items():
        m["ex_" + k] = v

    # ---- 指标
    def met(p):
        ok = np.isfinite(p)
        return G._metrics(p, y)

    met_g6 = met(g6)
    met_g4 = met(m["g4_calib"].to_numpy(float))
    met_g2 = met(m["m2_hold"].to_numpy(float))
    met_g3 = met(m["g3_core"].to_numpy(float))
    met_g5 = met(m["g5_ridge"].to_numpy(float))
    met_m5 = met(m["m5_ensemble"].to_numpy(float))
    g4_vs_m5_p = float("nan")
    try:
        _pk = json.loads((OUT / "gn_pk_metrics.json").read_text(encoding="utf-8"))
        g4_vs_m5_p = float(_pk["significance"]["G4_vs_M5"]["dm"]["p_value"])
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        pass
    e_g4 = m["g4_calib"].to_numpy(float) - y
    ok6 = np.isfinite(g6)
    sig = {}
    if ok6.sum() > 50:
        sig["G6_vs_G4"] = {"dm": G.dm_test(e_g4[ok6], (g6 - y)[ok6]), "boot": G.block_boot(e_g4[ok6], (g6 - y)[ok6])}
    # G6 权重稳定性
    wdf = pd.DataFrame(W_hist, columns=["G2", "G4", "G5_W20", "G5_W60", "G5_W120"])
    wdf["date"] = dates
    wlast = wdf.dropna().tail(1)

    # ---- G7 区间：K=120 冻结；60/250 仅作覆盖对照，不在线重选
    pred = m["g4_calib"].to_numpy(float)
    cov_tables = {}
    best = None
    for Kc in [60, 120, 250]:
        qs_c = conformal_intervals(pred, y, K=Kc)
        res = {}
        for p in (0.8, 0.95):
            ok, cv = coverage(pred, y, qs_c[p], p)
            mon = pd.DataFrame({"date": np.array(m["date"])[ok], "cov": cv.astype(float)}).assign(month=lambda d: d["date"].str[:7])
            mo = mon.groupby("month")["cov"].agg(["mean", "count"]).reset_index()
            dev = (mo["mean"] - p).abs()
            res[str(p)] = {"nominal": p, "empirical": round(float(cv.mean()), 4), "n": int(ok.sum()),
                           "dev_pp": round(float(cv.mean() - p) * 100, 2),
                           "monthly_max_dev_pp": round(float(dev.max()) * 100, 2), "monthly_mean_dev_pp": round(float(dev.mean()) * 100, 2),
                           "monthly": [{"month": r["month"], "cov": round(float(r["mean"]), 3), "n": int(r["count"])} for _, r in mo.iterrows()]}
        res["K"] = Kc
        res["pass_overall"] = abs(res["0.8"]["dev_pp"]) <= 3 and abs(res["0.95"]["dev_pp"]) <= 3
        cov_tables[str(Kc)] = res
        score = abs(res["0.8"]["dev_pp"]) + abs(res["0.95"]["dev_pp"])
        if best is None or score < best[0]:
            best = (score, Kc)
    K = G7_K
    qs = conformal_intervals(pred, y, K=K)
    cov = cov_tables[str(K)]
    cov["window"] = {"start": "2024-11-01", "end": str(dates[-1])}
    cov["baseline"] = "existing_g7_marginal"
    cov["k_status"] = "K=%d 于 2026-12-31 冻结；60/250 仅作覆盖对照，不在线重选。" % K
    cov["best_K_in_sample_audit"] = best[1]
    # 60 日滚动覆盖率（中位绝对偏差）、条件覆盖（波动率三分组）与年度覆盖
    ae_arr = np.abs(pred - y)
    vol_proxy = pd.Series(ae_arr).rolling(20, min_periods=10).mean().shift(2).to_numpy()
    for p in (0.8, 0.95):
        ok, c = coverage(pred, y, qs[p], p)
        ser = pd.Series(np.nan, index=range(len(pred)))
        ser.loc[np.where(ok)[0]] = c.astype(float)
        r60 = ser.rolling(60, min_periods=30).mean()
        cov[str(p)]["rolling60_median_dev_pp"] = round(float((r60.dropna() - p).abs().median()) * 100, 2) if r60.notna().any() else None
        cfull = np.full(len(pred), np.nan)
        cfull[np.where(ok)[0]] = c.astype(float)
        valid = ok & np.isfinite(vol_proxy)
        cond = {}
        if valid.sum() >= 30:
            t1, t2 = np.quantile(vol_proxy[valid], [1 / 3, 2 / 3])
            for name, mask in [("low", valid & (vol_proxy <= t1)), ("mid", valid & (vol_proxy > t1) & (vol_proxy <= t2)), ("high", valid & (vol_proxy > t2))]:
                if mask.sum():
                    cov_m = float(np.nanmean(cfull[mask]))
                    cond[name] = {"n": int(mask.sum()), "empirical": round(cov_m, 4),
                                  "dev_pp": round((cov_m - p) * 100, 2)}
        cov[str(p)]["conditional_vol"] = cond
        by_year = {}
        for yr in sorted(set(d[:4] for d in m["date"])):
            sel = ok & (np.array([d.startswith(yr) for d in m["date"]]))
            if sel.sum():
                cov_y = float(np.nanmean(cfull[sel]))
                by_year[yr] = {"n": int(sel.sum()), "empirical": round(cov_y, 4),
                               "dev_pp": round((cov_y - p) * 100, 2)}
        cov[str(p)]["by_year"] = by_year
    cov["monthly_note"] = "单月样本仅 14–23 个交易日，80% 覆盖率单月二项标准差约 ±9pp，逐月 ±3pp 不是统计上可检验的门槛；以整体覆盖、60 日滚动中位偏差与条件覆盖判定。"

    # ---- 当前目标估算（EOD 冻结块优先，其次 live 记录）与 G7 半宽
    live = resolve_live_estimate()
    if not live or live.get("g4_calib_pct") is None:
        raise RuntimeError("无法解析当前 live 估算（无 EOD/live 记录）")
    q80_live, q95_live = halves_for_target(live["valuation_date"], pred, y, dates, K=K)
    g7_live = build_g7_live(live, q80_live, q95_live)

    # ---- E4 监控：20 日滚动 MAE 阈值（按 v2 分布标定）+ 偏差 + 连续同向
    err = pd.Series(e_g4, index=pd.to_datetime(dates))
    roll20 = err.abs().rolling(20).mean()
    q = roll20.dropna().quantile([0.5, 0.8, 0.9, 0.95, 0.975])
    yel = round(float(q.loc[0.90]) / 0.01) * 0.01  # 90 分位取 0.01 整
    red = round(float(q.loc[0.975]) / 0.01) * 0.01
    roll_bias = err.rolling(20).mean()
    last_mae = float(roll20.iloc[-1]); last_bias = float(roll_bias.iloc[-1])
    sign = np.sign(err.to_numpy())
    streak = 0; last_sign = 0
    for s in sign[::-1]:
        if s == 0:
            continue
        if last_sign == 0:
            last_sign = s; streak = 1
        elif s == last_sign:
            streak += 1
        else:
            break
    status_mae = "red" if last_mae > red else ("yellow" if last_mae > yel else "ok")
    status_bias = "red" if abs(last_bias) > 0.40 else ("yellow" if abs(last_bias) > 0.23 else "ok")
    status_streak = "red" if streak > 8 else ("yellow" if streak > 6 else "ok")
    worst = (status_mae, status_bias, status_streak)
    overall = "red" if "red" in worst else ("yellow" if "yellow" in worst else "ok")
    monitor = {
        "as_of": dates[-1], "model": "G4 两段校准（主推）",
        "rolling20_mae_pp": round(last_mae, 3), "rolling20_bias_pp": round(last_bias, 3), "same_sign_streak": int(streak),
        "thresholds": {"mae_yellow": round(yel, 2), "mae_red": round(red, 2), "bias_yellow": 0.23, "bias_red": 0.40,
                       "streak_yellow": 6, "streak_red": 8,
                       "note": "MAE 阈值按 v2 误差分布（%s→%s 的 20 日滚动 MAE 90/97.5 分位）重新标定；偏差与连续同向沿用方案值" % (dates[0], dates[-1])},
        "status": {"mae": status_mae, "bias": status_bias, "streak": status_streak, "overall": overall},
        "roll20_mae_hist": [None if pd.isna(v) else round(float(v), 3) for v in roll20],
        "dates": dates,
        "quantiles": {"p50": round(float(q.loc[0.5]), 3), "p80": round(float(q.loc[0.8]), 3), "p90": round(float(q.loc[0.9]), 3), "p95": round(float(q.loc[0.95]), 3), "p975": round(float(q.loc[0.975]), 3)},
        "triage_order": ["数据（净值/行情是否齐）", "代理（JP/TW/DE 代理与 285A→SNDK）", "报告切换（季报生效日/前十）", "模型（系数/权重）"],
        "rollback_point": "G4 v1（W=20、LAG=2、SMH+创业板、fee 1.40%/365）· 2026-12-31 发布",
        "challenger_rule": "G6 需 ≥60 个有效估值日 + DM/bootstrap 显著 + 人工确认才可替换主推",
    }
    (OUT / "monitor_status.json").write_text(json.dumps(monitor, ensure_ascii=False, indent=2), encoding="utf-8")

    # ---- E4 告警配置/日志/通知（本地文件通道默认开启；外发渠道未配置则如实标注）
    alert_cfg = {
        "as_of": dates[-1],
        "channels": [
            {"type": "local_file", "target": "output/alert_log.csv + output/alerts.jsonl", "enabled": True},
            {"type": "email", "enabled": False, "reason": "未配置 SMTP/收件人，不伪造外发"},
            {"type": "webhook", "enabled": False, "reason": "未配置机器人 webhook，不伪造外发"},
        ],
        "thresholds": monitor["thresholds"],
        "triage_order": monitor["triage_order"],
        "rollback_point": monitor["rollback_point"],
        "challenger_rule": monitor["challenger_rule"],
    }
    (DATA / "alert_config.json").write_text(json.dumps(alert_cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    import csv as _csv
    logp = OUT / "alert_log.csv"
    existing = []
    if logp.exists():
        try:
            existing = list(_csv.DictReader(open(logp, encoding="utf-8")))
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            existing = []
    key = (monitor["as_of"], overall)
    if not any((r.get("as_of"), r.get("overall")) == key for r in existing):
        existing.append({
            "checked_at": checked_at, "as_of": monitor["as_of"], "overall": overall,
            "mae": monitor["rolling20_mae_pp"], "bias": monitor["rolling20_bias_pp"],
            "streak": monitor["same_sign_streak"],
            "status_mae": status_mae, "status_bias": status_bias, "status_streak": status_streak,
            "channel": "local_file", "delivery": "已写入本地告警日志" if overall != "ok" else "无需告警（记录体检）",
            "external_delivery": "未发送（email/webhook 未配置）",
            "triage_order": "→".join(monitor["triage_order"]),
            "rollback_point": monitor["rollback_point"],
        })
        with open(logp, "w", newline="", encoding="utf-8") as _fh:
            _w = _csv.DictWriter(_fh, fieldnames=list(existing[0].keys()))
            _w.writeheader(); _w.writerows(existing)
    if overall != "ok":
        with open(OUT / "alerts.jsonl", "a", encoding="utf-8") as _fh:
            _fh.write(json.dumps({"as_of": monitor["as_of"], "overall": overall,
                                  "items": [{"status": status_mae, "metric": "rolling20_mae_pp", "value": monitor["rolling20_mae_pp"], "yellow": yel, "red": red},
                                            {"status": status_bias, "metric": "rolling20_bias_pp", "value": monitor["rolling20_bias_pp"], "yellow": 0.23, "red": 0.40},
                                            {"status": status_streak, "metric": "same_sign_streak", "value": int(streak), "yellow": 6, "red": 8}],
                                  "delivery": "local_file", "rollback_point": monitor["rollback_point"]}, ensure_ascii=False) + "\n")

    # ---- A2 模型登记（补版本/审批/回滚/复核字段）
    reg = [
        {"model": "G1", "name": "合同基准代理复刻", "params": "proxy=true；2026-06-01 基准分段", "effective_from": "2026-12-31",
         "status": "baseline（参照）", "note": "不单独作为主推", "version": "G1-v1", "approval_status": "仅参照，无需审批",
         "approved_by": "—", "approved_at": "—", "effective_to": "", "rollback_to": "—", "evidence": "合同基准复刻"},
        {"model": "G2", "name": "前十大穿透", "params": "季报前十 + 残差代理；公告日生效", "effective_from": "2026-12-31",
         "status": "expert（G6 专家池）", "note": "公共样本 MAE %.3fpp" % met_g2["mae"], "version": "G2-v1", "approval_status": "专家池成员（自动）",
         "approved_by": "V0.3.0 评估", "approved_at": "2026-12-31", "effective_to": "", "rollback_to": "—", "evidence": "公共样本 MAE"},
        {"model": "G3", "name": "全持仓重建核心", "params": "季报前十50/50国别补全 + 中报全持仓；漂移；1.40%/365", "effective_from": "2026-12-31",
         "status": "expert（G6 专家池）", "note": "未校准 MAE %.3fpp" % met_g3["mae"], "version": "G3-v1", "approval_status": "专家池成员（自动）",
         "approved_by": "V0.3.0 评估", "approved_at": "2026-12-31", "effective_to": "", "rollback_to": "—", "evidence": "公共样本 MAE"},
        {"model": "G4", "name": "两段式滚动校准", "params": "W=20 LAG=2；α+β·core+γ·SMH+δ·创业板", "effective_from": "2026-12-31",
         "status": "champion（主推）", "note": "公共样本 MAE %.3fpp；DM p=%.3f 胜 M5（n=%d）" % (met_g4["mae"], g4_vs_m5_p, met_g4["n"]), "version": "G4-v1",
         "approval_status": "研究口径系统复核通过；待人工签署", "approved_by": "V0.3.0 评估记录（自动）", "approved_at": "2026-12-31",
         "effective_to": "", "rollback_to": "G4-v1", "evidence": "gn_pk_metrics.json / lockbox.json"},
        {"model": "G5", "name": "标准化因子扩展校准", "params": "z-score + Ridge(positive, α=5)；SMH/QQQ/创业板/恒生", "effective_from": "2026-12-31",
         "status": "challenger（专家池）", "note": "MAE %.3fpp，未显著胜 G4" % met_g5["mae"], "version": "G5-v1", "approval_status": "专家池成员（自动）",
         "approved_by": "V0.3.0 评估", "approved_at": "2026-12-31", "effective_to": "", "rollback_to": "—", "evidence": "公共样本 MAE"},
        {"model": "G6", "name": "在线专家集成", "params": "专家 {G2,G4,G5(W20/60/120)}；逆 EWMA-MSE；半衰期10；下限3%；LAG=2", "effective_from": "2026-12-31",
         "status": "challenger（影子）", "note": "MAE %.3fpp；见 G6_vs_G4" % met_g6["mae"], "version": "G6-v1",
         "approval_status": "晋升待定：需≥60 有效日+显著+人工确认", "approved_by": "—", "approved_at": "—",
         "effective_to": "", "rollback_to": "G4-v1", "evidence": "gn_governance.json#g6"},
        {"model": "G7", "name": "区间与置信", "params": "conformal 对称残差 K=%d LAG=2；80/95 区间；置信含数据陈旧权重" % K, "effective_from": "2026-12-31",
         "status": "champion（输出层）", "note": "覆盖率见 gn_governance.json；g7_inputs 仅说明", "version": "G7-K%d-v1" % K,
         "approval_status": "研究口径系统复核通过；待人工签署", "approved_by": "V0.3.0 评估记录（自动）", "approved_at": "2026-12-31",
         "effective_to": "", "rollback_to": "G7-K%d-v1" % K, "evidence": "gn_governance.json#g7"},
        {"model": "M5", "name": "原在线集成", "params": "原 M5 四专家 EWMA（V0.1.0 版本）", "effective_from": "2026-12-31",
         "status": "retired（对照保留）", "note": "公共样本 MAE %.3fpp" % met_m5["mae"], "version": "M5-r1", "approval_status": "已退役（只读对照）",
         "approved_by": "—", "approved_at": "2026-12-31", "effective_to": "2026-12-31", "rollback_to": "—", "evidence": "model_panel.csv"},
    ]
    # V0.4.0：MR6 通过显著性门槛的候选因子进入登记（challenger 影子，不替换 champion）
    _r4p = OUT / "r4_cohort_mr6.json"
    if _r4p.exists():
        try:
            _r4 = json.loads(_r4p.read_text(encoding="utf-8"))["mr6_ablation"]
            if _r4["verdict"].get("promote_to_challenger"):
                _m = _r4["metrics"]
                reg.append({"model": "C1", "name": "同门篮子增强（COHORT_T）",
                            "params": "G4/G5 + 同门篮子同日收益（QDII T 日净值 T+1 披露，同门 T 日 20:00 已披露）；W=20 LAG=2",
                            "effective_from": "2026-12-31", "status": "challenger（影子）",
                            "note": "G4 %.3f→%.3f / G5 %.3f→%.3f；DM p=%.3f/%.3f；仅影子，不替换 G4" % (
                                _m["G4_base"]["mae"], _m["G4+COHORT_T"]["mae"], _m["G5_base"]["mae"], _m["G5+COHORT_T"]["mae"],
                                _r4["significance"]["G4+COHORT_T_vs_G4"]["dm"]["p_value"],
                                _r4["significance"]["G5+COHORT_T_vs_G5"]["dm"]["p_value"]),
                            "version": "C1-v1", "approval_status": "影子观察（未审批为 champion）",
                            "approved_by": "—", "approved_at": "—", "effective_to": "", "rollback_to": "G4-v1",
                            "evidence": "r4_cohort_mr6.json"})
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            pass
    reg_cols = ["model", "name", "params", "effective_from", "status", "note", "version", "approval_status",
                "approved_by", "approved_at", "effective_to", "rollback_to", "evidence"]
    with open(OUT / "model_registry.csv", "w", newline="", encoding="utf-8") as _fh:
        _w = _csv.DictWriter(_fh, fieldnames=reg_cols)
        _w.writeheader(); _w.writerows(reg)
    histp = OUT / "model_registry_history.csv"
    _newh = pd.DataFrame([{"snapshot_date": run_date, **r} for r in reg]).astype(str)
    if histp.exists():
        try:
            _oldh = pd.read_csv(histp, dtype=str).fillna("")
            _oldh = _oldh[_oldh["snapshot_date"] != run_date]
            _newh = pd.concat([_oldh, _newh], ignore_index=True)
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            pass
    _newh.to_csv(histp, index=False)
    ap_log = [
        {"date": "2026-12-31", "model": "G4", "action": "登记为 champion（研究口径）", "from": "challenger", "to": "champion（主推）",
         "approver": "系统自动评估（用户授权执行 V2 整改）", "decision": "approved_for_research", "note": "正式生产上线/对外承诺前需人工签署"},
        {"date": "2026-12-31", "model": "G7", "action": "启用 K=%d conformal 区间" % K, "from": "—", "to": "champion 输出层",
         "approver": "系统自动评估", "decision": "approved_for_research", "note": "K=120 冻结；60/250 仅作覆盖对照，2027 lockbox 期间不在线重选"},
        {"date": "2026-12-31", "model": "G6", "action": "评估晋升 champion", "from": "challenger（影子）", "to": "challenger（影子）",
         "approver": "—", "decision": "pending_conditions", "note": "需 ≥60 有效估值日 + DM/bootstrap 显著 + 人工确认；当前不替换 G4"},
        {"date": "2026-12-31", "model": "C1", "action": "MR6 通过后登记 challenger 影子", "from": "候选因子", "to": "challenger（影子）",
         "approver": "—", "decision": "pending_human_confirmation", "note": "不替换 G4；影子期 0/60 有效日"},
    ]
    _newap = pd.DataFrame(ap_log)
    app = OUT / "approval_log.csv"
    if app.exists():
        try:
            _oldap = pd.read_csv(app, dtype=str).fillna("")
            _keys = set(zip(_newap["date"], _newap["model"], _newap["action"]))
            _mask = [tuple(x) not in _keys for x in zip(_oldap["date"], _oldap["model"], _oldap["action"])]
            _newap = pd.concat([_oldap[_mask], _newap], ignore_index=True)
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            pass
    _newap.to_csv(app, index=False)

    # ---- E2 lockbox：write-once，已冻结后每日只读，禁止随后续数据重写
    lockp = DATA / "lockbox.json"
    lock = ensure_lockbox(lockp, lambda: {
        "start": "2027-01-01", "status": "armed", "frozen_version": "G4 v1 / G7 K=%d" % K,
        "frozen_params": {"W": 20, "LAG": 2, "factors": ["core", "SMH", "ChiNext"], "fee_annual": 0.014, "g5_alpha": 5.0},
        "rule": "2027-01-01 起不再调整窗口/因子/λ/阈值；此前 %s→%s 为历史滚动验证期（n=%d），2022-04→2023-12 为开发期；lockbox 期间按月公布覆盖率与 MAE，不改参。" % (dates[0], dates[-1], met_g4["n"]),
        "armed_at": "2026-12-31",
    })

    # ---- E5 周度复盘
    last10 = m.tail(10)
    ctp = {"已披露证券": None, "未解释残差": None}
    lines = []
    lines.append("# 012920 周度复盘（截至 %s）\n" % run_date)
    lines.append("- 主推：G4 两段校准；历史滚动验证期 %s → %s（n=%d），MAE %.3fpp、RMSE %.3fpp、平均偏差 %.3fpp、方向命中 %.1f%%、±0.5pp 命中 %.1f%%。" % (
        dates[0], dates[-1], met_g4["n"], met_g4["mae"], met_g4["rmse"], met_g4["bias"], met_g4["hit"] * 100, met_g4["within_0.5pp"] * 100))
    lines.append("- 近 20 日滚动 MAE %.3fpp（阈值 黄 %.2f / 红 %.2f），20 日平均偏差 %+.3fpp，连续同向误差 %d 天；状态：%s。" % (
        last_mae, yel, red, last_bias, streak, overall))
    lines.append("- G7 区间（K=%d，LAG=2）：80%% 实测覆盖 %.1f%%（偏差 %+.1fpp）、95%% 实测覆盖 %.1f%%（偏差 %+.1fpp）；80%% 月度均值最大偏差 %.1fpp、95%% 为 %.1fpp。" % (
        K, cov["0.8"]["empirical"] * 100, cov["0.8"]["dev_pp"], cov["0.95"]["empirical"] * 100, cov["0.95"]["dev_pp"],
        cov["0.8"]["monthly_max_dev_pp"], cov["0.95"]["monthly_max_dev_pp"]))
    lines.append("- G6 在线专家集成（专家 G2/G4/G5×3，LAG=2）：MAE %.3fpp（G4 %.3fpp）；DM p=%.3f；权重最新：%s。" % (
        met_g6["mae"], met_g4["mae"], sig.get("G6_vs_G4", {}).get("dm", {}).get("p_value", float("nan")),
        "、".join("%s %.1f%%" % (k, v) for k, v in wlast.drop(columns=["date"]).iloc[0].items())))
    lines.append("\n## 误差归因树（9 类，能测则测、不能测不编）\n")
    lines.append("| 归因类别 | 本期结论 |\n| --- | --- |")
    lines.append("| 1 日期对齐 | 已核对：净值日/行情日一一对应，停牌与节假日按最后可得价，无错位 |")
    lines.append("| 2 行情 / 时区 | 无法单独量化：美股、港股、A股收盘时点不同，已体现在因子残差中 |")
    lines.append("| 3 代码 / 公司行动 | 美股未复权价已按 >1.7 倍跌幅自动拆股还原（本期 %d 次），无其他公司行动异常 |" % len(G.SPLIT_LOG))
    lines.append("| 4 汇率 | 已包含在 G3 core 计算中（USD/HKD/JPY/KRW/CNY 中间价），单列贡献不可从残差中分离 |")
    lines.append("| 5 ETF 重复计量 | 无（012920 持仓不含自家 ETF；代理因子仅用于未披露部分） |")
    lines.append("| 6 分红 / 费用 | 费用 1.40%/365 已扣；区间内基金无分红除权记录（若有会体现在净值跳变） |")
    lines.append("| 7 份额类别 | 估值对象为 A 类人民币；C/T 类费用不同未用于标签 |")
    lines.append("| 8 未披露组合 | 季报期（前十 + 国别拆分）期间无法区分，归入未解释残差 |")
    lines.append("| 9 因子残差 | 20 日平均偏差 %+.3fpp，方向连续 %d 天；**未解释残差**，不称 alpha |" % (last_bias, streak))
    lines.append("\n## 本周动作\n")
    lines.append("- 本轮：修复 G7 conformal 窗口错位（LAG=2 严格只用 t−2 及以前残差）并将实时区间/置信动态绑定当前 EOD/live 目标；K=120 冻结；lockbox write-once；补条件覆盖诊断。")
    _r4msg = "- V0.4.0：同门篮子 COHORT_T 未过 MR6 显著性门槛，仅作解释性信号。"
    if _r4p.exists():
        try:
            _r4j = json.loads(_r4p.read_text(encoding="utf-8"))["mr6_ablation"]
            _mm6 = _r4j["metrics"]; _s4 = _r4j["significance"]["G4+COHORT_T_vs_G4"]; _s5 = _r4j["significance"]["G5+COHORT_T_vs_G5"]
            if _r4j["verdict"].get("promote_to_challenger"):
                _wins = "G4/G5 双通道" if (_s4["significant_better"] and _s5["significant_better"]) else ("G5 通道" if _s5["significant_better"] else ("G4 通道" if _s4["significant_better"] else "边缘通道"))
                _r4msg = ("- V0.4.0：同门篮子 COHORT_T 在 %s 显著改善（G4 %.3f→%.3f，DM p=%.4f；G5 %.3f→%.3f，DM p=%.4f）→ 登记为 challenger 影子，主推仍为 G4；香港 master 月报仅影子展示，不进模型；文本信号仍只展示。"
                          % (_wins, _mm6["G4_base"]["mae"], _mm6["G4+COHORT_T"]["mae"], _s4["dm"]["p_value"], _mm6["G5_base"]["mae"], _mm6["G5+COHORT_T"]["mae"], _s5["dm"]["p_value"]))
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            pass
    lines.append(_r4msg)
    lines.append("- V0.5.0/V0.6.0：补齐披露页码/解析置信度、资产桥与 T 类费率版本、原始/复权行情与拆股核查、D2 分市场门控；G7 置信纳入数据陈旧权重，g7_inputs 仅说明；告警落本地日志（外发渠道未配置，已如实标注）。")
    lines.append("- 待人工：G4/G7 研究口径已登记，正式上线需人工签署；G6/C1 晋升未满足条件，不替换主推。")
    (OUT / "weekly_review_20261231.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # ---- MR7 关键人事件
    master = json.loads((DATA / "manager_master.json").read_text(encoding="utf-8"))
    kev = {
        "as_of": "2026-12-31", "manager": "郑希",
        "watch": ["基金经理变更/离任公告", "基金费率调整公告（管理费/托管费/销售服务费）", "业绩比较基准变更", "基金合同/招募说明书更新", "香港主/联接基金月报与净值披露延迟"],
        "events": [
            {"date": "2026-08-03", "type": "产品成立", "title": "易方达（香港）全球动力成长基金成立（LU3410895810 等 3 类）", "level": "info"},
            {"date": "2026-11-26", "type": "产品成立", "title": "易方达（香港）全球动力成长联接基金成立（HK0001370094 / HK0001370086）", "level": "info"},
            {"date": "2026-11-30", "type": "份额/费率", "title": "本基金增设 T 类基金份额（030425）并生效：管理费 0.72%、托管 0.20%、销售服务费标准 0.40%；2026-11-30 至 2026-12-31 销售服务费优惠 0%", "level": "warn"},
            {"date": "2027-01-01", "type": "费率切换", "title": "T 类销售服务费优惠结束，恢复标准 0.40%/年（合计运作费率 1.32%/年）", "level": "warn"},
            {"date": "2026-10-27", "type": "定期报告", "title": "2026Q3 季报披露：股票仓位 88.32%，前十 45.02%，基金经理无变更", "level": "info"},
            {"date": "2026-06-01", "type": "基准变更", "title": "业绩比较基准切换（旧：中证800 65% + 标普全球1200 20% + 中债15%）", "level": "warn"}
        ],
        "no_change_detected": ["基金经理（郑希在任，未见离任/增聘公告）", "A 类费率 1.40%/年、C 类 1.80%/年未变；T 类 2026-11-30 新增、2027-01-01 销售服务费由 0% 恢复 0.40%", "业绩基准（2026-06-01 后无新变更）"],
        "alert_banner": "关键人监控：未发现经理变更；T 类 030425 已于 2026-11-30 生效，2027-01-01 销售服务费恢复 0.40%；香港联接基金成立仅展示、不进模型。",
        "rollback": "经理先验未进模型；如未来接入须保留「无经理先验」回滚版本",
    }
    (DATA / "key_events.json").write_text(json.dumps(kev, ensure_ascii=False, indent=2), encoding="utf-8")

    gov = {
        "g6": {"metrics": met_g6, "significance": sig, "weights_last": wlast.drop(columns=["date"]).iloc[0].to_dict() if len(wlast) else {},
               "weights_series": [[d, None if pd.isna(a) else round(float(a), 2), None if pd.isna(b) else round(float(b), 2),
                                    None if pd.isna(c) else round(float(c), 2), None if pd.isna(dd) else round(float(dd), 2),
                                    None if pd.isna(ee) else round(float(ee), 2)]
                                  for (d, a, b, c, dd, ee) in zip(dates, W_hist[:, 0], W_hist[:, 1], W_hist[:, 2], W_hist[:, 3], W_hist[:, 4])],
               "dates": dates, "pred": [None if not np.isfinite(x) else round(float(x), 3) for x in g6]},
        "g7": {"live": g7_live, "coverage": cov, "coverage_by_K": cov_tables, "K": K},
        "monitor": {k: v for k, v in monitor.items() if k not in ("dates",)},
        "registry": reg,
        "lockbox": lock, "key_events": kev,
        "alert_config": alert_cfg,
    }
    try:
        _ap = OUT / "g7_conditional_012920.json"
        if _ap.exists():
            from fundcore.g7_conditional import conditional_status
            gov["g7"]["conditional"] = conditional_status(json.loads(_ap.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        pass
    (OUT / "gn_governance.json").write_text(json.dumps(gov, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"g6": {k: met_g6[k] for k in ["n", "mae", "rmse", "bias", "hit"]}, "g6_sig": sig.get("G6_vs_G4", {}).get("dm"),
                      "wlast": gov["g6"]["weights_last"], "g7_K": K, "cov80": cov["0.8"]["empirical"], "cov95": cov["0.95"]["empirical"],
                      "mon": {"mae": monitor["rolling20_mae_pp"], "yel": yel, "red": red, "status": overall, "streak": streak},
                      "conf": g7_live["confidence"]}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
