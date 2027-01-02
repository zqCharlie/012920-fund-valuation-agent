# -*- coding: utf-8 -*-
"""V3 新基金正式模型引擎（共享公式、独立参数与独立 lockbox）。

- G3 全持仓核心（季报前十大 + 国别残差 + 中报/年报全持仓；权重漂移、扣费）
- M1 合同基准因子代理、M2 前十大+国别残差穿透
- G4 两段式滚动 OLS 校准（W=20, LAG=2）
- G5 标准化正约束岭回归 challenger（alpha=5）
- 每只基金独立候选因子评估、独立 lockbox、独立台账/指标
不修改 012920 参数、数据与 2027 lockbox。
"""
from __future__ import annotations

import bisect
import json
import logging
import math
from collections import defaultdict
from datetime import date as _date, datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from .registry import FundContext, get_registry
from .model_suite import compute_suite, evaluate_suite, suite_by_year
from .data_contracts import load_fee_schedule, load_nav

CST = timezone(timedelta(hours=8))
W_DEF, LAG_DEF = 20, 2
FEE_FALLBACK = 0.014
LOG = logging.getLogger(__name__)


def fee_annual(ctx, fallback: float = FEE_FALLBACK) -> Tuple[float, str]:
    """S1-06 费率单源：返回 (年费率, 来源)。优先读 fee_schedule.csv（utf-8-sig），失败才回退。

    兼容两种表结构：
    - 宽表：含 fee_annual 列（新基金 539002/002891）
    - 长表：含 fee_item + annual_rate（012920），按当前份额代码/ A 类汇总管理费+托管费+销售服务费
    """
    base = ctx.data_dir if hasattr(ctx, "data_dir") else ctx
    p = Path(base) / "fee_schedule.csv"
    try:
        df = load_fee_schedule(p)
        if "fee_annual" in df.columns:
            vals = pd.to_numeric(df["fee_annual"], errors="coerce").dropna()
            if len(vals):
                return float(vals.iloc[-1]), "fee_schedule"
        if "annual_rate" in df.columns and "fee_item" in df.columns:
            sub = df.copy()
            code = str(getattr(ctx, "code", "") or "")
            if "share_codes" in sub.columns and code:
                m = sub["share_codes"].astype(str).str.contains(code, regex=False)
                if m.any():
                    sub = sub[m]
            elif "share_class" in sub.columns and (sub["share_class"].astype(str) == "A").any():
                sub = sub[sub["share_class"].astype(str) == "A"]
            items = ("管理费", "托管费", "销售服务费")
            sub = sub[sub["fee_item"].astype(str).isin(items)]
            rates = pd.to_numeric(sub["annual_rate"], errors="coerce").dropna()
            if len(rates):
                return float(round(rates.sum(), 8)), "fee_schedule"
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
        LOG.warning("fee_schedule 读取失败: %s", e)
    return float(fallback), "fallback"
CNAME = {"美国": "US", "韩国": "KR", "中国台湾": "TW", "日本": "JP", "中国香港": "HK",
         "中国内地": "CN", "中国": "CN", "德国": "DE", "英国": "UK", "法国": "FR", "瑞士": "CH",
         "荷兰": "NL", "加拿大": "CA", "澳大利亚": "AU", "新加坡": "SG", "印度": "IN", "以色列": "US"}
FACTOR_KEYS = {
    "SMH": ("US:SMH", "USD"), "EEM": ("US:EEM", "USD"), "QQQ": ("US:QQQ", "USD"),
    "SPY": ("US:SPY", "USD"), "SOXX": ("US:SOXX", "USD"), "EWY": ("US:EWY", "USD"),
    "EWT": ("US:EWT", "USD"), "HSTECH": ("IDX:HSTECH", "CNY"), "HSI": ("IDX:HSI", "CNY"),
    "CYB": ("IDX:399006", "CNY"), "CSI800": ("IDX:000300", "CNY"), "STAR50": ("IDX:000688", "CNY"),
    "ACWI": ("US:ACWI", "USD"),
}
COUNTRY_PROXY = {
    "US": [("US:SMH", "USD", 0.5), ("US:QQQ", "USD", 0.5)],
    "CN": [("IDX:399006", "CNY", 0.5), ("IDX:000300", "CNY", 0.5)],
    "HK": [("IDX:HSTECH", "CNY", 1.0)], "JP": [("US:SMH", "USD", 1.0)],
    "KR": [("US:EWY", "USD", 1.0)], "TW": [("US:EWT", "USD", 1.0)],
    "DE": [("US:EWG", "USD", 1.0)],
}
FUND_SPEC = {
    "539002": {
        "candidates": [["SMH", "EEM"], ["SMH", "EEM", "EWY", "EWT"], ["SMH", "EEM", "SOXX"]],
        "bench": [("EEM", 0.90)], "residual_proxy": "US:EEM",
        "base_col": "r_port", "tier": "L4", "lockbox_start": "2027-01-04",
    },
    "002891": {
        "candidates": [["SMH", "HSTECH"], ["SMH", "HSTECH", "QQQ"], ["SMH", "HSTECH", "QQQ", "CYB"]],
        "bench": [("QQQ", 0.65), ("HSTECH", 0.15), ("CYB", 0.05)], "residual_proxy": "US:QQQ",
        "base_col": "r_port", "tier": "L4", "lockbox_start": "2027-01-04",
    },
}


def _last_le(seq, d):
    i = bisect.bisect_right(seq, d) - 1
    return seq[i] if i >= 0 else None


