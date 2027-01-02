# -*- coding: utf-8 -*-
"""V3.0.0 新基金数据补齐：从中报/年报 PDF 解析全持仓，从定期报告公告提取权益/国别配置。

输出（按产品保存）：
  data/funds/<code>/holdings_full.csv
  data/funds/<code>/quarterly_ref.json
  data/funds/<code>/disclosure_events.csv
  data/funds/<code>/securities.csv
  data/funds/<code>/proxy_map.csv
  data/funds/<code>/fee_schedule.csv
"""
from __future__ import annotations
import json, re, time, hashlib, shutil
from pathlib import Path
from datetime import date
import requests
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys_path = str(ROOT / "src")
import sys
if sys_path not in sys.path: sys.path.insert(0, sys_path)

H = {"User-Agent": "Mozilla/5.0", "Referer": "https://fundf10.eastmoney.com/"}
CACHE = Path("/tmp/v3_cache"); CACHE.mkdir(parents=True, exist_ok=True)
PDFS = Path("/tmp/v3_pdfs")
CT = {"美国":"US","韩国":"KR","中国台湾":"TW","日本":"JP","中国香港":"HK","中国内地":"CN","中国":"CN","德国":"DE","英国":"UK","法国":"FR","瑞士":"CH","荷兰":"NL","加拿大":"CA","澳大利亚":"AU","新加坡":"SG","印度":"IN","以色列":"US"}
CTRY_KEYS = list(CT.keys())[:-1]

FUND_NAMES = {"539002": "建信新兴市场混合(QDII)A", "002891": "华夏移动互联混合人民币"}

def get_json(url, tries=5):
    key = hashlib.sha1(url.encode()).hexdigest()
    fp = CACHE / (key + ".json")
    if fp.exists():
        try: return json.loads(fp.read_text(encoding="utf-8"))
        except Exception: pass
    last = None
    for i in range(tries):
        try:
            r = requests.get(url, headers=H, timeout=25)
            if r.status_code == 200:
                d = r.json(); fp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8"); return d
            last = f"HTTP {r.status_code}"
        except Exception as e:
            last = str(e)
        time.sleep(1.5 * (i + 1))
    raise RuntimeError(f"GET failed {url}: {last}")

def report_date_from_title(title):
    m = re.search(r"(20\d\d)年", title)
    if not m: return None
    y = int(m.group(1))
    if "第1季度" in title or "第一季度" in title: return f"{y}-03-31"
    if "第2季度" in title or "第二季度" in title or "中期" in title: return f"{y}-06-30"
    if "第3季度" in title or "第三季度" in title: return f"{y}-09-30"
    if "第4季度" in title or "第四季度" in title or "年度" in title: return f"{y}-12-31"
    return None

def report_type(rd, title):
    if "中期" in title: return "中报"
    if "年度" in title and "季度" not in title: return "年报"
    if "季度" in title:
        q = rd[5:7]
        return {"03": "一季报", "06": "二季报", "09": "三季报", "12": "四季报"}.get(q, "季报")
    return "定期报告"

def parse_country(text):
    idxs = [m.start() for m in re.finditer(r"(?:在各个国家（地区）|期末在各个国家|按国家（地区）)", text)]
    if not idxs: return {}, None
    best = None
    for i in idxs:
        block = text[i:i+2200]
        m = re.search(r"\n\s*(?:5\.3|7\.3|8\.3|注：)", block)
        if m: block = block[:m.start()]
        ct = {}; total = None
        for line in block.split("\n"):
            s = line.strip()
            m = re.match(r"^(" + "|".join(re.escape(k) for k in CTRY_KEYS) + r")\s+([0-9,]+(?:\.\d+)?)\s+(\d+\.\d{2})\s*$", s)
            if m:
                ct[m.group(1)] = float(m.group(3)); continue
            m = re.match(r"^合计\s+([0-9,]+(?:\.\d+)?)\s+(\d+\.\d{2})\s*$", s)
            if m: total = float(m.group(2))
        if ct or total:
            if best is None or len(ct) > len(best[0]): best = (ct, total)
    if not best: return {}, None
    ct, total = best
    if total is None: total = round(sum(ct.values()), 2)
    return ct, total

