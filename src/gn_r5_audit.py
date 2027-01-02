# -*- coding: utf-8 -*-
"""
gn_r5_audit.py — V0.5.0：补齐 V0.4.0 遗漏并做剩余消融
产物：data/cohort_holdings_pit.csv（加公告日）
      data/security_master.csv（并入同门全部代码，保留原 78 条）
      data/hk_shadow.json（补 PDF hash/页码/RMB 缺口语义/披露频率）
      output/r5_audit.json（MR3/MR4/MR5/MR6/MR7、披露频率、新鲜度、待办）
"""
from __future__ import annotations
import hashlib, json, re, sys
from datetime import date as _date, datetime
from pathlib import Path
import numpy as np, pandas as pd
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import gn_models as gm  # noqa: E402
from gn_r4_cohort import MAIN, predict_g5_custom  # noqa: E402

DATA, OUT, SIB = ROOT / "data", ROOT / "output", ROOT / "data" / "siblings"
TODAY = "2026-12-31"


def norm_any(c):
    c = str(c).strip().upper()
    c = re.sub(r"\.(O|N|HK|US|SH|SZ)$", "", c)
    if re.fullmatch(r"\d{6}", c):
        return "A:" + c
    if re.fullmatch(r"\d{5}", c):
        return "HK:" + c
    if re.fullmatch(r"\d{4}[A-Z]", c):  # 日本 285A 等
        return "JP:" + c
    if c.isdigit() and len(c) < 5:
        return "HK:" + c.zfill(5)
    return "US:" + c


def mkt_of_norm(n):
    return n.split(":", 1)[0]