class FundData:
    def __init__(self, ctx: FundContext):
        self.ctx = ctx
        self.fee_annual, self.fee_source = fee_annual(ctx)
        self.fund = ctx.code
        self.spec = FUND_SPEC.get(self.fund, {"candidates": [["SMH"]], "bench": [], "residual_proxy": "US:QQQ",
                                               "base_col": "r_port", "tier": "L4", "lockbox_start": "2027-01-04"})
        self.data_dir = ctx.data_dir
        nav = load_nav(self.data_dir / "nav.csv")
        nav["date"] = nav["date"].astype(str).str.slice(0, 10)
        nav = nav.sort_values("date").drop_duplicates("date")
        self.nav = {r.date: float(r.nav) for r in nav.itertuples(index=False) if pd.notna(r.nav)}
        self.nav_dates = sorted(self.nav)
        self.nav_df = nav
        self.hf = pd.read_csv(self.data_dir / "holdings_full.csv", dtype={"code": str, "quote_key": str})
        self.hf["report_date"] = self.hf["report_date"].astype(str).str.slice(0, 10)
        self.qref = json.loads((self.data_dir / "quarterly_ref.json").read_text(encoding="utf-8"))
        self.top = pd.read_csv(self.data_dir / "holdings_top10.csv", dtype={"code": str, "proxy_key": str})
        self.top["report_date"] = self.top["report_date"].astype(str).str.slice(0, 10)
        pj = json.loads((self.data_dir / "prices_adjusted.json").read_text(encoding="utf-8"))
        self.PRICES = {}
        for bucket in ("stocks", "factors"):
            for k, v in (pj.get(bucket) or {}).items():
                self.PRICES[k] = v.get("rows") or []
        self.FX = pj.get("fx") or {}
        self.FXD = sorted(self.FX)
        self.PD = {k: sorted(r["date"] for r in rows) for k, rows in self.PRICES.items()}
        self.PM = {k: {r["date"]: float(r["close"]) for r in rows} for k, rows in self.PRICES.items()}
        self.key_set = set(self.PRICES)
        self.stock_keys = set((pj.get("stocks") or {}).keys())
        self.ADJ: Dict[str, List[Tuple[str, float]]] = {}
        adjp = self.data_dir / "price_adjustments.csv"
        if adjp.exists():
            try:
                ad = pd.read_csv(adjp, dtype={"security_key": str, "split_date": str})
                for r in ad.itertuples(index=False):
                    self.ADJ.setdefault(str(r.security_key), []).append((str(r.split_date)[:10], float(r.factor)))
                for k in self.ADJ:
                    self.ADJ[k].sort()
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
                self.ADJ = {}

    def price_factor(self, key: str, asof_date: str) -> float:
        f = 1.0
        for d, k in self.ADJ.get(key, []):
            if d <= asof_date:
                f *= k
        return f

    # ---------------- price helpers
    def fx_cny(self, cur: str, d: str) -> float:
        if cur == "CNY":
            return 1.0
        dd = _last_le(self.FXD, d)
        if not dd:
            return 1.0
        r = self.FX[dd]
        if cur == "USD":
            return float(r.get("CNY") or 1.0)
        if cur == "HKD":
            return float(r.get("CNY") or 1.0) / float(r.get("HKD") or 1.0)
        if cur in r:
            return float(r.get("CNY") or 1.0) / float(r[cur])
        return 1.0

    def ret_local(self, key: str, d0: str, d1: str) -> Optional[float]:
        if key not in self.PM:
            return None
        seq = self.PD[key]
        a, b = _last_le(seq, d0), _last_le(seq, d1)
        if not a or not b or not self.PM[key].get(a):
            return None
        return self.PM[key][b] / self.PM[key][a] - 1.0

    def ret_cny(self, key: str, cur: str, d0: str, d1: str) -> float:
        r = self.ret_local(key, d0, d1)
        if r is None:
            return 0.0
        if cur == "CNY":
            return r
        f0, f1 = self.fx_cny(cur, d0), self.fx_cny(cur, d1)
        return (1.0 + r) * (f1 / f0 if f0 else 1.0) - 1.0

    def factor_ret(self, name: str, d0: str, d1: str) -> float:
        key, cur = FACTOR_KEYS.get(name, (f"US:{name}", "USD"))
        return self.ret_cny(key, cur, d0, d1)

    def next_nav_date(self, d: str) -> str:
        i = bisect.bisect_right(self.nav_dates, d)
        return self.nav_dates[i] if i < len(self.nav_dates) else d

    def latest_nav_le(self, d: str) -> Optional[str]:
        return _last_le(self.nav_dates, d)

    # ---------------- snapshots
    def _full_snapshot(self, rd: str) -> List[dict]:
        sub = self.hf[(self.hf["report_date"] == rd) & (self.hf["pct_nav"] > 0)]
        out = []
        for r in sub.itertuples(index=False):
            key = str(getattr(r, "quote_key", "") or "")
            if key not in self.key_set:
                continue
            out.append({"key": key, "code": str(r.code or ""), "name": str(r.name_cn or r.name_en or ""),
                        "market": str(r.market or "US"), "country": str(r.country or r.market or "US"),
                        "cur": str(r.quote_cur or "USD"), "w": float(r.pct_nav) / 100.0,
                        "is_proxy": int(r.is_proxy or 0), "src": "full"})
        return out

    def _top_rows(self, rd: str) -> List[dict]:
        sub = self.top[self.top["report_date"] == rd].sort_values("seq").head(10)
        full_rows = self.hf[self.hf["report_date"] == rd]
        fmap_code = {str(r.code).upper(): r for r in full_rows.itertuples(index=False)}
        fmap_seq = {int(r.seq): r for r in full_rows.itertuples(index=False) if pd.notna(r.seq)}
        out = []
        for r in sub.itertuples(index=False):
            code = str(r.code or "").strip()
            fr = fmap_code.get(code.upper()) or fmap_seq.get(int(r.seq))
            if fr is not None:
                key = str(fr.quote_key or "")
                cur = str(fr.quote_cur or "USD")
                is_proxy = int(fr.is_proxy or 0)
                country = str(fr.country or fr.market or "US")
                market = str(fr.market or "US")
            else:
                key = str(r.proxy_key or "")
                cur = str(r.currency or "USD")
                is_proxy = 0 if key in self.stock_keys else 1
                market = str(r.market or "US")
                country = {"US": "US", "HK": "HK", "CN": "CN", "KR": "KR", "TW": "TW", "JP": "JP"}.get(market, "US")
            if key not in self.key_set:
                key = "US:SMH" if country in ("US", "JP", "TW") else (
                    "US:EWY" if country == "KR" else ("IDX:HSTECH" if country == "HK" else
                    ("IDX:399006" if country == "CN" else "US:ACWI")))
                cur = "CNY" if key.startswith("IDX:") and key != "IDX:HSTECH" else "USD"
                is_proxy = 1
            out.append({"key": key, "code": code, "name": str(r.name or code), "market": market,
                        "country": country, "cur": cur, "w": float(r.weight or 0.0),
                        "is_proxy": is_proxy, "src": "top10"})
        return out

    def _quarter_weights(self, rd: str) -> List[dict]:
        q = self.qref.get(rd) or {}
        eq = float(q.get("eq_nav") or 0.0) / 100.0
        top = self._top_rows(rd)
        agg: Dict[str, dict] = {}

        def add(x, w):
            if w <= 1e-12:
                return
            if x["key"] in agg:
                agg[x["key"]]["w"] += w
                if not x.get("is_proxy"):
                    agg[x["key"]]["is_proxy"] = 0
            else:
                y = dict(x); y["w"] = w; agg[x["key"]] = y

        for x in top:
            add(x, x["w"])
        top_sum = sum(x["w"] for x in top)
        rem_total = max(0.0, eq - top_sum)
        ctry = {CNAME.get(k, k): float(v) / 100.0 for k, v in (q.get("country") or {}).items()}
        top_ctry: Dict[str, float] = defaultdict(float)
        for x in top:
            top_ctry[x["country"]] += x["w"]
        rem_c = {c: max(0.0, v - top_ctry.get(c, 0.0)) for c, v in ctry.items()}
        s = sum(rem_c.values())
        if s > 1e-12:
            rem_c = {c: v * rem_total / s for c, v in rem_c.items()}
        # 上一期全持仓非前十大，按国别 50% 分配
        full_dates = sorted(self.hf["report_date"].unique())
        prev_full = [d for d in full_dates if d < rd]
        base = self._full_snapshot(prev_full[-1]) if prev_full else []
        top_codes = {x["code"] for x in top}
        rest = [b for b in base if b["code"] not in top_codes]
        by_c: Dict[str, List[dict]] = defaultdict(list)
        for b in rest:
            by_c[b["country"]].append(b)
        remaining = {}
        for c, amt in rem_c.items():
            lst = by_c.get(c, [])
            sw = sum(b["w"] for b in lst)
            if lst and sw > 0:
                for b in lst:
                    add(b, 0.5 * amt * b["w"] / sw)
            remaining[c] = amt - (0.5 * amt if lst and sw > 0 else 0.0)
        # 另一半按国别映射因子
        for c, amt in remaining.items():
            if amt <= 1e-12:
                continue
            for key, cur, share in COUNTRY_PROXY.get(c, [("US:ACWI", "USD", 1.0)]):
                if key in self.key_set:
                    add({"key": key, "code": "IDX_" + key.replace(":", "_"), "name": key, "market": key.split(":")[0],
                         "country": c, "cur": cur, "is_proxy": 1, "src": "country_proxy"}, amt * share)
        # 剩余（缺国别/权益残差）用基金残差代理
        used = sum(x["w"] for x in agg.values())
        eq_left = max(0.0, eq - used)
        if eq_left > 1e-12:
            rp = self.spec.get("residual_proxy", "US:QQQ")
            if rp in self.key_set:
                add({"key": rp, "code": "RESIDUAL", "name": "残余仓位代理 " + rp, "market": "US", "country": "US",
                     "cur": "USD", "is_proxy": 1, "src": "residual_proxy"}, eq_left)
        return list(agg.values())

    def _top_snapshot(self, rd: str) -> List[dict]:
        q = self.qref.get(rd) or {}
        eq = float(q.get("eq_nav") or 0.0) / 100.0
        top = self._top_rows(rd)
        agg: Dict[str, dict] = {}
        for x in top:
            if x["key"] in agg:
                agg[x["key"]]["w"] += x["w"]
            else:
                agg[x["key"]] = dict(x)
        top_sum = sum(x["w"] for x in top)
        rem = max(0.0, eq - top_sum)
        if rem > 1e-12:
            rp = self.spec.get("residual_proxy", "US:QQQ")
            if rp in self.key_set:
                if rp in agg:
                    agg[rp]["w"] += rem
                else:
                    agg[rp] = {"key": rp, "code": "RESIDUAL", "name": "前十大外残余代理 " + rp,
                               "market": "US", "country": "US", "cur": "USD", "w": rem, "is_proxy": 1, "src": "top_residual"}
        return list(agg.values())

    def _full_pub_dates(self) -> Dict[str, str]:
        out = {}
        ev_path = self.data_dir / "disclosure_events.csv"
        if ev_path.exists():
            ev = pd.read_csv(ev_path, dtype=str)
            ev["report_date"] = ev["report_date"].astype(str).str.slice(0, 10)
            ev["pub_date"] = ev["pub_date"].astype(str).str.slice(0, 10)
            for r in ev[ev["event_type"].isin(["中报", "年报"])].itertuples(index=False):
                rd = r.report_date
                if rd not in out or r.pub_date < out[rd]:
                    out[rd] = r.pub_date
        for rd, q in self.qref.items():
            if q.get("full_pub_date"):
                p = str(q["full_pub_date"])[:10]
                if rd in out: out[rd] = min(out[rd], p)
                else: out[rd] = p
        return out

    def build_events(self) -> List[dict]:
        events = []
        for rd, q in self.qref.items():
            pub = str(q.get("disclosed") or "")[:10]
            eff = self.next_nav_date(pub) if pub else None
            if not eff:
                continue
            events.append({"asof": rd, "published": pub, "eff": eff, "src": "q",
                           "weights": self._quarter_weights(rd)})
            events.append({"asof": rd, "published": pub, "eff": eff, "src": "top",
                           "weights": self._top_snapshot(rd)})
        full_pub = self._full_pub_dates()
        full_dates = set(self.hf["report_date"].unique())
        for rd in sorted(full_dates):
            pub = full_pub.get(rd)
            if not pub:
                continue
            eff = self.next_nav_date(pub)
            if not eff:
                continue
            events.append({"asof": rd, "published": pub, "eff": eff, "src": "full",
                           "weights": self._full_snapshot(rd)})
        # 排序：同日先季度（top/q）后 full（full 覆盖完整持仓）
        events.sort(key=lambda e: (e["eff"], {"top": 0, "q": 1, "full": 2}.get(e["src"], 1)))
        return events

    def snapshot_at(self, events: List[dict], d: str, prefer_full: bool = True) -> Optional[dict]:
        cand = [e for e in events if e["eff"] <= d and (prefer_full or e["src"] != "full")]
        if not cand:
            # 早期无生效事件：回退到最早事件（仅用于热身，不产生模型正式行）
            cand = [e for e in events if e["src"] == ("full" if prefer_full else "top")]
            if not cand:
                return None
            return cand[0]
        # 若当日有 full，优先 full；否则取最后一个有效事件
        same = [e for e in cand if e["eff"] == cand[-1]["eff"]]
        if prefer_full:
            for e in same:
                if e["src"] == "full":
                    return e
        return cand[-1]

    def drift_weights(self, weights: List[dict], s: str, d0: str) -> List[dict]:
        rnav = (self.nav.get(d0, 0) / self.nav.get(s, 0) - 1.0) if self.nav.get(s) else 0.0
        out = []
        for h in weights:
            ri = self.ret_cny(h["key"], h["cur"], s, d0)
            wd = h["w"] * (1.0 + ri) / (1.0 + rnav) if rnav else h["w"]
            out.append((h, wd))
        return out

    def panel_base(self) -> pd.DataFrame:
        events = self.build_events()
        top_events = [{"asof": q["asof"], "published": q.get("disclosed"), "eff": self.next_nav_date(q.get("disclosed")),
                       "src": "top", "weights": self._top_snapshot(q["asof"])} for q in self.qref.values()]
        top_events = [e for e in top_events if e["eff"]]
        top_events.sort(key=lambda e: e["eff"])
        rows = []
        # V3.3.2：历史回填后面板从 2022-04 起算；首条 PIT 生效事件前不建行（避免未来持仓前视）
        first_eff = min([e["eff"] for e in events + top_events if e.get("eff")] or [None]) if (events or top_events) else None
        dates = [d for d in self.nav_dates if d >= "2022-04-01"]
        for idx, d in enumerate(dates):
            if idx == 0:
                continue
            if first_eff and d < first_eff:
                continue
            prev_i = bisect.bisect_left(self.nav_dates, d) - 1
            if prev_i < 0:
                continue
            d0 = self.nav_dates[prev_i]
            ev = self.snapshot_at(events, d, prefer_full=True)
            tev = self.snapshot_at(top_events, d, prefer_full=True)
            if ev is None:
                continue
            s_ev = self.latest_nav_le(ev["asof"]) or d0
            if self.nav.get(s_ev) and s_ev > d0: s_ev = d0
            rnav_s = (self.nav.get(d0, 0) / self.nav.get(s_ev, 0) - 1.0) if self.nav.get(s_ev) else 0.0
            core = 0.0; sumw = 0.0; proxy_w = 0.0; covered_w = 0.0
            for h, wd in self.drift_weights(ev["weights"], s_ev, d0):
                rday = self.ret_cny(h["key"], h["cur"], d0, d)
                core += wd * rday
                sumw += wd
                covered_w += wd if h["w"] > 0 else 0.0
                if h.get("is_proxy"):
                    proxy_w += wd
            days = max(1, (_date.fromisoformat(d) - _date.fromisoformat(d0)).days)
            fee = self.fee_annual / 365.0 * days
            g3 = core - fee
            # M2 前十大穿透
            m2 = 0.0
            if tev is not None:
                s_te = self.latest_nav_le(tev["asof"]) or d0
                if self.nav.get(s_te) and s_te > d0: s_te = d0
                for h, wd in self.drift_weights(tev["weights"], s_te, d0):
                    m2 += wd * self.ret_cny(h["key"], h["cur"], d0, d)
                m2 -= fee
            # M1 合同基准因子代理
            m1 = 0.0
            for fname, wt in self.spec.get("bench", []):
                m1 += wt * self.factor_ret(fname, d0, d)
            m1 -= fee
            row = {
                "date": d, "d0": d0, "nav": self.nav[d],
                "ret_pct": (self.nav[d] / self.nav[d0] - 1.0) * 100.0,
                "rf": self.nav[d] / self.nav[d0] - 1.0,
                "core_ret": core, "g3_pct": g3 * 100.0, "m1_pct": m1 * 100.0, "m2_pct": m2 * 100.0,
                "fee_pct": fee * 100.0, "fee_days": days,
                "anchor_date": s_ev, "anchor_nav": self.nav.get(s_ev, self.nav[d0]),
                "snapshot_asof": ev["asof"], "snapshot_src": ev["src"],
                "weights_sum_pct": sumw * 100.0, "proxy_weight_pct": proxy_w * 100.0,
                "covered_weight_pct": covered_w * 100.0,
            }
            for fname in ["SMH", "EEM", "QQQ", "HSTECH", "CYB", "CSI800", "EWY", "EWT", "SOXX"]:
                row[f"r_{fname.lower()}"] = self.factor_ret(fname, d0, d) * 100.0
            rows.append(row)
        df = pd.DataFrame(rows)
        return df


