# -*- coding: utf-8 -*-
"""build_asset_bridge.py — D6：报告期资产结构（资产类别桥）+ 份额类别与费率版本

产物：
  data/asset_bridge.csv           报告日硬锚（资产类别、金额、占总投资比、占净值比、是否估计、来源）
  data/asset_bridge_estimated.csv 报告间滚动估计（月末前向填充，明确 is_estimate=True，不伪造日账）
  data/fee_schedule.csv           份额类别 × 费率项 × 有效期（A/C/T；T 2026-11-30 生效，2026-12-31 前销售服务费 0%，2027-01-01 起 0.40%）
  data/share_classes.csv          A/C/T 与美元份额代码、币种、生效日/状态
"""
from __future__ import annotations
import json, re
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

ITEM_ALIAS = {"银行存款和结算备付金合计": "银行存款和结算备付金合计", "其他资产": "其他各项资产",
              "其他各项资产": "其他各项资产", "买入返售金融资产": "买入返售金融资产",
              "固定收益投资": "固定收益投资", "基金投资": "基金投资", "权益投资": "权益投资"}


def build_asset_bridge():
    raw = json.loads((DATA / "holdings_full_ref.json").read_text(encoding="utf-8"))
    hard = {}
    for asof, v in raw.items():
        recs = []
        for a in v.get("assets", []):
            item = re.sub(r"\s+", "", str(a.get("item", "")))
            if not item or item == "合计":
                continue
            item = ITEM_ALIAS.get(item, item)
            recs.append({"report_date": asof, "pub_date": v.get("published"), "item": item,
                         "value": a.get("value"), "pct_total": a.get("pct_total"),
                         "is_estimate": False, "source": "定期报告·资产组合", "note": ""})
        hard[asof] = recs
    # 季报权益仓位（占基金总资产）与基金投资/存款/其他（若有）
    q = json.loads((DATA / "quarterly_ref.json").read_text(encoding="utf-8"))
    for asof, v in q.items():
        if asof in hard and hard[asof]:
            # 同日有中报/年报硬锚时以定期报告为准，仅补季报更早的公告日注释
            continue
        recs = []
        eq_assets = v.get("equity_pct_assets")
        if eq_assets is not None:
            recs.append({"report_date": asof, "pub_date": v.get("disclosed"), "item": "权益投资",
                         "value": v.get("equity_value"), "pct_total": eq_assets,
                         "is_estimate": False, "source": "季度报告·权益仓位",
                         "note": f"占基金资产净值 {v.get('eq_nav')}%"})
        for a in v.get("assets") or []:
            item = ITEM_ALIAS.get(re.sub(r"\s+", "", str(a.get("item", ""))), re.sub(r"\s+", "", str(a.get("item", ""))))
            if item in ("", "合计", "权益投资"):
                continue
            if a.get("pct") is None:
                continue
            recs.append({"report_date": asof, "pub_date": v.get("disclosed"), "item": item,
                         "value": None, "pct_total": a.get("pct"),
                         "is_estimate": False, "source": "季度报告·资产组合", "note": ""})
        if recs:
            known = sum(float(r["pct_total"] or 0) for r in recs)
            resid = round(100.0 - known, 2)
            if resid > 0.5:
                recs.append({"report_date": asof, "pub_date": v.get("disclosed"),
                             "item": "未解析差额（存款/其他，季报未抽样）", "value": None,
                             "pct_total": resid, "is_estimate": True, "source": "季报·轧差估计",
                             "note": "仅用于资产结构闭合，不进入模型权重"})
            hard[asof] = recs
    rows = [r for asof in sorted(hard) for r in hard[asof]]
    df = pd.DataFrame(rows).sort_values(["report_date", "item"]).reset_index(drop=True)
    df.to_csv(DATA / "asset_bridge.csv", index=False)

    # 报告间滚动（月末前向填充，明确估计标记；不冒充日账）
    anchors = sorted(df["report_date"].unique())
    dates = pd.date_range("2022-06-30", "2026-12-31", freq="ME")
    est = []
    for d in dates:
        ds = d.strftime("%Y-%m-%d")
        passed = [a for a in anchors if a <= ds]
        if not passed:
            continue
        a = passed[-1]
        for r in df[df["report_date"] == a].itertuples(index=False):
            est.append({"date": ds, "anchor_date": a, "item": r.item, "pct_total": r.pct_total,
                        "is_estimate": ds != a, "source": "报告日硬锚" if ds == a else "报告间前向滚动估计"})
    pd.DataFrame(est).to_csv(DATA / "asset_bridge_estimated.csv", index=False)
    return df


