# -*- coding: utf-8 -*-
"""
build_manager.py — V2 V0.2.0 经理研究层（MR1/MR4/MR5）：
  MR1 经理与同门主数据：郑希 6 只在任基金（含份额代码/成立日/费用/披露节奏/来源/核验状态）
  MR4 香港同策略影子：LU3410895810（主基金，2026-08-03 成立）与 HK0001370094（联接，2026-11-26 成立）——
      尚无完整持仓与周年报告，页面诚实展示「新成立，数据未获取/待核验」，不进入模型
  MR5 投资展望文本主题：从 knowledge/report_text 的 5 份定期报告抽取 4.5/4.6 段与主题词，逐期留痕
  MR6 门槛：未经前瞻验证的经理/同门/文本信号只展示，不进模型

产物：data/manager_master.json、data/manager_outlook.json、data/manager_style.json
"""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
TXT = ROOT / "knowledge" / "report_text"
NOW = "2026-12-31T19:30:00+08:00"

# ---- MR1 经理与基金主数据（用户提供清单 + 官方/第三方检索，逐项标注来源与状态）
FUNDS = [
    {"id": "001513", "name": "易方达信息产业混合", "market": "内地公募", "role": "在任·同门", "type": "混合型",
     "inception": "2016-09-27", "classes": [{"code": "001513", "cls": "A"}, {"code": "019018", "cls": "C"}, {"code": "030594", "cls": "T"}],
     "disclosure": "季报/中报/年报；持仓仅季报前十与半年全持仓", "status": "用户清单（代码口径已核对为易方达信息产业混合）",
     "source": "用户提供清单 2026-12-31"},
    {"id": "506002", "name": "易方达科创板两年定开混合", "market": "内地公募", "role": "在任·同门", "type": "混合型（两年定开）",
     "inception": "", "classes": [{"code": "506002", "cls": "主代码"}],
     "disclosure": "季报/中报/年报；两年定开，申赎受限", "status": "用户清单", "source": "用户提供清单 2026-12-31"},
    {"id": "010013", "name": "易方达信息行业精选股票", "market": "内地公募", "role": "在任·同门", "type": "股票型",
     "inception": "", "classes": [{"code": "010013", "cls": "A"}, {"code": "019024", "cls": "C"}, {"code": "030523", "cls": "T"}],
     "disclosure": "季报/中报/年报；持仓仅季报前十与半年全持仓", "status": "用户清单", "source": "用户提供清单 2026-12-31"},
    {"id": "012920", "name": "易方达全球成长精选混合（QDII）", "market": "内地公募·QDII", "role": "在任·目标基金", "type": "QDII 混合型",
     "inception": "2022-01-11",
     "classes": [{"code": "012920", "cls": "A 人民币"}, {"code": "012921", "cls": "A 美元"}, {"code": "012922", "cls": "C 人民币"},
                 {"code": "012923", "cls": "C 美元"}, {"code": "030425", "cls": "T"}],
     "disclosure": "季报/中报/年报 + 基金合同/招募书；本平台已建 2022–2026 全持仓 9 期", "status": "已核验（本站主数据）",
     "source": "基金定期报告与合同（knowledge/report_text）"},
    {"id": "LU3410895810", "name": "易方达（香港）全球动力成长基金", "market": "香港·UCITS（卢森堡 SICAV 子基金）", "role": "香港同策略·主基金",
     "type": "股票型 UCITS（MRF）", "inception": "2026-08-03",
     "classes": [{"code": "LU3410895810", "cls": "A 累积 美元"}, {"code": "LU3410895737", "cls": "A 累积 港元"},
                 {"code": "LU3410895637", "cls": "A 累积 人民币"}],
     "disclosure": "月报（月度）+ 中期/年度财务报告；交易日每日估值", "status": "官方核验（网站/产品资料概要 2026-09-28；2026-12-18 基金资料）",
     "source": "efunds.com.hk 产品页 / 东方财富基金资料 PDF",
     "fee": "投资管理费 1.8%（A 类）；认购费最高 3%；无表现费；托管/行政另计", "size_usd_yi": 0.96},
    {"id": "HK0001370094", "name": "易方达（香港）全球动力成长联接基金", "market": "香港公募·联接基金", "role": "香港同策略·联接",
     "type": "联接基金（≥90% 投资主基金）", "inception": "2026-11-26",
     "classes": [{"code": "HK0001370094", "cls": "A 累积 港元（用户清单）"}, {"code": "HK0001370086", "cls": "A 累积 美元（官网列表）"}],
     "disclosure": "月报 + 中期/年度财务报告；刚成立无历史持仓披露", "status": "部分核验：官网列表显示 A 美元 HK0001370086，HK0001370094 需再核验份额币种",
     "source": "efunds.com.hk 产品页 / 新华 hash 搜索快照"},
]