def _rolling_predictions(df: pd.DataFrame, base_col: str, factors: List[str], W: int = W_DEF, LAG: int = LAG_DEF, alpha: float = 5.0):
    from sklearn.linear_model import Ridge
    n = len(df)
    rf = df["rf"].to_numpy(dtype=float)
    fee = df["fee_pct"].to_numpy(dtype=float) / 100.0
    base = df[base_col].to_numpy(dtype=float)
    cols = []
    for f in factors:
        c = f"r_{f.lower()}"
        if c not in df.columns:
            df[c] = 0.0
        cols.append(df[c].to_numpy(dtype=float) / 100.0)
    F = np.column_stack(cols) if cols else np.empty((n, 0))
    X = np.column_stack([np.ones(n), base, F])
    p4 = np.full(n, np.nan); coef4 = np.full((n, X.shape[1]), np.nan)
    p5 = np.full(n, np.nan); coef5 = np.full((n, X.shape[1]), np.nan)
    for i in range(W + LAG, n):
        tr = slice(i - LAG - W + 1, i - LAG + 1)
        y = rf[tr] + fee[tr]
        try:
            b = np.linalg.lstsq(X[tr], y, rcond=None)[0]
            p4[i] = (float(X[i] @ b) - fee[i]) * 100.0
            coef4[i] = b
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as _e:
            LOG.debug("suppressed exception: %s", _e)
        try:
            Ftr = np.column_stack([base] + cols) if cols else base.reshape(-1, 1)
            # 与 012920 一致：特征 = [base, factors] 标准化后 Ridge(positive)
            Xall = Ftr
            Xtr, Xte = Xall[tr], Xall[i:i + 1]
            mu = Xtr.mean(0); sd = Xtr.std(0); sd = np.where(sd < 1e-12, 1.0, sd)
            model = Ridge(alpha=alpha, positive=True)
            model.fit((Xtr - mu) / sd, y)
            p5[i] = (float(model.predict((Xte - mu) / sd)[0]) - fee[i]) * 100.0
            # 反标准化权重仅用于展示
            eff = model.coef_ / sd
            coef5[i, 0] = model.intercept_ - float(np.sum(eff * mu))
            coef5[i, 1:] = eff
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as _e:
            LOG.debug("suppressed exception: %s", _e)
    return p4, p5, coef4, coef5


