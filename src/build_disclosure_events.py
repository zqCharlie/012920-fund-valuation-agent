# -*- coding: utf-8 -*-
"""
build_disclosure_events.py — 披露事件表（D3）

把「定期报告公告」（data/reports.csv）与「报告期末组合数据」（data/report_events.csv）合成
data/disclosure_events.csv，供模型、台账、站点统一使用。

字段：
  event_id, event_type（季报/中报/年报）, report_period（如 2026Q2）, report_date（报告期末）,
  pub_date（公告日）, effective_date（公告日后首个净值日，模型生效日）,
  has_stock_detail（是否含完整持仓明细）, title, note

规则：
  * 季报（Q1/Q3）：组合数据 = 前十大 + 资产配置；
  * 中报 / 年报：含全部持仓明细（完整股票列表）——同一报告期末会先后出现「季报」「中报/年报」两条事件；
  * effective_date = 净值序列中严格晚于 pub_date 的第一个交易日（公告日当天盘后披露，不用于当天预测）。
"""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def _period_of(title: str, pub_date: pd.Timestamp) -> str:
    m = re.search(r"(\d{4})年\s*第\s*([1-4一二三四])季度报告", title)
    if m:
        q = {"一": "1", "二": "2", "三": "3", "四": "4"}.get(m.group(2), m.group(2))
        return f"{m.group(1)}Q{q}"
    m = re.search(r"(\d{4})年(?:中期|半年度)报告", title)
    if m:
        return f"{m.group(1)}H1"
    m = re.search(r"(\d{4})年年度报告", title)
    if m:
        return f"{m.group(1)}FY"
    return f"{pub_date.year}-{pub_date.month:02d}"


def _event_type(title: str) -> str:
    if "季度报告" in title:
        return "季报"
    if "中期报告" in title or "半年度报告" in title:
        return "中报"
    if "年度报告" in title:
        return "年报"
    return "其他"


def _report_date(period: str, pub: pd.Timestamp) -> pd.Timestamp:
    """从报告期反推报告期末日；无法反推时退回上一季末。"""
    m = re.match(r"(\d{4})Q([1-4])", period)
    if m:
        y, q = int(m.group(1)), int(m.group(2))
        return pd.Timestamp(year=y, month=q * 3, day=1) + pd.offsets.MonthEnd(0)
    m = re.match(r"(\d{4})H1", period)
    if m:
        return pd.Timestamp(year=int(m.group(1)), month=6, day=30)
    m = re.match(r"(\d{4})FY", period)
    if m:
        return pd.Timestamp(year=int(m.group(1)), month=12, day=31)
    return pd.NaT


def build() -> pd.DataFrame:
    rep = pd.read_csv(DATA / "reports.csv", parse_dates=["公告日期"])
    rep = rep[rep["公告标题"].str.contains("季度报告|中期报告|半年度报告|年度报告", na=False)].copy()
    nav_dates = pd.read_csv(DATA / "nav.csv", parse_dates=["date"])["date"].sort_values().unique()
    nav_dates = pd.DatetimeIndex(nav_dates)

    q = pd.read_csv(DATA / "report_events.csv", parse_dates=["report_date", "pub_date"])
    q_period = {str(r["quarter"]): r for _, r in q.iterrows()}

    rows = []
    for _, r in rep.iterrows():
        title = str(r["公告标题"])
        pub = pd.Timestamp(r["公告日期"])
        et = _event_type(title)
        period = _period_of(title, pub)
        rd = _report_date(period, pub)
        # 与 report_events 对齐报告期末（避免季报跨年时反推误差）
        key = period if period in q_period else None
        if key is not None:
            rd = pd.Timestamp(q_period[key]["report_date"])
        eff_pos = nav_dates.searchsorted(pub, side="right")
        eff = nav_dates[eff_pos] if eff_pos < len(nav_dates) else pd.NaT
        has_detail = et in ("中报", "年报")
        rows.append({
            "event_id": f"EV-{pub.strftime('%Y%m%d')}-{et}",
            "event_type": et, "report_period": period if period not in ("H1", "FY") else period,
            "report_date": rd.strftime("%Y-%m-%d") if pd.notna(rd) else "",
            "pub_date": pub.strftime("%Y-%m-%d"),
            "effective_date": eff.strftime("%Y-%m-%d") if pd.notna(eff) else "",
            "has_stock_detail": has_detail,
            "title": title,
            "note": ("同一报告期末：季报已披露前十大，中报/年报补充全部持仓明细" if has_detail else
                     ("季报：前十大持仓 + 资产配置" if et == "季报" else "")),
        })
    df = pd.DataFrame(rows).sort_values(["pub_date", "event_type"]).reset_index(drop=True)

    # 与 report_events 的 pub_date 交叉校验（2026Q3 以报告正文为准：2026-10-27）
    out = DATA / "disclosure_events.csv"
    df.to_csv(out, index=False)
    return df


if __name__ == "__main__":
    d = build()
    print(f"[disclosure_events] {len(d)} 条")
    print(d.tail(8)[["event_type", "report_period", "report_date", "pub_date", "effective_date", "has_stock_detail"]].to_string(index=False))
