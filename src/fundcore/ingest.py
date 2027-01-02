# -*- coding: utf-8 -*-
"""公开数据接入（东方财富）：净值、基本档案、季度前十大持仓。

仅用于产品接入初版；所有数据落盘到 data/funds/<code>/，原始来源写进 profile。
"""
from __future__ import annotations
import logging
import json
import re
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd
import requests
from bs4 import BeautifulSoup

from .registry import FundContext
LOG = logging.getLogger(__name__)

HEADERS = {"Referer": "https://fundf10.eastmoney.com/", "User-Agent": "Mozilla/5.0"}
NAV_URL = "https://fund.eastmoney.com/pingzhongdata/{code}.js"
JBGK_URL = "https://fundf10.eastmoney.com/jbgk_{code}.html"
HOLD_URL = "https://fundf10.eastmoney.com/FundArchivesDatas.aspx?type=jjcc&code={code}&topline=10&year={year}"
CST = timezone(timedelta(hours=8))


def _get(url: str, timeout: int = 20) -> str:
    last = None
    for i in range(3):
        try:
            r = requests.get(url, headers=HEADERS, timeout=timeout)
            r.raise_for_status()
            r.encoding = r.encoding or "utf-8"
            return r.text
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
            last = e
            time.sleep(0.6 * (i + 1))
    raise RuntimeError(f"GET failed {url}: {last}")


def _js_var(text: str, name: str) -> Optional[str]:
    m = re.search(r"var\s+" + re.escape(name) + r"\s*=\s*(.*?);(?:\s*/\*|$)", text, re.S)
    return m.group(1).strip() if m else None


def _parse_js_json(text: str, name: str, default=None):
    raw = _js_var(text, name)
    if raw is None:
        return default
    try:
        return json.loads(raw)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return default


def parse_pingzhong(code: str) -> Dict:
    text = _get(NAV_URL.format(code=code))
    nav_raw = _parse_js_json(text, "Data_netWorthTrend", []) or []
    nav_rows = []
    for x in nav_raw:
        ts = x.get("x")
        if not ts or x.get("y") is None:
            continue
        d = datetime.fromtimestamp(float(ts) / 1000, tz=CST).strftime("%Y-%m-%d")
        nav_rows.append({"date": d, "nav": float(x["y"])})
    nav = pd.DataFrame(nav_rows).drop_duplicates("date").sort_values("date").reset_index(drop=True)
    if len(nav):
        nav["pct_chg"] = (nav["nav"].pct_change() * 100).round(4)
    pos_raw = _parse_js_json(text, "Data_fundSharesPositions", []) or []
    pos_rows = []
    for x in pos_raw:
        if isinstance(x, (list, tuple)) and len(x) >= 2 and x[0]:
            d = datetime.fromtimestamp(float(x[0]) / 1000, tz=CST).strftime("%Y-%m-%d")
            pos_rows.append({"date": d, "stock_pos_pct": float(x[1])})
    pos = pd.DataFrame(pos_rows).drop_duplicates("date").sort_values("date").reset_index(drop=True) if pos_rows else pd.DataFrame(columns=["date", "stock_pos_pct"])
    alloc_raw = _parse_js_json(text, "Data_assetAllocation", {}) or {}
    mgr_raw = _parse_js_json(text, "Data_currentFundManager", []) or []
    return {
        "name": (_js_var(text, "fS_name") or "").strip('"'),
        "nav": nav,
        "stock_pos": pos,
        "asset_allocation": alloc_raw if isinstance(alloc_raw, dict) else {},
        "managers_raw": mgr_raw if isinstance(mgr_raw, list) else [],
        "source_url": NAV_URL.format(code=code),
    }


def _parse_rate(s: str) -> Optional[float]:
    m = re.search(r"([0-9.]+)\s*%", s or "")
    if not m:
        return None
    return round(float(m.group(1)) / 100.0, 6)


