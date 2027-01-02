# -*- coding: utf-8 -*-
"""下载新基金 2022-2026 全部定期报告 PDF 并抽取带页码文本。"""
from __future__ import annotations
import json, time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
import pandas as pd, requests, pdfplumber

ROOT = Path(__file__).resolve().parents[1]
H = {"User-Agent": "Mozilla/5.0"}

def rid(ev_type, rd):
    y = rd[:4]
    return {"一季报": f"q1_{y}", "二季报": f"q2_{y}", "三季报": f"q3_{y}", "四季报": f"q4_{y}",
            "中报": f"interim_{y}", "年报": f"ar_{y}"}.get(ev_type, f"r_{rd}")

def download(fund, event):
    r = rid(event["event_type"], event["report_date"])
    out = ROOT / f"data/funds/{fund}/knowledge/reports"; out.mkdir(parents=True, exist_ok=True)
    p = out / f"{r}.pdf"
    if p.exists() and p.stat().st_size > 20000: return event, r, p
    aid = str(event["event_id"])
    for i in range(4):
        try:
            resp = requests.get(f"https://pdf.dfcfw.com/pdf/H2_{aid}_1.pdf", headers=H, timeout=60)
            if resp.status_code == 200 and resp.content[:4] == b"%PDF":
                p.write_bytes(resp.content); return event, r, p
        except Exception:
            pass
        time.sleep(1.5 * (i + 1))
    return event, r, None

def extract(p, txt_path):
    if txt_path.exists() and txt_path.stat().st_size > 500: return len(txt_path.read_text(encoding="utf-8"))
    chunks = []; pages = 0
    try:
        with pdfplumber.open(p) as pdf:
            pages = len(pdf.pages)
            for i, pg in enumerate(pdf.pages):
                t = pg.extract_text() or ""
                chunks.append(f"\n[[PAGE:{i+1}]]\n{t}")
    except Exception as e:
        chunks.append(f"[[ERROR:{e}]]")
    txt_path.parent.mkdir(parents=True, exist_ok=True)
    s = "".join(chunks)
    txt_path.write_text(s, encoding="utf-8")
    return len(s)

def main():
    for fund in ("539002", "002891"):
        ev = pd.read_csv(ROOT / f"data/funds/{fund}/disclosure_events.csv", dtype=str).fillna("").to_dict("records")
        # 初报/年报优先，避免同 report_date 的 id 冲突（rid 按类型+年唯一）
        print(fund, "events", len(ev))
        results = []
        with ThreadPoolExecutor(max_workers=4) as ex:
            futs = [ex.submit(download, fund, e) for e in ev]
            for f in as_completed(futs): results.append(f.result())
        outdir = ROOT / f"data/funds/{fund}/knowledge/report_text"
        for event, r, p in sorted(results, key=lambda x: x[1]):
            if p is None:
                print("FAIL", fund, r, event["event_id"]); continue
            n = extract(p, outdir / f"{r}.txt")
            print("ok", fund, r, p.stat().st_size, "chars", n)
        # 保存报告索引
        idx = []
        for e in ev:
            r = rid(e["event_type"], e["report_date"])
            idx.append({"id": r, "type": {"年报": "annual", "中报": "interim", "一季报": "quarterly", "二季报": "quarterly", "三季报": "quarterly", "四季报": "quarterly"}.get(e["event_type"], "report"),
                        "label": e["title"], "published": e["pub_date"], "report_date": e["report_date"], "event_id": e["event_id"],
                        "source_pdf": f"knowledge/reports/{r}.pdf", "text_file": f"knowledge/report_text/{r}.txt"})
        (ROOT / f"data/funds/{fund}/knowledge/reports_index.json").write_text(json.dumps(idx, ensure_ascii=False, indent=2), encoding="utf-8")

if __name__ == "__main__":
    main()
