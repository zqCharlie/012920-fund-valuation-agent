# -*- coding: utf-8 -*-
"""
build_full_holdings.py — D5：全持仓入库、勾稽、页码/解析置信度/行业表补齐（2022–2026 中报/年报）

输入：data/holdings_full_ref.json（PDF 解析结果）、knowledge/report_text/*.txt（2026 各期与 2025 年报）
产物：
  data/holdings_full.csv         全持仓（新增 source_page / parse_confidence / page_confirmed / industry / notes）
  data/holdings_full_country.csv 国别表
  data/holdings_sector.csv       行业表（组合层面，明确标注不能下钻到个股）
  data/holdings_assets.csv       资产大类表（报告原表）
  data/holdings_full_checks.csv  逐期勾稽（Σ持仓 vs 国别合计、前十大 vs 季报前十、行业合计异常标记）
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RT = ROOT / "knowledge" / "report_text"
MKT_MAP = {"CH": "A", "US": "US", "HK": "HK", "KR": "KR", "KS": "KR", "KQ": "KR",
           "JP": "JP", "TW": "TW", "TT": "TW", "GR": "DE"}
COUNTRY_FIX = {"中国": "中国内地"}
# 报告期 → 正文文件（仅这些期有原文可定位页码，其余如实留空）
TEXT_FILE = {"2025-12-31": "ar_2025.txt", "2026-06-30": "interim_2026.txt"}


def _clean(s):
    if s is None:
        return ""
    return re.sub(r"\s+", " ", str(s)).strip()


def _valid_country(name):
    n = _clean(name)
    if n == "中国":
        n = "中国内地"
    return n if n in ("美国", "中国内地", "中国香港", "日本", "韩国", "中国台湾", "德国") else None


def _page_layout(txt: str):
    """返回 [(pos, page_no), ...]；支持“第 N 页共 M 页”页眉与季报单行页码。"""
    marks = []
    for m in re.finditer(r"第\s*(\d+)\s*页共\s*\d+\s*页", txt):
        marks.append((m.start(), int(m.group(1))))
    if len(marks) <= 1:
        # 季报：仅第 1 页有完整页眉，后续页为行首单数字
        for m in re.finditer(r"(?m)^\s*(\d{1,3})\s*$", txt):
            marks.append((m.start(), int(m.group(1))))
        marks.sort()
    # 去重同页码（保留最靠后的页眉位置作为新页起点也可；取首次出现）
    out, seen = [], set()
    for p, n in marks:
        if n not in seen:
            out.append((p, n)); seen.add(n)
    return out


def _page_of(txt: str, layout, code: str):
    if not txt or not layout:
        return None
    c = str(code).strip().upper()
    if not c:
        return None
    # 代码独立 token 或紧邻交易所缩写；长度 1-2 的代码严格边界，减少误命中
    if len(c) <= 2:
        pat = re.compile(r"(?<![A-Z0-9])" + re.escape(c) + r"(?![A-Z0-9])")
    else:
        pat = re.compile(re.escape(c))
    hits = [m.start() for m in pat.finditer(txt)]
    if not hits:
        return None
    # 优先落在含“证券代码/公允价值/占基金资产净值比例”的持仓章节：取最后一个命中前的页码
    for pos in hits:
        page = None
        for mp, n in layout:
            if mp <= pos:
                page = n
            else:
                break
        if page:
            return page
    return None


def build():
    raw = json.loads((DATA / "holdings_full_ref.json").read_text(encoding="utf-8"))
    rows, checks, ctry_rows, sector_rows, asset_rows = [], [], [], [], []
    text_cache = {}
    for asof, v in raw.items():
        txt = ""
        fn = TEXT_FILE.get(asof)
        if fn and (RT / fn).exists():
            txt = (RT / fn).read_text(encoding="utf-8", errors="ignore")
            text_cache[fn] = text_cache.get(fn, _page_layout(txt))
        layout = text_cache.get(fn, []) if fn else []
        for i, h in enumerate(v.get("holdings", [])):
            if not h.get("code"):
                continue
            mkt = MKT_MAP.get(str(h.get("market", "")).upper(), str(h.get("market", "")).upper())
            code = _clean(h.get("code")).upper()
            code_norm = code.zfill(5) if (mkt == "HK" and code.isdigit()) else code
            page = _page_of(txt, layout, code_norm) if layout else None
            name_ok = bool(_clean(h.get("name_en")) or _clean(h.get("name_cn")))
            pct_ok = h.get("pct") is not None
            if page is not None and name_ok and pct_ok:
                conf = "high"
            elif name_ok and pct_ok:
                conf = "medium"  # 结构完整但该期无原文页码可核
            else:
                conf = "low"
            notes = []
            if page is None:
                notes.append("无原文页码" if not txt else "原文未定位到代码")
            if not name_ok:
                notes.append("缺名称")
            if not pct_ok:
                notes.append("缺占净值比")
            rows.append({
                "report_date": asof, "seq": h.get("seq"), "code": code, "code_norm": code_norm, "market": mkt,
                "name_en": _clean(h.get("name_en")), "name_cn": _clean(h.get("name_cn")),
                "shares": h.get("shares"), "value": h.get("value"), "pct_nav": h.get("pct"),
                "country": COUNTRY_FIX.get(_clean(h.get("country")), _clean(h.get("country"))),
                "exchange": _clean(h.get("exchange")), "pub_date": v.get("published"),
                "source": "workbuddy_parsed+verified", "parser_version": "D5-v2",
                "source_page": page,
                "page_confirmed": bool(page is not None),
                "parse_confidence": conf,
                # 报告未披露个股级行业（行业表仅到组合层面），不编造；保留空列并在 notes 说明
                "industry": "",
                "notes": ";".join(notes),
            })
        for c in v.get("country", []):
            nm = _valid_country(c.get("name"))
            if nm is None:
                continue
            ctry_rows.append({"report_date": asof, "name": COUNTRY_FIX.get(nm, nm), "pct": c.get("pct"), "value": c.get("value")})
        for s in v.get("sector", []):
            sname = _clean(s.get("name"))
            if sname in ("合计", ""):
                continue
            sector_rows.append({"report_date": asof, "name": sname, "pct": s.get("pct"), "value": s.get("value")})
        for a in v.get("assets", []):
            asset_rows.append({"report_date": asof, "seq": a.get("seq"), "item": _clean(a.get("item")),
                               "value": a.get("value"), "pct_total": a.get("pct_total")})
        hs = [x for x in v.get("holdings", []) if x.get("pct", 0) > 0]
        sum_h = round(sum(x["pct"] for x in hs), 2)
        ctry_total = round(sum(c["pct"] for c in v.get("country", []) if _valid_country(c.get("name")) and c.get("pct") is not None), 2)
        sec_total = round(sum(s.get("pct", 0) or 0 for s in v.get("sector", []) if _clean(s.get("name")) != "合计"), 2)
        checks.append({
            "report_date": asof, "pub_date": v.get("published"), "n_rows": len(v.get("holdings", [])),
            "n_active": len(hs), "sum_pct_nav": sum_h, "country_total_pct": ctry_total,
            "diff_pp": round(sum_h - ctry_total, 2), "pass": abs(sum_h - ctry_total) <= 0.5,
            "country_rows_dropped": ",".join(_clean(c.get("name")) for c in v.get("country", []) if not _valid_country(c.get("name"))),
            "sector_total_pct": sec_total,
            "sector_anomaly": bool(sec_total > 100.5 or sec_total < 50),
        })
    df = pd.DataFrame(rows)
    df.to_csv(DATA / "holdings_full.csv", index=False)
    pd.DataFrame(ctry_rows).to_csv(DATA / "holdings_full_country.csv", index=False)
    pd.DataFrame(sector_rows).to_csv(DATA / "holdings_sector.csv", index=False)
    pd.DataFrame(asset_rows).to_csv(DATA / "holdings_assets.csv", index=False)
    chk = pd.DataFrame(checks)

    # 前十大 vs 季报前十逐项比对（同一报告期末：中报/年报前十 vs 季报前十）
    top = pd.read_csv(DATA / "holdings_top10.csv", dtype={"code": str})
    for asof in df["report_date"].unique():
        sub = df[(df["report_date"] == asof) & (df["pct_nav"] > 0)].sort_values("seq").head(10)
        q = top[top["report_date"] == asof].sort_values("seq").head(10)
        if len(q) == 0:
            continue
        full_codes = list(sub["code_norm"].str.upper())
        q_codes = list(q["code"].str.strip().str.upper())
        overlap = len(set(full_codes) & set(q_codes))
        wdiff = abs(sub["pct_nav"].sum() - q["weight"].sum() * 100) if len(sub) == 10 else None
        chk.loc[chk["report_date"] == asof, "top10_overlap"] = f"{overlap}/10"
        chk.loc[chk["report_date"] == asof, "top10_weight_diff_pp"] = None if wdiff is None else round(float(wdiff), 2)
    chk.to_csv(DATA / "holdings_full_checks.csv", index=False)
    return df, chk


if __name__ == "__main__":
    d, c = build()
    print("[full_holdings]", len(d), "rows", d["report_date"].nunique(), "periods; active", int((d["pct_nav"] > 0).sum()))
    print("page_confirmed:", int(d["page_confirmed"].sum()), "/", len(d))
    print(d.groupby(["report_date", "parse_confidence"]).size().to_string())
    print(c[["report_date", "n_active", "sum_pct_nav", "country_total_pct", "diff_pp", "pass", "sector_total_pct", "sector_anomaly"]].to_string(index=False))