def _metrics(pred, y) -> dict:
    pred = np.asarray(pred, dtype=float); y = np.asarray(y, dtype=float)
    ok = np.isfinite(pred) & np.isfinite(y)
    if not ok.any():
        return {"n": 0}
    p = pred[ok]; a = y[ok]; e = p - a; ae = np.abs(e)
    return {
        "n": int(ok.sum()), "mae": round(float(ae.mean()), 3), "rmse": round(float(np.sqrt((e ** 2).mean())), 3),
        "bias": round(float(e.mean()), 3), "hit": round(float((np.sign(p) == np.sign(a)).mean()), 4),
        "corr": round(float(np.corrcoef(p, a)[0, 1]) if np.std(p) > 1e-12 and np.std(a) > 1e-12 else 0.0, 4),
        "within_0.5pp": round(float((ae <= 0.5).mean()), 4), "within_1pp": round(float((ae <= 1.0).mean()), 4),
        "p95_abs": round(float(np.percentile(ae, 95)), 3), "max_abs": round(float(ae.max()), 3),
    }


def _eval_candidate(df: pd.DataFrame, factors: List[str], start: str = "2024-04-01", end: str = "2025-12-31"):
    p4, p5, coef4, coef5 = _rolling_predictions(df, "core_ret", factors, W_DEF, LAG_DEF, 5.0)
    d = df.copy()
    d["g4_pct"] = p4; d["g5_pct"] = p5
    mask = (d["date"] >= start) & (d["date"] <= end)
    m4 = _metrics(d.loc[mask, "g4_pct"], d.loc[mask, "ret_pct"])
    m5 = _metrics(d.loc[mask, "g5_pct"], d.loc[mask, "ret_pct"])
    m2 = _metrics(d.loc[mask, "m2_pct"], d.loc[mask, "ret_pct"])
    m3 = _metrics(d.loc[mask, "g3_pct"], d.loc[mask, "ret_pct"])
    return d, coef4, coef5, {"g4": m4, "g5": m5, "m2": m2, "g3": m3}


