# -*- coding: utf-8 -*-
"""
build_security_master.py — D4：证券主数据（统一 security_id / 代码 / 名称 / 市场 / 交易所 / 时区 / 币种 / 类型 / 别名）

规则：
  * 多源合并：前十大、全持仓、同门季报/全持仓、stocks 目录、prices_v2 因子/个股、既有主数据；
  * 显式字段：security_id、code、code_norm、name、name_cn、name_en、market、exchange、currency、
    timezone、country、asset_type（stock/ADR/ETF/index）、aliases、source、updated_at；
  * 市场判定先按“来源市场前缀/字段”，再看代码规则；不再把无法识别的数字代码兜底为 US：
    字母代码（含 . -）按美股处理；4 位/3 位+字母按日本；6 位 A；5 位 HK；其它→UNKNOWN。
  * 285A（KIOXIA）显式校正为 JP/TSE/JPY；保留人工校正记录。

产物：data/security_master.csv
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

MKT_MAP = {"CH": "A", "CN": "A", "A": "A", "US": "US", "HK": "HK", "KR": "KR", "KS": "KR", "KQ": "KR",
           "JP": "JP", "TW": "TW", "TT": "TW", "DE": "DE", "GR": "DE"}
TZ = {"A": "Asia/Shanghai", "HK": "Asia/Hong_Kong", "JP": "Asia/Tokyo", "TW": "Asia/Taipei",
      "KR": "Asia/Seoul", "DE": "Europe/Berlin", "US": "America/New_York", "UNKNOWN": ""}
CUR = {"A": "CNY", "HK": "HKD", "JP": "JPY", "TW": "TWD", "KR": "KRW", "DE": "EUR", "US": "USD", "UNKNOWN": ""}
COUNTRY = {"A": "中国内地", "HK": "中国香港", "JP": "日本", "TW": "中国台湾", "KR": "韩国",
           "DE": "德国", "US": "美国", "UNKNOWN": ""}
EXCH = {"A": "SSE/SZSE/BSE", "HK": "HKEX", "JP": "TSE", "TW": "TWSE", "KR": "KRX", "DE": "XETRA", "US": "US"}
# 美股 ADR（在美国上市、主体在海外）与 ETF 显式表
ADR_US = {"TSM", "ASML", "BABA", "JD", "PDD", "NVO", "SAP", "TM", "SONY", "UL", "AZN", "GSK", "HSBC",
          "BP", "SHEL", "SNY", "NVS", "DEO", "BTI", "RIO", "BHP", "MUFG", "SMFG", "TS", "ING", "STLA",
          "HMC", "LYG", "BIDU", "NTES", "TCOM", "YUMC", "ZTO", "BZ", "ARM"}
ETF_US = {"SMH", "SOXX", "QQQ", "SPY", "ACWI", "IWM", "IVW", "IVE", "MTUM", "USMV", "XLK", "XLC",
          "XLV", "XLI", "XLY", "XLP", "EWY", "EWT", "EWG", "EWJ", "VWO", "VEA", "EFA", "EEM", "FXI",
          "KWEB", "MCHI", "ASHR", "CHIQ", "CQQQ", "XSD", "PSI", "AIQ", "BOTZ", "ROBO", "ICLN",
          "TAN", "LIT", "GDX", "TLT", "IEF", "SHY", "HYG", "LQD", "TIP", "BIL", "GLD", "SLV"}
INDEX_KEYS = {"IDX_US_ACWI", "IDX:399006", "IDX:HSI", "IDX:HSTECH", "IDX:CSI800", "IDX:CBOND", "IDX:SOX"}


def _code_norm(market: str, code: str) -> str:
    c = str(code).strip().upper()
    if market == "HK" and c.isdigit():
        return c.zfill(5)
    return c


def classify_code(code: str, market_hint: str = "") -> str:
    c = str(code).strip().upper()
    mh = MKT_MAP.get(str(market_hint).upper(), str(market_hint).upper())
    if mh in ("A", "HK", "JP", "TW", "KR", "DE", "US"):
        return mh
    if re.fullmatch(r"\d{6}", c):
        return "A"
    if re.fullmatch(r"\d{5}", c):
        return "HK"
    if re.fullmatch(r"\d{3}[A-Z]|\d{4}", c):
        return "JP"
    if re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,11}", c):
        return "US"
    return "UNKNOWN"


def _asset_type(market: str, code: str, name: str = "") -> str:
    c = str(code).strip().upper()
    if c.startswith("IDX") or c in INDEX_KEYS or "指数" in str(name):
        return "index"
    if market == "US" and c in ETF_US:
        return "ETF"
    if market == "US" and c in ADR_US:
        return "ADR"
    if "ETF" in str(name).upper() or "基金" in str(name):
        return "ETF"
    return "stock"


def _add(rows: dict, code: str, market_hint: str = "", name_cn: str = "", name_en: str = "",
         source: str = "", exchange: str = "", country: str = "", currency: str = ""):
    if not code:
        return
    c = str(code).strip().upper()
    if not c or c in ("CN", "NAN", "NONE"):
        return
    mkt = classify_code(c, market_hint)
    norm = _code_norm(mkt, c)
    key = f"{mkt}:{norm}" if mkt != "UNKNOWN" else norm
    r = rows.get(key)
    if r is None:
        r = {"security_id": key, "code": c, "code_norm": norm, "market": mkt,
             "exchange": exchange or EXCH.get(mkt, ""), "currency": currency or CUR.get(mkt, ""),
             "timezone": TZ.get(mkt, ""), "country": country or COUNTRY.get(mkt, ""),
             "name": "", "name_cn": "", "name_en": "", "asset_type": _asset_type(mkt, norm, name_cn or name_en),
             "aliases": set(), "source": set()}
        rows[key] = r
    else:
        if market_hint and MKT_MAP.get(str(market_hint).upper(), str(market_hint).upper()) in TZ and r["market"] == "UNKNOWN":
            r["market"] = classify_code(c, market_hint)
        if exchange and not r["exchange"]:
            r["exchange"] = exchange
        if currency and not r["currency"]:
            r["currency"] = currency
        if country and not r["country"]:
            r["country"] = country
    if name_cn:
        if not r["name_cn"]:
            r["name_cn"] = name_cn
        r["aliases"].add(name_cn)
    if name_en:
        if not r["name_en"]:
            r["name_en"] = name_en
        r["aliases"].add(name_en)
    nm = name_cn or name_en
    if nm and not r["name"]:
        r["name"] = nm
    if source:
        r["source"].add(source)


def build() -> pd.DataFrame:
    rows: dict[str, dict] = {}
    # 既有主数据作为先验（保留人工字段/市场）
    p_sm = DATA / "security_master.csv"
    old = None
    if p_sm.exists():
        try:
            old = pd.read_csv(p_sm, dtype=str).fillna("")
            for _, x in old.iterrows():
                srcs = [s for s in str(x.get("source", "")).split("|") if s] or ["legacy"]
                for s in srcs:
                    _add(rows, x.get("code", ""), x.get("market", ""), x.get("name", ""), "", s,
                         x.get("exchange", ""), x.get("country", ""), x.get("currency", ""))
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            old = None

    # 前十大（仅有代码/名称/权重，含市场由代码规则判定）
    p = DATA / "holdings_top10.csv"
    if p.exists():
        t = pd.read_csv(p, dtype={"code": str})
        for _, r in t.iterrows():
            _add(rows, r.get("code"), "", str(r.get("name", "")), "", "holdings_top10")

    # 全持仓（含 market 字段与中英文名）
    p = DATA / "holdings_full.csv"
    if p.exists():
        t = pd.read_csv(p, dtype={"code": str})
        for _, r in t.iterrows():
            _add(rows, r.get("code"), str(r.get("market", "")), str(r.get("name_cn", "")),
                 str(r.get("name_en", "")), "holdings_full", str(r.get("exchange", "")))

    # 同门季报前十（norm 形如 A:002463 / HK:00700）
    for fn in ("cohort_holdings_pit.csv", "cohort_full_holdings.csv"):
        p = DATA / fn
        if p.exists():
            t = pd.read_csv(p, dtype=str)
            for _, r in t.iterrows():
                norm = str(r.get("norm", ""))
                mk = norm.split(":", 1)[0] if ":" in norm else ""
                cd = norm.split(":", 1)[1] if ":" in norm else r.get("code", "")
                _add(rows, cd, mk, str(r.get("name", "")), "", fn.replace(".csv", ""))

    # stocks 目录
    sd = DATA / "stocks"
    if sd.exists():
        for f in sorted(sd.glob("*.csv")):
            _add(rows, f.stem, "", "", "", "stocks_dir")

    # prices_v2 因子/指数（方便类型与别名）
    pj = DATA / "prices_v2.json"
    if pj.exists():
        pv = json.loads(pj.read_text(encoding="utf-8"))
        for k in (pv.get("factors") or {}):
            mk, cd = (k.split(":", 1) + [""])[:2]
            _add(rows, cd, mk, "", "", "prices_v2_factor")

    # 人工校正（有依据的例外）
    if "JP:285A" in rows:
        rows["JP:285A"].update({"name": "KIOXIA（铠侠）", "name_cn": "铠侠", "name_en": "KIOXIA Holdings",
                                 "market": "JP", "exchange": "TSE", "currency": "JPY", "country": "日本",
                                 "timezone": "Asia/Tokyo", "asset_type": "stock"})
        rows["JP:285A"]["source"].add("manual: TSE 285A")

    out = []
    for r in rows.values():
        mkt = r["market"]
        r["asset_type"] = _asset_type(mkt, r["code_norm"], r["name"])
        # 交易所/币种/时区统一规范
        if mkt == "A":
            c0 = r["code_norm"][0] if r["code_norm"] else ""
            r["exchange"] = "SSE" if c0 in ("5", "6", "9") else ("BSE" if c0 in ("4", "8") else "SZSE")
            r["currency"] = "CNY"
        elif mkt == "US":
            r["exchange"] = "US"
            r["currency"] = "USD"
        elif mkt == "HK":
            r["exchange"] = "HKEX"; r["currency"] = "HKD"
        elif mkt == "JP":
            r["exchange"] = "TSE"; r["currency"] = "JPY"
        elif mkt == "TW":
            r["exchange"] = "TWSE"; r["currency"] = "TWD"
        elif mkt == "KR":
            r["exchange"] = "KRX"; r["currency"] = "KRW"
        elif mkt == "DE":
            r["exchange"] = "XETRA"; r["currency"] = "EUR"
        r["timezone"] = TZ.get(mkt, "")
        r["country"] = COUNTRY.get(mkt, "")
        aliases = sorted({a for a in r["aliases"] if a})
        if r["code_norm"] not in aliases and r["code_norm"]:
            aliases.append(r["code_norm"])
        if mkt == "HK" and r["code"] != r["code_norm"]:
            aliases.append(r["code"])
        out.append({
            "security_id": r["security_id"], "code": r["code"], "code_norm": r["code_norm"],
            "name": r["name"], "name_cn": r["name_cn"], "name_en": r["name_en"],
            "market": mkt, "exchange": r["exchange"], "currency": r["currency"],
            "timezone": r["timezone"], "country": r["country"], "asset_type": r["asset_type"],
            "aliases": "|".join(sorted(set(aliases))),
            "source": "|".join(sorted(r["source"])),
            "updated_at": datetime.now().strftime("%Y-%m-%d"),
        })
    df = pd.DataFrame(out).sort_values(["market", "code_norm"]).reset_index(drop=True)
    df.to_csv(DATA / "security_master.csv", index=False)
    return df


def lookup(code: str, market_hint: str = ""):
    p = DATA / "security_master.csv"
    if not p.exists():
        return None
    df = pd.read_csv(p, dtype=str)
    c = str(code).strip().upper()
    m = df[df["code"].str.upper() == c]
    if len(m) == 0:
        m = df[df["code_norm"].str.upper() == c]
    if len(m) and market_hint:
        mh = MKT_MAP.get(str(market_hint).upper(), str(market_hint).upper())
        m2 = m[m["market"] == mh]
        if len(m2):
            m = m2
    return m.iloc[0].to_dict() if len(m) else None


if __name__ == "__main__":
    d = build()
    print(f"[security_master] {len(d)} 条")
    print(d.groupby(["market", "exchange", "currency"]).size().to_string())
    print(d[d["code"] == "285A"].to_string(index=False))
