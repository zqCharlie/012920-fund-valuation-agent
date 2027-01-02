# -*- coding: utf-8 -*-
"""build_price_data.py — D7：原始/复权行情分离、拆股核查、市场日历、价格年龄、代理清单、汇率双轨

输入：data/prices_v2.json（原始未复权）、data/fx_mid.csv（估值口径中间价）、data/holdings_full.csv
产物：
  data/prices_raw.json          原始行情（与 prices_v2.json 同内容的只读副本，保留原始值）
  data/prices_adjusted.json     复权行情（仅美股/ETF 按整数拆股因子还原；附 meta）
  data/price_adjustments.csv    拆股还原明细（日期、原始比、因子、来源）
  data/price_anomalies.csv      拆股后单日 |收益|>40% 的自动核查标记
  data/market_calendar.csv      各市场交易日历（由行情记录存在性推导，覆盖 2024-03-01 起）
  data/price_freshness.csv      每个标的最后行情日 / 价格年龄 / 状态
  data/proxy_map.csv            代理标的与占比（最新全持仓权重）
  data/fx_dual_track.csv        汇率双轨（估值口径 vs 即时口径）
  data/fx_meta.json             汇率元数据、覆盖币种与缺口（TWD 无数据）
"""
from __future__ import annotations

import json
import math
import shutil
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
ASOF = "2026-12-30"
STALE_CAL_DAYS = 7

PROXY = {
    "JP:285A": ("US:SNDK", "USD", "日本铠侠无本地行情，以闪迪（SNDK）作代理"),
    "JP:8035": ("US:SMH", "USD", "日本半导体设备无本地行情，以 SMH 作代理"),
    "JP:4062": ("US:SMH", "USD", "日本封装材料无本地行情，以 SMH 作代理"),
    "JP:6981": ("US:SMH", "USD", "日本电子元件无本地行情，以 SMH 作代理"),
    "JP:5803": ("US:SMH", "USD", "日本光缆无本地行情，以 SMH 作代理"),
    "JP:5332": ("US:SPY", "USD", "日本玻璃基板无本地行情，以 SPY 作代理"),
    "TW:3037": ("US:SMH", "USD", "台湾载板无本地行情，以 SMH 作代理"),
    "DE:AIXA": ("US:SMH", "USD", "德国半导体设备无本地行情，以 SMH 作代理"),
}
CUR_MAP = {"US": "USD", "CH": "CNY", "HK": "HKD", "KR": "KRW", "JP": "JPY", "TW": "TWD", "DE": "EUR"}


def adjust_splits(rows):
    rows = [dict(r) for r in rows]
    logs = []
    for i in range(1, len(rows)):
        prev, cur = rows[i - 1]["close"], rows[i]["close"]
        if prev <= 0 or cur <= 0:
            continue
        ratio = prev / cur
        if ratio > 1.7:
            k = min([2, 3, 4, 5, 6, 8, 10, 15, 20], key=lambda x: abs(math.log(ratio / x)))
            if abs(math.log(ratio / k)) < 0.22:
                for j in range(i, len(rows)):
                    rows[j]["close"] = round(rows[j]["close"] * k, 6)
                logs.append({"split_date": rows[i]["date"], "ratio_raw": round(ratio, 3), "factor": k})
    return rows, logs