def parse_jbgk(code: str) -> Dict:
    r = requests.get(JBGK_URL.format(code=code), headers=HEADERS, timeout=20)
    r.raise_for_status()
    r.encoding = "utf-8"
    soup = BeautifulSoup(r.text, "lxml")
    kv: Dict[str, str] = {}
    for tr in soup.select("table.info tr"):
        cells = [c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])]
        for i in range(0, len(cells) - 1, 2):
            if cells[i]:
                kv[cells[i]] = cells[i + 1]
    def num_date(s: str) -> Optional[str]:
        m = re.search(r"(\d{4})年(\d{2})月(\d{2})日", s or "")
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else None
    managers = [x.strip() for x in re.split(r"[、,，]", kv.get("基金经理人", "")) if x.strip()]
    return {
        "full_name": kv.get("基金全称", ""),
        "short_name": kv.get("基金简称", ""),
        "code": code,
        "fund_type": kv.get("基金类型", ""),
        "issue_date": num_date(kv.get("发行日期", "")),
        "inception_date": num_date(kv.get("成立日期/规模", "")),
        "inception_scale": kv.get("成立日期/规模", ""),
        "net_assets": kv.get("净资产规模", ""),
        "shares_scale": kv.get("份额规模", ""),
        "manager_company": kv.get("基金管理人", ""),
        "custodian": kv.get("基金托管人", ""),
        "managers": managers,
        "management_fee": _parse_rate(kv.get("管理费率", "")),
        "custody_fee": _parse_rate(kv.get("托管费率", "")),
        "sales_service_fee": _parse_rate(kv.get("销售服务费率", "")),
        "benchmark": kv.get("业绩比较基准", ""),
        "raw": kv,
        "source_url": JBGK_URL.format(code=code),
    }


def _market_from_link(href: str, code: str) -> str:
    m = re.search(r"/unify/r/(\d+)\.", href or "")
    mk = m.group(1) if m else ""
    if mk in ("105", "106", "107"):
        return "US"
    if mk == "177":
        return "KR"
    if mk == "116":
        return "HK"
    if mk in ("0", "1", "2"):
        return "CN"
    if mk == "156":
        return "TW"
    if mk == "155":
        return "TW"
    # fallback by code shape
    c = str(code).strip()
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9.\-]{0,9}", c):
        return "US"
    if re.fullmatch(r"\d{5}", c):
        return "HK"
    if re.fullmatch(r"\d{6}", c):
        return "CN"
    return "OTHER"


def parse_holdings_html(html_text: str, code_hint: str = "") -> List[Dict]:
    out: List[Dict] = []
    for item in BeautifulSoup(html_text, "lxml").select("div.boxitem"):
        h4 = item.find("h4")
        if not h4:
            continue
        title = h4.get_text(" ", strip=True)
        dm = re.search(r"截止至\s*[：:]\s*(\d{4}-\d{2}-\d{2})", title)
        if not dm:
            continue
        report_date = dm.group(1)
        table = item.find("table")
        if not table:
            continue
        headers = [re.sub(r"\s+", "", th.get_text(" ", strip=True)) for th in table.select("thead th")]
        def idx(keys):
            for i, h in enumerate(headers):
                if any(k in h for k in keys):
                    return i
            return None
        i_code = idx(["股票代码", "证券代码"])
        i_name = idx(["股票名称", "证券名称"])
        i_w = idx(["占净值比例"])
        i_sh = idx(["持股数"])
        i_mv = idx(["持仓市值"])
        if i_code is None or i_w is None:
            continue
        seq = 0
        for tr in table.select("tbody tr"):
            tds = tr.find_all("td")
            if len(tds) <= max(i_code, i_name or 0, i_w):
                continue
            a = tds[i_code].find("a")
            code = (a.get_text(" ", strip=True) if a else tds[i_code].get_text(" ", strip=True)).strip()
            if not code or code in ("--", "---"):
                continue
            link = a.get("href", "") if a else ""
            name = tds[i_name].get_text(" ", strip=True) if i_name is not None and len(tds) > i_name else ""
            def num_cell(i):
                if i is None or len(tds) <= i:
                    return None
                s = tds[i].get_text(" ", strip=True).replace(",", "").replace("%", "").strip()
                try:
                    return float(s)
                except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
                    return None
            w_pct = num_cell(i_w)
            if w_pct is None:
                continue
            seq += 1
            out.append({
                "report_date": report_date,
                "seq": seq,
                "code": code,
                "name": name,
                "weight": round(w_pct / 100.0, 6),
                "shares_wan": num_cell(i_sh),
                "mktval_wan": num_cell(i_mv),
                "market": _market_from_link(link, code),
                "currency": "CNY" if _market_from_link(link, code) == "CN" else ("HKD" if _market_from_link(link, code) == "HK" else "USD"),
            })
    return out


def fetch_holdings(code: str, years: List[int]) -> pd.DataFrame:
    rows: List[Dict] = []
    for y in years:
        try:
            text = _get(HOLD_URL.format(code=code, year=y))
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
            LOG.warning("[ingest %s] holdings %s failed: %s", code, y, e)
            continue
        m = re.search(r'content:"(.*?)",arryear:', text, re.S)
        if not m:
            continue
        try:
            html = json.loads('"' + m.group(1) + '"')
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            html = m.group(1).replace('\\"', '"').replace("\\'", "'")
        rows.extend(parse_holdings_html(html, code))
        time.sleep(0.15)
    if not rows:
        return pd.DataFrame(columns=["report_date", "seq", "code", "name", "weight", "shares_wan", "mktval_wan", "market", "currency", "proxy_key"])
    df = pd.DataFrame(rows).drop_duplicates(["report_date", "seq"], keep="last").sort_values(["report_date", "seq"]).reset_index(drop=True)
    return df