def clean(s): return re.sub(r"\s+", " ", str(s or "").replace("\n", " ")).strip()

def download_pdf(aid, fund, rd):
    path = PDFS / f"{fund}_{rd}.pdf"
    if path.exists() and path.stat().st_size > 50000: return path
    for i in range(4):
        try:
            r = requests.get(f"https://pdf.dfcfw.com/pdf/H2_{aid}_1.pdf", headers={"User-Agent": "Mozilla/5.0"}, timeout=60)
            if r.status_code == 200 and r.content[:4] == b"%PDF":
                path.write_bytes(r.content); return path
        except Exception:
            pass
        time.sleep(1.5 * (i + 1))
    return None

def parse_country_pdf(path):
    CTN = ["美国","韩国","中国台湾","日本","中国香港","中国内地","中国","德国","英国","法国","瑞士","荷兰","加拿大","澳大利亚","新加坡","印度","以色列","中国台湾地区"]
    import pdfplumber
    with pdfplumber.open(path) as pdf:
        for pi, page in enumerate(pdf.pages):
            if pi < 3: continue
            text = page.extract_text() or ""
            if "国家（地区）" not in text or "基金资产净值" not in text: continue
            for t in page.extract_tables():
                if not t: continue
                hdr = " ".join(clean(c) for row in t[:2] for c in (row or []) if c)
                if "国家" not in hdr and "地区" not in hdr: continue
                ct = {}; total = None
                for r in t:
                    if not r: continue
                    vals = [clean(c) for c in r if clean(c)]
                    if len(vals) < 3: continue
                    cname = re.sub(r"\s+", "", vals[0])
                    # last numeric pct cell
                    pct = None
                    for v in reversed(vals[1:]):
                        m = re.search(r"(\d+\.\d{2})", v)
                        if m: pct = float(m.group(1)); break
                    if pct is None: continue
                    if cname in ("合计", "总计"):
                        total = pct; continue
                    cname = cname.replace("中国台湾地区", "中国台湾")
                    if cname in CTN or cname in CT:
                        key = "中国台湾" if cname == "中国台湾地区" else cname
                        ct[key] = pct
                if ct or total:
                    if total is None: total = round(sum(ct.values()), 2)
                    return {k: v for k, v in ct.items() if k in CT or k == "中国台湾"}, total
    return {}, None


def parse_002891(path):
    PCT = re.compile(r"^\d+\.\d{2}$"); NUM = re.compile(r"^[\d,]+(?:\.\d+)?$")
    rows = {}
    with pdfplumber.open(path) as pdf:
        for pi, p in enumerate(pdf.pages):
            for t in p.extract_tables():
                for r in t:
                    if not r or len(r) < 8 or not r[0] or not str(r[0]).strip().isdigit(): continue
                    last = clean(r[-1])
                    if not PCT.match(last): continue
                    nums = [clean(c) for c in r[:-1] if NUM.match(clean(c))]
                    if len(nums) < 2: continue
                    seq = int(str(r[0]).strip())
                    if seq in rows: continue
                    code = clean(r[3]) if len(r) >= 9 else clean(r[2])
                    country = clean(r[5]) if len(r) >= 9 else clean(r[4])
                    en = clean(r[1]) if len(r) >= 9 else ""
                    cn = clean(r[2]) if len(r) >= 9 else ""
                    rows[seq] = {"seq": seq, "code": code, "name_en": en, "name_cn": cn,
                                 "country_raw": country, "shares": nums[-2].replace(",", ""),
                                 "value_cny": nums[-1].replace(",", ""), "pct_nav": float(last)}
    return [rows[k] for k in sorted(rows)]

