# -*- coding: utf-8 -*-
"""
gn_r4_cohort.py — V0.4.0：MR2 经理风格、MR3 同门协同、MR4 香港影子、MR6 消融

输入：data/cohort_holdings.csv、data/cohort_overlap.csv、data/siblings/nav_*.csv、data/nav.csv、
      data/holdings_top10.csv、data/holdings_full.csv、data/model_g_panel.csv、data/fx_mid.csv
输出：data/cohort_signal.csv（同门篮子日收益 r_cohort）
      data/hk_shadow.json（香港主基金 2026-11-30 月报结构化数据，人工校对转录）
      output/r4_cohort_mr6.json（MR2/MR3/MR4 指标 + MR6 消融显著性）
"""
from __future__ import annotations

import json
import sys
from datetime import date as _date
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import gn_models as gm  # noqa: E402

DATA = ROOT / "data"
OUT = ROOT / "output"
SIB = DATA / "siblings"
MAIN = {"001513": "易方达信息产业混合A", "506002": "易方达科创板两年定开混合", "010013": "易方达信息行业精选股票A"}


def _d(s):
    return _date.fromisoformat(str(s)[:10])


def load_sib_nav():
    out = {}
    for c in MAIN:
        df = pd.read_csv(SIB / f"nav_{c}.csv", dtype={"date": str})
        df = df.dropna(subset=["nav"]).sort_values("date").reset_index(drop=True)
        df["ret"] = df["nav"].pct_change()
        out[c] = df
    return out


def last_le_idx(dates, d):
    """dates: sorted list[str]；返回最后一个 <= d 的下标，无则 -1。"""
    import bisect
    return bisect.bisect_right(dates, d) - 1


def cohort_factor(rows, navs, lag=1):
    """同门篮子收益因子：将 3 只同门 A 类日收益等权，按 lag 个交易日平移以匹配 [d0, date] 窗口。
    lag=1 表示用截至 date 前一个同门交易日的区间收益（PIT 安全：目标日净值公布晚于同门净值已知时点）。"""
    dates = sorted(set().union(*[set(n["date"]) for n in navs.values()]))
    all_dates = sorted(set(d for n in navs.values() for d in n["date"]))
    all_dates = sorted(set(all_dates))
    rets = {}
    for c, df in navs.items():
        rets[c] = dict(zip(df["date"], df["ret"].fillna(0.0)))
    ret_c = {}
    for d in all_dates:
        v = [rets[c].get(d, np.nan) for c in MAIN]
        v = [x for x in v if np.isfinite(x)]
        ret_c[d] = float(np.mean(v)) if v else 0.0
    # 累积净值（1 起点）以便跨窗口取区间收益
    cum = {}
    x = 1.0
    for d in all_dates:
        x *= (1 + ret_c[d])
        cum[d] = x
    out = np.full(len(rows), np.nan)
    for i, r in enumerate(rows):
        i1 = last_le_idx(all_dates, r["date"])
        i0 = last_le_idx(all_dates, r["d0"])
        j1, j0 = i1 - lag, i0 - lag
        if j1 < 0 or j0 < 0:
            continue
        out[i] = cum[all_dates[j1]] / cum[all_dates[j0]] - 1
    return out, ret_c


def predict_g5_custom(rows, base, factor_cols, W=20, LAG=2, alpha=5.0):
    from sklearn.linear_model import Ridge
    n = len(rows)
    rf = np.array([r["rf"] for r in rows]); fee = np.array([r["fee"] for r in rows])
    F = np.column_stack([base] + factor_cols)
    p = np.full(n, np.nan)
    for i in range(W + LAG, n):
        tr = slice(i - LAG - W + 1, i - LAG + 1)
        Xtr, Xte = F[tr], F[i:i + 1]
        mu, sd = Xtr.mean(0), Xtr.std(0)
        sd = np.where(sd < 1e-12, 1.0, sd)
        m = Ridge(alpha=alpha, positive=True)
        m.fit((Xtr - mu) / sd, rf[tr] + fee[tr])
        p[i] = float(m.predict((Xte - mu) / sd)[0]) - fee[i]
    return p * 100.0