def save_nav(ctx: FundContext, nav: pd.DataFrame) -> Path:
    ctx.ensure_dirs()
    p = ctx.path("nav.csv")
    nav.to_csv(p, index=False, encoding="utf-8")
    return p


def save_profile(ctx: FundContext, jb: Dict, pz: Dict) -> Dict:
    mgr = []
    for m in pz.get("managers_raw", []):
        if isinstance(m, dict):
            mgr.append({
                "name": m.get("name") or m.get("MGRNAME") or "",
                "tenure": m.get("workTime") or m.get("fundManagerWorkTime") or "",
                "desc": m.get("fundManagerDesc") or "",
            })
    prof = {
        "fund_code": ctx.code,
        "fund_name": jb.get("full_name") or ctx.name,
        "short_name": jb.get("short_name") or ctx.short_name,
        "fund_type": jb.get("fund_type", ""),
        "inception_date": jb.get("inception_date"),
        "net_assets": jb.get("net_assets", ""),
        "shares_scale": jb.get("shares_scale", ""),
        "manager_company": jb.get("manager_company", ""),
        "custodian": jb.get("custodian", ""),
        "managers": mgr or [{"name": n} for n in jb.get("managers", [])],
        "fees": {
            "management_fee": jb.get("management_fee"),
            "custody_fee": jb.get("custody_fee"),
            "sales_service_fee": jb.get("sales_service_fee"),
            "fee_annual": round(float(jb.get("management_fee") or 0) + float(jb.get("custody_fee") or 0), 6),
        },
        "benchmark": {"formula": jb.get("benchmark", ""), "source": "基金合同/天天基金档案"},
        "sources": [pz.get("source_url"), jb.get("source_url")],
        "as_of": datetime.now(tz=CST).strftime("%Y-%m-%d"),
    }
    ctx.config_dir.mkdir(parents=True, exist_ok=True)
    (ctx.config_dir / "profile.json").write_text(json.dumps(prof, ensure_ascii=False, indent=2), encoding="utf-8")
    return prof


def ingest_fund(ctx: FundContext, years: Optional[List[int]] = None) -> Dict:
    bid = None
    try:
        adapter = __import__(f"funds.{ctx.code}.adapter", fromlist=["PROXY_MAP", "DEFAULT_PROXY", "RESIDUAL_PROXY"])
        PROXY_MAP = getattr(adapter, "PROXY_MAP", {})
        DEFAULT_PROXY = getattr(adapter, "DEFAULT_PROXY", {})
        RESIDUAL_PROXY = getattr(adapter, "RESIDUAL_PROXY", "US:QQQ")
        bench_fn = getattr(adapter, "benchmark_returns", None)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
        LOG.warning("[ingest %s] adapter import fallback: %s", ctx.code, e)
        PROXY_MAP, DEFAULT_PROXY, RESIDUAL_PROXY, bench_fn = {}, {}, "US:QQQ", None

    pz = parse_pingzhong(ctx.code)
    if pz["nav"].empty:
        raise RuntimeError(f"{ctx.code} NAV 为空")
    save_nav(ctx, pz["nav"])
    pz["stock_pos"].to_csv(ctx.path("stock_positions.csv"), index=False, encoding="utf-8")

    jb = parse_jbgk(ctx.code)
    prof = save_profile(ctx, jb, pz)

    if years is None:
        current = datetime.now(tz=CST).year
        start = max(current - 4, 2023)
        years = list(range(start, current + 1))
    h = fetch_holdings(ctx.code, years)
    # proxy map
    def proxy_for(row):
        c = str(row["code"]).strip()
        mk = str(row.get("market", "US"))
        return PROXY_MAP.get(c) or PROXY_MAP.get(f"{mk}:{c}") or DEFAULT_PROXY.get(mk) or DEFAULT_PROXY.get("US") or "US:SPY"
    if len(h):
        h["proxy_key"] = h.apply(proxy_for, axis=1)
    h.to_csv(ctx.path("holdings_top10.csv"), index=False, encoding="utf-8")
    LOG.info("[ingest %s] nav=%s %s→%s, holdings=%s reports=%s, name=%s", ctx.code, len(pz["nav"]),
             pz["nav"].date.min(), pz["nav"].date.max(), len(h), h.report_date.nunique() if len(h) else 0,
             prof.get("short_name"))
    return {"nav_rows": len(pz["nav"]), "holding_rows": len(h), "profile": prof}