def parse_539002(path):
    PCT = re.compile(r"^\d+\.\d{2}$")
    CODE = re.compile(r"(US[0-9A-Z]{10}|KR[0-9A-Z]{12}|TW[0-9A-Z]{10}|JP[0-9A-Z]{10}|KY[0-9A-Z]{9,10}|HK[0-9A-Z]{10}|CNE[0-9A-Z]{9,10}|BMG[0-9A-Z]{9,10}|IL[0-9A-Z]{10})")
    rows = []; active = False
    with pdfplumber.open(path) as pdf:
        for pi, page in enumerate(pdf.pages):
            t = page.extract_text() or ""
            if not active and ("排序的所有权益投资明细" in t or "排序的所有股票投资明细" in t) and "金额单位" in t and ("证券代" in t or "公司名称" in t):
                active = True
            if not active: continue
            words = page.extract_words(x_tolerance=1.5, y_tolerance=2)
            cutoff = None
            for w in words:
                if "重大变动" in w["text"]:
                    cutoff = w["top"] - 4; break
            if cutoff is not None:
                words = [w for w in words if w["top"] < cutoff]
            groups = {}
            for w in words:
                k = next((k for k in groups if abs(k - w["top"]) < 3), None)
                if k is None: k = w["top"]; groups[k] = []
                groups[k].append(w)
            anchors = []
            for y, ws in sorted(groups.items()):
                ws = sorted(ws, key=lambda x: x["x0"]); toks = [w["text"] for w in ws]
                if len(toks) < 3 or not toks[0].isdigit() or len(toks[0]) > 2 or not PCT.match(toks[-1]): continue
                if any(x in "".join(toks) for x in ["合计", "银行存款", "其他各项资产"]): continue
                if not any(re.match(r"^[\d,]+\.\d{2}$", x) for x in toks[1:-1]): continue
                anchors.append((y, ws))
            uniq = []
            for y, ws in anchors:
                if not uniq or abs(y - uniq[-1][0]) > 8: uniq.append((y, ws))
            for i, (y, ws) in enumerate(uniq):
                top = (uniq[i - 1][0] + y) / 2 if i > 0 else y - 38
                bot = (y + uniq[i + 1][0]) / 2 if i + 1 < len(uniq) else y + 32
                band = [w for w in words if top < (w["top"] + w["bottom"]) / 2 < bot]
                codetxt = "".join(w["text"] for w in sorted([w for w in band if 200 <= w["x0"] < 252], key=lambda w: (w["top"], w["x0"])))
                m = CODE.search(codetxt.replace(" ", ""))
                code = m.group(1) if m else ""
                if not code:
                    # fallback: any ISO-like code in band
                    m = CODE.search("".join(w["text"] for w in sorted(band, key=lambda w: (w["top"], w["x0"]))).replace(" ", ""))
                    code = m.group(1) if m else ""
                country = next((w["text"] for w in band if w["text"] in CT), "")
                name_en = clean(" ".join(w["text"] for w in sorted([w for w in band if 100 <= w["x0"] < 165], key=lambda w: (w["top"], w["x0"]))))
                name_cn = clean(" ".join(w["text"] for w in sorted([w for w in band if 165 <= w["x0"] < 205], key=lambda w: (w["top"], w["x0"]))))
                val = next((w["text"] for w in ws[1:-1] if re.match(r"^[\d,]+\.\d{2}$", w["text"]) and ("," in w["text"] or float(w["text"]) > 1000)), "")
                rows.append({"seq": int(ws[0]["text"]), "code": code, "name_en": name_en, "name_cn": name_cn,
                             "country_raw": country, "shares": "", "value_cny": val.replace(",", ""),
                             "pct_nav": float(ws[-1]["text"])})
            if cutoff is not None: break
    return rows

