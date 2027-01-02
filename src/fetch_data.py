# -*- coding: utf-8 -*-
"""
fetch_data.py — 012920（易方达全球成长精选混合(QDII)A）估值模型数据抓取与缓存

数据源（均为公开可得；免费接口，仅供研究/原型验证）：
  1. 基金净值、阶段持仓、定期报告公告：东方财富（经 akshare: fund_open_fund_info_em /
     fund_portfolio_hold_em / fund_announcement_report_em），并与基金定期报告原文核对。
  2. 资产配置（股票/存托凭证/现金占净值比、净资产）：东方财富 F10「资产配置」页。
  3. 指数与汇率：
       - 费城半导体指数 SOX：东方财富（akshare.index_us_sox_em）
       - 纳斯达克100 / 标普500 / 纳斯达克综指：新浪（index_us_daily_sina）
       - MSCI ACWI 代理（ETF: ACWI）：新浪美股（stock_us_hist_sina）
       - 恒生科技 / 恒生指数：新浪港股指数（index_hk_daily_sina）
       - 中证800 / 创业板指：新浪 A 股指数（index_zh_daily_sina）
       - 中债-新综合财富(总值)指数（基准中「中债-总全价(总值)」的代理）：中债（akshare）
       - 人民币汇率中间价（美元、港元）：国家外汇管理局（akshare.fx_central_parity_safe）
  4. 前十大持仓个股行情：新浪（美股/港股/A股，均取前复权 qfq，避免拆股/送转造成的价格跳变）。

用法：python src/fetch_data.py [--force]
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from datetime import date
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
STOCKS = DATA / "stocks"
FUND = "012920"


def _ak():
    import akshare as ak  # 延迟导入，避免未安装时影响纯读取
    return ak


CACHE_TTL_HOURS = 18  # 行情类缓存：超过 TTL 视为过期，下次运行自动增量刷新（D2）
SLOW_TTL_HOURS = 24   # 报告 / 持仓等低频数据：每日至少检查一次，避免新季报/年报公告滞后 72h


def cached(path: Path, force: bool, ttl_hours: float = CACHE_TTL_HOURS) -> bool:
    """缓存有效条件：存在、体积合理、未强制刷新、且 mtime 在 TTL 之内（不再无限期复用旧文件）。"""
    if force or not path.exists() or path.stat().st_size <= 500:
        return False
    age_h = (time.time() - path.stat().st_mtime) / 3600.0
    return age_h < ttl_hours


def fetch_nav(force=False):
    """净值增量刷新。

    不走 18h 行情缓存：官方净值在交易日 20:00 后随时可能披露，晚间检查必须每次尝试抓取；
    抓取成功以接口最近 30 条覆盖本地同日期行（同时吸收官方更正），失败保留本地文件并显式提示。
    """
    out = DATA / "nav.csv"
    # 优先用东方财富 f10 实时历史净值接口（比 akshare 封装的日更接口更快拿到 T 日晚间披露），
    # 与本地 nav.csv 合并增量；接口不可用时回退 akshare 全量。
    try:
        h = {"Referer": "https://fundf10.eastmoney.com/", "User-Agent": "Mozilla/5.0"}
        r = requests.get("https://api.fund.eastmoney.com/f10/lsjz",
                         params={"fundCode": FUND, "pageIndex": 1, "pageSize": 30}, headers=h, timeout=15)
        r.raise_for_status()
        lst = r.json().get("Data", {}).get("LSJZList", [])
        if not lst:
            raise RuntimeError("empty lsjz")
        new = pd.DataFrame([{"date": x["FSRQ"], "nav": float(x["DWJZ"]),
                             "pct_chg": float(x["JZZZL"]) if x.get("JZZZL") not in (None, "") else None}
                            for x in lst])
        new["date"] = pd.to_datetime(new["date"])
        if out.exists():
            old = pd.read_csv(out, parse_dates=["date"])
            keep = old[~old["date"].isin(new["date"])]
            df = pd.concat([keep, new], ignore_index=True).sort_values("date").drop_duplicates("date", keep="last").reset_index(drop=True)
        else:
            df = new.sort_values("date").reset_index(drop=True)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e1:
        try:
            ak = _ak()
            df = ak.fund_open_fund_info_em(symbol=FUND, indicator="单位净值走势")
            df.columns = ["date", "nav", "pct_chg"]
            df["date"] = pd.to_datetime(df["date"])
            df = df.sort_values("date").reset_index(drop=True)
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e2:
            if out.exists():
                chk = pd.read_csv(out, parse_dates=["date"])
                print(f"[nav] 抓取失败（f10: {e1}; akshare: {e2}），保留本地 {len(chk)} 行至 {chk['date'].max().date()}")
                return False
            raise
    df.to_csv(out, index=False)
    print("[nav]", len(df), df["date"].min().date(), "→", df["date"].max().date())
    return True


def fetch_reports(force=False):
    out = DATA / "reports.csv"
    if cached(out, force, SLOW_TTL_HOURS):
        return
    ak = _ak()
    df = ak.fund_announcement_report_em(symbol=FUND)
    df.to_csv(out, index=False)
    print("[reports]", len(df))


def fetch_holdings(force=False):
    out = DATA / "holdings.csv"
    if cached(out, force, SLOW_TTL_HOURS):
        return
    ak = _ak()
    parts = []
    # 年份上限随当前年份滚动，避免跨年后仍停留在旧年份范围（2027Q1 报告需抓 2027 年）
    for y in range(2022, date.today().year + 1):
        try:
            h = ak.fund_portfolio_hold_em(symbol=FUND, date=str(y))
            if len(h):
                h["year"] = y
                parts.append(h)
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:  # pragma: no cover
            print("  holdings err", y, e)
        time.sleep(0.3)
    df = pd.concat(parts, ignore_index=True)
    df.columns = ["seq", "code", "name", "weight_pct", "shares_wan", "mktval_wan", "quarter", "year"]
    df["code"] = df["code"].astype(str).str.strip()
    df.to_csv(out, index=False)
    print("[holdings]", len(df), df["quarter"].nunique(), "quarters")


def fetch_asset_alloc(force=False):
    """F10 资产配置表：报告期、股票占净比、债券占净比、现金占净比、存托凭证占净比、净资产（亿元）"""
    out = DATA / "asset_alloc.csv"
    if cached(out, force, SLOW_TTL_HOURS):
        return
    url = f"https://fundf10.eastmoney.com/zcpz_{FUND}.html"
    html = requests.get(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://fundf10.eastmoney.com/"},
                        timeout=30).text
    tables = pd.read_html(html)
    tbl = None
    for t in tables:
        cols = [str(c) for c in t.columns]
        if any("股票占净比" in c for c in cols):
            tbl = t
            break
    if tbl is None:
        raise RuntimeError("asset allocation table not found")

    def pct(x):
        if pd.isna(x):
            return None
        s = str(x).replace("%", "").replace("---", "").strip()
        try:
            return float(s) / 100.0
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            return None

    df = pd.DataFrame({
        "report_date": pd.to_datetime(tbl["报告期"]),
        "stock_pct": tbl["股票占净比"].map(pct),
        "bond_pct": tbl["债券占净比"].map(pct),
        "cash_pct": tbl["现金占净比"].map(pct),
        "dr_pct": tbl["存托凭证占净比"].map(pct),
        "net_assets_yi": pd.to_numeric(tbl["净资产（亿元）"], errors="coerce"),
    }).sort_values("report_date").reset_index(drop=True)
    df["equity_pct"] = df["stock_pct"].fillna(0) + df["dr_pct"].fillna(0)
    df.to_csv(out, index=False)
    print("[asset_alloc]", len(df), df["report_date"].max().date())


def _save_level(df: pd.DataFrame, date_col: str, val_col: str, name: str):
    out = DATA / f"idx_{name}.csv"
    d = df[[date_col, val_col]].copy()
    d.columns = ["date", "close"]
    d["date"] = pd.to_datetime(d["date"])
    d["close"] = pd.to_numeric(d["close"], errors="coerce")
    d = d.dropna().drop_duplicates("date").sort_values("date")
    d.to_csv(out, index=False)
    print(f"[idx:{name}]", len(d), d["date"].min().date(), "→", d["date"].max().date(), "last", d["close"].iloc[-1])


def fetch_indices(force=False):
    ak = _ak()
    jobs = []

    def need(name):
        return not cached(DATA / f"idx_{name}.csv", force)

    if need("SOX"):
        df = ak.index_us_sox_em()
        df = df.rename(columns={"日期": "date", "最新值": "close"})
        _save_level(df, "date", "close", "SOX")
    for name, sym in [("NDX", ".NDX"), ("SPX", ".INX"), ("IXIC", ".IXIC")]:
        if need(name):
            df = ak.index_us_daily_sina(symbol=sym)
            _save_level(df, "date", "close", name)
    if need("ACWI"):
        df = ak.stock_us_hist_sina(symbol="ACWI")
        _save_level(df, "date", "close", "ACWI")
    for name, sym in [("HSTECH", "HSTECH"), ("HSI", "HSI")]:
        if need(name):
            df = ak.index_hk_daily_sina(symbol=sym)
            _save_level(df, "date", "close", name)
    for name, sym in [("CSI800", "sh000906"), ("CYB", "sz399006")]:
        if need(name):
            df = ak.index_zh_daily_sina(symbol=sym)
            _save_level(df, "date", "close", name)
    if need("CBOND"):
        df = ak.bond_new_composite_index_cbond(indicator="财富", period="总值")
        _save_level(df, "date", "value", "CBOND")
    if not cached(DATA / "fx_mid.csv", force):  # 修复：FX 实际落在 fx_mid.csv，而非 idx_FX.csv
        df = ak.fx_central_parity_safe()
        d = df[["日期", "美元", "港元"]].copy()
        d.columns = ["date", "usd", "hkd"]
        d["date"] = pd.to_datetime(d["date"])
        for c in ["usd", "hkd"]:
            d[c] = pd.to_numeric(d[c], errors="coerce") / 100.0  # 中间价单位为“每100外币”
        d = d.dropna().sort_values("date")
        d.to_csv(DATA / "fx_mid.csv", index=False)
        print("[fx]", len(d), d["date"].max().date(), "USDCNY", d["usd"].iloc[-1], "HKDCNY", d["hkd"].iloc[-1])


def _stock_symbol(code: str):
    """返回 (market, sina_symbol)"""
    code = str(code).strip()
    if re.fullmatch(r"\d{6}", code):
        return ("A", ("sh" if code[0] == "6" else "sz") + code)
    if re.fullmatch(r"\d{5}", code):
        return ("HK", code.zfill(5))
    if re.fullmatch(r"[A-Za-z\.\-]+", code):
        return ("US", code.upper())
    return (None, None)


def fetch_stocks(force=False):
    ak = _ak()
    h = pd.read_csv(DATA / "holdings.csv", dtype={"code": str})
    # 各期前 10 大（每个季度按出现顺序取前 10 行）
    top = h.groupby("quarter", sort=True).head(10)
    codes = sorted(set(top["code"].astype(str).str.strip()))
    (DATA / "top10_codes.txt").write_text("\n".join(codes), encoding="utf-8")
    ok, fail = [], []
    for code in codes:
        market, sym = _stock_symbol(code)
        if market is None:
            fail.append((code, "unparsed"))
            continue
        out = STOCKS / f"{code}.csv"
        if cached(out, force):
            ok.append(code)
            continue
        try:
            if market == "US":
                df = ak.stock_us_hist_sina(symbol=sym, adjust="qfq")
            elif market == "HK":
                df = ak.stock_hk_hist_sina(symbol=sym, adjust="qfq")
            else:
                df = ak.stock_zh_a_hist_sina(symbol=sym, adjust="qfq")
            df = df[["date", "close"]].copy()
            df["date"] = pd.to_datetime(df["date"])
            df["close"] = pd.to_numeric(df["close"], errors="coerce")
            df = df.dropna().sort_values("date")
            if len(df) < 200:
                raise RuntimeError(f"too few rows {len(df)}")
            df.to_csv(out, index=False)
            ok.append(code)
            print(f"  [stock:{code}] {market} {len(df)} rows → {df['date'].max().date()}")
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
            fail.append((code, repr(e)[:120]))
            print(f"  [stock:{code}] FAIL {e}")
        time.sleep(0.25)
    print("[stocks] ok", len(ok), "fail", len(fail), fail[:10])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--nav-only", action="store_true", help="V0.9.0：仅抓官方净值（nav_watch 用）")
    args = ap.parse_args()
    if args.nav_only:
        ok = fetch_nav(args.force)
        raise SystemExit(0 if ok else 2)
    DATA.mkdir(exist_ok=True)
    STOCKS.mkdir(exist_ok=True)
    fetch_nav(args.force)
    fetch_reports(args.force)
    fetch_holdings(args.force)
    fetch_asset_alloc(args.force)
    fetch_indices(args.force)
    fetch_stocks(args.force)


if __name__ == "__main__":
    main()
