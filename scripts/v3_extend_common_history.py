# -*- coding: utf-8 -*-
"""将公共行情中的美股因子/持仓个股回溯补齐至 2021-01（新浪美股日 K，按重叠日复权比例校准）。"""
from __future__ import annotations
import json, re, time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
COMMON = ROOT / "data/common"
H = {"User-Agent": "Mozilla/5.0", "Referer": "https://finance.sina.com.cn/"}
START = "2021-01-01"
END = "2024-03-15"

def fetch_symbol(sym):
    u = f"https://stock.finance.sina.com.cn/usstock/api/jsonp.php/x/US_MinKService.getDailyK?symbol={sym}&___qn=3"
    for i in range(3):
        try:
            r = requests.get(u, headers=H, timeout=30)
            m = re.search(r"x\((\[.*\])\)", r.text, re.S)
            if not m: return sym, []
            data = json.loads(m.group(1))
            return sym, [(x["d"], float(x["c"])) for x in data if x.get("c") not in (None, "")]
        except Exception:
            time.sleep(1.0 + i)
    return sym, []

def main():
    pj = json.loads((COMMON / "prices_v2.json").read_text(encoding="utf-8"))
    keys = [k for k in pj.get("factors", {}) if k.startswith("US:")]
    for fund in ("539002", "002891"):
        for fn, col in (("holdings_full.csv", "quote_key"), ("holdings_top10.csv", "proxy_key")):
            d = pd.read_csv(ROOT / f"data/funds/{fund}/{fn}", dtype=str)
            if col in d:
                keys += [k for k in d[col].dropna().unique() if k.startswith("US:")]
    keys = sorted(set(keys))
    todo = []
    for k in keys:
        bucket = pj.get("factors", {}).get(k) or pj.get("stocks", {}).get(k)
        rows = (bucket or {}).get("rows") or []
        if not rows or rows[0]["date"] > "2022-01-10":
            todo.append(k)
    print("keys", len(keys), "todo", len(todo))
    fetched = {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(fetch_symbol, k.split(":", 1)[1]): k for k in todo}
        for f in as_completed(futs):
            k = futs[f]; sym, rows = f.result(); fetched[k] = rows
            print("fetch", k, len(rows), rows[0][0] if rows else None, rows[-1][0] if rows else None)
    changed = 0
    for k, rows in fetched.items():
        if not rows: continue
        bucket = pj.get("factors", {}).get(k) or pj.get("stocks", {}).get(k)
        if bucket is None: continue
        existing = {r["date"]: r for r in bucket.get("rows", [])}
        if not existing: continue
        # 以重叠交易日中位数比例校准复权因子
        ratios = []
        for d, c in rows:
            if d in existing and float(existing[d]["close"] or 0) > 0:
                ratios.append(float(existing[d]["close"]) / c)
        ratio = float(pd.Series(ratios[-20:]).median()) if ratios else 1.0
        add = []
        for d, c in rows:
            if d < START or d in existing: continue
            add.append({"date": d, "close": round(c * ratio, 4)})
        if add:
            merged = add + sorted(bucket["rows"], key=lambda r: r["date"])
            bucket["rows"] = merged
            changed += 1
    print("changed buckets", changed)
    (COMMON / "prices_v2.json").write_text(json.dumps(pj, ensure_ascii=False), encoding="utf-8")
    for fund in ("539002", "002891"):
        p = ROOT / f"data/funds/{fund}/prices_v2.json"
        if p.exists() and not p.is_symlink():
            p.write_text(json.dumps(pj, ensure_ascii=False), encoding="utf-8")
        elif p.is_symlink():
            tgt = p.resolve()
            if tgt == (COMMON / "prices_v2.json").resolve():
                pass
            else:
                tgt.write_text(json.dumps(pj, ensure_ascii=False), encoding="utf-8")
    # 摘要
    for k in ["US:SMH", "US:EEM", "US:QQQ", "US:NVDA", "US:TSM"]:
        b = pj.get("factors", {}).get(k) or pj.get("stocks", {}).get(k)
        print(k, len(b["rows"]) if b else 0, b["rows"][0]["date"] if b else None, b["rows"][-1]["date"] if b else None)

if __name__ == "__main__":
    main()