def build_fee_schedule():
    sc = [
        {"share_class": "A", "code": "012920", "currency": "CNY", "effective_from": "2022-01-11",
         "effective_to": "", "status": "存续", "note": "A 类人民币（本系统估值对象，回测口径）"},
        {"share_class": "A", "code": "012921", "currency": "USD", "effective_from": "2022-01-11",
         "effective_to": "", "status": "存续", "note": "A 类美元现汇"},
        {"share_class": "C", "code": "012922", "currency": "CNY", "effective_from": "2022-01-11",
         "effective_to": "", "status": "存续", "note": "C 类人民币（计提销售服务费）"},
        {"share_class": "C", "code": "012923", "currency": "USD", "effective_from": "2022-01-11",
         "effective_to": "", "status": "存续", "note": "C 类美元现汇"},
        {"share_class": "T", "code": "030425", "currency": "CNY", "effective_from": "2026-11-30",
         "effective_to": "", "status": "存续（2026-11-30 新增）",
         "note": "T 类人民币，面向基金投顾业务个人投资者；管理费 0.72% + 托管 0.20%；销售服务费标准 0.40%，2026-11-30 至 2026-12-31 优惠 0%"},
    ]
    pd.DataFrame(sc).to_csv(DATA / "share_classes.csv", index=False)
    fs = []
    rows = [
        # class, codes, item, rate, from, to, note
        ("A", "012920/012921", "管理费", 0.0120, "2022-01-11", "", "基金合同：A 类管理费年费率 1.20%"),
        ("A", "012920/012921", "托管费", 0.0020, "2022-01-11", "", "基金合同：A 类托管费年费率 0.20%"),
        ("A", "012920/012921", "销售服务费", 0.0, "2022-01-11", "", "A 类不收取销售服务费；A 类合计 1.40%/年 → 模型按 1.40%/365×天数 扣减"),
        ("C", "012922/012923", "管理费", 0.0120, "2022-01-11", "", "基金合同：C 类管理费年费率 1.20%"),
        ("C", "012922/012923", "托管费", 0.0020, "2022-01-11", "", "基金合同：C 类托管费年费率 0.20%"),
        ("C", "012922/012923", "销售服务费", 0.0040, "2022-01-11", "", "2025 年报/2026 中报：C 类销售服务费年费率 0.40%；合计 1.80%/年（本系统未用它做回测标签）"),
        ("T", "030425", "管理费", 0.0072, "2026-11-30", "", "易方达 2026-11-30《关于旗下部分基金增设 T 类基金份额并修订基金合同、托管协议的公告》：T 类管理费 0.72%"),
        ("T", "030425", "托管费", 0.0020, "2026-11-30", "", "同上：T 类托管费 0.20%"),
        ("T", "030425", "销售服务费", 0.0, "2026-11-30", "2026-12-31", "公告：T 类销售服务费率优惠活动，优惠后 0%/年；活动时间为 T 类生效日（2026-11-30）至 2026-12-31（含）"),
        ("T", "030425", "销售服务费", 0.0040, "2027-01-01", "", "公告：优惠期后 T 类销售服务费恢复标准年费率 0.40%；产品资料概要（2026-12-28）亦载明 0.40%，并约定直销/持有超一年部分在赎回或终止时返还"),
    ]
    for sc_, code, item, rate, eff, eff_to, note in rows:
        fs.append({"share_class": sc_, "share_codes": code, "fee_item": item, "annual_rate": rate,
                   "effective_from": eff, "effective_to": eff_to, "note": note})
    df = pd.DataFrame(fs)
    df.to_csv(DATA / "fee_schedule.csv", index=False)
    return df


if __name__ == "__main__":
    a = build_asset_bridge(); f = build_fee_schedule()
    print("[asset_bridge]", len(a), "rows", a["report_date"].nunique(), "periods;", a["item"].unique().tolist())
    print(a.groupby("report_date")["pct_total"].sum().round(2).to_string())
    print("[fee_schedule]", len(f), "rows")
    print(f[["share_class", "fee_item", "annual_rate", "effective_from", "effective_to"]].to_string(index=False))