# 539002 全持仓名称/ISIN -> 标的映射（直接行情优先；缺失用代理并披露）
US_ISIN_TICKER = {
    "US8740391003": "TSM", "US67066G1040": "NVDA", "US80004C2008": "SNDK", "US11135F1012": "AVGO",
    "US9581021055": "WDC", "US5951121038": "MU", "US55024U1097": "LITE", "US2193501051": "GLW",
    "US82982T1060": "SMH", "USN070592100": "ASML", "US6098391054": "SMH", "US5128073062": "LRCX",
    "US4824801009": "KLAC", "US02079K3059": "GOOGL", "US02079K1079": "GOOGL", "US5949181045": "MSFT",
    "US0231351067": "AMZN", "US86800U1043": "SMH", "US30303M1027": "META", "US88160R1014": "TSLA",
    "US1273871087": "CDNS", "US8716071076": "SNPS", "US0079031078": "AMD", "US6833441057": "SMH",
    "US00215W1009": "EWT", "US0420682058": "SMH", "US0382221051": "SMH", "US7223041028": "PDD",
    "US7223151009": "PDD", "US0378331005": "AAPL", "US0404131064": "QQQ", "US0404132054": "QQQ",
    "US04626A1034": "ALAB", "US5012421013": "SMH", "US03831W1080": "QQQ", "US92537N1081": "VRT",
    "US11135F1012": "AVGO", "US5738741041": "MRVL", "US0420682058": "SMH", "US49338L1035": "SMH",
    "US00846U1016": "SMH", "US67103H1077": "ORCL", "US68389X1054": "ORCL", "US00724F1012": "ADBE",
    "US0404131064": "QQQ", "US11135F1012": "AVGO", "US80004C2008": "SNDK", "US82982T1060": "SMH",
    "US5951121038": "MU", "US2193501051": "GLW", "US5128073062": "LRCX", "US4824801009": "KLAC",
    "US67066G1040": "NVDA", "US8740391003": "TSM", "US11135F1012": "AVGO", "US9581021055": "WDC",
    "US55024U1097": "LITE", "USN070592100": "ASML", "US02079K3059": "GOOGL",
}
COUNTRY_PROXY = {"KR": "US:EWY", "TW": "US:EWT", "JP": "US:SMH", "HK": "IDX:HSTECH", "CN": "IDX:000688", "US": "US:SMH", "UK": "US:VGK", "DE": "US:EWG", "FR": "US:VGK", "CH": "US:VGK", "NL": "US:VGK", "CA": "US:ACWI", "AU": "US:ACWI", "SG": "US:ACWI", "IN": "US:ACWI"}

def resolve_quote(market, code, name_en, name_cn, prices_keys):
    name = (name_en + " " + name_cn).upper()
    if market == "US":
        t = code.upper().strip() if code else ""
        if t and t not in ("-", "—") and not t.startswith("US"):
            if f"US:{t}" in prices_keys: return f"US:{t}", "USD", False, "direct"
            proxy = "US:SMH"
            if any(k in name for k in ["SEMICON", "MICRO", "CHIP", "OPTICAL", "LUMENTUM", "BROADCOM", "NVIDIA", "TSMC", "TAIWAN SEMI", "LAM RESEARCH", "KLA", "ASML", "MICRON", "SANDISK", "WESTERN DIGITAL", "APPLIED MATERIAL", "ONTO", "ASTERA", "MARVELL", "ARM", "CREDO", "SITIME", "MONOLITHIC", "QUALCOMM", "ADVANTEST", "MURATA", "TOKYO ELECTRON", "DISCO", "ENTEGRIS", "GLOBALFOUNDRIES", "STMICRO", "TEXAS INSTRUM", "ANALOG DEVICES", "SEAGATE"]):
                proxy = "US:SMH"
            return proxy, "USD", True, "US单一标的行情缺失，按半导体/科技因子代理"
        if t.startswith("US"):
            tick = US_ISIN_TICKER.get(t)
            if tick and f"US:{tick}" in prices_keys: return f"US:{tick}", "USD", tick in ("SMH", "EWT", "QQQ"), "direct"
            return "US:SMH", "USD", True, "美股标的用半导体因子代理"
        return "US:SMH", "USD", True, "美股标的用半导体因子代理"
    if market == "KR": return "US:EWY", "USD", True, "韩国标的用 EWY 代理"
    if market == "TW": return "US:EWT", "USD", True, "台湾标的用 EWT 代理"
    if market == "JP": return "US:SMH", "USD", True, "日本半导体标的用 SMH 代理"
    if market == "HK":
        c5 = code.zfill(5) if str(code).isdigit() else str(code)
        for cand in (f"HK:{c5}", f"HK:{int(code)}" if str(code).isdigit() else None):
            if cand and cand in prices_keys: return cand, "HKD", False, "direct"
        return "IDX:HSTECH", "CNY", True, "港股标的用恒生科技代理"
    if market == "CN":
        c = str(code).zfill(6)
        if f"CH:{c}" in prices_keys: return f"CH:{c}", "CNY", False, "direct"
        proxy = "IDX:000688" if c.startswith("688") else ("IDX:399006" if c.startswith(("300", "301")) else "IDX:000300")
        return proxy, "CNY", True, "A股标的用对应板块指数代理"
    return "US:ACWI", "USD", True, "其他市场用全球股票因子代理"

