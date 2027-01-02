# -*- coding: utf-8 -*-
"""V3.3.2 补全 539002 / 002891 2022-2023 历史披露、季度参考、全持仓与前十大。"""
from __future__ import annotations
import json, re, sys, time
from pathlib import Path
import importlib.util
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts"))
import v3_ingest_new_funds as V
from fundcore.ingest import fetch_holdings

FUNDS = ("539002", "002891")
TARGET_START, TARGET_END = "2022-03-31", "2026-09-30"
H = {"User-Agent": "Mozilla/5.0", "Referer": "https://fund.eastmoney.com/"}

def all_anns(fund):
    out, page = [], 1
    while True:
        u = f"https://api.fund.eastmoney.com/f10/JJGG?fundcode={fund}&pageIndex={page}&pageSize=100&type=3"
        d = requests.get(u, headers=H, timeout=30).json()
        rows = d.get("Data") or []
        out += rows
        if len(rows) < 100 or page >= 3: break
        page += 1
    return out

def build_events(fund):
    ev = []
    for a in all_anns(fund):
        t = a["TITLE"]; rd = V.report_date_from_title(t)
        if not rd or not (TARGET_START <= rd <= TARGET_END): continue
        if not any(k in t for k in ("季度", "中期", "年度")): continue
        if "摘要" in t or "提示" in t: continue
        ev.append({"event_id": a["ID"], "event_type": V.report_type(rd, t),
                   "report_period": rd[:4] + "Q" + str((int(rd[5:7]) - 1) // 3 + 1),
                   "report_date": rd, "pub_date": a["PUBLISHDATEDesc"][:10], "title": t})
    ev = sorted(ev, key=lambda x: (x["report_date"], x["pub_date"]))
    return ev

def parse_539002_fixed(path):
    """修复：7.5 重大变动标题所在页先解析完本页持仓再退出，避免漏掉跨页末行。"""
    import pdfplumber
    PCT = re.compile(r"^\d+\.\d{2}$")
    CODE = re.compile(r"(US[0-9A-Z]{10}|KR[0-9A-Z]{12}|TW[0-9A-Z]{10}|JP[0-9A-Z]{10}|KY[0-9A-Z]{9,10}|HK[0-9A-Z]{10}|CNE[0-9A-Z]{9,10}|BMG[0-9A-Z]{9,10}|IL[0-9A-Z]{10})")
    rows = []; active = False
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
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
                codetxt = "".join(w["text"] for w in sorted([w for w in band if 200 <= w["x0"] < 252], key=lambda w: (w["top"], w["x0"]))).replace(" ", "")
                m = CODE.search(codetxt); code = m.group(1) if m else ""
                if not code:
                    m = CODE.search("".join(w["text"] for w in sorted(band, key=lambda w: (w["top"], w["x0"]))).replace(" ", ""))
                    code = m.group(1) if m else ""
                country = next((w["text"] for w in band if w["text"] in V.CT), "")
                name_en = V.clean(" ".join(w["text"] for w in sorted([w for w in band if 100 <= w["x0"] < 165], key=lambda w: (w["top"], w["x0"]))))
                name_cn = V.clean(" ".join(w["text"] for w in sorted([w for w in band if 165 <= w["x0"] < 205], key=lambda w: (w["top"], w["x0"]))))
                val = next((w["text"] for w in ws[1:-1] if re.match(r"^[\d,]+\.\d{2}$", w["text"]) and ("," in w["text"] or float(w["text"]) > 1000)), "")
                rows.append({"seq": int(ws[0]["text"]), "code": code, "name_en": name_en, "name_cn": name_cn,
                             "country_raw": country, "shares": "", "value_cny": val.replace(",", ""),
                             "pct_nav": float(ws[-1]["text"])})
            if cutoff is not None: break
    return rows

def full_rows(fund, rd, pub_date, rows, prices_keys):
    out = []
    for r in rows:
        craw = re.sub(r"\s+", "", r["country_raw"] or "")
        if craw not in V.CT:
            craw = {"中国台湾地区": "中国台湾", "中国大陆": "中国内地", "中国": "中国内地"}.get(craw, craw)
        country = V.CT.get(craw, "")
        c = r["code"] or ""
        if not country:
            if c.startswith(("US", "IL", "BM")): country = "US"
            elif c.startswith("KR"): country = "KR"
            elif c.startswith("TW"): country = "TW"
            elif c.startswith("JP"): country = "JP"
            elif c.startswith(("HK", "KY", "CNE")): country = "HK"
            elif fund == "002891": country = "US" if not c.isdigit() else "CN"
            else: country = "US"
        qkey, cur, is_proxy, note = V.resolve_quote(country, c, r["name_en"], r["name_cn"], prices_keys)
        out.append({"report_date": rd, "pub_date": pub_date, "seq": r["seq"], "code": r["code"], "code_norm": r["code"],
                    "name_en": r["name_en"], "name_cn": r["name_cn"], "market": country, "country": country,
                    "shares": r["shares"], "value_cny": r["value_cny"], "pct_nav": r["pct_nav"], "quote_key": qkey,
                    "quote_cur": cur, "is_proxy": int(is_proxy), "proxy_note": note})
    return out

def main():
    import pdfplumber
    V.pdfplumber = pdfplumber
    prices = json.loads((ROOT / "data/common/prices_adjusted.json").read_text(encoding="utf-8"))
    prices_keys = set(prices["stocks"].keys()) | set(prices["factors"].keys())
    for fund in FUNDS:
        ddir = ROOT / "data/funds" / fund
        anns_events = build_events(fund)
        pd.DataFrame(anns_events).to_csv(ddir / "disclosure_events.csv", index=False, encoding="utf-8-sig")
        by_rd = {}
        for e in anns_events: by_rd.setdefault(e["report_date"], []).append(e)
        qref = json.loads((ddir / "quarterly_ref.json").read_text(encoding="utf-8"))
        for rd in sorted(by_rd):
            if rd in qref and qref[rd].get("eq_nav") is not None: continue
            evs = sorted(by_rd[rd], key=lambda x: x["pub_date"])
            first = evs[0]
            full_ev = next((x for x in evs if x["event_type"] in ("中报", "年报")), None)
            ct, eq, src_ev = {}, None, None
            for cand in ([full_ev] if full_ev else []) + [first]:
                if not cand: continue
                p = V.download_pdf(cand["event_id"], fund, rd)
                if p:
                    ct, eq = V.parse_country_pdf(p)
                    if eq is not None:
                        src_ev = cand; break
            qref[rd] = {"asof": rd, "disclosed": first["pub_date"], "full_pub_date": full_ev["pub_date"] if full_ev else None,
                        "eq_nav": eq, "country": ct, "sector": {}, "source": "定期报告 PDF 解析",
                        "announcement_id": (src_ev or first)["event_id"]}
            print("qref", fund, rd, eq, ct, "via", (src_ev or first)["event_type"])
        qref = dict(sorted(qref.items()))
        (ddir / "quarterly_ref.json").write_text(json.dumps(qref, ensure_ascii=False, indent=2), encoding="utf-8")

        hf = pd.read_csv(ddir / "holdings_full.csv", dtype={"code": str})
        existing_rd = set(hf["report_date"].astype(str))
        add = []
        for rd, evs in sorted(by_rd.items()):
            if rd in existing_rd: continue
            full_ev = next((x for x in evs if x["event_type"] in ("中报", "年报")), None)
            if not full_ev: continue
            p = V.download_pdf(full_ev["event_id"], fund, rd)
            rows = parse_539002_fixed(p) if fund == "539002" else V.parse_002891(p)
            rows_out = full_rows(fund, rd, full_ev["pub_date"], rows, prices_keys)
            add += rows_out
            print("full", fund, rd, "rows", len(rows), "sum", round(sum(x["pct_nav"] for x in rows), 2), "eq", qref.get(rd, {}).get("eq_nav"))
        if add:
            add_df = pd.DataFrame(add)
            hf = pd.concat([add_df, hf], ignore_index=True)
            hf["report_date"] = hf["report_date"].astype(str)
            hf = hf.sort_values(["report_date", "seq"]).reset_index(drop=True)
            hf.to_csv(ddir / "holdings_full.csv", index=False, encoding="utf-8-sig")

        # 前十大：补齐 2022 四个季度（现有从 2023-03 开始）
        top = pd.read_csv(ddir / "holdings_top10.csv", dtype={"code": str})
        have = set(top["report_date"].astype(str))
        if any(d.startswith("2022-") for d in by_rd) and not any(d.startswith("2022-") for d in have):
            new = fetch_holdings(fund, [2022])
            if len(new):
                adapter = importlib.import_module(f"funds.{fund}.adapter")
                pm, dp = adapter.PROXY_MAP, adapter.DEFAULT_PROXY
                new["report_date"] = new["report_date"].astype(str)
                new["code"] = new["code"].astype(str)
                new["proxy_key"] = [pm.get(str(c), dp.get(str(m), "US:SOXX")) for c, m in zip(new["code"], new["market"])]
                top = pd.concat([new, top], ignore_index=True)
                top = top.sort_values(["report_date", "seq"]).reset_index(drop=True)
                top.to_csv(ddir / "holdings_top10.csv", index=False, encoding="utf-8-sig")
                print("top10", fund, "added", len(new), sorted(new["report_date"].unique().tolist()))

        # 核对表
        hf2 = pd.read_csv(ddir / "holdings_full.csv")
        checks = []
        for rd, g in hf2.groupby("report_date"):
            rep = (qref.get(rd) or {}).get("eq_nav")
            s = float(g["pct_nav"].sum())
            delta = round(s - rep, 2) if rep is not None else None
            checks.append({"report_date": rd, "rows": len(g), "sum_pct": round(s, 2), "report_eq_nav": rep,
                           "delta_pp": delta, "status": "ok" if delta is not None and abs(delta) <= 0.5 else "check",
                           "source_pdf": str((V.PDFS / f"{fund}_{rd}.pdf"))})
        pd.DataFrame(checks).to_csv(ddir / "holdings_full_checks.csv", index=False, encoding="utf-8-sig")
        print(fund, "qref periods", len(qref), "full periods", hf2["report_date"].nunique(), "top10", top["report_date"].nunique())
        print(pd.DataFrame(checks).to_string(index=False))

if __name__ == "__main__":
    main()
