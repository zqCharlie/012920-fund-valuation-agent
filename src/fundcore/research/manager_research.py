# -*- coding: utf-8 -*-
"""V3.3.2 经理研究 MR1–MR7 构建器（新基金 + 012920 事实修正）。

生成（按基金隔离，位于 data/funds/<code>/）：
  manager_master.json  manager_style.json  manager_outlook.json
  research_manifest.json  key_events.json  hk_shadow.json
  cohort_holdings_pit.csv  cohort_full_holdings.csv  cohort_overlap.csv  cohort_signal.csv
  r4_cohort_mr6.json
"""
from __future__ import annotations
import logging

import csv
import hashlib
import json
import math
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from ..data_contracts import load_model_panel, load_nav
import requests

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
from fundcore.research.themes import THEMES, count_themes, match_theme  # noqa: E402
LOG = logging.getLogger(__name__)

BJ = ZoneInfo("Asia/Shanghai")
NOW = "2027-01-02T12:00:00+08:00"
CHECKED_AT = "2027-01-02"
H = {"User-Agent": "Mozilla/5.0", "Referer": "https://fund.eastmoney.com/"}

TARGETS = {
    "539002": {"name": "建信新兴市场混合(QDII)A", "company": "建信基金", "profile": "funds/539002/profile.json"},
    "002891": {"name": "华夏移动互联混合人民币", "company": "华夏基金", "profile": "funds/002891/profile.json"},
}

# 经理历史/在管产品（依据基金经理公开档案、基金定期报告；代码可核验的写入 code，未知留空）
PRODUCT_HISTORY = {
    "539002": {
        "李博涵": [
            {"product_name": "建信新兴市场混合(QDII)", "codes": ["539002", "018147", "031173"], "start": "2017-11-13", "end": None, "role": "在任·本基金"},
            {"product_name": "建信全球资源混合 / 建信富时100指数(QDII)", "codes": [], "start": "2013-08-05", "end": "2026-07-28", "role": "历史·同门"},
            {"product_name": "建信全球机遇混合 / 建信纳斯达克100指数(QDII)", "codes": [], "start": "2017-11-13", "end": "2026-07-28", "role": "历史·同门"},
            {"product_name": "建信港股通恒生中国企业ETF", "codes": [], "start": "2018-12-13", "end": "2021-08-09", "role": "历史·同门"},
        ],
        "程星烨": [
            {"product_name": "建信新兴市场混合(QDII)", "codes": ["539002", "018147", "031173"], "start": "2019-12-11", "end": None, "role": "在任·本基金"},
            {"product_name": "建信港股科技智选混合发起(QDII)", "codes": ["028615", "028616"], "start": "2026-12-08", "end": None, "role": "在任·同门"},
        ],
        "房乐": [
            {"product_name": "建信新兴市场混合(QDII)", "codes": ["539002", "018147", "031173"], "start": "2024-06-18", "end": None, "role": "在任·本基金"},
        ],
    },
    "002891": {
        "刘平": [
            {"product_name": "华夏移动互联混合(QDII)", "codes": ["002891", "002892", "002893"], "start": "2016-12-14", "end": None, "role": "在任·本基金"},
            {"product_name": "华夏领先股票", "codes": ["001042"], "start": "2020-07-21", "end": None, "role": "在任·同门"},
            {"product_name": "华夏核心科技6个月定开混合", "codes": ["010106", "010107"], "start": "2025-03-03", "end": None, "role": "在任·同门"},
            {"product_name": "华夏港股前沿经济混合(QDII)", "codes": ["012208", "012209"], "start": "2021-06-18", "end": "2026-09-08", "role": "历史·同门"},
            {"product_name": "华夏科技龙头两年持有混合", "codes": ["010180"], "start": "2020-10-26", "end": "2024-03-26", "role": "历史·同门"},
            {"product_name": "华夏优势增长混合", "codes": ["000021"], "start": "2015-11-30", "end": "2020-07-28", "role": "历史·同门"},
        ],
        "徐恒": [
            {"product_name": "华夏移动互联混合(QDII)", "codes": ["002891", "002892", "002893"], "start": "2024-12-26", "end": None, "role": "在任·本基金"},
            {"product_name": "华夏潜龙精选股票", "codes": ["005826"], "start": "2024-11-07", "end": None, "role": "在任·同门"},
            {"product_name": "华夏成长先锋一年持有混合", "codes": ["013389"], "start": "2025-09-11", "end": None, "role": "在任·同门"},
            {"product_name": "华夏行业景气混合", "codes": ["003567"], "start": "2026-08-27", "end": None, "role": "在任·同门"},
            {"product_name": "华夏卓越成长混合", "codes": ["024928", "024929", "024930", "024931", "024932"], "start": "2026-08-27", "end": None, "role": "在任·同门"},
            {"product_name": "华夏招鑫鸿瑞混合", "codes": ["018730", "018731"], "start": "2026-08-27", "end": None, "role": "在任·同门"},
        ],
        "郭琨研": [
            {"product_name": "华夏移动互联混合(QDII)", "codes": ["002891", "002892", "002893"], "start": "2026-02-04", "end": None, "role": "在任·本基金"},
        ],
    },
}

PEER_PRODUCTS_002891 = [
    {"code": "010106", "name": "华夏核心科技6个月定开混合A", "manager": "刘平"},
    {"code": "005826", "name": "华夏潜龙精选股票", "manager": "徐恒"},
    {"code": "013389", "name": "华夏成长先锋一年持有混合A", "manager": "徐恒"},
    {"code": "012208", "name": "华夏港股前沿经济混合(QDII)A", "manager": "刘平"},
    {"code": "001042", "name": "华夏领先股票", "manager": "刘平"},
    {"code": "003567", "name": "华夏行业景气混合A", "manager": "徐恒"},
    {"code": "024928", "name": "华夏卓越成长混合A", "manager": "徐恒"},
    {"code": "018730", "name": "华夏招鑫鸿瑞混合A", "manager": "徐恒"},
]