def main():
    import pdfplumber
    globals()["pdfplumber"] = pdfplumber
    prices = json.loads((ROOT / "data/common/prices_adjusted.json").read_text(encoding="utf-8"))
    prices_keys = set(prices["stocks"].keys()) | set(prices["factors"].keys())
    for fund in ("539002", "002891"):
        ddir = ROOT / "data/funds" / fund; ddir.mkdir(parents=True, exist_ok=True)
        anns = get_json(f"https://api.fund.eastmoney.com/f10/JJGG?fundcode={fund}&pageIndex=1&pageSize=100&type=3").get("Data", [])
        events = []
        for a in anns:
            rd = report_date_from_title(a["TITLE"])
            if not rd or rd < "2023-12-31" or rd > "2026-09-30": continue
            if not any(k in a["TITLE"] for k in ("季度", "中期", "年度")): continue
            if "摘要" in a["TITLE"] or "提示" in a["TITLE"]: continue
            events.append({"event_id": a["ID"], "event_type": report_type(rd, a["TITLE"]),
                           "report_period": rd[:4] + ("Q" + str((int(rd[5:7]) - 1) // 3 + 1)),
                           "report_date": rd, "pub_date": a["PUBLISHDATEDesc"][:10], "title": a["TITLE"]})
        # 每个报告期保留所有事件（季报/中报/年报），供披露事件追踪
        events = sorted(events, key=lambda x: (x["report_date"], x["pub_date"]))
        # 同一报告期末：qref 公告日取最早一份（季报）；全持仓公告日取中报/年报发布日期
        by_rd = {}
        for e in events: by_rd.setdefault(e["report_date"], []).append(e)
        qref = {}
        for rd, evs in sorted(by_rd.items()):
            first = sorted(evs, key=lambda x: x["pub_date"])[0]
            full_ev = next((x for x in evs if x["event_type"] in ("中报", "年报")), None)
            pdf_ev = full_ev or first
            path = download_pdf(pdf_ev["event_id"], fund, rd)
            ct, eq = parse_country_pdf(path) if path else ({}, None)
            if eq is None:
                print("WARN country pdf failed", fund, rd, path)
            qref[rd] = {"asof": rd, "disclosed": first["pub_date"], "full_pub_date": full_ev["pub_date"] if full_ev else None,
                        "eq_nav": eq, "country": ct, "sector": {}, "source": "定期报告 PDF 解析",
                        "announcement_id": pdf_ev["event_id"]}
        pd.DataFrame(events).to_csv(ddir / "disclosure_events.csv", index=False, encoding="utf-8-sig")
        # 全持仓解析（中报/年报）
        full_rows = []
        for rd, evs in sorted(by_rd.items()):
            full_ev = next((x for x in evs if x["event_type"] in ("中报", "年报")), None)
            if not full_ev: continue
            path = PDFS / f"{fund}_{rd}.pdf"
            if not path.exists():
                print("missing pdf", path); continue
            rows = parse_539002(path) if fund == "539002" else parse_002891(path)
            print(fund, rd, "full rows", len(rows), "sum", round(sum(r["pct_nav"] for r in rows), 2), "eq", qref[rd]["eq_nav"])
            for r in rows:
                craw = re.sub(r"\s+", "", r["country_raw"] or "")
                if craw not in CT:
                    craw = {"中国台湾地区": "中国台湾", "中国大陆": "中国内地", "中国": "中国内地"}.get(craw, craw)
                country = CT.get(craw, "")
                c = r["code"] or ""
                if not country:
                    if c.startswith(("US", "IL", "BM")): country = "US"
                    elif c.startswith("KR"): country = "KR"
                    elif c.startswith("TW"): country = "TW"
                    elif c.startswith("JP"): country = "JP"
                    elif c.startswith(("HK", "KY", "CNE")): country = "HK"
                    elif fund == "002891":
                        # 002891 表格 code 列可直接判市场；美国 ticker 多数为纯字母
                        country = "US" if not c.isdigit() else "CN"
                    else: country = "US"
                qkey, cur, is_proxy, note = resolve_quote(country, r["code"], r["name_en"], r["name_cn"], prices_keys)
                full_rows.append({"report_date": rd, "pub_date": full_ev["pub_date"], "seq": r["seq"], "code": r["code"],
                                  "code_norm": r["code"], "name_en": r["name_en"], "name_cn": r["name_cn"],
                                  "market": country, "country": country, "shares": r["shares"], "value_cny": r["value_cny"],
                                  "pct_nav": r["pct_nav"], "quote_key": qkey, "quote_cur": cur,
                                  "is_proxy": int(is_proxy), "proxy_note": note})
        hf = pd.DataFrame(full_rows)
        hf.to_csv(ddir / "holdings_full.csv", index=False, encoding="utf-8-sig")
        (ddir / "quarterly_ref.json").write_text(json.dumps(qref, ensure_ascii=False, indent=2), encoding="utf-8")
        sec = hf.drop_duplicates("code")[["code", "name_en", "name_cn", "market", "country", "quote_key", "quote_cur", "is_proxy", "proxy_note"]].copy()
        sec.to_csv(ddir / "securities.csv", index=False, encoding="utf-8-sig")
        px = hf[["code", "market", "quote_key", "quote_cur", "is_proxy"]].drop_duplicates("code")
        px.to_csv(ddir / "proxy_map.csv", index=False, encoding="utf-8-sig")
        pd.DataFrame([{"fund_code": fund, "effective_from": "2022-01-01", "management_fee": 0.012, "custody_fee": 0.002,
                       "sales_service_fee": 0.0, "fee_annual": 0.014, "source": "基金合同/定期报告"}]).to_csv(ddir / "fee_schedule.csv", index=False, encoding="utf-8-sig")
        for name in ["prices_adjusted.json", "prices_v2.json", "security_master.csv", "fx_mid.csv", "fx_dual_track.csv",
                     "trade_calendar_cn.csv", "trade_calendar_hk.csv", "trade_calendar_us.csv", "market_calendar.csv",
                     "price_adjustments.csv", "official_nav_calendar.csv", "official_nav_calendar_meta.json"]:
            src = ROOT / "data/common" / name
            if not src.exists():
                src2 = ROOT / "data" / name
                if src2.exists(): src = src2
            if not src.exists(): continue
            dst = ddir / name
            if not dst.exists() and not dst.is_symlink(): dst.symlink_to(src.resolve())
        # 代码未识别清单
        miss = hf[hf["code"].astype(str).str.len() == 0]
        if len(miss): print("unresolved code rows", len(miss), miss[["report_date", "seq", "name_en", "name_cn", "pct_nav"]].head(12).to_dict("records"))
        print(fund, "done: full", len(hf), "qref", len(qref), "events", len(events), "proxy share", round(hf["is_proxy"].mean()*100,1), "%")
        print(" eq by rd:", {rd: qref[rd]["eq_nav"] for rd in qref})

if __name__ == "__main__":
    main()
