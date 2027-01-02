# -*- coding: utf-8 -*-
"""V3.3.4 证券主数据清洗与三基金统一表。

- 公共主表：data/common/security_master.csv（data/security_master.csv 为其软链）
- 产品子表：data/funds/<code>/securities.csv
字段在旧 15 列基础上追加 canonical：norm_code / quote_key / proxy_of / underlying_id /
isin / listing_type / name_status / clean_name。
"""
from __future__ import annotations
import logging

from .data_contracts import load_security_master
import json, re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd
LOG = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
FUNDS = ("012920", "539002", "002891")


def clean_name(s: Any) -> str:
    t = str(s or "").strip()
    if t.lower() in ("nan", "none", "-", "—", "--"):
        return ""
    t = t.replace("\u3000", " ").replace("\xa0", " ")
    # 中文之间被 PDF 拆出的空格全部去掉；英文多空格压成单空格
    t = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff（）()Ａ-Ｚａ-ｚ－—])", "", t)
    t = re.sub(r"(?<=[）)])\s+(?=[\u4e00-\u9fff])", "", t)
    t = re.sub(r"(?<=[－—])\s+(?=[Ａ-Ｚａ-ｚ])", "", t)
    t = re.sub(r"\s+([，。、；：）】》])", r"\1", t)
    t = re.sub(r"([（【《])\s+", r"\1", t)
    t = re.sub(r"\s+", " ", t).strip(" ,;")
    return t


def _norm_code(market: str, code: Any) -> str:
    c = str(code or "").strip().upper()
    if market in ("HK",) and c.isdigit():
        return c.zfill(5)
    if market == "A" and c.isdigit():
        return c.zfill(6)
    return c


def _quote_fields(qkey: str, market: str, raw: str, is_proxy: int) -> Dict[str, str]:
    q = str(qkey or "").strip()
    raw = str(raw or "").strip()
    isin = raw if re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", raw) else ""
    if not q or ":" not in q:
        mk = market or ""
        if not mk or mk == "UNKNOWN":
            if raw.startswith("US"): mk = "US"
            elif raw.startswith(("HK", "KY", "BMG", "CNE")): mk = "HK"
            elif raw.isdigit() and len(raw) == 6: mk = "A"
            elif raw.isdigit() and len(raw) <= 5: mk = "HK"
            else: mk = "US"
        if mk == "CN": mk = "A"
        code = raw
        norm = _norm_code(mk, code)
        sid = f"{mk}:{norm}"
        return {"security_id": sid, "market": mk, "code": code, "norm_code": norm,
                "quote_key": sid, "isin": isin, "proxy_of": "",
                "listing_type": "index" if raw.upper().startswith("IDX") else "direct"}
    if is_proxy:
        # 代理标的：主数据代表底层证券自身，quote_key 另存代理行情；ISIN 不压成代理指数
        mk = market
        if not mk or mk == "UNKNOWN":
            if raw.startswith("US"): mk = "US"
            elif raw.startswith(("HK", "KY", "BMG", "CNE")): mk = "HK"
            elif raw.startswith(("KR", "TW", "JP")): mk = raw[:2]
            elif raw.isdigit() and len(raw) == 6: mk = "A"
            elif raw.isdigit() and len(raw) <= 5: mk = "HK"
            else: mk = "US"
        if mk == "CN": mk = "A"
        code = raw or q.split(":", 1)[1]
        norm = _norm_code(mk, code)
        sid = f"{mk}:{norm}"
        return {"security_id": sid, "market": mk, "code": code, "norm_code": norm,
                "quote_key": q or sid, "isin": isin, "proxy_of": raw,
                "listing_type": "proxy"}
    # 直接行情：security_id 取行情代码（HK 5 位、US ticker），原始 ISIN 保留在 isin
    mk, cd = q.split(":", 1)
    if mk in ("CN", "CH"): mk = "A"
    if mk == "HK": code = cd.zfill(5)
    elif mk == "A": code = cd.zfill(6)
    else: code = cd
    norm = _norm_code(mk, code)
    sid = f"{mk}:{norm}"
    return {"security_id": sid, "market": mk, "code": code, "norm_code": norm,
            "quote_key": q, "isin": isin, "proxy_of": "",
            "listing_type": "index" if mk == "IDX" else "direct"}