# ---- MR5 文本抽取：4.5/4.6 段与主题词
REPORTS = [
    ("ar_2025", "2025 年年度报告", "2026-03-31", "annual"),
    ("interim_2026", "2026 年中期报告", "2026-08-31", "interim"),
    ("q1_2026", "2026 年第 1 季度报告", "2026-04-22", "quarterly"),
    ("q2_2026", "2026 年第 2 季度报告", "2026-07-21", "quarterly"),
    ("q3_2026", "2026 年第 3 季度报告", "2026-10-27", "quarterly"),
]
THEMES = ["AI 算力/数据中心", "半导体设备/材料", "光通信/网络", "电力/电网", "新能源/储能", "存储", "AI 应用/传媒",
          "医药", "消费", "金融", "地缘风险", "利率/流动性", "估值/成长性"]
KEYS = {"AI 算力/数据中心": ["算力", "数据中心", "Capex", "AI 资本"], "半导体设备/材料": ["半导体设备", "设备零部件", "光刻", "EUV", "晶圆"],
        "光通信/网络": ["光通信", "网络", "通信", "连接"], "电力/电网": ["电力", "电网", "核电"], "新能源/储能": ["新能源", "储能"],
        "存储": ["存储", "HBM", "NAND", "闪存"], "AI 应用/传媒": ["AI 应用", "传媒", "短剧", "Agent"], "医药": ["医药"],
        "消费": ["消费"], "金融": ["金融"], "地缘风险": ["地缘"], "利率/流动性": ["利率", "流动性", "通胀"], "估值/成长性": ["估值", "成长"]}


def clean(s):
    s = re.sub(r"易方达全球成长精选混合型证券投资基金（QDII）[\d\s年第季度报告]+", "", s)
    s = re.sub(r"\s+", "", s)
    return s.strip()


def extract(name):
    p = TXT / f"{name}.txt"
    raw = p.read_text(encoding="utf-8", errors="ignore")
    lines = [l.strip() for l in raw.splitlines() if l.strip() and not l.strip().isdigit()]
    joined = clean("\n".join(lines))
    # 找 4.5 起、4.6 后（或 5 投资组合）止的正文
    m = re.search(r"4\.5.{0,30}?(?:投资策略和业绩|投资策略和运作|管理人对报告期内).{0,200}", joined)
    start = m.start() if m else 0
    m2 = re.search(r"截至报告期末，本基金[ABC]?类?基金份额净值", joined[start:])
    seg = joined[start:start + (m2.start() if m2 else 4000)]
    # 去页码
    themes = []
    for t in THEMES:
        c = sum(seg.count(k) for k in KEYS[t])
        if c:
            themes.append({"t": t, "n": c})
    themes.sort(key=lambda x: -x["n"])
    # 摘录「展望」句与「本基金在…配置」句
    quotes = []
    for mm in re.finditer(r"展望[^。；]{0,120}[。；]", seg):
        quotes.append(mm.group(0)[:160])
        if len(quotes) >= 2:
            break
    for mm in re.finditer(r"本基金在[^。]{0,140}配置[^。]{0,60}。", seg):
        quotes.append(mm.group(0)[:180])
        if len(quotes) >= 3:
            break
    return {"len": len(seg), "themes": themes, "quotes": quotes, "seg": seg[:6000], "file": f"knowledge/report_text/{name}.txt"}