def main():
    hold = pd.read_csv(DATA / "cohort_holdings.csv", dtype={"fund_code": str, "code": str})
    tgt = pd.read_csv(DATA / "holdings_top10.csv", dtype={"code": str})
    ov = pd.read_csv(DATA / "cohort_overlap.csv", dtype={"fund_code": str, "report_date": str})
    navs = load_sib_nav()

    # ---------------- MR2 经理风格（同门前十大画像）
    mr2 = {"per_fund": {}, "pairwise_overlap": {}, "overlap_with_012920": {}}
    for c, nm in MAIN.items():
        s = hold[hold.fund_code == c]
        cr10 = s.groupby("report_date")["pct_nav"].sum()
        # 季间留存率（换手代理）
        ret = []
        rds = sorted(s.report_date.unique())
        for a, b in zip(rds[:-1], rds[1:]):
            sa = set(s[s.report_date == a]["norm"]); sb = set(s[s.report_date == b]["norm"])
            ret.append(len(sa & sb) / 10.0)
        mr2["per_fund"][c] = {"name": nm, "periods": int(len(rds)), "cr10_mean": round(float(cr10.mean()), 2),
                              "cr10_last": round(float(cr10.iloc[-1]), 2), "turnover_proxy_mean": round(float(np.mean(ret)), 3),
                              "top_theme": s[s.report_date == rds[-1]].sort_values("pct_nav", ascending=False)[["code", "name", "pct_nav"]].to_dict("records")}
    # 同门两两重叠
    for a, b in [("001513", "010013"), ("001513", "506002"), ("010013", "506002")]:
        vals = []
        for rd in sorted(hold.report_date.unique()):
            sa = set(hold[(hold.fund_code == a) & (hold.report_date == rd)]["norm"])
            sb = set(hold[(hold.fund_code == b) & (hold.report_date == rd)]["norm"])
            vals.append(len(sa & sb))
        mr2["pairwise_overlap"][f"{a}_vs_{b}"] = {"mean_shared": round(float(np.mean(vals)), 2), "max": int(np.max(vals)), "last": int(vals[-1])}
    mr2["overlap_with_012920"] = {
        "by_fund": ov.groupby("fund_code").agg(mean_shared=("shared_n", "mean"), mean_target_weight=("shared_w_target", "mean")).round(2).to_dict("index"),
        "latest": ov[ov.report_date == ov.report_date.max()][["fund_code", "shared_n", "shared_w_target", "shared_names"]].to_dict("records"),
        "periods": int(ov.report_date.nunique())}

    # ---------------- MR3 同门协同（信念分 + 重叠）
    latest = hold[hold.report_date == hold.report_date.max()]
    conv = latest.groupby(["norm"]).agg(n_funds=("fund_code", "nunique"), avg_w=("pct_nav", "mean"),
                                        names=("name", "first")).reset_index().sort_values(["n_funds", "avg_w"], ascending=False)
    tgt_last = tgt[tgt.report_date == tgt.report_date.max()].copy()
    tgt_last["norm"] = tgt_last["code"].map(lambda x: _norm(x))
    held_by = dict(zip(conv["norm"], conv["n_funds"]))
    tgt_last["cohort_funds"] = tgt_last["norm"].map(lambda x: int(held_by.get(x, 0)))
    mr3 = {"latest_report": str(hold.report_date.max()),
           "conviction_top": conv.head(12).to_dict("records"),
           "012920_top10_coheld": tgt_last[["code", "name", "weight", "cohort_funds"]].to_dict("records"),
           "coheld_weight_share": round(float(tgt_last.loc[tgt_last.cohort_funds > 0, "weight"].sum() / tgt_last["weight"].sum()), 4),
           "coheld_n": int((tgt_last.cohort_funds > 0).sum())}

    # ---------------- MR6 消融：同门篮子因子进入 G4 / G5
    rows = gm.series()
    base = np.array([r["core"] for r in rows])
    yv = np.array([r["y"] for r in rows])
    fac_lag1, ret_c = cohort_factor(rows, navs, lag=1)
    fac_same, _ = cohort_factor(rows, navs, lag=0)  # 同日同门净值：目标净值公布前不可得，仅信息上限参考
    # 输出信号表
    sig = pd.DataFrame({"date": [r["date"] for r in rows], "r_cohort": fac_lag1, "r_cohort_sameday_info_only": fac_same})
    sig.to_csv(DATA / "cohort_signal.csv", index=False)

    smh = np.array([gm.f_ret("SMH", r) for r in rows])
    cn = np.array([gm.f_ret("CN", r) for r in rows])

    def evaluate(extra, colname):
        X = np.column_stack([smh, cn, extra]) if extra is not None else np.column_stack([smh, cn])
        # G4 风格：线性滚动回归（不可用值行整窗剔除）
        n = len(rows)
        rf = np.array([r["rf"] for r in rows]); fee = np.array([r["fee"] for r in rows])
        F = np.column_stack([np.ones(n), base, X])
        p = np.full(n, np.nan)
        for i in range(gm.W_DEF + gm.LAG_DEF, n):
            tr = slice(i - gm.LAG_DEF - gm.W_DEF + 1, i - gm.LAG_DEF + 1)
            if not np.all(np.isfinite(F[tr])) or not np.isfinite(F[i]).all():
                continue
            b = np.linalg.lstsq(F[tr], rf[tr] + fee[tr], rcond=None)[0]
            p[i] = float(F[i] @ b) - fee[i]
        p *= 100.0
        # G5 风格：标准化岭
        ok = np.isfinite(extra)
        p5 = np.full(n, np.nan)
        # 用 0 占位并在不可用日期屏蔽预测
        extra0 = np.where(ok, extra, 0.0)
        p5 = predict_g5_custom(rows, base, [smh, cn, extra0])
        p5[~ok] = np.nan
        return p, p5

    p_g4_base = gm.predict_calib(rows, base, ["SMH", "CN"])
    p_g5_base = gm.predict_g5(rows, base)
    p_g4_c, p_g5_c = evaluate(fac_lag1, "cohort_lag1")
    p_g4_same, p_g5_same = evaluate(fac_same, "cohort_sameday")

    base_df = pd.DataFrame({"date": [r["date"] for r in rows], "y": yv, "g4": p_g4_base, "g5": p_g5_base,
                            "g4_cohort": p_g4_c, "g5_cohort": p_g5_c,
                            "g4_cohort_sameday_info": p_g4_same, "g5_cohort_sameday_info": p_g5_same})
    pk = base_df.dropna(subset=["g4", "g5", "g4_cohort", "g5_cohort"]).copy()
    pk = pk[pk.date >= "2024-10-11"].reset_index(drop=True)

    mr6 = {"sample": {"start": pk.date.min(), "end": pk.date.max(), "n": int(len(pk))},
           "timing_note": "012920 为 QDII（T 日净值 T+1 披露），A 股同门 T 日净值 T 日约 20:00 已披露（早于美股 T 日收盘），故 COHORT_T（同日同门篮子）在估算 012920 T 日净值时可用；COHORT_T-1 为保守滞后版。",
           "metrics": {}, "significance": {}, "by_year": {}, "sensitivity_W": {}}
    for nm, col in [("G4_base", "g4"), ("G4+COHORT_T", "g4_cohort_sameday_info"), ("G4+COHORT_T-1", "g4_cohort"),
                    ("G5_base", "g5"), ("G5+COHORT_T", "g5_cohort_sameday_info"), ("G5+COHORT_T-1", "g5_cohort")]:
        sub = pk.dropna(subset=[col])
        mr6["metrics"][nm] = gm._metrics(sub[col].to_numpy(float), sub["y"].to_numpy(float))
    yv2 = pk["y"].to_numpy(float)
    e = lambda col: pk[col].to_numpy(float) - yv2
    # d = |e1|-|e2|；负值且 CI 上限<0 表示 1 显著优于 2
    for lab, a, b in [("G4+COHORT_T_vs_G4", "g4_cohort_sameday_info", "g4"), ("G5+COHORT_T_vs_G5", "g5_cohort_sameday_info", "g5"),
                      ("G4+COHORT_T-1_vs_G4", "g4_cohort", "g4"), ("G5+COHORT_T-1_vs_G5", "g5_cohort", "g5")]:
        dm = gm.dm_test(e(a), e(b)); bt = gm.block_boot(e(a), e(b))
        mr6["significance"][lab] = {"dm": dm, "boot": bt,
                                    "improvement_pp": round(-dm["mean_diff_pp"], 4),
                                    "significant_better": bool(dm["p_value"] < 0.05 and bt["ci_hi"] < 0)}
    for yr in ["2024", "2025", "2026"]:
        s = pk[pk.date.str.startswith(yr)]
        mr6["by_year"][yr] = {k: gm._metrics(s[k].to_numpy(float), s["y"].to_numpy(float))["mae"]
                              for k in ["g4", "g4_cohort_sameday_info", "g4_cohort", "g5", "g5_cohort_sameday_info", "g5_cohort"] if len(s)}
        mr6["by_year"][yr]["n"] = int(len(s))
    # 稳健性：W 变化下 COHORT_T 对 G4 的增益
    for W in [10, 15, 20, 30, 40]:
        p0 = gm.predict_calib(rows, base, ["SMH", "CN"], W=W)
        # 同 W 的 COHORT_T 版本
        n = len(rows); rf = np.array([r["rf"] for r in rows]); fee = np.array([r["fee"] for r in rows])
        F = np.column_stack([np.ones(n), base, smh, cn, fac_same])
        pp = np.full(n, np.nan)
        for i in range(W + gm.LAG_DEF, n):
            tr = slice(i - gm.LAG_DEF - W + 1, i - gm.LAG_DEF + 1)
            if not np.all(np.isfinite(F[tr])) or not np.isfinite(F[i]).all():
                continue
            b = np.linalg.lstsq(F[tr], rf[tr] + fee[tr], rcond=None)[0]
            pp[i] = float(F[i] @ b) - fee[i]
        pp *= 100.0
        d0 = pd.DataFrame({"date": [r["date"] for r in rows], "y": yv, "b": p0, "n": pp}).dropna()
        d0 = d0[d0.date >= "2024-10-11"]
        mr6["sensitivity_W"][str(W)] = {"base": gm._metrics(d0["b"].to_numpy(float), d0["y"].to_numpy(float))["mae"],
                                        "cohort": gm._metrics(d0["n"].to_numpy(float), d0["y"].to_numpy(float))["mae"],
                                        "n": int(len(d0))}
    sig4 = mr6["significance"]["G4+COHORT_T_vs_G4"]["significant_better"]
    sig5 = mr6["significance"]["G5+COHORT_T_vs_G5"]["significant_better"]
    mr6["verdict"] = {"promote_to_challenger": bool(sig4 or sig5),
                      "rule": "COHORT_T 在 G4 或 G5 通道中 MAE 显著改善（DM p<0.05 且 bootstrap 95%CI 上限<0）→ 晋升 challenger（影子运行，不替代 champion）；否则仅作解释性信号",
                      "g4_delta_mae": round(mr6["metrics"]["G4+COHORT_T"]["mae"] - mr6["metrics"]["G4_base"]["mae"], 3),
                      "g5_delta_mae": round(mr6["metrics"]["G5+COHORT_T"]["mae"] - mr6["metrics"]["G5_base"]["mae"], 3),
                      "sig4": bool(sig4), "sig5": bool(sig5)}

    # ---------------- MR4 香港影子（master 61 / feeder 65）
    hk_master = pd.read_csv(SIB / "nav_hk_61_USD_599.csv", dtype={"date": str})
    hk_hkd = pd.read_csv(SIB / "nav_hk_61_HKD_598.csv", dtype={"date": str})
    hk_f = None
    for f in sorted(SIB.glob("nav_hk_65_*.csv")):
        d = pd.read_csv(f, dtype={"date": str})
        if len(d) > 5:
            hk_f = d; break
    nav012 = pd.read_csv(DATA / "nav.csv", dtype={"date": str}).sort_values("date")
    m = nav012[["date", "nav"]].merge(hk_master[["date", "nav"]], on="date", suffixes=("_012", "_hk"))
    m["r_012"] = m["nav_012"].pct_change(); m["r_hk"] = m["nav_hk"].pct_change()
    mm = m.dropna()
    corr = float(np.corrcoef(mm["r_012"], mm["r_hk"])[0, 1])
    # 香港月报结构化（人工校对转录；PDF 页 2 前十大 / 页 1 地区与行业）
    hk_json = {
        "source": {"report_date": "2026-11-30", "pdf": "knowledge/hk_docs/hk_61_monthly_2026-11-30.pdf",
                   "url": "https://www.efunds.com.hk/uploadfiles/files/2026_12_18/35ddliXVuSY.pdf",
                   "retrieved_at": "2026-12-31", "method": "pdftoppm 200dpi 渲染后人工逐项转录并放大校对（PDF 图表文字层缺失）"},
        "fund": {"name": "易方达（香港）全球动力成长基金", "inception": "2026-08-03", "base_ccy": "USD",
                 "nav_2026_11_30": {"USD_A_acc": 8.4727, "HKD_A_acc": 84.5930, "RMB_A_acc": 83.4140},
                 "aum_usd_m": 96, "manager": "郑希"},
        "top10": [
            {"rank": 1, "code": "US912797TM97", "name": "B 01/21/27（美国国库券）", "weight": 11.45},
            {"rank": 2, "code": "US912797WB95", "name": "B 02/11/27（美国国库券）", "weight": 7.03},
            {"rank": 3, "code": "MSFT", "name": "微软公司", "weight": 5.49},
            {"rank": 4, "code": "AMZN", "name": "亚马逊公司", "weight": 4.73},
            {"rank": 5, "code": "HSBSUDD ID", "name": "汇丰环球流动基金-美元流动基金", "weight": 4.26},
            {"rank": 6, "code": "NET", "name": "Cloudflare股份有限公司", "weight": 4.09},
            {"rank": 7, "code": "KO", "name": "可口可乐", "weight": 3.85},
            {"rank": 8, "code": "V", "name": "维萨公司", "weight": 3.11},
            {"rank": 9, "code": "TMO", "name": "Thermo Fisher Scientific公司", "weight": 2.90},
            {"rank": 10, "code": "COHR", "name": "高意", "weight": 2.86}],
        "region": {"美国": 86.85, "中国内地": 7.24, "中国香港": 1.61, "其他": 4.30},
        "sector_top": {"信息科技": 37.52, "工业": 18.71, "必需性消费": 10.87, "金融": 5.41, "医疗保健": 4.99,
                       "非必需性消费": 4.83, "其他": 4.32,
                       "注": "另有美国国库券 11.15% 与汇丰美元流动基金 4.26%（合计约 15.4% 现金/短债类缓冲）"},
        "commentary": {
            "market": "2026年11月全球资本市场分化、波动率提升，费城半导体与纳指波动明显；A股主要指数上涨但内部分化；AI应用（网络安全、机器人、AI for Science等）活跃，全球算力产业链偏弱。",
            "positioning": "产品成立以来至报告期末主要超配AI科技（尤其AI算力），低配大金融。",
            "adjustment": "11月在控制整体节奏前提下，加大网络安全、大模型公司、消费品、医药及AI for Science相关标的配置比例。",
            "outlook": "全球利率维持高位、宏观短期难改，预计市场维持相对波动、趋势性机会有限，但较大幅度调整后部分全球权益资产配置性价比提升。"},
        "feeder": {"code": "HK0001370094", "name": "易方达（香港）全球动力成长联接基金", "inception": "2026-11-26",
                   "note": "联接基金月报尚未上线（官网仅基金说明书/产品资料概要）；净值有 HKD/RMB/USD 三类自 2026-11-27 起 20 个交易日；不与 master 持仓相加"},
    }
    # 重叠：master 前十大（剔除国库券/货基） vs 012920 2026-09-30 前十大 & 2026-06-30 全持仓
    hk_stocks = {"MSFT", "AMZN", "NET", "KO", "V", "TMO", "COHR"}
    t10 = tgt[tgt.report_date == "2026-09-30"]
    ov_top = sorted(hk_stocks & set(t10["code"].astype(str)))
    full = pd.read_csv(DATA / "holdings_full.csv", dtype={"code": str, "code_norm": str})
    fs = full[full.report_date.astype(str) == "2026-06-30"].copy()
    fs["code_u"] = fs["code"].astype(str).str.upper().str.replace(r"\.(O|N|HK|US)$", "", regex=True)
    ov_full = fs[fs["code_u"].isin(hk_stocks)][["code", "name_en", "name_cn", "pct_nav", "country"]].to_dict("records")
    hk_json["overlap"] = {"with_012920_top10_2026_09_30": ov_top,
                          "with_012920_full_2026_06_30": ov_full,
                          "note": "master 股票前十 7 只（不含 2 只美债 18.48% 与货基 4.26%）；012920 前十为半导体/AI硬件，风格交集在 AI 科技但个股几乎不重合"}
    # CAGR/区间表现
    perf = {"common_start": mm.date.min(), "common_end": mm.date.max(), "n": int(len(mm)),
            "corr_daily_usd_local": round(corr, 3),
            "cum_012920": round(float(m["nav_012"].iloc[-1] / m["nav_012"].iloc[0] - 1) * 100, 2),
            "cum_hk_master_usd": round(float(m["nav_hk"].iloc[-1] / m["nav_hk"].iloc[0] - 1) * 100, 2),
            "note": "012920 为人民币份额、master 为美元份额，未做汇率调整；仅作方向/相关性参考，不作标签"}
    # 与人民币换算的相关性（用 fx_mid.csv）
    try:
        fx = pd.read_csv(DATA / "fx_mid.csv")
        print("fx cols", fx.columns.tolist())
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
        print("fx skip", e)
    mr4 = {"hk_shadow": hk_json, "performance": perf}
    # feeder 跟踪
    if hk_f is not None:
        mm2 = hk_f[["date", "nav"]].merge(hk_hkd[["date", "nav"]], on="date", suffixes=("_f", "_m"))
        if len(mm2) > 3:
            mr4["feeder"] = {"n_common": int(len(mm2)), "corr": round(float(mm2["nav_f"].pct_change().corr(mm2["nav_m"].pct_change())), 3),
                             "cum_feeder": round(float(mm2["nav_f"].iloc[-1] / mm2["nav_f"].iloc[0] - 1) * 100, 2),
                             "cum_master": round(float(mm2["nav_m"].iloc[-1] / mm2["nav_m"].iloc[0] - 1) * 100, 2),
                             "note": "联接基金按 ≥90% 投资 master，不与 master 持仓相加"}
    (DATA / "hk_shadow.json").write_text(json.dumps(mr4["hk_shadow"], ensure_ascii=False, indent=2), encoding="utf-8")

    res = {"generated_at": "2026-12-31", "mr2_manager_style": mr2, "mr3_cohort": mr3, "mr4_hk_shadow": mr4, "mr6_ablation": mr6}
    (OUT / "r4_cohort_mr6.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"mr2": mr2["pairwise_overlap"], "mr3_coheld": (mr3["coheld_n"], mr3["coheld_weight_share"]),
                      "mr6": {"sample": mr6["sample"], "mae": {k: v["mae"] for k, v in mr6["metrics"].items()},
                              "sig": mr6["significance"], "verdict": mr6["verdict"]},
                      "mr4_perf": perf, "feeder": mr4.get("feeder")}, ensure_ascii=False, indent=1))


def _norm(c):
    import re
    c = str(c).strip().upper()
    c = re.sub(r"\.(O|N|HK|US|SH|SZ)$", "", c)
    if c.isdigit():
        return "A:" + c if len(c) == 6 else "HK:" + c.zfill(5)
    return "US:" + c


if __name__ == "__main__":
    main()