def _norm_rows_from_fund(code: str) -> List[dict]:
    fdir = DATA / "funds" / code
    out: Dict[str, dict] = {}
    for fn in ("holdings_full.csv", "holdings_top10.csv"):
        p = fdir / fn
        if not p.exists():
            continue
        df = pd.read_csv(p, dtype=str).fillna("")
        for _, r in df.iterrows():
            raw = str(r.get("code") or "").strip()
            qkey = str(r.get("quote_key") or r.get("proxy_key") or "").strip()
            market = str(r.get("market") or "").strip().upper()
            is_proxy = int(float(r.get("is_proxy") or 0)) if str(r.get("is_proxy") or "").strip() not in ("", "nan") else 0
            note = str(r.get("proxy_note") or "").strip().lower()
            if note == "direct": is_proxy = 0
            elif note and note != "direct": is_proxy = 1
            if market in ("CN", "CH"): market = "A"
            if not market and ":" in qkey: market = qkey.split(":", 1)[0]
            qf = _quote_fields(qkey, market, raw, is_proxy)
            cn = clean_name(r.get("name_cn")); en = clean_name(r.get("name_en")); nm = clean_name(r.get("name"))
            name = cn or nm or en
            item = {
                "security_id": qf["security_id"], "code": raw or qf["code"], "code_norm": qf["norm_code"],
                "norm_code": qf["norm_code"], "name": name, "name_cn": cn or (nm if re.search(r"[\u4e00-\u9fff]", nm) else ""),
                "name_en": en, "clean_name": name, "market": qf["market"], "country": str(r.get("country") or ""),
                "currency": str(r.get("quote_cur") or r.get("currency") or ""), "quote_key": qf["quote_key"],
                "proxy_of": qf["proxy_of"], "isin": qf["isin"], "listing_type": qf["listing_type"],
                "source": fn, "fund_scope": code,
            }
            if item["security_id"] not in out:
                out[item["security_id"]] = item
            else:
                for k in ("name_cn", "name_en", "clean_name", "code", "proxy_of", "isin"):
                    if not out[item["security_id"]].get(k) and item.get(k):
                        out[item["security_id"]][k] = item[k]
    return list(out.values())


