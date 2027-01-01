# -*- coding: utf-8 -*-
"""
build_features.py — 构建 012920 的日度特征表（全部按“当时可知”口径对齐）

产物：
  data/features.csv        以基金净值日期为主键：净值、日收益、各因子收益、基准收益
  data/report_events.csv   每期季报：报告期、公告日、股票+存托凭证占净值比、前十大合计
  data/holdings_top10.csv  每期前十大持仓（季度末权重）
  data/snapshot_meta.json  数据截止日期等元信息
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

QUARTER_END = {1: "03-31", 2: "06-30", 3: "09-30", 4: "12-31"}
CN_NUM = {"一": 1, "二": 2, "三": 3, "四": 4, "1": 1, "2": 2, "3": 3, "4": 4}


def load_levels(nav_dates: pd.DatetimeIndex) -> pd.DataFrame:
    """把各指数的日收盘序列按“≤当前净值日最近一个交易日”对齐到净值日期。"""
    def align(path: Path, col: str = "close"):
        d = pd.read_csv(path, parse_dates=["date"]).sort_values("date")
        a = pd.merge_asof(pd.DataFrame({"date": nav_dates}), d[["date", col]], on="date",
                          direction="backward")
        return a[col].to_numpy()

    out = pd.DataFrame(index=nav_dates)
    for name in ["SOX", "NDX", "SPX", "IXIC", "ACWI", "HSTECH", "HSI", "CSI800", "CYB", "CBOND"]:
        out[name] = align(DATA / f"idx_{name}.csv")
    fx = pd.read_csv(DATA / "fx_mid.csv", parse_dates=["date"]).sort_values("date")
    m = pd.merge_asof(pd.DataFrame({"date": nav_dates}), fx, on="date", direction="backward")
    out["USDCNY"] = m["usd"].to_numpy()
    out["HKDCNY"] = m["hkd"].to_numpy()
    return out


def parse_report_events() -> pd.DataFrame:
    rep = pd.read_csv(DATA / "reports.csv")
    pat = re.compile(r"(\d{4})\s*年\s*第?\s*([1-4一二三四])\s*季度报告")
    rows = []
    for _, r in rep.iterrows():
        m = pat.search(str(r["公告标题"]))
        if not m:
            continue
        y, q = int(m.group(1)), CN_NUM[m.group(2)]
        rows.append({"report_date": pd.Timestamp(f"{y}-{QUARTER_END[q]}"),
                     "quarter": f"{y}Q{q}", "pub_date": pd.to_datetime(r["公告日期"])})
    return pd.DataFrame(rows).sort_values("report_date").reset_index(drop=True)


def build_top10():
    h = pd.read_csv(DATA / "holdings.csv", dtype={"code": str, "quarter": str})
    top = h.groupby("quarter", sort=False).head(10).copy()
    top["weight"] = top["weight_pct"].astype(float) / 100.0
    top["code"] = top["code"].str.strip()
    # quarter 形如 “2026年3季度股票投资明细”
    def q2date(s):
        m = re.match(r"(\d{4})年([1-4])季度", s)
        y, q = int(m.group(1)), int(m.group(2))
        return pd.Timestamp(f"{y}-{QUARTER_END[q]}")
    top["report_date"] = top["quarter"].map(q2date)
    top = top[["report_date", "seq", "code", "name", "weight", "shares_wan", "mktval_wan"]]
    return top.reset_index(drop=True)


def main():
    nav = pd.read_csv(DATA / "nav.csv", parse_dates=["date"]).sort_values("date").reset_index(drop=True)
    # 2022-01-11~2022-03-31 为周度披露期；2022-04-01 起为日度
    nav = nav[nav["date"] >= "2022-04-01"].reset_index(drop=True)
    nav["ret"] = nav["nav"].pct_change()
    dates = pd.DatetimeIndex(nav["date"])

    lv = load_levels(dates)
    feat = pd.DataFrame({"date": nav["date"], "nav": nav["nav"], "ret": nav["ret"]})

    # ---- 本地货币因子日收益（跨节假日按水平比值） ----
    for name in ["SOX", "NDX", "SPX", "IXIC", "ACWI", "HSTECH", "HSI", "CSI800", "CYB", "CBOND"]:
        feat[f"r_{name}"] = lv[name].pct_change().to_numpy()
    feat["fx_usd"] = lv["USDCNY"].pct_change().to_numpy()   # 人民币/美元 中间价变动
    feat["fx_hkd"] = lv["HKDCNY"].pct_change().to_numpy()

    # 人民币口径
    feat["r_ACWI_cny"] = (1 + feat["r_ACWI"]) * (1 + feat["fx_usd"]) - 1
    feat["r_HSI_cny"] = (1 + feat["r_HSI"]) * (1 + feat["fx_hkd"]) - 1
    feat["r_SOX_cny"] = (1 + feat["r_SOX"]) * (1 + feat["fx_usd"]) - 1

    # ---- 业绩基准复刻（2026-06-01 起基准变更，公告口径见 2026Q3 报告 p6） ----
    b1 = 0.65 * feat["r_CSI800"] + 0.20 * feat["r_ACWI_cny"] + 0.15 * feat["r_CBOND"]
    b2 = (0.30 * feat["r_ACWI_cny"] + 0.25 * feat["r_HSI_cny"] +
          0.30 * feat["r_CSI800"] + 0.15 * feat["r_CBOND"])
    feat["bench_ret"] = np.where(feat["date"] < "2026-06-01", b1, b2)

    # ---- 报告事件 & 仓位 ----
    ev = parse_report_events()
    aa = pd.read_csv(DATA / "asset_alloc.csv", parse_dates=["report_date"])
    ev = ev.merge(aa[["report_date", "stock_pct", "dr_pct", "cash_pct", "equity_pct", "net_assets_yi"]],
                  on="report_date", how="left")
    top = build_top10()
    ev["top10_weight"] = ev["report_date"].map(top.groupby("report_date")["weight"].sum())
    ev["top10_coverage"] = ev["top10_weight"] / ev["equity_pct"]
    ev.to_csv(DATA / "report_events.csv", index=False)
    top.to_csv(DATA / "holdings_top10.csv", index=False)

    feat.to_csv(DATA / "features.csv", index=False)
    meta = {
        "fund": "012920",
        "nav_start": str(feat["date"].min().date()),
        "nav_end": str(feat["date"].max().date()),
        "n_nav": int(len(feat)),
        "data_cut": "2026-12-31",
        "note": "因子收益按净值日期对齐：A股/港股/美股均取当地交易日 D 的收盘（美股 D 日为北京时间 D+1 凌晨收盘），"
                "汇率使用当日人民银行中间价；节假日以最近可得水平的比值自然跨过。",
    }
    (DATA / "snapshot_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    print(feat.tail(3).to_string())
    print("\nreport events:")
    print(ev[["quarter", "report_date", "pub_date", "equity_pct", "top10_weight", "top10_coverage"]].to_string())
    print("\nNaN check:", feat.isna().sum()[lambda s: s > 0].to_dict())


if __name__ == "__main__":
    main()