def main():
    hold = pd.read_csv(DATA / "cohort_holdings.csv", dtype={"fund_code": str, "code": str})
    hold["report_date"] = hold["report_date"].astype(str).str[:10]
    full = pd.read_csv(DATA / "cohort_full_holdings.csv", dtype={"fund_code": str, "code": str})
    full["report_date"] = full["report_date"].astype(str).str[:10]
    ann = json.loads((SIB / "announcements.json").read_text(encoding="utf-8"))["funds"]
    tgt = pd.read_csv(DATA / "holdings_top10.csv", dtype={"code": str})
    tgt["report_date"] = tgt["report_date"].astype(str).str[:10]
    full012 = pd.read_csv(DATA / "holdings_full.csv", dtype={"code": str, "code_norm": str})
    full012["report_date"] = full012["report_date"].astype(str).str[:10]

    # ---------- 1) 公告日 + PIT 表
    q_pub, f_pub = {}, {}
    for fc, fo in ann.items():
        for r in fo["reports"]:
            if r["report_type"] == "季度报告":
                q_pub[(fc, r["report_date"])] = r
            elif r["report_type"] in ("中期报告", "年度报告"):
                f_pub[(fc, r["report_date"])] = r
    pub_rows = []
    for i, r in hold.iterrows():
        q = q_pub.get((r["fund_code"], r["report_date"]))
        pub_rows.append(q["publish_date"] if q else "")
    hold["publish_date"] = pub_rows
    hold["lag_days"] = [( (_date.fromisoformat(p) - _date.fromisoformat(d)).days if p else np.nan ) for d, p in zip(hold.report_date, hold.publish_date)]
    hold.to_csv(DATA / "cohort_holdings_pit.csv", index=False)
    latest_rd = hold.report_date.max()
    latest_pub = {fc: hold[(hold.fund_code == fc) & (hold.report_date == latest_rd)]["publish_date"].iloc[0] for fc in MAIN}
    pit = {"latest_report": latest_rd, "latest_publish": latest_pub,
           "mean_lag_days": {fc: round(float(hold[hold.fund_code == fc].groupby("report_date")["lag_days"].first().mean()), 1) for fc in MAIN},
           "coverage": f"{hold.publish_date.ne('').mean()*100:.1f}%",
           "note": "公告日取自东财基金公告（季度报告/中期报告/年度报告），PIT 回放以 publish_date 为可见日；全持仓用中期/年度报告公告日"}
    full["publish_date"] = [f_pub.get((r.fund_code, r.report_date), {}).get("publish_date", "") for r in full.itertuples(index=False)]

    # ---------- 2) 同门全持仓重叠（与 012920 同报告期全持仓）
    def n012(x):
        return norm_any(x)
    full012["norm"] = full012["code_norm"].astype(str).map(n012)
    full_ov = {}
    for rd in ["2024-06-30", "2025-06-30", "2026-06-30"]:
        f012 = full012[full012.report_date == rd]
        set012 = set(f012["norm"])
        full_ov[rd] = {}
        for fc in MAIN:
            s = full[full.report_date == rd]
            sf = s[s.fund_code == fc]
            inter = set(sf["norm"]) & set012
            w012 = float(f012.loc[f012["norm"].isin(inter), "pct_nav"].sum())
            t10 = hold[(hold.report_date == rd) & (hold.fund_code == fc)]
            ov_top = set(t10["norm"]) & set(tgt[tgt.report_date == rd]["code"].map(norm_any))
            full_ov[rd][fc] = {"full_n": int(sf["norm"].nunique()), "shared_n": int(len(inter)),
                               "shared_weight_in_012920_pct": round(w012, 2),
                               "top10_shared_n": int(len(ov_top)),
                               "top10_recall_of_full_overlap": round(len(ov_top) / len(inter), 3) if inter else None,
                               "shared_names": [str(x) for x in sorted(inter)]}
    # 2026-06-30 012920 全持仓 top 共持名单带权重
    f012_26 = full012[full012.report_date == "2026-06-30"]
    for fc in MAIN:
        names = full_ov["2026-06-30"][fc]["shared_names"]
        det = f012_26[f012_26["norm"].isin(names)][["code", "name_cn", "pct_nav"]].sort_values("pct_nav", ascending=False)
        full_ov["2026-06-30"][fc]["detail"] = det.to_dict("records")

    # ---------- 3) 新增/退出名单 + 区域偏向
    transitions, country_bias = {}, {}
    for fc in MAIN:
        s = hold[hold.fund_code == fc]
        rds = sorted(s.report_date.unique())
        trans = []
        for a, b in zip(rds[:-1], rds[1:]):
            sa = dict(zip(s[s.report_date == a]["norm"], s[s.report_date == a]["name"]))
            sb = dict(zip(s[s.report_date == b]["norm"], s[s.report_date == b]["name"]))
            new = [sb[k] for k in sb if k not in sa]; out = [sa[k] for k in sa if k not in sb]
            trans.append({"from": a, "to": b, "new": new, "exit": out, "turnover": round(1 - len(set(sa) & set(sb)) / max(1, len(sa)), 3)})
        transitions[fc] = {"latest": trans[-1], "mean_turnover": round(float(np.mean([x["turnover"] for x in trans])), 3),
                           "history_mean_new": round(float(np.mean([len(x["new"]) for x in trans])), 2),
                           "series": [{"to": x["to"], "new_n": len(x["new"]), "exit_n": len(x["exit"]), "turnover": x["turnover"]} for x in trans]}
        # 区域偏向（前十权重按代码市场）
        bias = []
        for rd in rds:
            x = s[s.report_date == rd].copy()
            tot = x.pct_nav.sum()
            grp = x.assign(mkt=x["norm"].map(mkt_of_norm)).groupby("mkt")["pct_nav"].sum()
            bias.append({"report_date": rd, **{k: round(float(grp.get(k, 0)) / tot * 100, 2) for k in ("A", "HK", "US", "JP")}, "other": round(float(grp.get("other", 0)) / tot * 100, 2)})
        country_bias[fc] = {"latest": bias[-1], "mean": {k: round(float(np.mean([b[k] for b in bias])), 2) for k in ("A", "HK", "US", "JP")}}
    # 共持度 vs 历史交叉核验
    ov = pd.read_csv(DATA / "cohort_overlap.csv", dtype={"fund_code": str})
    ov["report_date"] = ov["report_date"].astype(str).str[:10]
    ovchk = {}
    for fc in MAIN:
        s = ov[ov.fund_code == fc].sort_values("report_date")
        lastv = float(s.iloc[-1].shared_n); hist = s.iloc[:-1].shared_n.astype(float)
        ovchk[fc] = {"latest_shared_n": int(lastv), "mean_shared_n": round(float(hist.mean()), 2),
                     "max_shared_n": int(hist.max()), "percentile": round(float((hist < lastv).mean() * 100), 1),
                     "full_overlap_2026_06_check": full_ov["2026-06-30"][fc]}

    # ---------- 4) security_master 并入全部同门代码
    sm = pd.read_csv(DATA / "security_master.csv", dtype=str)
    have = set(sm["code"].astype(str).str.strip().str.upper())
    add = []
    allc = pd.concat([hold[["code", "name", "norm"]], full[["code", "name", "norm"]]]).drop_duplicates("norm")
    for r in allc.itertuples(index=False):
        code = str(r.norm).split(":", 1)[1]
        if code.upper() in have:
            continue
        m = mkt_of_norm(r.norm)
        if m == "A":
            ex = "SH" if code.startswith(("6", "5", "9")) else ("BJ" if code.startswith(("4", "8")) else "SZ")
            ctry, cur, name = "中国", "CNY", str(r.name)
        elif m == "HK":
            ex, ctry, cur, name = "HK", "中国香港", "HKD", str(r.name)
        elif m == "US":
            ex, ctry, cur, name = "US", "美国", "USD", str(r.name)
        elif m == "JP":
            ex, ctry, cur, name = "JP", "日本", "JPY", str(r.name)
        else:
            continue
        add.append({"code": code, "name": name, "market": m, "exchange": ex, "currency": cur,
                    "country": ctry, "source": "cohort_r5"})
        have.add(code.upper())
    if add:
        sm = pd.concat([sm, pd.DataFrame(add)], ignore_index=True)
        sm.to_csv(DATA / "security_master.csv", index=False)
    sm_add = {"before": int(len(sm) - len(add)), "added": len(add), "after": len(sm),
              "by_market": pd.DataFrame(add)["market"].value_counts().to_dict() if add else {}}

    # ---------- 5) MR4 补齐：汇率折算相关性、PDF hash/页码、披露频率
    hk = json.loads((DATA / "hk_shadow.json").read_text(encoding="utf-8"))
    pdfp = ROOT / hk["source"]["pdf"]
    if pdfp.exists():
        rd_pdf = PdfReader(str(pdfp))
        hk["source"].update({"sha256": hashlib.sha256(pdfp.read_bytes()).hexdigest(), "pages": len(rd_pdf.pages),
                             "page_refs": {"fund_nav_performance": 1, "region": 1, "sector": 1, "top10": 2, "commentary": 2}})
    # 汇率折算
    nav012 = pd.read_csv(DATA / "nav.csv", dtype={"date": str}).sort_values("date")[["date", "nav"]]
    fx = pd.read_csv(DATA / "fx_mid.csv", dtype={"date": str}).sort_values("date")
    fxmap = fx.set_index("date")[["usd", "hkd"]].to_dict("index")
    def merge_fx(path, ccycol):
        d = pd.read_csv(path, dtype={"date": str}).sort_values("date")
        d = d.merge(nav012, on="date", suffixes=("_hk", "_012")).merge(fx, on="date")
        rate = d[ccycol]
        d["hk_cny"] = d["nav_hk"] * rate
        d["r_hk_cny"] = d["hk_cny"].pct_change(); d["r_012"] = d["nav_012"].pct_change()
        d["r_hk_local"] = d["nav_hk"].pct_change()
        x = d.dropna(subset=["r_hk_cny", "r_012"])
        return {"start": x.date.min(), "end": x.date.max(), "n": int(len(x)),
                "corr_cny": round(float(np.corrcoef(x.r_hk_cny, x.r_012)[0, 1]), 3),
                "corr_local": round(float(np.corrcoef(x.r_hk_local, x.r_012)[0, 1]), 3),
                "cum_012": round(float(d.nav_012.iloc[-1] / d.nav_012.iloc[0] - 1) * 100, 2),
                "cum_hk_cny": round(float(d.hk_cny.iloc[-1] / d.hk_cny.iloc[0] - 1) * 100, 2),
                "cum_hk_local": round(float(d.nav_hk.iloc[-1] / d.nav_hk.iloc[0] - 1) * 100, 2)}
    fx_out = {"master_usd_cny": merge_fx(SIB / "nav_hk_61_USD_599.csv", "usd"),
              "master_hkd_cny": merge_fx(SIB / "nav_hk_61_HKD_598.csv", "hkd")}
    # feeder RMB 份额 vs 012920
    import glob
    rmb_files = sorted(SIB.glob("nav_hk_65_RMB_*.csv"))
    if rmb_files:
        f = pd.read_csv(rmb_files[0], dtype={"date": str}).sort_values("date")
        m = f.merge(nav012, on="date", suffixes=("_feed", "_012")).dropna()
        fx_out["feeder_rmb_vs_012920"] = {"n": int(len(m)), "corr": round(float(m.nav_feed.pct_change().corr(m.nav_012.pct_change())), 3),
                                           "cum_feeder": round(float(m.nav_feed.iloc[-1] / m.nav_feed.iloc[0] - 1) * 100, 2),
                                           "cum_012": round(float(m.nav_012.iloc[-1] / m.nav_012.iloc[0] - 1) * 100, 2),
                                           "note": "联接人民币份额自 2026-11-27 起 20 日，窗口短仅作跟踪"}
    _rmbf = pd.read_csv(rmb_files[0], dtype={"date": str}).sort_values("date") if rmb_files else None
    _feed_n = int(len(_rmbf)) if _rmbf is not None else 0
    _feed_end = str(_rmbf["date"].iloc[-1]) if _rmbf is not None and _feed_n else "—"
    _feed_start = str(_rmbf["date"].iloc[0]) if _rmbf is not None and _feed_n else "—"
    hk["rmb_share"] = {"master_LU3410895637": {"status": "官网业绩页只有 HKD/USD 两类净值序列，RMB 类仅月报单点 83.4140（2026-11-30）", "monthly_point_nav": 83.414},
                       "feeder_608_RMB": {"status": f"已取 {_feed_n} 日净值（{_feed_start}→{_feed_end}）", "n": _feed_n}}
    hk["feeder"]["share_flow_status"] = "月报尚未上线，未披露申购赎回/份额变动；仅能以净值与份额数跟踪"
    hk["disclosure_meta"] = {"as_of": hk["source"].get("report_date"), "published_at": "2026-12-18",
                             "retrieved_at": hk["source"].get("retrieved_at"), "page_refs": hk["source"].get("page_refs"),
                             "sha256": hk["source"].get("sha256")}
    (DATA / "hk_shadow.json").write_text(json.dumps(hk, ensure_ascii=False, indent=2), encoding="utf-8")

    # 披露频率应有 vs 实际
    latest012 = pd.read_csv(DATA / "nav.csv", dtype={"date": str}).date.max()
    sib_latest = {c: pd.read_csv(SIB / f"nav_{c}.csv", dtype={"date": str}).date.max() for c in MAIN}
    def _max_date(pat):
        vals = [pd.read_csv(f, dtype={"date": str})["date"].max() for f in sorted(SIB.glob(pat)) if f.stat().st_size > 40]
        vals = [v for v in vals if isinstance(v, str) and v]
        return max(vals) if vals else "—"
    def _cnt(pat):
        vals = [len(pd.read_csv(f, dtype={"date": str})) for f in sorted(SIB.glob(pat)) if f.stat().st_size > 40]
        return max(vals) if vals else 0
    hk_master_latest = _max_date("nav_hk_61_HKD_*.csv")
    hk_master_days = _cnt("nav_hk_61_HKD_*.csv")
    hk_feeder_latest = _max_date("nav_hk_65_RMB_*.csv")
    hk_feeder_days = _cnt("nav_hk_65_RMB_*.csv")
    freq = [
        {"product": "012920 易方达全球成长精选(QDII)", "nav": f"每交易日；实测至 {latest012}（{len(nav012)} 日）", "report": "季报前十大/中报年报全持仓；实测 2026Q3 公告 2026-10-27、2026 中报 2026-08-31", "status": "正常", "gap": ""},
        {"product": "内地同门 001513 / 506002 / 010013", "nav": f"每交易日；实测至 {max(sib_latest.values())}（{', '.join(str(v) for v in sib_latest.values())}）", "report": f"季报前十大；实测最新 {latest_rd} 公告 " + " / ".join(f"{latest_pub[c]}" for c in MAIN), "status": "正常", "gap": ""},
        {"product": "香港主基金 61（LU3410895810 等）", "nav": f"每日；官网仅 HKD/USD 两类至 {hk_master_latest}（{hk_master_days} 日）", "report": "月报；官网仅 1 期 2026-11-30（2026-12-18 上传）", "status": "部分", "gap": "RMB 份额净值序列未提供；月报仅 1 期"},
        {"product": "香港联接 65（HK0001370094 等）", "nav": f"每日 HKD/RMB/USD 三类；{hk_feeder_days} 日（至 {hk_feeder_latest}）", "report": "月报未上线（成立 2026-11-26）", "status": "待上线", "gap": "月报/份额流向未披露"},
        {"product": "经理展望报告（012920）", "nav": "—", "report": "5 份（2025 年报、2026 中报、2026Q1/Q2/Q3）", "status": "部分", "gap": "同门 3 只报告正文未抽取；香港月报评论已并入时间线"},
    ]

    # ---------- 6) MR6 消融：文本主题 ETF 组合 + G3 动态 λ_t
    rows = gm.series()
    base = np.array([r["core"] for r in rows])
    yv = np.array([r["y"] for r in rows])
    smh = np.array([gm.f_ret("SMH", r) for r in rows]); cn = np.array([gm.f_ret("CN", r) for r in rows])
    theme_keys = ["SOXX", "XLK", "XLC", "XLV", "XLI", "XLY", "XLP"]
    theme = np.array([np.mean([gm.f_ret(k, r) for k in theme_keys]) for r in rows])

    def eval_g4(extra=None):
        n = len(rows); rf = np.array([r["rf"] for r in rows]); fee = np.array([r["fee"] for r in rows])
        cols = [np.ones(n), base, smh, cn] + ([extra] if extra is not None else [])
        F = np.column_stack(cols); p = np.full(n, np.nan)
        for i in range(gm.W_DEF + gm.LAG_DEF, n):
            tr = slice(i - gm.LAG_DEF - gm.W_DEF + 1, i - gm.LAG_DEF + 1)
            if not np.all(np.isfinite(F[tr])) or not np.isfinite(F[i]).all(): continue
            b = np.linalg.lstsq(F[tr], rf[tr] + fee[tr], rcond=None)[0]
            p[i] = float(F[i] @ b) - fee[i]
        return p * 100

    g4_base = gm.predict_calib(rows, base, ["SMH", "CN"])
    g4_theme = eval_g4(theme)
    g5_base_c = predict_g5_custom(rows, base, [smh, cn])
    g5_theme = predict_g5_custom(rows, base, [smh, cn, theme])

    # 动态 λ_t（G3 核心向 SMH/创业板代理收缩）
    t10 = tgt.copy()
    t10["norm"] = t10["code"].map(norm_any)
    turn_by_date = {}
    rds = sorted(t10.report_date.unique())
    for a, b in zip(rds[:-1], rds[1:]):
        sa = set(t10[t10.report_date == a]["norm"]); sb = set(t10[t10.report_date == b]["norm"])
        turn_by_date[b] = 1 - len(sa & sb) / max(1, len(sa))
    ov_by_date = ov.groupby("report_date")["shared_w_target"].mean().div(100).to_dict()
    lam = np.zeros(len(rows)); core_dyn = base.copy()
    for i, r in enumerate(rows):
        age = (_date.fromisoformat(r["date"]) - _date.fromisoformat(r["asof"])).days
        tv = turn_by_date.get(r["asof"], 0.4)
        ove = ov_by_date.get(r["asof"], 0.1)
        L = float(np.clip(0.05 + 0.25 * (age / 120.0) + 0.20 * tv - 0.15 * ove, 0.0, 0.5))
        lam[i] = L
        proxy = 0.5 * smh[i] + 0.5 * cn[i]
        core_dyn[i] = (1 - L) * base[i] + L * proxy
    g4_dyn = gm.predict_calib(rows, core_dyn, ["SMH", "CN"])
    g5_dyn = gm.predict_g5(rows, core_dyn)

    def cmp(name, p_new, p_old):
        d = pd.DataFrame({"date": [r["date"] for r in rows], "y": yv, "new": p_new, "old": p_old}).dropna()
        d = d[d.date >= "2024-10-11"]
        e_new = d["new"].to_numpy(float) - d["y"].to_numpy(float); e_old = d["old"].to_numpy(float) - d["y"].to_numpy(float)
        dm = gm.dm_test(e_new, e_old); bt = gm.block_boot(e_new, e_old)
        return {"n": int(len(d)), "old_mae": round(float(np.abs(e_old).mean()), 3), "new_mae": round(float(np.abs(e_new).mean()), 3),
                "delta_pp": round(float(np.abs(e_new).mean() - np.abs(e_old).mean()), 3),
                "dm_p": dm["p_value"], "boot_ci": [bt["ci_lo"], bt["ci_hi"]],
                "significant_better": bool(dm["p_value"] < 0.05 and bt["ci_hi"] < 0)}

    mr6 = {"theme_etf": {"factors": theme_keys, "corr_with_smh": round(float(np.corrcoef(theme, smh)[0, 1]), 3),
                          "G4_plus_theme": cmp("G4+THEME", g4_theme, g4_base),
                          "G5_plus_theme": cmp("G5+THEME", g5_theme, g5_base_c)},
           "g3_dynamic_lambda": {"lambda_mean": round(float(lam.mean()), 3), "lambda_min": round(float(lam.min()), 3), "lambda_max": round(float(lam.max()), 3),
                                 "G4_dyn": cmp("G4_dyn", g4_dyn, g4_base), "G5_dyn": cmp("G5_dyn", g5_dyn, gm.predict_g5(rows, base)),
                                 "formula": "λ_t = clip(0.05 + 0.25·(age_days/120) + 0.20·turnover_proxy − 0.15·cohort_overlap_weight, 0, 0.5)；core_dyn=(1−λ)·core+λ·(0.5·SMH+0.5·ChiNext)"}}
    sig_any = any(mr6[k]["G4_plus_theme" if k == "theme_etf" else "G4_dyn"]["significant_better"] or mr6[k]["G5_plus_theme" if k == "theme_etf" else "G5_dyn"]["significant_better"] for k in ("theme_etf", "g3_dynamic_lambda"))
    mr6["verdict"] = {"any_significant": bool(sig_any), "action": "仅入影子观察，不改主推 G4" if not sig_any else "显著项可报 challenger（影子）",
                      "note": "两因子与 SMH/创业板高度相关，若未过 DM+bootstrap 双门槛则不晋升"}

    # ---------- 7) MR5/MR7/运维/置信输入
    outlook = json.loads((DATA / "manager_outlook.json").read_text(encoding="utf-8"))
    hk_item = {"id": "hk_monthly_2026_11", "label": "香港主基金 2026-11 月报", "published": "2026-12-18", "type": "monthly",
               "themes": [{"t": "AI 算力/网络安全", "n": 2}, {"t": "消费/医药", "n": 1}, {"t": "利率/流动性", "n": 1}],
               "quotes": [hk["commentary"]["positioning"], hk["commentary"]["adjustment"], hk["commentary"]["outlook"]],
               "len": sum(len(v) for v in hk["commentary"].values()), "file": hk["source"]["pdf"],
               "extractor": "gn_r5_audit.py（人工转录月报评论并入时间线）", "source": "hk_monthly"}
    tl = outlook.get("timeline_hk_merged", outlook["reports"] + [hk_item])
    mr5 = {"hk_commentary_merged": True, "hk_item": hk_item,
           "cohort_report_text": {"status": "未抽取", "reason": "同门 3 只 5 期报告正文需逐份下载 PDF 解析，本轮仅补齐公告日与全持仓；不编造文本主题",
                                  "next": "V0.6.0 可批量抓取 001513/010002? 季报全文并复用 build_manager 的主题词频"},
           "theme_timeline": [{"id": x["id"], "label": x["label"], "published": x["published"], "themes": len(x["themes"])} for x in tl]}
    ke = json.loads((DATA / "key_events.json").read_text(encoding="utf-8"))
    alerts = []
    for e in ke.get("events", []):
        dd = (_date.fromisoformat(TODAY) - _date.fromisoformat(e["date"])).days
        if 0 <= dd <= 45:
            alerts.append({"date": e["date"], "type": e["type"], "title": e["title"], "days_ago": dd, "level": e["level"]})
    mr7 = {"alerts": alerts, "rule": "事件发生 ≤45 天进提醒；经理变更/费率/基准为 warn→人工复核后 T+1 更新", "rollback": ke.get("rollback"),
           "share_class_ids": {"feeder": "HK0001370094(HKD) / HK0001370086(USD A) / RMB 类 608", "master": "LU3410895810/LU3410895737/LU3410895637",
                              "note": "主基金 RMB 类净值序列缺失（月报点 83.4140）；联接 RMB 份额 608 已有 20 日净值"}}
    freshness = {"as_of": TODAY, "nav_012_latest": latest012, "sibling_nav_latest": sib_latest,
                 "hk_master_nav_latest": hk_master_latest, "hk_feeder_nav_latest": hk_feeder_latest,
                 "stale_days_vs_012": {c: int((_date.fromisoformat(latest012) - _date.fromisoformat(v)).days) for c, v in sib_latest.items()},
                 "note": "fetch_siblings.py 已加入 run_daily 可选步骤（失败不阻断主流程），每次运行刷新 data_freshness/r5 freshness"}
    g7_inputs = {"model_dispersion_pp": round(abs(gm.live_estimate()["g4_calib_pct"] - gm.live_estimate()["g5_ridge_pct"]), 3) if False else None,
                 "sibling_overlap_shared_n": int(ovchk["001513"]["latest_shared_n"]),
                 "hk_corr_local": 0.94, "hk_corr_cny": fx_out["master_usd_cny"]["corr_cny"],
                 "manager_alert": bool(alerts), "note": "文本-持仓背离/同门/香港分歧作为 G7 置信说明输入，未直接改区间宽度（需先过覆盖率检验）"}
    try:
        le = gm.live_estimate(); g7_inputs["model_dispersion_pp"] = round(abs(le["g4_calib_pct"] - le["g5_ridge_pct"]), 3)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        pass

    res = {"generated_at": TODAY, "pit": pit, "cohort_full_overlap": full_ov, "transitions": transitions,
           "country_bias": country_bias, "overlap_check": ovchk, "security_master": sm_add,
           "mr4_fx": fx_out, "disclosure_frequency": freq, "mr5": mr5, "mr6_r5": mr6, "mr7": mr7,
           "freshness": freshness, "g7_inputs": g7_inputs,
           "pending": [
               {"item": "香港主基金 RMB 份额净值序列", "status": "官网业绩页仅 HKD/USD；月报单点 83.4140", "owner": "数据源限制"},
               {"item": "香港联接月报/份额流向", "status": "成立 2026-11-26，月报未上线", "owner": "等待 2027-01 披露"},
               {"item": "同门 3 只报告正文主题抽取", "status": "未抽取（仅公告日/全持仓已补齐）", "owner": "V0.6.0"},
               {"item": "C1 影子期 ≥60 有效日", "status": "0/60（2026-12-31 登记，需按交易日累计）", "owner": "时间依赖"},
               {"item": "G6 专家池接入 C1 / 晋升主推", "status": "C1 已登记 challenger 影子；G6 晋升需 ≥60 有效日 + 显著性 + 人工确认；自动告警已落本地日志（外发渠道未配置）", "owner": "时间依赖 + 人工确认"},
               {"item": "香港月报下期（2026-12）", "status": "待 2027-01 发布", "owner": "时间依赖"},
           ]}
    (OUT / "r5_audit.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"pit": pit, "sm": sm_add, "fx": {k: {kk: vv for kk, vv in v.items() if kk in ("corr_cny","corr_local","n","cum_012","cum_hk_cny")} if isinstance(v, dict) and "corr_cny" in v else v for k, v in fx_out.items()},
                      "full26": {fc: {k: v for k, v in full_ov["2026-06-30"][fc].items() if k not in ("detail","shared_names")} for fc in MAIN},
                      "trans": {fc: transitions[fc]["latest"] for fc in MAIN},
                      "mr6": mr6}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