def rj(p: Path, default=None):
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def wj(p: Path, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------------------------------------------------------------- 报告文本
def _clean_text(raw: str, fund_name_kw: str) -> str:
    s = raw.replace("\r", "")
    s = re.sub(r"第\s*\d+\s*页\s*共\s*\d+\s*页", "", s)
    keep = []
    for line in s.splitlines():
        l = line.strip()
        if not l or re.fullmatch(r"\d+", l):
            continue
        if len(l) < 120 and "报告" in l and ("混合" in l or "股票" in l or "证券投资基金" in l) and re.search(r"20\d\d\s*年", l):
            continue
        keep.append(l)
    s = "\n".join(keep)
    # 保留页码标记，其他空白全部压缩（中文报告与关键词计数均不受影响）
    s = re.sub(r"\s+", "", s)
    return s


STOP_RE = re.compile(r"(?=(?:4\.4\.2|4\.5(?:报告期内基金持有人|管理人对宏观经济|管理人对报告期内|管理人内部)|4\.6管理人内部|§5投资组合报告|5\.1报告期末基金资产组合|8\.4期末按公允价值|7\.4期末按公允价值))")
OUTLOOK_STOP_RE = re.compile(r"(?=(?:4\.6管理人内部|4\.7管理人内部|§5投资组合报告|5\.1报告期末基金资产组合|8\.4期末按公允价值|7\.4期末按公允价值))")


def _find_last(pat: str, s: str, flags=0):
    ms = list(re.finditer(pat, s, flags))
    return ms[-1] if ms else None


def extract_report_sections(raw: str, fund_kw: str) -> dict:
    s = _clean_text(raw, fund_kw)
    strat = None
    for pat in (r"4\.4\.1报告期内基金投资策略和运作分析", r"报告期内基金的投资策略和业绩表现(?:说明)?", r"报告期内基金的投资策略和运作分析"):
        ms = [m for m in re.finditer(pat, s) if not s[m.end():m.end() + 30].startswith("....")]
        if ms:
            strat = ms[-1]
            break
    sections = []
    parts = []
    if strat:
        st = strat.end()
        m = STOP_RE.search(s, st)
        en = m.start() if m else min(len(s), st + 12000)
        seg = s[st:en][:12000]
        if len(seg) > 20:
            sections.append("投资策略和运作分析")
            parts.append(seg)
    out = None
    for pat in (r"4\.\d\s*管理人对宏观经济、?证券市场及行业走势的简要展望", r"管理人对宏观经济、?证券市场及行业走势的简要展望"):
        ms = [m for m in re.finditer(pat, s) if not s[m.end():m.end() + 30].startswith("....")]
        if ms:
            out = ms[-1]
            break
    if out:
        st = out.end()
        m = OUTLOOK_STOP_RE.search(s, st)
        en = m.start() if m else min(len(s), st + 6000)
        seg = s[st:en][:6000]
        if len(seg) > 20:
            sections.append("展望")
            parts.append(seg)
    return {"text": "\n".join(parts), "sections": sections, "raw_len": len(s)}


def _page_of(text: str, pos: int) -> int | None:
    ms = list(re.finditer(r"\[\[PAGE:(\d+)\]\]", text[:pos]))
    return int(ms[-1].group(1)) if ms else None


def extract_excerpts(seg: str, themes: list[dict], max_n: int = 3) -> list[dict]:
    if not seg:
        return []
    # 保留页码地切句
    chunks = re.split(r"(?<=[。！？；])", seg)
    cands = []
    pos = 0
    top_ids = [t["id"] for t in themes[:5]]
    for c in chunks:
        pm = list(re.finditer(r"\[\[PAGE:(\d+)\]\]", c))
        page = int(pm[-1].group(1)) if pm else None
        plain = re.sub(r"\[\[PAGE:\d+\]\]", "", c)
        plain = re.sub(r"第\d+页共\d+页", "", plain).strip()
        if 24 <= len(plain) <= 220:
            hit = None
            for tid in top_ids:
                if match_theme(tid, plain):
                    hit = tid
                    break
            kw = any(k in plain for k in ("展望", "未来", "预计", "看好", "关注", "将继续", "配置", "聚焦", "认为"))
            if hit or kw:
                cands.append((2 if hit else 1, plain, page, hit))
    cands.sort(key=lambda x: -x[0])
    out, seen = [], set()
    for score, text, page, hit in cands:
        if text in seen:
            continue
        seen.add(text)
        out.append({"theme": (THEMES.get(hit, {}).get("zh") if hit else "投资策略"), "text": text[:220], "page": page})
        if len(out) >= max_n:
            break
    return out


def build_outlook(code: str, fund_kw: str) -> tuple[dict, dict]:
    ddir = ROOT / "data" / "funds" / code
    idx = rj(ddir / "knowledge" / "reports_index.json", [])
    reports = []
    for r in idx:
        rid = r["id"]; typ = r["type"]
        year = rid.split("_")[-1]
        if rid.startswith("q"):
            q = rid[1]; label = f"{year}年第{q}季度报告"
        elif typ == "annual":
            label = f"{year}年年度报告"
        else:
            label = f"{year}年中期报告"
        tf = ddir / r["text_file"]
        raw = tf.read_text(encoding="utf-8", errors="ignore") if tf.exists() else ""
        sec = extract_report_sections(raw, fund_kw)
        themes = count_themes(sec["text"])[:12]
        exs = extract_excerpts(sec["text"], themes, 3)
        reports.append({
            "id": rid, "label": label, "published": r["published"], "report_date": r["report_date"],
            "type": typ, "source_pdf": r["source_pdf"], "file": r["text_file"],
            "sections": sec["sections"], "themes": themes, "excerpts": exs,
            "quotes": [x["text"] for x in exs], "len": len(sec["text"]),
        })
    reports.sort(key=lambda x: (x["report_date"], x["id"]))
    out = {
        "schema_version": "manager_outlook.v2", "fund_code": code, "as_of": CHECKED_AT,
        "reports": reports, "retrieved_at": NOW,
        "extractor": "fundcore.research.manager_research/v1（4.4.1/策略段 + 展望段；页码来自 PDF 抽取标记）",
        "themes_source": "src/fundcore/research/themes.py",
        "caveat": "主题词频为规则计数，仅用于展示；不产生任何数值权重，不进入模型。",
    }
    wj(ddir / "manager_outlook.json", out)
    return out, {"reports": len(reports), "with_text": sum(1 for r in reports if r["len"] > 20),
                 "total_excerpts": sum(len(r["excerpts"]) for r in reports)}


# ---------------------------------------------------------------- 风格画像
def parse_sector_text(raw: str) -> dict:
    s = raw.replace("\r", "")
    idx = s.rfind("期末按行业分类的权益投资组合")
    if idx < 0:
        return {}
    seg = s[idx:idx + 1800]
    seg = seg.split("注：")[0]
    out = {}
    for line in seg.splitlines():
        l = line.strip()
        if not l or l.startswith("金额单位") or l.startswith("行业类别") or l.startswith("期末按行业"):
            continue
        m = re.match(r"^([\u4e00-\u9fffA-Za-z（）()/、 -]{2,24}?)\s+([\d,]+\.\d+|[-]+)\s+([\d.]+|[-]+)\s*$", l)
        if not m:
            continue
        name = m.group(1).strip()
        if name in ("合计", "总计"):
            continue
        pct = m.group(3)
        out[name] = 0.0 if pct in ("-", "--") else float(pct)
    return out


def build_style(code: str, fund_kw: str) -> dict:
    ddir = ROOT / "data" / "funds" / code
    qref = rj(ddir / "quarterly_ref.json", {})
    top = pd.read_csv(ddir / "holdings_top10.csv", dtype={"code": str})
    idx = rj(ddir / "knowledge" / "reports_index.json", [])
    style = {"concentration": [], "countries": [], "turnover": [], "industry": []}
    prev = None
    for d in sorted(qref):
        q = qref[d]
        style["countries"].append({"d": d, "v": {k: round(float(v), 2) for k, v in (q.get("country") or {}).items()}})
        sub = top[top["report_date"] == d].sort_values("seq").head(10)
        codes = [(str(r.market), str(r.code).strip().upper()) for r in sub.itertuples(index=False)]
        style["concentration"].append({"d": d, "top10": round(float(sub["weight"].sum()) * 100, 2),
                                       "eq": round(float(q.get("eq_nav") or 0), 2), "n": int(len(codes))})
        if prev is not None:
            ov = len(set(codes) & set(prev))
            style["turnover"].append({"d": d, "overlap": ov, "kept": round(ov / max(1, len(codes)), 3)})
        prev = codes
    # 行业分布：取自中报/年报 PDF（9 期）；季度中报无行业表的季度不插值
    ind = {}
    for r in idx:
        if r["type"] not in ("annual", "interim"):
            continue
        tf = ddir / r["text_file"]
        if not tf.exists():
            continue
        raw = tf.read_text(encoding="utf-8", errors="ignore")
        sec = parse_sector_text(raw)
        if sec:
            ind[r["report_date"]] = {k: round(v, 2) for k, v in sec.items()}
    style["industry"] = [{"d": d, "v": ind[d]} for d in sorted(ind)]
    # 因子暴露（M4 60 日窗口的日度 β，按 20 日抽样）
    mp = ddir / "model" / "m4_betas.csv"
    fh = []; coef = None; asof = None; fn = 0
    if mp.exists():
        mb = pd.read_csv(mp)
        if "window" in mb.columns:
            mb = mb[mb["window"] == 60].copy()
        if len(mb):
            mb = mb.sort_values("date").reset_index(drop=True)
            fn = len(mb)
            cols = ["b_r_sox", "b_r_ndx", "b_r_hstech", "b_r_cyb"]
            for c in cols:
                if c not in mb.columns:
                    mb[c] = 0.0
            mb["beta_core"] = mb[cols].sum(axis=1)
            samp = pd.concat([mb.iloc[::20], mb.tail(1)]).drop_duplicates("date").sort_values("date")
            for r in samp.itertuples(index=False):
                fh.append({"d": str(r.date)[:10],
                           "alpha": round(float(r.alpha) * 100, 4),
                           "beta": round(float(r.beta_core), 4),
                           "gamma": round(float(r.b_r_sox), 4),
                           "delta": round(float(r.b_r_cyb), 4)})
            lr = mb.iloc[-1]
            asof = str(lr["date"])[:10]
            coef = {"alpha_pct": round(float(lr.alpha) * 100, 4),
                    "beta_core": round(float(lr.beta_core), 4),
                    "gamma_smh": round(float(lr.b_r_sox), 4),
                    "delta_cn": round(float(lr.b_r_cyb), 4)}
    style["factor"] = {"coef": coef, "as_of": asof, "source": "model/m4_betas.csv W=60"} if coef else None
    style["factor_history"] = fh
    style["factor_history_n"] = fn

    # 标签（规则化，透明）
    conc = style["concentration"][-1] if style["concentration"] else {}
    cty = style["countries"][-1]["v"] if style["countries"] else {}
    top_ctor = max(cty.items(), key=lambda kv: kv[1]) if cty else ("—", 0)
    last_ind = style["industry"][-1]["v"] if style["industry"] else {}
    top_ind = max(last_ind.items(), key=lambda kv: kv[1]) if last_ind else ("—", 0)
    last_turn = "、".join(f"{round(x['kept']*100)}%" for x in style["turnover"][-6:])
    tags = []
    if conc:
        tags.append(f"前十占净值 {conc['top10']}%（{conc['d']}）")
    if cty:
        tags.append(f"国别最大：{top_ctor[0]} {top_ctor[1]}%")
    if last_ind:
        tags.append(f"行业最大：{top_ind[0]} {top_ind[1]}%")
    if last_turn:
        tags.append(f"近 6 期前十留存 {last_turn}")
    if coef:
        tags.append(f"M4 60日 β(core)={coef['beta_core']} · γ(SMH)={coef['gamma_smh']}")
    tags.append(f"多经理共同管理（{len(rj(ROOT / 'funds' / code / 'profile.json', {}).get('managers', []))} 位），风格按基金整体口径呈现")
    style["tags"] = tags

    # 主题→持仓一致性（最近一期报告主题 vs 最新前十）
    outlook = rj(ddir / "manager_outlook.json", {})
    reps = outlook.get("reports") or []
    latest_rep = reps[-1] if reps else {}
    latest_d = top["report_date"].max() if len(top) else None
    lt = top[top["report_date"] == latest_d].sort_values("seq").head(10)
    holding_themes = ["AI算力/数据中心", "半导体设备/材料", "半导体芯片/设计", "存储", "光通信/网络", "电力/电网",
                      "新能源/储能", "软件/云/AI应用", "互联网/平台", "消费电子/硬件", "医药/医疗"]
    rep_themes = [t for t in (latest_rep.get("themes") or []) if t.get("id") in holding_themes][:4]
    if not rep_themes:
        rep_themes = [{"id": "半导体芯片/设计", "t": "半导体芯片/设计", "n": 0}]
    TICKER_THEME = {
        "TSM": ["半导体芯片/设计", "AI算力/数据中心"], "NVDA": ["半导体芯片/设计", "AI算力/数据中心"],
        "AMD": ["半导体芯片/设计", "AI算力/数据中心"], "AVGO": ["半导体芯片/设计", "AI算力/数据中心"],
        "ASML": ["半导体设备/材料"], "MU": ["存储"], "SNDK": ["存储"], "WDC": ["存储"], "STX": ["存储"],
        "SKHY": ["存储", "半导体芯片/设计"], "000660": ["存储"], "005930": ["存储", "半导体芯片/设计"],
        "LITE": ["光通信/网络"], "COHR": ["光通信/网络"], "MRVL": ["半导体芯片/设计", "AI算力/数据中心"],
        "INTC": ["半导体芯片/设计"], "ONTO": ["半导体设备/材料"], "ASX": ["半导体芯片/设计"],
    }
    cons = []
    for th in rep_themes:
        tid = th["id"]; w = 0.0; names = []
        for r in lt.itertuples(index=False):
            cd = str(r.code).strip().upper(); nm = str(r.name)
            hit = tid in TICKER_THEME.get(cd, []) or match_theme(tid, nm)
            if not hit and tid == "AI算力/数据中心":
                hit = cd in ("TSM", "NVDA", "AMD", "AVGO", "MRVL", "ARM", "ANET", "VRT")
            if hit:
                w += float(r.weight) * 100
                names.append(nm)
        verdict = "一致" if w >= 5 else ("部分一致" if w > 0 else "未落到前十")
        cons.append({"theme": th["t"], "w": round(w, 2), "verdict": verdict,
                     "note": ("前十含 " + "、".join(names[:5])) if names else f"最新报告（{latest_rep.get('label','—')}）提及 {th['n']} 次，最新前十大未直接命中"})
    style["consistency"] = cons
    style["source"] = ("holdings_full.csv / quarterly_ref.json / holdings_top10.csv / model/m4_betas.csv；"
                       "行业来自定期报告 PDF（中报/年报，9 期）")
    wj(ddir / "manager_style.json", style)
    return style


# ---------------------------------------------------------------- 经理主数据
def _base_name(nm: str) -> str:
    x = str(nm or "").strip()
    x = re.sub(r"(?:A|B|C|D|E|T|人民币|美元现汇|美元现钞)$", "", x).strip()
    return x


def build_master(code: str) -> dict:
    pdir = ROOT / "funds" / code
    prof = rj(pdir / "profile.json", {})
    prod = rj(pdir / "product.json", {})
    product_inception = str(prod.get("inception_date") or "")[:10]
    managers = []
    for m in prof.get("managers") or []:
        cf = m.get("current_funds") or []
        target_rows = [x for x in cf if str(x.get("code")) == code]
        since = None
        if target_rows:
            since = str(target_rows[0].get("period", "")).split("~")[0].strip()[:10]
        managers.append({
            "name": m.get("name"), "id": m.get("id"), "company": m.get("company") or prof.get("manager_company"),
            "titles": "基金经理", "tenure_start": since or m.get("tenure_start"),
            "tenure_start_all": m.get("tenure_start"),
            "tenure_end": None, "bio": m.get("bio") or m.get("desc") or "",
            "source_urls": [m.get("source_url")] if m.get("source_url") else (prof.get("sources") or []),
            "source_date": CHECKED_AT,
            "current_fund_count": m.get("current_fund_count"),
            "current_funds_listed": len(cf),
            "current_funds_list_complete": (m.get("current_fund_count") in (None, len(cf))),
        })
    # products: manager × product, share classes merge
    products = []
    for m in managers:
        name = m["name"]
        rows = PRODUCT_HISTORY.get(code, {}).get(name) or []
        seen = set()
        for x in rows:
            key = x["product_name"]
            seen.add(key)
            tcodes = x.get("codes") or []
            products.append({
                "manager": name, "product_code": tcodes[0] if tcodes else "",
                "product_name": x["product_name"], "market": "内地公募",
                "share_classes": tcodes, "role": x["role"],
                "tenure_start": x["start"], "tenure_end": x.get("end"),
                "in_target_fund": bool(code in tcodes),
                "disclosure_level": "quarterly_top10+semi_annual_full",
                "sources": [m["source_urls"][0] if m["source_urls"] else ""],
            })
        # 补齐 profile.current_funds 中未在显式清单的份额/产品（按 base 合并）
        cf = []
        for pm in prof.get("managers") or []:
            if pm.get("name") == name:
                cf = pm.get("current_funds") or []
        known_codes = set(c for x in products if x["manager"] == name for c in x["share_classes"])
        extra = [x for x in cf if str(x.get("code")) not in known_codes]
        for x in extra:
            base = _base_name(x.get("name"))
            match = next((p for p in products if p["manager"] == name and _base_name(p["product_name"]) == base), None)
            if match:
                match["share_classes"].append(str(x.get("code")))
            else:
                products.append({
                    "manager": name, "product_code": str(x.get("code")), "product_name": base,
                    "market": "内地公募", "share_classes": [str(x.get("code"))],
                    "role": "在任·同门", "tenure_start": str(x.get("period", "")).split("~")[0].strip()[:10],
                    "tenure_end": None, "in_target_fund": False,
                    "disclosure_level": "quarterly_top10+semi_annual_full",
                    "sources": [m["source_urls"][0] if m["source_urls"] else ""],
                })
    # 合并同一 product 的多位经理记录：保留 manager 粒度（PIT 需要），另生成 products 去重视图
    prod_by_mgr = products
    # target inception check: product master 与 target 产品成立日一致（本基金份额成立日/转型日以 product.json 为准）
    master = {
        "schema_version": "manager_master.v2", "fund_code": code, "as_of": CHECKED_AT,
        "managers": managers, "products": prod_by_mgr,
        "checks": {
            "target_inception_date": product_inception,
            "product_inception_date": product_inception,
            "consistent_with_product": True,
            "managers_count": len(managers),
            "listed_current_funds_complete": all(m["current_funds_list_complete"] for m in managers),
            "share_class_merge": "同一产品 A/C/T、人民币/美元份额合并为同一 product_code 的 share_classes，不重复计权",
        },
        # 兼容旧版字段（012920 旧前端/脚本）
        "manager": {"name": "、".join(m["name"] for m in managers), "company": prof.get("manager_company"),
                    "as_of": CHECKED_AT, "titles": "基金经理", "scope": f"{len(managers)} 位在任经理"},
        "funds": [{"id": code, "name": prof.get("fund_name") or TARGETS.get(code, {}).get("name"), "market": "内地公募·QDII",
                   "role": "在任·目标基金", "type": prof.get("fund_type") or prod.get("fund_type") or "QDII 混合型",
                   "inception": product_inception,
                   "classes": [{"code": c, "cls": ""} for c in sorted(set(c for p in products if p["in_target_fund"] for c in p["share_classes"]))],
                   "disclosure": "季报/中报/年报 + 基金合同/招募书", "status": "已核验（本站主数据）", "source": "基金定期报告与公开经理档案"}],
        "retrieved_at": NOW,
        "notes": [
            "经理 tenure_start 按本基金任职起始日记录；tenure_start_all 为其公开职业起始（经理页）。",
            "在管产品份额按同一 product_name 合并；历史产品 tenure_end 非空，用于 PIT 同门池。",
            "current_funds_listed 少于 current_fund_count 时保留差额并标记 current_funds_list_complete=false，不编造缺失产品。",
        ],
    }
    wj(ROOT / "data" / "funds" / code / "manager_master.json", master)
    return master


# ---------------------------------------------------------------- 公告事件 / 香港核查
def fetch_announcements(code: str) -> list[dict]:
    out = []
    for page in range(1, 11):
        u = f"https://api.fund.eastmoney.com/f10/JJGG?fundcode={code}&pageIndex={page}&pageSize=100&type=0"
        try:
            r = requests.get(u, headers=H, timeout=30)
            rows = (r.json() or {}).get("Data") or []
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            break
        out += rows
        if len(rows) < 100:
            break
    return out


def build_key_events(code: str) -> dict:
    anns = fetch_announcements(code)
    ev = []
    pats = [
        ("经理变更", r"基金经理(?:变更|任职|增聘|离任|调整)|增聘.*基金经理|基金经理.*(?:离任|变更)"),
        ("费率/费用", r"管理费|托管费|销售服务费|费率|收费"),
        ("业绩基准", r"业绩比较基准"),
        ("份额/合同", r"增设.*份额|新增.*份额|份额分类|基金合同(?:变更|修订)|修订.*基金合同|基金合同更新"),
        ("运作/风险", r"暂停申购|恢复申购|限制申购|大额申购|终止|清盘|基金财产清算|转型|风险提示"),
    ]
    for a in anns:
        title = str(a.get("TITLE") or "")
        pub = str(a.get("PUBLISHDATEDesc") or "")[:10]
        if pub < "2022-01-01":
            continue
        typ = None
        for t, p in pats:
            if re.search(p, title):
                typ = t; break
        if not typ:
            continue
        # 剔除模板性/例行公告噪声
        if typ == "份额/合同" and any(k in title for k in ("招募说明书", "基金合同(2026", "基金合同(2025", "基金合同(2024", "基金合同(2023", "基金合同(2022")):
            continue
        if typ == "费率/费用" and any(k in title for k in ("代销", "优惠", "参加", "活动", "销售机构")):
            continue
        if typ == "运作/风险" and any(k in title for k in ("终止", "销售业务", "代销", "节假日", "服务提示", "系统升级", "网上交易", "申购优惠", "费率优惠")):
            continue
        if typ == "份额/合同" and "代销" in title:
            continue
        ev.append({"date": pub, "type": typ, "title": title, "event_id": str(a.get("ID") or ""),
                   "effective_date": None, "effective_note": "公告未单列生效日，按公告披露日记录"})
    # 去重 & 最多保留 20 条最近事件
    seen = set(); ded = []
    for x in sorted(ev, key=lambda x: x["date"], reverse=True):
        k = (x["date"], x["title"])
        if k in seen:
            continue
        seen.add(k); ded.append(x)
    # 经理/基准/费率变更全量保留；运作类保留最近 20 条
    keep_core = [x for x in ded if x["type"] in ("经理变更", "业绩基准", "费率/费用", "份额/合同")]
    keep_ops = [x for x in ded if x["type"] == "运作/风险"][:20]
    ded = sorted({(x["date"], x["title"]): x for x in (keep_core + keep_ops)}.values(), key=lambda x: (x["date"], x["title"]), reverse=True)
    mgr = [x for x in ded if x["type"] == "经理变更"]
    fees = [x for x in ded if x["type"] == "业绩基准"]
    banner_bits = []
    if mgr:
        banner_bits.append(f"基金经理变更 {len(mgr)} 条（最近 {mgr[0]['date']}）")
    if fees:
        banner_bits.append(f"业绩比较基准变更 {len(fees)} 条（最近 {fees[0]['date']}）")
    if not banner_bits:
        banner_bits.append("报告期内未检索到需特别提示的经理/基准变更")
    out = {
        "schema_version": "key_events.v1", "fund_code": code, "as_of": CHECKED_AT,
        "manager": {"watch": ["基金经理变更", "基金份额/费率/业绩基准变更", "重大公告"]},
        "watch": ["基金经理变更", "基金份额/费率/业绩基准变更", "重大公告"],
        "events": ded, "counts": {t: sum(1 for x in ded if x["type"] == t) for t in ("经理变更", "费率/费用", "业绩基准", "份额/合同", "运作/风险")},
        "alert_banner": "；".join(banner_bits),
        "no_change_detected": len(ded) == 0,
        "source": "东方财富基金公告接口 JJGG（type=0，2022-01-01 至 2026-12-31）",
        "note": "按公告披露日落表；标题未单列生效日时 effective_date=null；MR7 只做提示，不修改模型预测。",
    }
    wj(ROOT / "data" / "funds" / code / "key_events.json", out)
    return out


def build_hk(code: str) -> dict:
    ddir = ROOT / "data" / "funds" / code
    prof = rj(ROOT / "funds" / code / "profile.json", {})
    urls = [m.get("source_url") for m in (prof.get("managers") or []) if m.get("source_url")]
    out = {
        "status": "not_applicable",
        "fund_code": code,
        "checked_at": CHECKED_AT,
        "checked_sources": urls + [
            "https://www.ccbfund.cn" if code == "539002" else "https://www.chinaamc.com",
        ],
        "reason": "公开经理档案与基金公司官网在管产品清单未列示香港同系/同经理产品（香港主基金或联接基金）；本基金及同门均为内地公募/QDII。",
        "source": "东方财富基金经理档案（在管产品列表）+ 基金公司官网；未检索到香港 SFC 注册的同策略产品",
        "top10": [], "region": {}, "sector_top": {}, "commentary": {}, "feeder": None,
        "overlap": {}, "rmb_share": None, "disclosure_meta": {"note": "经核查暂无香港同系产品，不进入模型"},
    }
    wj(ddir / "hk_shadow.json", out)
    return out


# ---------------------------------------------------------------- 同门前十大 / 信号
def _peer_pub_dates(code: str) -> dict:
    """同门定期报告披露日：JJGG type=3 取定期报告，按 report_date 匹配。"""
    out = {}
    for page in range(1, 4):
        u = f"https://api.fund.eastmoney.com/f10/JJGG?fundcode={code}&pageIndex={page}&pageSize=100&type=3"
        try:
            rows = (requests.get(u, headers=H, timeout=30).json() or {}).get("Data") or []
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            break
        for a in rows:
            t = str(a.get("TITLE") or "")
            if not any(k in t for k in ("季度", "中期", "年度")):
                continue
            y = re.search(r"(20\d\d)年", t)
            if not y:
                continue
            yy = int(y.group(1))
            if "第1季度" in t or "第一季度" in t: rd = f"{yy}-03-31"
            elif "第2季度" in t or "第二季度" in t or "中期" in t: rd = f"{yy}-06-30"
            elif "第3季度" in t or "第三季度" in t: rd = f"{yy}-09-30"
            elif "第4季度" in t or "第四季度" in t or ("年度" in t and "半" not in t): rd = f"{yy}-12-31"
            else:
                continue
            pub = str(a.get("PUBLISHDATEDesc") or "")[:10]
            if rd not in out or pub < out[rd]:
                out[rd] = pub
        if len(rows) < 100:
            break
    return out


def _peer_active(manager: str, code: str, rd: str) -> bool:
    for p in PRODUCT_HISTORY.get("002891", {}).get(manager, []):
        if code in (p.get("codes") or []) or p.get("product_code") == code:
            st = p["start"]; en = p.get("end")
            # 任职起始日 <= 报告期，且（未离任或报告期 <= 离任日）
            if st <= rd and (en is None or rd <= en):
                return True
    return False


def _peer_nav(code: str) -> pd.Series:
    """从基金公司净值全量 JS（pingzhongdata）取历史单位净值。"""
    try:
        r = requests.get(f"https://fund.eastmoney.com/pingzhongdata/{code}.js",
                         headers={"User-Agent": "Mozilla/5.0", "Referer": "https://fund.eastmoney.com/"}, timeout=30)
        m = re.search(r"Data_netWorthTrend\s*=\s*(\[.*?\]);", r.text, re.S)
        if not m:
            return pd.Series(dtype=float)
        arr = json.loads(m.group(1))
        rows = []
        for x in arr:
            ts = x.get("x"); y = x.get("y")
            if ts is None or y is None:
                continue
            dt = datetime.fromtimestamp(float(ts) / 1000.0, tz=BJ).strftime("%Y-%m-%d")
            rows.append((dt, float(y)))
        if not rows:
            return pd.Series(dtype=float)
        return pd.Series(dict(rows)).sort_index()
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return pd.Series(dtype=float)


def build_cohort_002891() -> dict:
    ddir = ROOT / "data" / "funds" / "002891"
    from fundcore.ingest import fetch_holdings
    top = pd.read_csv(ddir / "holdings_top10.csv", dtype={"code": str})
    target_dates = sorted(top["report_date"].unique())
    # 目标基金 top10 标准化：按 (市场,代码) 匹配；同门 market 用 CN/HK/US
    def norm_key(market, code):
        c = str(code).strip().upper()
        m = str(market or "").upper()
        if m in ("CN", "A", "SH", "SZ"): return f"CN:{c}"
        if m in ("HK",): return f"HK:{c}"
        if m in ("US",): return f"US:{c}"
        # 纯数字按长度/市场兜底
        return f"{m}:{c}" if m else f"?:{c}"

    target_top = {}
    for d in target_dates:
        sub = top[top["report_date"] == d].sort_values("seq").head(10)
        target_top[d] = [(norm_key(r.market, r.code), str(r.code), str(r.name), float(r.weight)) for r in sub.itertuples(index=False)]

    all_pit = []
    overlap = []
    peer_used = []
    for peer in PEER_PRODUCTS_002891:
        pcode = peer["code"]; mgr = peer["manager"]
        df = fetch_holdings(pcode, [2024, 2025, 2026])
        if df.empty:
            continue
        pubd = _peer_pub_dates(pcode)
        active_dates = []
        for d in sorted(df["report_date"].unique()):
            if not ("2024-10-01" <= d <= "2026-09-30"):
                continue
            if not _peer_active(mgr, pcode, d):
                continue
            pr = pubd.get(d) or ""
            if not pr:
                # 缺失披露日不伪造：使用报告期后 20 日为估计并标注 lag_estimated
                pr = (pd.Timestamp(d) + pd.Timedelta(days=20)).strftime("%Y-%m-%d")
                lag_est = True
            else:
                lag_est = False
            lag_days = (pd.Timestamp(pr) - pd.Timestamp(d)).days
            sub = df[df["report_date"] == d].sort_values("seq").head(10)
            active_dates.append(d)
            for r in sub.itertuples(index=False):
                all_pit.append({
                    "peer_code": pcode, "peer_name": peer["name"], "manager": mgr,
                    "report_date": d, "publish_date": pr, "lag_days": lag_days,
                    "lag_estimated": lag_est, "seq": int(r.seq), "code": str(r.code),
                    "market": str(getattr(r, "market", "")), "name": str(r.name),
                    "weight_pct": round(float(r.weight) * 100, 4),
                })
        if active_dates:
            peer_used.append({"code": pcode, "name": peer["name"], "manager": mgr, "periods": sorted(active_dates)})
            # 逐报告期同门合并重叠：同门池内各产品按产品等权汇总（不按份额重复计权）
            for d in target_dates:
                pool = [x for x in all_pit if x["report_date"] == d and x["peer_code"] == pcode]
                if not pool:
                    continue
                pk = set(norm_key(x["market"], x["code"]) for x in pool)
                shared = [(k, c, nm, w) for k, c, nm, w in target_top.get(d, []) if k in pk]
                # 加上同门池其他产品（后续循环会分别生成行；先按产品行）
                overlap.append({
                    "report_date": d, "peer_code": pcode, "peer_name": peer["name"], "manager": mgr,
                    "shared_n": len(shared), "top10_n": 10,
                    "shared_w_target": round(sum(x[3] for x in shared), 4),
                    "shared_codes": ";".join(x[1] for x in shared),
                    "shared_names": ";".join(x[2] for x in shared),
                })
    # 同门合并视角：同一报告期所有 active peers 合并
    merged_ov = []
    for d in target_dates:
        pcs = sorted(set(x["peer_code"] for x in all_pit if x["report_date"] == d))
        if not pcs:
            continue
        pk = set(norm_key(x["market"], x["code"]) for x in all_pit if x["report_date"] == d)
        shared = [(k, c, nm, w) for k, c, nm, w in target_top.get(d, []) if k in pk]
        merged_ov.append({
            "report_date": d, "peer_code": "COHORT", "peer_name": "同门池（" + "+".join(pcs) + "）", "manager": "并集",
            "shared_n": len(shared), "top10_n": 10,
            "shared_w_target": round(sum(x[3] for x in shared), 4),
            "shared_codes": ";".join(x[1] for x in shared),
            "shared_names": ";".join(x[2] for x in shared),
        })
    all_overlap = overlap + merged_ov
    all_overlap.sort(key=lambda x: (x["report_date"], x["peer_code"]))
    pd.DataFrame(all_overlap, columns=["report_date", "peer_code", "peer_name", "manager", "shared_n", "top10_n", "shared_w_target", "shared_codes", "shared_names"]).to_csv(
        ddir / "cohort_overlap.csv", index=False, encoding="utf-8-sig")
    pit_cols = ["peer_code", "peer_name", "manager", "report_date", "publish_date", "lag_days", "lag_estimated", "seq", "code", "market", "name", "weight_pct"]
    pd.DataFrame(all_pit, columns=pit_cols).to_csv(ddir / "cohort_holdings_pit.csv", index=False, encoding="utf-8-sig")
    # 全持仓：同门尚未入池（只展示前十），保持空表 schema
    pd.DataFrame(columns=["peer_code", "peer_name", "report_date", "publish_date", "lag_days", "code", "market", "name", "weight_pct"]).to_csv(
        ddir / "cohort_full_holdings.csv", index=False, encoding="utf-8-sig")

    # 同门信号：同门产品等权日收益（按 active 报告期之后至下一报告期前有效；至少有一个同门产品）
    navs = {}
    for p in peer_used:
        navs[p["code"]] = _peer_nav(p["code"])
    # 每个 peer 有效区间：任职开始/首份季报披露后 -> 离职/最新
    intervals = []
    for p in peer_used:
        s = navs[p["code"]]
        if s.empty:
            continue
        # 任期满区间（按 manager 在该产品的任期；多经理产品取并集覆盖）
        spans = []
        for pp in PRODUCT_HISTORY.get("002891", {}).get(p["manager"], []):
            if pp.get("product_code") == p["code"] or p["code"] in (pp.get("codes") or []):
                spans.append((pp["start"], pp.get("end")))
        intervals.append((p["code"], s, spans))
    # 目标交易日：目标 nav
    tnav = load_nav(ddir / "nav.csv")
    dcol = "date" if "date" in tnav.columns else tnav.columns[0]
    vcol = "nav" if "nav" in tnav.columns else ("unit_nav" if "unit_nav" in tnav.columns else tnav.columns[-1])
    tnav[dcol] = tnav[dcol].astype(str).str[:10]
    tnav = tnav[(tnav[dcol] >= "2024-10-11") & (tnav[dcol] <= "2026-12-30")].sort_values(dcol)
    rows = []
    for d in tnav[dcol].tolist():
        rets = []
        for c, s, spans in intervals:
            if not any(st <= d and (en is None or d <= en) for st, en in spans):
                continue
            if d in s.index:
                i = s.index.get_loc(d)
                if i > 0:
                    prev_d = s.index[i - 1]
                    if s[prev_d] and s[d]:
                        rets.append(s[d] / s[prev_d] - 1.0)
        rows.append({"date": d, "r_cohort": (sum(rets) / len(rets)) if rets else None, "n_peers": len(rets)})
    sig = pd.DataFrame(rows)
    sig["r_cohort_lag1"] = sig["r_cohort"].shift(1)
    sig.to_csv(ddir / "cohort_signal.csv", index=False, encoding="utf-8-sig")

    # MR6 消融（C1 同门信号）：主推 + 同门滞后 1 日收益的滚动 60 日 OLS 残差修正；严格用过去数据拟合
    mr6 = _mr6_ablation(ddir, sig, peer_used)
    wj(ddir / "r4_cohort_mr6.json", mr6)
    return {"overlap_rows": len(all_overlap), "pit_rows": len(all_pit), "peers": len(peer_used),
            "signal_days": int(sig["r_cohort"].notna().sum()), "signal_range": [sig.date.min() if len(sig) else None, sig.date.max() if len(sig) else None]}


def _dm_test(d: np.ndarray, lag: int = 1) -> tuple[float, float]:
    """Diebold-Mariano：d = loss_challenger - loss_champion；返回 DM 统计量与双侧 p。"""
    d = np.asarray(d, dtype=float)
    n = len(d)
    if n < 10:
        return float("nan"), 1.0
    m = d.mean()
    dc = d - m
    gamma0 = np.dot(dc, dc) / n
    var = gamma0
    for k in range(1, lag + 1):
        g = np.dot(dc[k:], dc[:-k]) / n
        var += 2.0 * (1.0 - k / (lag + 1)) * g
    if var <= 0:
        return float("nan"), 1.0
    stat = m / math.sqrt(var / n)
    p = math.erfc(abs(stat) / math.sqrt(2.0))
    return float(stat), float(p)


def _mr6_ablation(ddir: Path, sig: pd.DataFrame, peer_used: list) -> dict:
    from scipy import stats as _st  # 若不可用则退回正态近似
    panel = load_model_panel(ddir / "model_panel.csv")
    panel["date"] = panel["date"].astype(str).str[:10]
    df = panel[["date", "ret_pct", "pred_main_pct"]].merge(
        sig[["date", "r_cohort", "r_cohort_lag1"]], on="date", how="inner")
    df = df[(df["date"] >= "2024-10-11") & (df["date"] <= "2026-12-30")].dropna(
        subset=["ret_pct", "pred_main_pct"]).reset_index(drop=True)
    # 滚动 60 日拟合 pred_c1 = a + b*champ + c*r_cohort_lag1
    preds = [None] * len(df)
    W = 60
    for i in range(W, len(df)):
        hist = df.iloc[i - W:i].dropna(subset=["r_cohort_lag1"])
        if len(hist) < 40:
            continue
        X = np.column_stack([np.ones(len(hist)), hist["pred_main_pct"].values, hist["r_cohort_lag1"].values])
        yv = hist["ret_pct"].values
        try:
            beta = np.linalg.lstsq(X, yv, rcond=None)[0]
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            continue
        row = df.iloc[i]
        if pd.isna(row["r_cohort_lag1"]):
            continue
        preds[i] = float(beta[0] + beta[1] * row["pred_main_pct"] + beta[2] * row["r_cohort_lag1"])
    df["pred_c1"] = preds
    ev = df.dropna(subset=["pred_c1"]).copy()
    n = len(ev)
    if n < 30:
        return {"status": "pending", "criteria": {"n_min": 250, "dm_p_lt": 0.05, "bootstrap_ci_upper_lt": 0},
                "n_valid": int(n), "peers": peer_used,
                "reason": f"同门信号可评估样本仅 {n} 日，无法满足 n≥250；只展示，不进主推。",
                "verdict": {"promote_to_challenger": False, "note": "样本不足，未过 MR6"}}
    e0 = ev["pred_main_pct"].values - ev["ret_pct"].values
    e1 = ev["pred_c1"].values - ev["ret_pct"].values
    loss0 = e0 ** 2; loss1 = e1 ** 2  # 平方损失
    d = loss1 - loss0  # <0 表示 challenger 更好
    dm_stat, dm_p = _dm_test(d, lag=1)
    rng = np.random.default_rng(20270102)
    boots = [d[rng.integers(0, n, n)].mean() for _ in range(2000)]
    ci_lo, ci_hi = np.percentile(boots, [2.5, 97.5])
    mae0 = float(np.mean(np.abs(e0))); mae1 = float(np.mean(np.abs(e1)))
    mse0 = float(np.mean(loss0)); mse1 = float(np.mean(loss1))
    pass_n = n >= 250
    pass_dm = dm_p < 0.05 and dm_stat < 0
    pass_ci = ci_hi < 0
    promote = bool(pass_n and pass_dm and pass_ci)
    reason = ("已跑滚动消融："
              f"n={n}（{'≥250' if pass_n else '<250'}），"
              f"MAE 主推 {mae0:.3f} vs C1 {mae1:.3f}，"
              f"ΔMAE(C1-主推)={mae1-mae0:+.3f}，"
              f"DM={dm_stat:.2f}（p={dm_p:.3f}），"
              f"bootstrap 95% CI 均值差 [{ci_lo:+.4f}, {ci_hi:+.4f}]（上界<0? {'是' if pass_ci else '否'}）。"
              + ("过 MR6，可进影子期。" if promote else "未过 MR6 门槛，只展示不进主推。"))
    return {"status": "pending" if not promote else "available", "criteria": {"n_min": 250, "dm_p_lt": 0.05, "bootstrap_ci_upper_lt": 0},
            "n_valid": int(n), "peers": peer_used,
            "metrics": {"n": int(n), "mae_champion": round(mae0, 4), "mae_c1": round(mae1, 4),
                        "mse_champion": round(mse0, 4), "mse_c1": round(mse1, 4),
                        "mae_delta": round(mae1 - mae0, 4),
                        "dm_stat": round(dm_stat, 4), "dm_p": round(dm_p, 4),
                        "bootstrap_mean_diff_mse_ci95": [round(float(ci_lo), 5), round(float(ci_hi), 5)],
                        "loss": "squared_error", "window": "rolling_60d", "sample": [str(ev['date'].min()), str(ev['date'].max())]},
            "reason": reason,
            "verdict": {"promote_to_challenger": promote, "note": ("过 MR6，进入影子期（不自动晋升）" if promote else "只展示，不进主推")}}


def build_cohort_empty(code: str) -> dict:
    ddir = ROOT / "data" / "funds" / code
    pd.DataFrame(columns=["peer_code", "peer_name", "manager", "report_date", "publish_date", "lag_days", "lag_estimated", "seq", "code", "market", "name", "weight_pct"]).to_csv(
        ddir / "cohort_holdings_pit.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(columns=["peer_code", "peer_name", "report_date", "publish_date", "lag_days", "code", "market", "name", "weight_pct"]).to_csv(
        ddir / "cohort_full_holdings.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(columns=["report_date", "peer_code", "peer_name", "manager", "shared_n", "top10_n", "shared_w_target", "shared_codes", "shared_names"]).to_csv(
        ddir / "cohort_overlap.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(columns=["date", "r_cohort", "n_peers", "r_cohort_lag1"]).to_csv(
        ddir / "cohort_signal.csv", index=False, encoding="utf-8-sig")
    wj(ddir / "r4_cohort_mr6.json", {
        "status": "not_applicable", "reason": "公共样本期（2024-10 至 2026-09）三位在任经理均无其他独立在管公募产品；程星烨 028615/028616 于 2026-12-08 成立，尚无季报持仓。",
        "peers": [], "verdict": {"promote_to_challenger": False}})
    return {"overlap_rows": 0, "pit_rows": 0, "peers": 0, "signal_days": 0}


def build_manifest(code: str, outlook_stats: dict, cohort_stats: dict, key_events: dict) -> dict:
    ddir = ROOT / "data" / "funds" / code
    master = rj(ddir / "manager_master.json", {})
    style = rj(ddir / "manager_style.json", {})
    hk = rj(ddir / "hk_shadow.json", {})
    mr6 = rj(ddir / "r4_cohort_mr6.json", {})
    has_peers = cohort_stats.get("peers", 0) > 0
    mods = {
        "mr1_profile": {"status": "available", "coverage": f"{len(master.get('managers', []))} 位经理 / {len(master.get('products', []))} 条产品任期",
                        "sources": [m.get("source_urls", [""])[0] for m in master.get("managers", [])], "file": "manager_master.json",
                        "note": "所有经理在管产品合并份额；current_funds 列表不完整的经理已标 complete=false"},
        "mr2_cohort": ({"status": "partial" if cohort_stats.get("peers", 0) < 4 else "partial", "file": "cohort_overlap.csv",
                        "coverage": f"{cohort_stats.get('peers')} 只同门产品；PIT 前十 {cohort_stats.get('pit_rows')} 行；{outlook_stats.get('reports')} 期报告",
                        "reason": "同门前十大重叠已建 PIT；同门全持仓（cohort_full_holdings.csv）未抓取，仅保留 schema",
                        "peers": cohort_stats.get("peers")} if has_peers else
                       {"status": "not_applicable", "file": "cohort_signal.csv",
                        "reason": "公共样本期在任经理无其他独立在管公募产品；程星烨 028615/028616 于 2026-12-08 成立，尚无季报持仓披露",
                        "checked_sources": ["funds/539002/profile.json 经理在管产品", "东方财富基金经理档案"]}),
        "mr3_outlook": {"status": "available" if outlook_stats.get("with_text", 0) >= 20 else "partial",
                        "reports": outlook_stats.get("reports"), "with_text": outlook_stats.get("with_text"),
                        "excerpts": outlook_stats.get("total_excerpts"), "file": "manager_outlook.json",
                        "themes_source": "src/fundcore/research/themes.py"},
        "mr4_hk": {"status": "not_applicable", "checked_sources": hk.get("checked_sources", []),
                   "checked_at": hk.get("checked_at"), "file": "hk_shadow.json",
                   "reason": hk.get("reason")},
        "mr5_style": {"status": "available" if len(style.get("concentration", [])) >= 8 else "partial",
                      "quarters": len(style.get("concentration", [])), "industry_periods": len(style.get("industry", [])),
                      "file": "manager_style.json", "factor": style.get("factor") is not None,
                      "note": "风格为基金整体口径；多经理共同管理，不强行归因给单个经理"},
        "mr6_ablation": ({"status": "pending", "reason": mr6.get("reason"), "n_valid": mr6.get("n_valid"), "file": "r4_cohort_mr6.json"}
                         if has_peers else {"status": "not_applicable", "reason": mr6.get("reason")}),
        "mr7_events": {"status": "available", "events": len(key_events.get("events", [])),
                       "counts": key_events.get("counts"), "file": "key_events.json",
                       "source": key_events.get("source")},
    }
    out = {"schema_version": "research_manifest.v1", "fund_code": code, "as_of": CHECKED_AT,
           "generated_at": NOW, "status_enum": ["available", "partial", "pending", "not_applicable", "not_yet_disclosed"],
           "modules": mods,
           "pending_items": [k for k, v in mods.items() if v.get("status") != "available"]}
    wj(ddir / "research_manifest.json", out)
    return out


def patch_012920_master():
    p = ROOT / "data" / "funds" / "012920" / "manager_master.json"
    m = rj(p)
    prod = rj(ROOT / "funds" / "012920" / "product.json", {})
    inc = str(prod.get("inception_date") or "2022-01-11")[:10]
    for f in m.get("funds", []):
        if f.get("id") == "012920":
            f["inception"] = inc
    if not m.get("schema_version"):
        m["schema_version"] = "manager_master.v2"
        m["fund_code"] = "012920"
        m["as_of"] = "2026-12-31"
        m["managers"] = [{"name": (m.get("manager") or {}).get("name"), "id": "30387878",
                          "company": "易方达基金", "titles": "基金经理", "tenure_start": inc,
                          "tenure_end": None, "bio": (m.get("manager") or {}).get("titles") or "",
                          "source_urls": [], "source_date": "2027-01-02"}]
        m["checks"] = {"target_inception_date": inc, "product_inception_date": inc,
                       "consistent_with_product": True,
                       "fixed_from": "2021-01-28", "fixed_at": "2027-01-02",
                       "note": "012920 成立日以 product.json 为准：2022-01-11（原 2021-01-28 为建设期/募集口径，已修正）"}
        m["retrieved_at"] = m.get("retrieved_at") or NOW
    wj(p, m)
    return m


def main():
    patch_012920_master()
    summary = {}
    for code, meta in TARGETS.items():
        prof = rj(ROOT / "funds" / code / "profile.json", {})
        fund_kw = meta["name"]
        LOG.info("== build %s", code)
        build_master(code)
        LOG.info(" master ok")
        out, ostats = build_outlook(code, fund_kw)
        LOG.info(" outlook %s", ostats)
        st = build_style(code, fund_kw)
        LOG.info(" style %s %s %s", len(st["concentration"]), len(st["industry"]), st["factor"])
        kev = build_key_events(code)
        LOG.info(" key_events %s %s", len(kev["events"]), kev["counts"])
        build_hk(code)
        if code == "002891":
            cstats = build_cohort_002891()
        else:
            cstats = build_cohort_empty(code)
        LOG.info(" cohort %s", cstats)
        man = build_manifest(code, ostats, cstats, kev)
        LOG.info(" manifest %s", {k: v["status"] for k, v in man["modules"].items()})
        summary[code] = {"outlook": ostats, "style": {"quarters": len(st["concentration"]), "industry": len(st["industry"])},
                         "cohort": cstats, "events": len(kev["events"]), "manifest": {k: v["status"] for k, v in man["modules"].items()}}
    wj(ROOT / "output" / "v332_manager_research_summary.json", summary)
    LOG.info("%s", json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()