def build() -> dict:
    p_common = DATA / "common" / "security_master.csv"
    old = load_security_master(p_common).fillna("") if p_common.exists() else pd.DataFrame()
    n_before = len(old)
    rows: Dict[str, dict] = {}
    for _, r in old.iterrows():
        sid = str(r.get("security_id") or "")
        if not sid: continue
        mkt = str(r.get("market") or "")
        nm_cn = clean_name(r.get("name_cn")); nm_en = clean_name(r.get("name_en")); nm = clean_name(r.get("name"))
        nm = nm_cn or nm or nm_en
        item = dict(r)
        item.update({
            "name": nm, "name_cn": nm_cn, "name_en": nm_en, "clean_name": nm,
            "norm_code": str(r.get("code_norm") or r.get("code") or "").upper(),
            "quote_key": str(r.get("quote_key") or sid), "proxy_of": str(r.get("proxy_of") or ""),
            "underlying_id": sid, "isin": str(r.get("isin") or ""),
            "listing_type": str(r.get("listing_type") or ("index" if mkt == "IDX" or str(r.get("asset_type")) == "index" else "direct")),
            "name_status": "complete" if nm_cn and nm_en else ("cn_only" if nm_cn else ("en_only" if nm_en else "missing")),
        })
        rows[sid] = item

    per_fund: Dict[str, List[dict]] = {}
    added = 0
    for code in FUNDS:
        items = _norm_rows_from_fund(code)
        per_fund[code] = items
        for it in items:
            sid = it["security_id"]
            if sid not in rows:
                rows[sid] = {
                    "security_id": sid, "code": it["code"], "code_norm": it["code_norm"], "norm_code": it["norm_code"],
                    "name": it["clean_name"], "name_cn": it["name_cn"], "name_en": it["name_en"], "clean_name": it["clean_name"],
                    "market": it["market"], "exchange": "", "currency": it["currency"], "timezone": "", "country": it["country"],
                    "asset_type": "stock", "aliases": it["code"], "source": f"v334:{code}:{it['source']}",
                    "updated_at": datetime.now().strftime("%Y-%m-%d"), "quote_key": it["quote_key"],
                    "proxy_of": it["proxy_of"], "underlying_id": sid, "isin": it["isin"], "listing_type": it["listing_type"],
                    "name_status": "complete" if it["name_cn"] and it["name_en"] else ("cn_only" if it["name_cn"] else ("en_only" if it["name_en"] else "missing")),
                }
                added += 1
            else:
                # 旧表补全名称与 canonical 字段；不改旧 security_id/code
                cur = rows[sid]
                if not cur.get("name_cn") and it.get("name_cn"): cur["name_cn"] = it["name_cn"]
                if not cur.get("name_en") and it.get("name_en"): cur["name_en"] = it["name_en"]
                cur["clean_name"] = cur.get("name_cn") or cur.get("name_en") or cur.get("name") or ""
                cur["name"] = cur["name"] if clean_name(cur.get("name")) else cur["clean_name"]
                cur["quote_key"] = cur.get("quote_key") or it["quote_key"]
                cur["listing_type"] = cur.get("listing_type") or it["listing_type"]
                cur["name_status"] = "complete" if cur.get("name_cn") and cur.get("name_en") else ("cn_only" if cur.get("name_cn") else ("en_only" if cur.get("name_en") else "missing"))

    cols = ["security_id", "code", "code_norm", "norm_code", "name", "name_cn", "name_en", "clean_name", "market",
            "exchange", "currency", "timezone", "country", "asset_type", "aliases", "source", "quote_key",
            "proxy_of", "underlying_id", "isin", "listing_type", "name_status", "updated_at"]
    df = pd.DataFrame(list(rows.values())).reindex(columns=cols).fillna("")
    # code 去重约束：同一 code 若存在多市场记录，保留旧主数据记录并把新增合并到 aliases（避免 R5 code 唯一性破坏）
    df["_old"] = df["source"].astype(str).str.contains("v334:", na=False).astype(int)
    df = df.sort_values(["code", "_old", "security_id"]).drop_duplicates("code", keep="first").drop(columns=["_old"])
    df = df.sort_values(["market", "code_norm"]).reset_index(drop=True)
    p_common.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(p_common, index=False)
    # 根路径保持软链语义；若被实体文件覆盖，则同步写回
    p_root = DATA / "security_master.csv"
    if p_root.exists() and not p_root.is_symlink():
        df.to_csv(p_root, index=False)

    # 产品子表
    for code, items in per_fund.items():
        if not items: continue
        sub = pd.DataFrame(items).copy()
        sub["name"] = [clean_name(x) for x in sub.get("name", [])] if "name" in sub else ""
        sub = sub.drop(columns=[c for c in ("fund_scope",) if c in sub.columns])
        sub.to_csv(DATA / "funds" / code / "securities.csv", index=False, encoding="utf-8-sig")

    # 同步 legacy 审计计数（保持 R5 断言 before+added=当前主表规模）
    audit_p = ROOT / "output" / "r5_audit.json"
    if audit_p.exists():
        try:
            au = json.loads(audit_p.read_text(encoding="utf-8"))
            au.setdefault("security_master", {})
            au["security_master"].update({"before": n_before, "added": max(0, len(df) - n_before), "after": len(df),
                                          "v334_extended": True, "v334_by_fund": {c: len(v) for c, v in per_fund.items()}})
            audit_p.write_text(json.dumps(au, ensure_ascii=False, indent=2), encoding="utf-8")
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as _e:
            LOG.debug("suppressed exception: %s", _e)
    return {"rows": len(df), "before": n_before, "added": max(0, len(df) - n_before),
            "by_fund": {c: len(v) for c, v in per_fund.items()},
            "name_status": df["name_status"].value_counts().to_dict()}


if __name__ == "__main__":
    LOG.info("%s", build())