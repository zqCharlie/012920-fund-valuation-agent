# -*- coding: utf-8 -*-
"""
fetch_siblings.py — V0.4.0：MR2/MR3 数据获取（内地同门 3 只基金净值与季报持仓；香港主/联接基金净值与月报）

来源：
  内地：天天基金（fund.eastmoney.com/pingzhongdata/<code>.js 完整净值；fundf10.eastmoney.com FundArchivesDatas.aspx 季报前十）
  香港：易方达（香港）官网产品页（product 61=全球动力成长 master；65=联接 feeder）
        - 净值：页面内嵌 _shareclasses（base64 JSON）全部份额历史净值
        - 月报 PDF：/tc/products/61/documents/ 选项链接，下载到 knowledge/hk_docs/
产物：
  data/siblings/nav_<code>.csv         内地三只 + 香港两只份额净值
  data/siblings/fund_meta.json         基金名称、当前基金经理（官网接口）
  data/cohort_holdings.csv             同门季报前十持仓（PIT：report_date + retrieved_at）
  data/cohort_overlap.csv              同门 vs 012920 前十大重叠度
  data/hk_shadow.json                  香港主基金 2026-11 月报前十大/地区/行业/评论（人工校对转录，附页码与 PDF URL）
  data/hk_docs/…                       月报 PDF 原件
"""
from __future__ import annotations

import base64
import json
import re
import shutil
import subprocess
import time
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

import pandas as pd
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
SIB = DATA / "siblings"
SIB.mkdir(exist_ok=True)
(ROOT / "knowledge" / "hk_docs").mkdir(parents=True, exist_ok=True)
NOW = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"}
MAIN = {"001513": "易方达信息产业混合A", "506002": "易方达科创板两年定开混合", "010013": "易方达信息行业精选股票A"}


def get(url, ref=None, retries=3):
    h = dict(UA)
    if ref:
        h["Referer"] = ref
    last = None
    for i in range(retries):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=40).read()
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError) as e:
            last = e
            time.sleep(1.5)
    raise last


def fetch_main_nav(code):
    raw = get(f"https://fund.eastmoney.com/pingzhongdata/{code}.js").decode("utf-8", "ignore")
    name = re.search(r'var fS_name = "([^"]+)"', raw)
    arr = json.loads(re.search(r"var Data_netWorthTrend = (\[.*?\]);", raw).group(1))
    df = pd.DataFrame([{"date": pd.to_datetime(x["x"], unit="ms", utc=True).tz_convert("Asia/Shanghai").strftime("%Y-%m-%d"),
                        "nav": x["y"], "ret_pct": x.get("equityReturn")} for x in arr])
    # 同一日重复取最后
    df = df.drop_duplicates("date", keep="last").sort_values("date")
    df.to_csv(SIB / f"nav_{code}.csv", index=False)
    try:
        i = raw.index("Data_currentFundManager")
        j = raw.index("[", i)
        mg = json.JSONDecoder().raw_decode(raw[j:])[0]
        mgs = [{"name": m.get("name"), "workTime": m.get("workTime"), "fundSize": m.get("fundSize")} for m in mg]
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError) as e:
        mgs = []
    return name.group(1) if name else MAIN[code], mgs, len(df), df["date"].iloc[0], df["date"].iloc[-1]


def parse_holdings(code, year):
    url = f"https://fundf10.eastmoney.com/FundArchivesDatas.aspx?type=jjcc&code={code}&topline=10&year={year}&month="
    raw = get(url, ref="https://fundf10.eastmoney.com/").decode("utf-8", "ignore")
    m = re.search(r'content:"(.*?)",arryear', raw, re.S)
    if not m:
        return []
    html = m.group(1).encode("utf-8").decode("unicode_escape")
    # unicode_escape 会损坏中文，改用直接字符串（响应本身为 utf-8 文本已正确解码）；仅在需要时反转义
    if "\\u" in m.group(1):
        html = m.group(1).encode("latin1", "ignore").decode("unicode_escape")
    else:
        html = m.group(1)
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for box in soup.select(".boxitem"):
        h4 = box.find("h4")
        if not h4:
            continue
        txt = h4.get_text(" ", strip=True)
        mq = re.search(r"(\d{4})年(\d)季度", txt)
        md = re.search(r"截止至[：:]\s*(\d{4}-\d{2}-\d{2})", txt)
        if not mq or not md:
            continue
        rd = md.group(1)
        for tr in box.select("tbody tr"):
            tds = tr.find_all("td")
            if len(tds) < 7:
                continue
            rank = tds[0].get_text(strip=True)
            c = tds[1].get_text(strip=True)
            nm = tds[2].get_text(strip=True)
            pv = None
            for td in tds[3:]:
                t = td.get_text(strip=True)
                if t.endswith("%") and re.match(r"^[0-9]+(\.[0-9]+)?%$", t):
                    pv = float(t[:-1])
                    break
            if pv is None:
                continue
            out.append({"report_date": rd, "fund_code": code, "rank": int(rank) if rank.isdigit() else None,
                        "code": c, "name": nm, "pct_nav": pv, "source": url, "retrieved_at": NOW})
    return out