def main():
    raw = json.loads((DATA / "prices_v2.json").read_text(encoding="utf-8"))
    if not (DATA / "prices_raw.json").exists():
        shutil.copyfile(DATA / "prices_v2.json", DATA / "prices_raw.json")
    adj = {"stocks": {}, "factors": {}, "fx": raw.get("fx", {})}
    adj_rows, anomalies = [], []
    for grp in ("stocks", "factors"):
        for key, v in raw[grp].items():
            rows0 = v["rows"]
            is_us = key.startswith("US:")
            if is_us:
                rows, logs = adjust_splits(rows0)
                for lg in logs:
                    adj_rows.append({"security_key": key, "market": "US", "code": key.split(":", 1)[1],
                                     "source": v.get("source", ""), "method": "整数倍拆股还原（收盘价×因子）", **lg})
            else:
                rows, logs = rows0, []
            adj[grp][key] = {"source": v.get("source", ""), "rows": rows}
            # 自动核查：单日 |收益|>40%
            for i in range(1, len(rows)):
                p0, p1 = rows[i - 1]["close"], rows[i]["close"]
                if p0 and p0 > 0:
                    r = p1 / p0 - 1
                    if abs(r) > 0.40:
                        hit = [lg for lg in (logs if is_us else []) if lg["split_date"] == rows[i]["date"]]
                        anomalies.append({"security_key": key, "date": rows[i]["date"], "prev_close": p0,
                                          "close": p1, "ret_pct": round(r * 100, 2),
                                          "status": "已拆股还原（原日收益已修正）" if hit else "未解释异常（波动>40%，已标记待核）",
                                          "split_factor": hit[0]["factor"] if hit else ""})
    adj["meta"] = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "raw_source": "data/prices_raw.json（原始未复权，prices_v2.json 只读副本）",
        "adjustment": "仅 US: 标的按整数倍拆股因子还原；A/港/韩/日为原始行情（prices_v2 已为复权或原始序列，未二次调整）",
        "split_events": len(adj_rows),
        "n_stocks": len(adj["stocks"]), "n_factors": len(adj["factors"]), "n_fx_days": len(adj["fx"]),
        "fx_currencies": sorted({c for x in adj["fx"].values() for c in x}),
        "note": "TWD 汇率缺失（prices_v2 fx 仅 5 币种），台湾个股均走代理或未直接换汇；页面需展示该缺口",
    }
    (DATA / "prices_adjusted.json").write_text(json.dumps(adj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    pd.DataFrame(adj_rows).to_csv(DATA / "price_adjustments.csv", index=False)
    pd.DataFrame(anomalies).to_csv(DATA / "price_anomalies.csv", index=False)

    # 市场日历
    cal = {}
    for grp in ("stocks", "factors"):
        for key, v in raw[grp].items():
            mk = key.split(":", 1)[0]
            mk = "A" if mk == "CH" else mk
            for r in v["rows"]:
                cal.setdefault(r["date"], set()).add(mk)
    for d in raw.get("fx", {}):
        cal.setdefault(d, set()).add("FX")
    mkt_order = ["US", "HK", "A", "JP", "KR", "TW", "DE", "FX"]
    cal_rows = [{"date": d, **{m: int(m in s) for m in mkt_order}} for d, s in sorted(cal.items())]
    pd.DataFrame(cal_rows).to_csv(DATA / "market_calendar.csv", index=False)

    # 价格年龄：以各市场日历的最新交易日/2026-12-30 为基准
    mcal = {d: s for d, s in cal.items()}
    dates_sorted = sorted(mcal)
    freq_rows = []
    for grp in ("stocks", "factors"):
        for key, v in raw[grp].items():
            mk = key.split(":", 1)[0]
            mk = "A" if mk == "CH" else mk
            rows = v["rows"]
            last_d = max(r["date"] for r in rows) if rows else ""
            # 该市场在基准日前最新有行情的日期（用于判断停牌/陈旧）
            nxt = [d for d in dates_sorted if d > last_d and mk in mcal[d]]
            age_td = len(nxt)
            try:
                age_cal = (datetime.strptime(ASOF, "%Y-%m-%d") - datetime.strptime(last_d, "%Y-%m-%d")).days if last_d else 9999
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
                age_cal = 9999
            stale = age_cal > STALE_CAL_DAYS
            freq_rows.append({"security_key": key, "market": mk, "last_date": last_d,
                              "age_calendar_days": age_cal, "age_trading_days": age_td,
                              "max_staleness_days": STALE_CAL_DAYS, "status": "stale" if stale else "ok"})
    pd.DataFrame(freq_rows).to_csv(DATA / "price_freshness.csv", index=False)

    # 代理清单（最新全持仓权重）
    hf = pd.read_csv(DATA / "holdings_full.csv", dtype={"code": str, "code_norm": str})
    latest = hf["report_date"].max()
    latest_h = hf[(hf["report_date"] == latest) & (hf["pct_nav"] > 0)]
    wmap = {}
    for r in latest_h.itertuples(index=False):
        k = f"{r.market}:{r.code_norm}"
        wmap[k] = (float(r.pct_nav), str(r.name_cn))
    px = []
    for pk, (tk, cur, reason) in PROXY.items():
        w, nm = wmap.get(pk, (None, ""))
        px.append({"proxy_key": pk, "name": nm, "proxy_target": tk, "proxy_currency": cur,
                   "weight_pct_nav": w, "weight_date": latest, "reason": reason,
                   "has_local_price": False})
    pd.DataFrame(px).to_csv(DATA / "proxy_map.csv", index=False)

    # 汇率双轨
    mid = pd.read_csv(DATA / "fx_mid.csv", parse_dates=["date"]).sort_values("date")
    mid["date"] = mid["date"].dt.strftime("%Y-%m-%d")
    fx = raw.get("fx", {})
    dates = sorted(set(fx) & set(mid["date"]))
    m = mid.set_index("date")
    dual = []
    for d in dates:
        x = fx[d]
        v_usd = float(m.loc[d, "usd"])   # CNY per USD
        v_hkd = float(m.loc[d, "hkd"])   # CNY per HKD
        dual.append({"date": d,
                     "cny_per_usd_valuation": v_usd, "hkd_cny_valuation": v_hkd,
                     "hkd_per_usd_valuation_derived": round(v_usd / v_hkd, 4) if v_hkd else None,
                     "cny_per_usd_spot": x.get("CNY"), "hkd_per_usd_spot": x.get("HKD"),
                     "eur_per_usd_spot": x.get("EUR"), "jpy_per_usd_spot": x.get("JPY"), "krw_per_usd_spot": x.get("KRW")})
    pd.DataFrame(dual).to_csv(DATA / "fx_dual_track.csv", index=False)
    fx_meta = {
        "valuation_track": {"file": "data/fx_mid.csv", "fields": ["usd（CNY per USD）", "hkd（CNY per HKD）"],
                            "start": str(mid["date"].min()), "end": str(mid["date"].max()), "n": int(len(mid))},
        "spot_track": {"file": "data/prices_v2.json#fx（并导出 fx_dual_track.csv）",
                       "fields": ["CNY", "EUR", "HKD", "JPY", "KRW"], "quote": "per USD",
                       "start": min(fx), "end": max(fx), "n": len(fx)},
        "dual_track_overlap": {"file": "data/fx_dual_track.csv", "n": len(dual),
                               "mean_abs_diff_cny": round(float(np.mean([abs(x["cny_per_usd_valuation"] - x["cny_per_usd_spot"]) for x in dual if x["cny_per_usd_spot"]])), 4) if dual else None,
                               "mean_abs_diff_hkd_per_usd": round(float(np.mean([abs(x["hkd_per_usd_valuation_derived"] - x["hkd_per_usd_spot"]) for x in dual if x["hkd_per_usd_spot"] and x["hkd_per_usd_valuation_derived"]])), 4) if dual else None},
        "missing_currencies": ["TWD"],
        "note": "估值口径 fx_mid 为人民币直接标价（CNY per USD / CNY per HKD），行情库 fx 为每美元折算（per USD）；双轨表已统一到 USD 口径便于对照。TWD 无数据，台湾持仓在模型中全部走代理，不直接折算。",
    }
    (DATA / "fx_meta.json").write_text(json.dumps(fx_meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[price_data] stocks={len(adj['stocks'])} factors={len(adj['factors'])} splits={len(adj_rows)} anomalies={len(anomalies)}")
    print("stale:", int((pd.DataFrame(freq_rows)["status"] == "stale").sum()), "/", len(freq_rows))
    print("fx overlap:", len(dual), "TWD missing")


if __name__ == "__main__":
    main()
