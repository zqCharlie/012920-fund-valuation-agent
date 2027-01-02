# -*- coding: utf-8 -*-
"""补充 V3 新基金基金经理公开档案（天天基金经理页）。

用法：python3 scripts/v3_enrich_profiles.py
只更新 funds/<code>/profile.json 中 managers 的公开字段与 sources，不触碰模型参数/lockbox。
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
CODES = ["539002", "002891"]
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}
MAX_FUNDS_PER_MANAGER = 8


def _get(url: str) -> str:
    r = requests.get(url, headers=UA, timeout=20)
    r.raise_for_status()
    r.encoding = r.apparent_encoding or "utf-8"
    return r.text


def _manager_ids(code: str) -> dict:
    html = _get(f"https://fundf10.eastmoney.com/jjjl_{code}.html")
    out = {}
    for m in re.finditer(r"manager/(\d+)\.html[^>]*>([^<]+)", html):
        name = m.group(2).strip()
        if name and name not in out:
            out[name] = m.group(1)
    return out


def _parse_manager(mid: str, name: str) -> dict:
    url = f"https://fund.eastmoney.com/manager/{mid}.html"
    soup = BeautifulSoup(_get(url), "html.parser")
    meta = soup.find("meta", attrs={"name": "description"})
    bio = (meta.get("content") if meta else "") or ""
    bio = re.sub(r"\s+", " ", bio).strip()
    txt = soup.get_text(" ", strip=True)
    m_start = re.search(r"任职起始日期：\s*(\d{4}-\d{2}-\d{2})", txt)
    m_comp = re.search(r"现任基金公司：\s*(\S+)", txt)
    m_scale = re.search(r"现任基金资产\s*总规模\s*([0-9.]+)\s*亿元", txt)
    m_best = re.search(r"在管基金最佳\s*任期回报\s*([+-]?[0-9.]+%)", txt)
    current = []
    for tbl in soup.find_all("table"):
        hs = [c.get_text(" ", strip=True) for c in tbl.find_all("th")]
        if "基金代码" in hs and "任职时间" in hs:
            for tr in tbl.find_all("tr")[1:]:
                cs = [c.get_text(" ", strip=True) for c in tr.find_all("td")]
                if len(cs) >= 7 and "至今" in cs[5]:
                    current.append({
                        "code": cs[0], "name": cs[1], "type": cs[3],
                        "scale_yi": cs[4], "period": cs[5], "days": cs[6], "ret": cs[7] if len(cs) > 7 else "",
                    })
            break
    return {
        "name": name, "id": mid, "source_url": url,
        "bio": bio, "desc": bio[:260] + ("…" if len(bio) > 260 else ""),
        "tenure_start": m_start.group(1) if m_start else "",
        "company": m_comp.group(1) if m_comp else "",
        "total_scale_yi": m_scale.group(1) if m_scale else "",
        "best_tenure_return": m_best.group(1) if m_best else "",
        "current_fund_count": len(current),
        "current_funds": current[:MAX_FUNDS_PER_MANAGER],
    }


def main():
    for code in CODES:
        pp = ROOT / "funds" / code / "profile.json"
        prof = json.loads(pp.read_text(encoding="utf-8"))
        ids = _manager_ids(code)
        out = []
        for m in prof.get("managers") or []:
            name = m.get("name") or ""
            mid = m.get("id") or ids.get(name)
            if not mid:
                out.append(m)
                continue
            try:
                info = _parse_manager(mid, name)
                # 保留原任职年限（基金页口径）；补充公开档案字段
                info["tenure"] = m.get("tenure") or ""
                out.append(info)
                time.sleep(0.25)
            except Exception as e:  # 失败保留原记录，不让单个经理阻断
                print(f"[warn] {code} {name}: {type(e).__name__}: {e}")
                out.append(m)
        prof["managers"] = out
        srcs = list(prof.get("sources") or [])
        for m in out:
            u = m.get("source_url")
            if u and u not in srcs:
                srcs.append(u)
        prof["sources"] = srcs
        pp.write_text(json.dumps(prof, ensure_ascii=False, indent=2), encoding="utf-8")
        print(code, [(m.get("name"), m.get("tenure_start"), m.get("current_fund_count"), len(m.get("bio") or "")) for m in out])


if __name__ == "__main__":
    main()