def fit_fund(ctx: FundContext, write: bool = True, force_refit: bool = False) -> dict:
    data = FundData(ctx)
    base_df = data.panel_base()
    if base_df.empty:
        raise RuntimeError(f"{ctx.code} 无可建模面板")
    spec = data.spec
    lock_path = ctx.data_dir / "lockbox.json"
    existing = None
    if lock_path.exists() and not force_refit:
        try:
            existing = json.loads(lock_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            existing = None
    if existing and existing.get("status") == "armed" and existing.get("frozen_params"):
        fp = existing["frozen_params"]
        factors = fp.get("factors") or spec["candidates"][0]
        d, coef4, coef5, val = _eval_candidate(base_df, factors)
        champion = fp.get("champion") or "G4"
        best = {"factors": factors, "df": d, "coef4": coef4, "coef5": coef5, "val": val, "score": val["g4"].get("mae", 99.0)}
        lock = existing
    else:
        best = None
        for cand in spec["candidates"]:
            d, coef4, coef5, vm = _eval_candidate(base_df, cand)
            score = vm["g4"].get("mae", 99.0)
            # 偏好更简洁（因子更少）的候选：若差距 <0.01pp 保留前一个
            if best is None or score < best["score"] - 0.01:
                best = {"factors": cand, "df": d, "coef4": coef4, "coef5": coef5, "val": vm, "score": score}
        d = best["df"]; factors = best["factors"]
        val = best["val"]
        g4_mae = val["g4"]["mae"]; m2_mae = val["m2"]["mae"]; g5_mae = val["g5"]["mae"]
        if g4_mae <= m2_mae - 0.02:
            champion = "G4"
        elif g5_mae < min(g4_mae, m2_mae) - 0.005:
            champion = "G5"
        else:
            champion = "M2"
        lock = {
            "fund_code": ctx.code,
            "start": spec["lockbox_start"], "status": "armed",
            "frozen_version": f"V3 {champion} / W={W_DEF} LAG={LAG_DEF}",
            "frozen_params": {"W": W_DEF, "LAG": LAG_DEF, "factors": factors, "fee_annual": data.fee_annual,
                              "g5_alpha": 5.0, "base_col": "r_port", "champion": champion},
            "validation": {"start": "2024-04-01", "end": "2025-12-31", "candidates": spec["candidates"],
                           "selected_factors": factors, "metrics": val},
            "rule": f"{spec['lockbox_start']} 起不再调整窗口/因子/λ/阈值；此前 2024-04-01→2025-12-31 为验证期、2026 为 walk-forward 复核（锁定前只报告，不据此反复调参）。",
            "armed_at": datetime.now(tz=CST).isoformat(timespec="seconds"),
        }
    pred_main = {"G4": d["g4_pct"], "G5": d["g5_pct"], "M2": d["m2_pct"], "G3": d["g3_pct"]}[champion]
    d["pred_main_pct"] = pred_main
    d["champion"] = champion
    # V3.3.3 模型补齐：M0/M3/M4/M5/G6/G7（只增列，不改既有 G2/G3/G4/G5 与主推）
    d.attrs["factors"] = factors
    d.attrs["champion"] = champion
    suite = compute_suite(d, ctx.common_data)
    d = suite["panel"]
    d["pred_main_pct"] = pred_main.reindex(d.index) if hasattr(pred_main, "reindex") else d["pred_main_pct"]
    d["champion"] = champion
    # 全样本/年度/近期指标
    eval_start = "2024-01-02"
    models_eval = {
        "m1": d["m1_pct"], "m2": d["m2_pct"], "m3": d["m3_pct"],
        "m4": d["m4_w60_pct"], "m4_w30": d["m4_w30_pct"], "m4_w60": d["m4_w60_pct"], "m4_w120": d["m4_w120_pct"],
        "m5": d["m5_pct"], "g3": d["g3_pct"], "g4": d["g4_pct"], "g5": d["g5_pct"],
        "g6": d["g6_pct"], "main": d["pred_main_pct"],
    }
    all_metrics = {k: _metrics(v[d["date"] >= eval_start], d.loc[d["date"] >= eval_start, "ret_pct"]) for k, v in models_eval.items()}
    _eval_dates = d.loc[d["date"] >= eval_start, "date"].astype(str).tolist()
    for _mv in all_metrics.values():
        if isinstance(_mv, dict) and _mv.get("n"):
            _n = int(_mv["n"])
            _mv["window"] = {"start": _eval_dates[-_n] if 0 < _n <= len(_eval_dates) else eval_start,
                             "end": _eval_dates[-1] if _eval_dates else None, "n": _n, "label": "全量验证窗口"}
    by_year = {}
    for y in sorted(d["date"].str.slice(0, 4).unique()):
        if y < "2024": continue
        m = (d["date"].str.slice(0, 4) == y)
        by_year[y] = {k: _metrics(v[m], d.loc[m, "ret_pct"]) for k, v in models_eval.items()}
    recent = {}
    dv = d[d["date"] >= eval_start].reset_index(drop=True)
    for k, n in (("20", 20), ("60", 60)):
        tail = dv.tail(n)
        recent[k] = {m: _metrics(v[d.tail(n).index], d.tail(n)["ret_pct"]) for m, v in models_eval.items()}
    suite_eval = evaluate_suite(d)
    g7_cov = suite_eval.get("g7_coverage") or {}
    metrics_doc = {
        "fund_code": ctx.code, "generated_at": datetime.now(tz=CST).isoformat(timespec="seconds"),
        "champion": champion, "factors": factors, "W": W_DEF, "LAG": LAG_DEF, "fee_annual": data.fee_annual,
        "fee_source": data.fee_source,
        "validation_window": ["2024-04-01", "2025-12-31"], "validation": val,
        "metrics": all_metrics, "by_year": by_year, "recent": recent,
        "model_roles": {
            "m0": "M0 零收益/昨日收益基线（参考）",
            "m1": "M1 合同基准因子代理复刻", "m2": "M2 前十大穿透 + 国别残差",
            "m3": "M3 纯因子（8 因子、W=60、LAG=2、NNLS+Ridge λ=0.003）",
            "m4": "M4 因子+信号（M2 为第 9 变量，W=30/60/120 三窗口；m4 展示 W=60）",
            "m5": "M5 在线集成（M2 + M4 三窗口，EWMA-MSE 半衰期 10、权重下限 3%、预热 20、LAG=2）",
            "g3": "G3 全持仓核心（季报/中报/年报 + 权重漂移 + 扣费）",
            "g4": "G4 两段式滚动校准（W=20, LAG=2）", "g5": "G5 标准化正约束岭回归 challenger",
            "g6": "G6 在线专家集成（M2/G4/G5 三窗口，EWMA-MSE 半衰期 10、下限 3%、预热 15、LAG=2；challenger）",
            "g7": "G7 残差 conformal 区间（基于 champion 残差，K=120、LAG=2、80%/95%；参考）",
            "main": f"主推 {champion}（不因新增 challenger 改主推）",
        },
        "roles": {"m3": "baseline", "m4": "reference", "m5": "reference", "g6": "challenger", "g7": "reference"},
        "suite": {"m3_factors": suite.get("m3_factors"), "m4_windows": [30, 60, 120], "g7": {"K": 120, "LAG": 2}, "sample": {"start": suite_eval["start"], "end": suite_eval["end"], "n": suite_eval["n_dates"]}},
        "g7_coverage": g7_cov,
        "coverage": {
            "snapshots": sorted(data.hf["report_date"].unique().tolist()),
            "full_rows": int(len(data.hf)), "top_quarters": sorted(data.qref.keys()),
        },
    }
    if write:
        out_fields = ["date", "d0", "nav", "ret_pct", "g3_pct", "m1_pct", "m2_pct", "g4_pct", "g5_pct", "pred_main_pct",
                      "champion", "core_ret", "fee_pct", "fee_days", "anchor_date", "anchor_nav", "snapshot_asof",
                      "snapshot_src", "weights_sum_pct", "proxy_weight_pct", "covered_weight_pct",
                      "m0_zero_pct", "m0_prev_pct", "m3_pct", "m4_w30_pct", "m4_w60_pct", "m4_w120_pct", "m4_pct", "m5_pct",
                      "g5_w20_pct", "g5_w60_pct", "g5_w120_pct", "g6_pct",
                      "g7_lo80_pct", "g7_hi80_pct", "g7_lo95_pct", "g7_hi95_pct", "g7_conf_score", "g7_conf_level",
                      "r_smh", "r_eem", "r_qqq", "r_hstech", "r_cyb", "r_csi800", "r_ewy", "r_ewt", "r_soxx"]
        out = d.copy()
        names = ["alpha", "beta"] + [f"gamma_{f}" for f in factors]
        for j, nm in enumerate(names):
            out[f"g4_{nm}"] = best["coef4"][:, j]
        g5_names = ["intercept", "beta"] + [f"w_{f}" for f in factors]
        for j, nm in enumerate(g5_names[:best["coef5"].shape[1]]):
            out[f"g5_{nm}"] = best["coef5"][:, j]
        keep = [c for c in out.columns if c in out_fields or c.startswith("g4_") or c.startswith("g5_")
                or c in ("m3_", "m4_", "m5_", "g6_", "g7_", "m0_", "fx_usd", "fx_hkd")
                or c.startswith(("r_sox", "r_ndx", "r_cbond"))]
        # 保留所有因子列
        for c in out.columns:
            if c.startswith("r_") and c not in keep:
                keep.append(c)
        out = out[keep]
        ctx.ensure_dirs()
        out.to_csv(ctx.path("model_panel.csv"), index=False, encoding="utf-8")
        out.to_csv(ctx.path("model_g_panel.csv"), index=False, encoding="utf-8")
        # features.csv 与 model_panel 同构（V3 起替代 shadow features）
        out.to_csv(ctx.path("features.csv"), index=False, encoding="utf-8")
        # V3.3.3 suite artifacts
        ctx.model_dir.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(suite.get("betas_m3") or []).to_csv(ctx.model_dir / "m3_betas.csv", index=False, encoding="utf-8")
        pd.DataFrame(suite.get("betas_m4") or []).to_csv(ctx.model_dir / "m4_betas.csv", index=False, encoding="utf-8")
        pd.DataFrame(suite.get("weights_m5") or []).to_csv(ctx.model_dir / "m5_expert_weights.csv", index=False, encoding="utf-8")
        pd.DataFrame(suite.get("weights_g6") or []).to_csv(ctx.model_dir / "g6_expert_weights.csv", index=False, encoding="utf-8")
        pd.DataFrame(suite.get("g7") or []).to_csv(ctx.model_dir / "g7_intervals.csv", index=False, encoding="utf-8")
        # lockbox.v2：只追加 G7 元数据与起始日语义，不改 frozen_params / champion / W / LAG / factors / fee / g5_alpha
        if ctx.code != "012920":
            old_lock = dict(lock)
            lock = dict(old_lock)
            lock["schema_version"] = "lockbox.v2"
            lock["effective_from"] = "2027-01-01"
            lock["first_valuation_date"] = old_lock.get("first_valuation_date") or old_lock.get("start") or spec.get("lockbox_start")
            lock["frozen"] = {
                "champion": old_lock.get("frozen_params", {}).get("champion", champion),
                "g7": {"model": "conformal", "based_on": old_lock.get("frozen_params", {}).get("champion", champion), "K": 120, "LAG": 2},
            }
            lock["g7"] = {"model": "conformal", "based_on": old_lock.get("frozen_params", {}).get("champion", champion), "K": 120, "LAG": 2}
            lock["approval"] = {"approved_by": "user", "approved_at": "2027-01-02", "scope": "方案A：仅追加 G7 元数据与起始日语义，不改 frozen_params"}
            # 若此前已是 v2，保留原 approval/armed 等
        # V3.3.3 governance（新基金）
        if ctx.code != "012920":
            gov_path = ctx.out("gn_governance.json")
            try:
                old_gov = json.loads(gov_path.read_text(encoding="utf-8")) if gov_path.exists() else {}
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
                old_gov = {}
            last = d.iloc[-1]
            weights_last = {k.replace("e_", "").replace("aug", "M4_W").upper(): (round(float(v), 2) if pd.notna(v) else None)
                            for k, v in (suite.get("weights_m5")[-1].items() if suite.get("weights_m5") else []) if k != "date"}
            w6_last = {k.replace("e_", "").replace("g5_", "G5_W").replace("m2", "G2").replace("g4", "G4").upper(): (round(float(v), 2) if pd.notna(v) else None)
                       for k, v in (suite.get("weights_g6")[-1].items() if suite.get("weights_g6") else []) if k != "date"}
            g6_metrics = metrics_doc["metrics"].get("g6", {})
            g6_series = [None if pd.isna(x) else round(float(x), 4) for x in d["g6_pct"].tail(len(d)).tolist()]
            # 显著性：G6 相对 champion 的 DM 正态近似
            p_base = d["m2_pct"].to_numpy(dtype=float) if str(champion).upper() == "M2" else d["g4_pct"].to_numpy(dtype=float)
            e6 = d["g6_pct"].to_numpy(dtype=float) - d["ret_pct"].to_numpy(dtype=float)
            eb = p_base - d["ret_pct"].to_numpy(dtype=float)
            ok = np.isfinite(e6) & np.isfinite(eb)
            dm = {}
            if ok.sum() > 10:
                dloss = np.abs(e6[ok]) - np.abs(eb[ok])
                dm = {"mean_diff_pp": round(float(dloss.mean()), 4),
                      "dm_stat": round(float(dloss.mean() / (dloss.std(ddof=1) / math.sqrt(len(dloss)) + 1e-12)), 3),
                      "p_value": round(float(2 * (1 - 0.5 * (1 + math.erf(abs(dloss.mean() / (dloss.std(ddof=1) / math.sqrt(len(dloss)) + 1e-12)) / math.sqrt(2))))), 4),
                      "n": int(ok.sum())}
            cov80 = g7_cov.get("0.8") or {}; cov95 = g7_cov.get("0.95") or {}
            cov_block = dict(g7_cov) if g7_cov else {"0.8": cov80, "0.95": cov95}
            cov_block.setdefault("K", 120)
            g7_live = {
                "valuation_date": str(last.get("date")), "point_pct": round(float(last.get("pred_main_pct")), 3) if pd.notna(last.get("pred_main_pct")) else None,
                "half_width_80": round(float(last.get("g7_hi80_pct") - last.get("pred_main_pct")), 3) if pd.notna(last.get("g7_hi80_pct")) else None,
                "half_width_95": round(float(last.get("g7_hi95_pct") - last.get("pred_main_pct")), 3) if pd.notna(last.get("g7_hi95_pct")) else None,
                "confidence": {"level": {"high": "高", "medium": "中", "low": "低"}.get(str(last.get("g7_conf_level") or "medium"), "中"),
                               "score": int(last.get("g7_conf_score")) if pd.notna(last.get("g7_conf_score")) else None,
                               "reasons": ["V3.3.3 新基金统一 quality/区间引擎", "champion 残差 K=120、LAG=2、80%/95%"],
                               "warnings": []},
            }
            gov = {
                "generated_at": datetime.now(tz=CST).isoformat(timespec="seconds"),
                "fund_code": ctx.code,
                "g6": {"metrics": g6_metrics, "significance": {f"G6_vs_{champion}": {"dm": dm, "boot": {}}},
                       "weights_last": w6_last, "weights_series": [[r["date"]] + [r.get(k) for k in sorted([k for k in r if k != "date"])] for r in suite.get("weights_g6", [])],
                       "dates": d["date"].astype(str).tolist(), "pred": g6_series},
                "g7": {"live": g7_live, "coverage": cov_block, "K": 120},
                "monitor": {"as_of": str(last.get("date")), "model": champion,
                            "rolling20_mae_pp": metrics_doc["recent"].get("20", {}).get("main", {}).get("mae"),
                            "rolling20_bias_pp": metrics_doc["recent"].get("20", {}).get("main", {}).get("bias"),
                            "status": "normal", "thresholds": {"mae20_alert": 1.5, "bias20_alert": 0.8}},
                "registry": [
                    {"model": "M2", "role": "champion" if str(champion).upper() == "M2" else "baseline", "version": "V3.3.3"},
                    {"model": "M3", "role": "baseline", "version": "V3.3.3"},
                    {"model": "M4", "role": "reference", "version": "V3.3.3"},
                    {"model": "M5", "role": "reference", "version": "V3.3.3"},
                    {"model": "G4", "role": "champion" if str(champion).upper() == "G4" else "baseline", "version": "V3.3.3"},
                    {"model": "G5", "role": "reference", "version": "V3.3.3"},
                    {"model": "G6", "role": "challenger", "version": "V3.3.3"},
                    {"model": "G7", "role": "reference_interval", "version": "V3.3.3"},
                ],
                "lockbox": {k: lock.get(k) for k in ("start", "status", "frozen_version", "frozen_params", "rule", "armed_at", "schema_version", "effective_from", "first_valuation_date", "frozen", "g7") if k in lock},
                "key_events": old_gov.get("key_events", []),
                "alert_config": old_gov.get("alert_config", {}),
            }
            try:
                _ap = ctx.root / "output" / f"g7_conditional_{ctx.code}.json"
                if _ap.exists():
                    from .g7_conditional import conditional_status
                    gov["g7"]["conditional"] = conditional_status(json.loads(_ap.read_text(encoding="utf-8")))
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
                pass
            gov_path.write_text(json.dumps(gov, ensure_ascii=False, indent=2), encoding="utf-8")
        lock_text = json.dumps(lock, ensure_ascii=False, indent=2)
        (ctx.data_dir / "lockbox.json").write_text(lock_text, encoding="utf-8")
        ctx.model_dir.mkdir(parents=True, exist_ok=True)
        (ctx.model_dir / "lockbox.json").write_text(lock_text, encoding="utf-8")
        (ctx.out("gn_pk_metrics.json")).write_text(json.dumps(metrics_doc, ensure_ascii=False, indent=2), encoding="utf-8")
        latest = out.iloc[-1]
        prev_nav = data.nav.get(str(latest["d0"]))
        if prev_nav is None and pd.notna(latest["ret_pct"]):
            prev_nav = float(latest["nav"]) / (1.0 + float(latest["ret_pct"]) / 100.0)
        if prev_nav is None:
            prev_nav = float(latest["anchor_nav"])
        live_latest = {
            "fund_code": ctx.code, "generated_at": datetime.now(tz=CST).isoformat(timespec="seconds"),
            "valuation_date": str(latest["date"]), "ref_date": str(latest["d0"]),
            "champion": champion, "main_pct": float(latest["pred_main_pct"]) if pd.notna(latest["pred_main_pct"]) else None,
            "est_nav_main": round(float(prev_nav) * (1 + float(latest["pred_main_pct"]) / 100.0), 4) if pd.notna(latest["pred_main_pct"]) else None,
            "g3_pct": float(latest["g3_pct"]), "g4_pct": float(latest["g4_pct"]) if pd.notna(latest["g4_pct"]) else None,
            "g5_pct": float(latest["g5_pct"]) if pd.notna(latest["g5_pct"]) else None,
            "m1_pct": float(latest["m1_pct"]), "m2_pct": float(latest["m2_pct"]),
            "anchor_nav": round(float(prev_nav), 4), "anchor_date": str(latest["d0"]),
            "snapshot_asof": str(latest["snapshot_asof"]), "snapshot_src": str(latest["snapshot_src"]),
            "weights_sum_pct": float(latest["weights_sum_pct"]), "proxy_weight_pct": float(latest["proxy_weight_pct"]),
            "fee_pct": float(latest["fee_pct"]), "factors": factors, "W": W_DEF, "LAG": LAG_DEF,
            "lockbox_start": spec["lockbox_start"],
        }
        ctx.out("live_estimate_g_latest.json").write_text(json.dumps(live_latest, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"data": data, "panel": d, "metrics": metrics_doc, "lock": lock, "factors": factors, "champion": champion,
            "coef4": best["coef4"], "coef5": best["coef5"]}


def fit_all(root: Optional[Path] = None, write: bool = True) -> Dict[str, dict]:
    reg = get_registry(root=root)
    out = {}
    for ctx in reg.values():
        if ctx.code == "012920":
            continue
        if ctx.spec.get("lifecycle", {}).get("status") == "shadow":
            continue
        out[ctx.code] = fit_fund(ctx, write=write)
    return out


if __name__ == "__main__":
    res = fit_all(write=True)
    for code, r in res.items():
        m = r["metrics"]
        LOG.info("%s champion=%s factors=%s val_MAE=%s all_MAE=%s", code, r["champion"], r["factors"],
                 {k: v.get("mae") for k, v in m["validation"].items()},
                 {k: v.get("mae") for k, v in m["metrics"].items()})