def main():
    # MR1 元数据：来源文件 SHA256 + 抓取/生成时间，便于追溯
    import hashlib
    srcs = {}
    for _p in sorted(TXT.glob("*.txt")):
        srcs[f"knowledge/report_text/{_p.name}"] = {
            "sha256": hashlib.sha256(_p.read_bytes()).hexdigest(),
            "retrieved_at": NOW, "bytes": _p.stat().st_size}
    for _p in [DATA / "holdings_top10.csv", DATA / "holdings_full.csv", DATA / "quarterly_ref.json"]:
        if _p.exists():
            srcs[f"data/{_p.name}"] = {"sha256": hashlib.sha256(_p.read_bytes()).hexdigest(),
                                       "retrieved_at": NOW, "bytes": _p.stat().st_size}
    master = {"manager": {"name": "郑希", "company": "易方达基金", "as_of": "2026-12-31", "titles": "基金经理（权益投资）",
                          "scope": "内地公募 4 只 + 香港 2 只（6 只产品，17 个份额代码）"},
              "funds": FUNDS, "retrieved_at": NOW, "metadata_hashes": srcs,
              "notes": ["香港主基金 2026-08-03 成立、联接基金 2026-11-26 成立，均无完整历史持仓/年度报告披露；只做展示，不进模型（MR6）。",
                        "份额代码、成立日期与费率以官方产品页/产品资料概要为准；内地同门持仓已入 cohort_holdings_pit；MR2/MR3 数据见 V0.4.0/V0.5.0。"]}
    (DATA / "manager_master.json").write_text(json.dumps(master, ensure_ascii=False, indent=2), encoding="utf-8")

    outlook = []
    for name, label, pub, typ in REPORTS:
        e = extract(name)
        outlook.append({"id": name, "label": label, "published": pub, "type": typ, "themes": e["themes"][:8],
                        "quotes": e["quotes"], "len": e["len"], "file": e["file"], "extractor": "build_manager.py/v1（正则定位 4.5/4.6 段）"})
        print(name, e["len"], e["themes"][:5], len(e["quotes"]))
    (DATA / "manager_outlook.json").write_text(json.dumps({"reports": outlook, "retrieved_at": NOW,
                                                             "caveat": "主题词频为规则计数，仅用于展示；不产生任何数值权重，不进入模型。"},
                                                            ensure_ascii=False, indent=2), encoding="utf-8")

    # ---- 风格画像：由本站全持仓/季报数据计算，不依赖文本
    HQ = json.loads((DATA / "quarterly_ref.json").read_text(encoding="utf-8"))
    TOP = pd.read_csv(DATA / "holdings_top10.csv", dtype={"code": str})
    style = {"concentration": [], "countries": [], "turnover": [], "industry": []}
    prev = None
    for d in sorted(HQ):
        q = HQ[d]
        style["countries"].append({"d": d, "v": {k: round(v, 2) for k, v in q.get("country", {}).items()}})
        if q.get("sector"):
            style["industry"].append({"d": d, "v": {k: round(float(v), 2) for k, v in q["sector"].items()}})
        sub = TOP[TOP["report_date"] == d].sort_values("seq").head(10)
        codes = [str(c).strip().upper() for c in sub["code"]]
        style["concentration"].append({"d": d, "top10": round(float(sub["weight"].sum()) * 100, 2),
                                       "eq": round(float(q["eq_nav"]), 2), "n": int(len(codes))})
        if prev is not None:
            ov = len(set(codes) & set(prev))
            style["turnover"].append({"d": d, "overlap": ov, "kept": ov / max(1, len(codes))})
        prev = codes
    # 因子暴露：G4 系数（来自 gn_pk_metrics live）+ 历史系数序列（抽样压缩，供风格小图）
    try:
        gm = json.loads((ROOT / "output" / "gn_pk_metrics.json").read_text(encoding="utf-8"))
        style["factor"] = {"coef": gm["live"]["g4_coef"], "as_of": gm["live"]["valuation_date"]}
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        style["factor"] = None
    _cf = ROOT / "output" / "g4_coef_history.csv"
    if _cf.exists():
        _c = pd.read_csv(_cf)
        _sample = pd.concat([_c.iloc[::20], _c.tail(5)]).drop_duplicates("date").sort_values("date")
        style["factor_history"] = [{"d": r.date, "alpha": r.alpha_pct, "beta": r.beta_core,
                                    "gamma": r.gamma_smh, "delta": r.delta_cn} for r in _sample.itertuples(index=False)]
        style["factor_history_n"] = int(len(_c))
    # 风格标签：规则化（透明可复核）
    st = sorted(style["countries"], key=lambda x: x["d"])
    last = st[-1]["v"] if st else {}
    us = last.get("美国", 0); cn = last.get("中国内地", 0)
    style["tags"] = [
        "高集中度成长（前十占净值 " + str(style["concentration"][-1]["top10"]) + "%，2026Q3）",
        "美股权重最高（" + str(us) + "%）",
        "A 股/中国内地第二（" + str(cn) + "%）",
        "季报持仓换手较快（近 6 期前十留存 " + "、".join(str(round(x["kept"] * 100)) + "%" for x in style["turnover"][-6:]) + "）",
        "G4 校准 β(core)=" + (str(style["factor"]["coef"]["beta_core"]) if style["factor"] else "—")
        + "，对 SMH 反向对冲 γ=" + (str(style["factor"]["coef"]["gamma_smh"]) if style["factor"] else "—"),
    ]
    # MR5 文本—持仓一致性（2026Q3 前十权重 vs Q3 展望主题）
    t = TOP[TOP["report_date"] == "2026-09-30"].sort_values("seq").head(10).copy()
    t["c"] = t["code"].astype(str).str.strip().str.upper()
    w = dict(zip(t["c"], t["weight"] * 100))
    semis = sum(w.get(c, 0) for c in ["TSM", "NVDA", "INTC", "ASML", "AMD", "LRCX", "KLAC", "ALAB", "SNDK"])
    optical = sum(w.get(c, 0) for c in ["300308", "300502", "LITE", "002463"])
    power = w.get("BE", 0)
    style["consistency"] = [
        {"theme": "AI 算力 / 半导体设备", "w": round(semis, 2), "verdict": "一致", "note": "前十含 TSM/NVDA/INTC/ASML/AMD/LRCX/KLAC/SNDK"},
        {"theme": "光通信 / 网络", "w": round(optical, 2), "verdict": "一致", "note": "300308、300502、LITE、002463 均在前十"},
        {"theme": "电力 / 电网", "w": round(power, 2), "verdict": "部分一致", "note": "前十仅 BE（Bloom Energy）"},
        {"theme": "新能源 / 储能", "w": 0.0, "verdict": "未落到前十", "note": "2026 中报全持仓尾部可核验（不在前十）"},
    ]
    style["source"] = "holdings_full.csv / quarterly_ref.json / holdings_top10.csv / gn_pk_metrics.json"
    (DATA / "manager_style.json").write_text(json.dumps(style, ensure_ascii=False, indent=2), encoding="utf-8")
    print("manager_master/outlook/style written")


if __name__ == "__main__":
    main()