def norm_code(c):
    c = str(c).strip().upper()
    c = re.sub(r"\.(O|N|HK|US|SH|SZ)$", "", c)
    if c.isdigit():
        if len(c) == 6:
            return "A:" + c
        return "HK:" + c.zfill(5)
    if c.startswith("BK") or c.startswith("SH") or c.startswith("SZ"):
        return "A:" + re.sub(r"^(SH|SZ)", "", c)
    return "US:" + c


def fetch_hk():
    hk = {}
    for pid, key in [("61", "master"), ("65", "feeder")]:
        info = get(f"https://www.efunds.com.hk/tc/products/{pid}/info/").decode("utf-8", "ignore")
        docs = get(f"https://www.efunds.com.hk/tc/products/{pid}/documents/").decode("utf-8", "ignore")
        perf = get(f"https://www.efunds.com.hk/tc/products/{pid}/performance/").decode("utf-8", "ignore")
        # NAV
        m = re.search(r"const _shareclasses = '([A-Za-z0-9+/=]+)'", perf)
        scl = json.loads(base64.b64decode(m.group(1)).decode("utf-8")) if m else []
        classes = []
        for sc in scl:
            navs = sc.get("navs") or []
            if not navs:
                continue
            cc = sc.get("scls_currency")
            code = sc.get("scls_id")
            df = pd.DataFrame(navs).rename(columns={"d": "date", "v": "nav"})
            df["nav"] = pd.to_numeric(df["nav"], errors="coerce")
            df = df.dropna().drop_duplicates("date").sort_values("date")
            df["ret_pct"] = df["nav"].pct_change() * 100
            df.to_csv(SIB / f"nav_hk_{pid}_{cc}_{code}.csv", index=False)
            classes.append({"id": code, "name": sc.get("scls_name"), "currency": cc, "n": int(len(df)), "first": df["date"].iloc[0] if len(df) else None, "last": df["date"].iloc[-1] if len(df) else None})
        # 文件清单
        ds = []
        for li in BeautifulSoup(docs, "html.parser").select("li"):
            tit = li.select_one(".tit")
            if not tit:
                continue
            opts = [(o.get_text(strip=True), o.get("value")) for o in li.select("option")]
            if opts:
                ds.append({"title": tit.get_text(strip=True), "files": opts})
        hk[key] = {"product_id": pid, "classes": classes, "documents": ds, "url_info": f"https://www.efunds.com.hk/tc/products/{pid}/info/"}
        # 下载月报 PDF
        for d in ds:
            if "月報" in d["title"] or "Monthly" in d["title"]:
                for label, path in d["files"]:
                    if path and path.startswith("/uploadfiles/"):
                        fn = f"hk_{pid}_monthly_{label}.pdf"
                        dst = ROOT / "knowledge" / "hk_docs" / fn
                        if not dst.exists():
                            dst.write_bytes(get("https://www.efunds.com.hk" + path))
                        d["saved"] = str(dst.relative_to(ROOT))
    return hk


def main():
    meta = {"retrieved_at": NOW, "funds": {}}
    for code, nm in MAIN.items():
        name, mgs, n, d0, d1 = fetch_main_nav(code)
        meta["funds"][code] = {"name": name, "managers": mgs, "nav_n": n, "nav_from": d0, "nav_to": d1}
        print("NAV", code, name, n, d0, d1, "managers", [x["name"] for x in mgs])
    # 季报前十 2023–2026
    rows = []
    for code in MAIN:
        for yr in [2023, 2024, 2025, 2026]:
            try:
                r = parse_holdings(code, yr)
                print("HOLD", code, yr, len(r), sorted({x["report_date"] for x in r}))
                rows += r
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError) as e:
                print("HOLD FAIL", code, yr, e)
    df = pd.DataFrame(rows).drop_duplicates(["report_date", "fund_code", "code"])
    df["norm"] = df["code"].map(norm_code)
    df.to_csv(DATA / "cohort_holdings.csv", index=False)
    # 与 012920 前十大重叠
    tgt = pd.read_csv(DATA / "holdings_top10.csv", dtype={"code": str})
    tgt["norm"] = tgt["code"].map(norm_code)
    ov = []
    for rd in sorted(set(df["report_date"]) & set(tgt["report_date"].astype(str))):
        tset = tgt[tgt["report_date"] == rd]
        tmap = dict(zip(tset["norm"], tset["weight"] * 100))
        for code in MAIN:
            s = df[(df["report_date"] == rd) & (df["fund_code"] == code)]
            if not len(s):
                continue
            shared = [x for x in s["norm"] if x in tmap]
            ov.append({"report_date": rd, "fund_code": code, "shared_n": len(shared), "top10_n": int(len(s)),
                       "shared_w_target": round(sum(tmap[x] for x in shared), 2),
                       "shared_codes": ";".join(shared),
                       "shared_names": ";".join(s[s["norm"].isin(shared)]["name"].astype(str))})
    ovdf = pd.DataFrame(ov).sort_values(["report_date", "fund_code"])
    ovdf.to_csv(DATA / "cohort_overlap.csv", index=False)
    print(ovdf.tail(12).to_string())
    # 香港
    hk = fetch_hk()
    meta["hk"] = hk
    (SIB / "fund_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    for k, v in hk.items():
        print("HK", k, [(c["currency"], c["n"], c["first"], c["last"]) for c in v["classes"]])
        print("HK docs", k, [(d["title"], d.get("saved")) for d in v["documents"]])


if __name__ == "__main__":
    main()
