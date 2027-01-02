# -*- coding: utf-8 -*-
"""V0.5.0：补抓同门基金公告日期（季报/中报/年报）与半年报全持仓（东财公开接口）。"""
from __future__ import annotations
import json, re, time
from datetime import datetime
from pathlib import Path
import pandas as pd, requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
SIB = ROOT / "data" / "siblings"
FUNDS = {"001513": "易方达信息产业混合A", "506002": "易方达科创板两年定开混合", "010013": "易方达信息行业精选股票A"}
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Referer": "https://fundf10.eastmoney.com/"}

def norm(c):
    c = str(c).strip().upper()
    c = re.sub(r"\.(O|N|HK|US|SH|SZ)$", "", c)
    if c.isdigit():
        return "A:" + c if len(c) == 6 else "HK:" + c.zfill(5)
    return "US:" + c

def fetch_announcements():
    out = {}
    for code, name in FUNDS.items():
        rows = []
        for page in range(1, 8):
            u = f"https://api.fund.eastmoney.com/f10/JJGG?fundcode={code}&pageIndex={page}&pageSize=50&type=3"
            try:
                r = requests.get(u, headers=H, timeout=25); js = r.json()
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
                print("ann fail", code, e); break
            data = js.get("Data") or []
            if not data: break
            for it in data:
                rows.append({"fund_code": code, "title": it.get("TITLE", ""), "publish_date": (it.get("PUBLISHDATEDesc") or "")[:10], "id": it.get("ID", "")})
            last = data[-1].get("PUBLISHDATEDesc") or ""
            if last < "2022-12-31": break
            time.sleep(0.25)
        # 去重
        seen = set(); uniq = []
        for r in rows:
            k = (r["title"], r["publish_date"])
            if k not in seen: seen.add(k); uniq.append(r)
        # 报告类映射
        reports = []
        for r in uniq:
            t = r["title"]
            m = re.search(r"(20\d{2})年第([1-4])季度报告", t)
            if m:
                y, q = int(m.group(1)), int(m.group(2))
                end = {1: "03-31", 2: "06-30", 3: "09-30", 4: "12-31"}[q]
                reports.append({"report_date": f"{y}-{end}", "report_type": "季度报告", "title": t, "publish_date": r["publish_date"], "id": r["id"]}); continue
            m = re.search(r"(20\d{2})年中期报告", t)
            if m:
                reports.append({"report_date": f"{m.group(1)}-06-30", "report_type": "中期报告", "title": t, "publish_date": r["publish_date"], "id": r["id"]}); continue
            m = re.search(r"(20\d{2})年年度报告", t)
            if m:
                reports.append({"report_date": f"{m.group(1)}-12-31", "report_type": "年度报告", "title": t, "publish_date": r["publish_date"], "id": r["id"]})
        out[code] = {"name": name, "reports": reports, "all_notices_checked": len(uniq)}
        print("ann", code, "reports", len(reports), "latest", reports[:3])
    (SIB / "announcements.json").write_text(json.dumps({"retrieved_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S+08:00"), "funds": out}, ensure_ascii=False, indent=2), encoding="utf-8")

def fetch_full():
    rows = []
    for code in FUNDS:
        for year in ["2024", "2025", "2026"]:
            u = f"https://fundf10.eastmoney.com/FundArchivesDatas.aspx?type=jjcc&code={code}&topline=5000&year={year}&month=6"
            try:
                r = requests.get(u, headers=H, timeout=30)
                txt = r.text
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
                print("full fail", code, year, e); continue
            if "content:" not in txt: continue
            try:
                content = json.loads(txt.split("content:", 1)[1].rsplit(",arryear", 1)[0].strip())
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
                m = re.search(r'content:"(.*?)",arryear', txt, re.S)
                content = m.group(1) if m else ""
            soup = BeautifulSoup(content, "html.parser")
            for box in soup.select(".boxitem"):
                h = box.find("h4")
                dates = re.findall(r"20\d{2}-\d{2}-\d{2}", h.get_text(" ", strip=True) if h else "")
                if not dates: continue
                rd = dates[0]
                if not rd.endswith("06-30"): continue  # 仅半年报全持仓
                trs = box.find_all("tr")[1:]
                if len(trs) <= 10: continue
                for tr in trs:
                    tds = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
                    if len(tds) < 5 or not tds[1]: continue
                    pct = tds[4].replace("%", "").replace(",", "")
                    try: pct = float(pct)
                    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration): continue
                    rows.append({"report_date": rd, "fund_code": code, "rank": int(tds[0]) if tds[0].isdigit() else None,
                                 "code": tds[1], "name": tds[2], "pct_nav": pct, "norm": norm(tds[1]),
                                 "source": u, "retrieved_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S+08:00")})
            time.sleep(0.4)
    df = pd.DataFrame(rows).drop_duplicates(["report_date", "fund_code", "code"])
    df.to_csv(ROOT / "data" / "cohort_full_holdings.csv", index=False)
    print("full rows", len(df), df.groupby(["fund_code", "report_date"]).size().to_dict())

if __name__ == "__main__":
    fetch_announcements()
    fetch_full()
