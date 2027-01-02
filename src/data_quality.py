# -*- coding: utf-8 -*-
"""
data_quality.py — 数据质量与新鲜度体检（D2）

输出：output/data_freshness.json
  * generated_at / snapshot_id（站点顶栏「快照号」）
  * calendar_date：基准日历（全球指数/汇率最新交易日）
  * sources[]：每源 last_successful_market_date / cursor / fetched_at / lag / status / domain / gate
  * domains[]：分市场域（US/HK/A/KR/JP/TW/DE）汇总
  * gate：pass / degraded / blocked；blocked_reasons / degraded_reasons
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = ROOT / "output"
OUT.mkdir(exist_ok=True)


def _max_date(path: Path, col: str = "date"):
    if not path.exists():
        return None
    if path.is_dir():
        ds = [_max_date(f, col) for f in sorted(path.glob("*.csv"))]
        ds = [x for x in ds if x is not None]
        return max(ds) if ds else None
    try:
        d = pd.read_csv(path, usecols=[col])
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
        return None
    s = pd.to_datetime(d[col], errors="coerce").dropna()
    return s.max() if len(s) else None


def _bdays(a: pd.Timestamp, b: pd.Timestamp) -> int:
    if a is None or b is None or pd.isna(a) or pd.isna(b) or b <= a:
        return 0
    return int(len(pd.bdate_range(a + pd.Timedelta(days=1), b)))


def _price_domains(calendar_date):
    """从 D7 复权/原始行情与主数据推导分市场域覆盖。"""
    out = {}
    p = DATA / "prices_adjusted.json"
    if not p.exists():
        return out
    pj = json.loads(p.read_text(encoding="utf-8"))
    last_dates, counts = {}, {}
    for grp in ("stocks", "factors"):
        for k, v in pj.get(grp, {}).items():
            mk = k.split(":", 1)[0]
            mk = "A" if mk == "CH" else mk
            rows = v.get("rows", [])
            if not rows:
                continue
            last_dates[mk] = max(last_dates.get(mk, ""), rows[-1]["date"])
            counts[mk] = counts.get(mk, 0) + 1
    # 持仓/主数据中的市场覆盖
    sm = pd.read_csv(DATA / "security_master.csv", dtype=str) if (DATA / "security_master.csv").exists() else pd.DataFrame()
    hf = pd.read_csv(DATA / "holdings_full.csv", dtype={"code": str}) if (DATA / "holdings_full.csv").exists() else pd.DataFrame()
    latest = hf["report_date"].max() if len(hf) else None
    lw = {}
    if latest:
        sub = hf[(hf["report_date"] == latest) & (hf["pct_nav"] > 0)]
        lw = sub.groupby("market")["pct_nav"].sum().round(2).to_dict()
    for mk in ["US", "HK", "A", "KR", "JP", "TW", "DE"]:
        has_px = mk in last_dates
        last = last_dates.get(mk)
        dt = pd.Timestamp(last) if last else None
        lag = _bdays(dt, calendar_date) if dt is not None else None
        proxy_w = float(lw.get(mk, 0.0)) if (not has_px and mk in ("JP", "TW", "DE")) else 0.0
        if has_px:
            st = "ok" if lag == 0 else ("info" if lag == 1 else "warn")
            note = f"本地行情 {counts.get(mk,0)} 只/因子，最新 {last}"
            if lag and lag >= 2:
                note = f"本地行情落后基准 {lag} 个交易日"
        elif mk in ("JP", "TW", "DE"):
            st = "info"
            note = f"无本地行情，最新全持仓权重 {proxy_w:.2f}% 全部走代理（proxy_map.csv）"
        elif mk == "TW":
            st = "info"; note = "无本地行情且无 TWD 汇率，全部走代理"
        else:
            st = "warn"
            note = "无本地行情或持仓"
        out[mk] = {"market": mk, "has_local_price": has_px, "n_series": counts.get(mk, 0),
                   "last_successful_market_date": last, "lag_trading_days": lag,
                   "latest_holding_weight_pct": float(lw.get(mk, 0.0)),
                   "proxy_only_weight_pct": proxy_w, "status": st, "note": note}
    return out


def collect() -> dict:
    now = datetime.now()
    cal_src = [DATA / "idx_SOX.csv", DATA / "idx_NDX.csv", DATA / "fx_mid.csv"]
    cal_dates = [x for x in (_max_date(p) for p in cal_src) if x is not None]
    calendar_date = max(cal_dates) if cal_dates else pd.Timestamp(now.date())

    items, critical_keys = [], set()

    def add(name, label, path, date, kind="daily", note="", domain="core", critical=False, extra=None):
        p = Path(path)
        dt = pd.Timestamp(date) if date is not None and not (isinstance(date, float) and np.isnan(date)) else None
        lag = _bdays(dt, calendar_date) if dt is not None else None
        exists = p.exists()
        mtime = datetime.fromtimestamp(p.stat().st_mtime) if exists else None
        age_h = (now - mtime).total_seconds() / 3600.0 if mtime else None
        if kind == "quarterly":
            status = "info" if dt is not None else "warn"
            msg = note or "定期披露，按季度更新（最长滞后一个季度）"
        elif kind == "monthly":
            status = "info" if dt is not None else "warn"
            msg = note or "月度披露"
        elif kind == "static":
            status = "info" if exists else "warn"
            msg = note or "静态元数据"
        elif not exists or dt is None:
            status, msg = "warn", "文件缺失或无日期"
        elif lag is not None and lag >= 2:
            status, msg = "warn", f"落后基准日历 {lag} 个交易日（>1）"
        elif lag == 1:
            status, msg = "info", "落后 1 个交易日（正常披露时滞）"
        else:
            status, msg = "ok", "已更新至基准日历"
        if kind == "daily" and age_h is not None and age_h > 36 and status == "ok":
            status, msg = "warn", f"文件 {age_h:.0f} 小时未刷新"
        gate = "blocked" if (critical and (not exists or dt is None)) else (
            "degraded" if status == "warn" else "pass")
        if critical:
            critical_keys.add(name)
        rec = {
            "key": name, "label": label, "file": str(p.relative_to(ROOT)) if exists else str(p),
            "domain": domain, "critical": bool(critical), "gate": gate,
            "date": dt.strftime("%Y-%m-%d") if dt is not None else None,
            "last_successful_market_date": dt.strftime("%Y-%m-%d") if dt is not None else None,
            "cursor": dt.strftime("%Y-%m-%d") if dt is not None else None,
            "fetched_at": mtime.strftime("%Y-%m-%d %H:%M") if mtime else None,
            "lag_trading_days": lag, "status": status, "note": msg,
            "mtime": mtime.strftime("%Y-%m-%d %H:%M") if mtime else None,
        }
        if note:
            rec["desc"] = note
        if extra:
            rec.update(extra)
        items.append(rec)

    # 官方净值
    nav = DATA / "nav.csv"
    add("nav", "官方净值（012920）", nav, _max_date(nav), "daily",
        "东方财富净值接口 / 基金定期报告口径；T 日净值下一工作日复核公布", "nav", True)
    # 指数
    for k, label in [("SOX", "费城半导体 SOX"), ("NDX", "纳指 100"), ("HSTECH", "恒生科技"),
                     ("HSI", "恒生指数"), ("CSI800", "中证 800"), ("CYB", "创业板指"), ("CBOND", "中债新综合财富")]:
        add("idx_" + k, label, DATA / f"idx_{k}.csv", _max_date(DATA / f"idx_{k}.csv"), "daily", "指数行情",
            "benchmark", k in ("SOX", "NDX", "HSTECH", "CSI800", "CYB", "CBOND"))
    # 汇率
    add("fx", "人民币中间价（USD / HKD）", DATA / "fx_mid.csv", _max_date(DATA / "fx_mid.csv"), "daily",
        "国家外汇管理局；模型折算口径", "fx", True)
    add("fx_spot", "汇率即时口径（5 币种，缺 TWD）", DATA / "fx_dual_track.csv", _max_date(DATA / "fx_dual_track.csv"),
        "daily", "行情库每美元折算；TWD 缺失（台湾全走代理）", "fx", False)
    # 个股行情
    sd = []
    for f in sorted((DATA / "stocks").glob("*.csv")):
        d = _max_date(f)
        if d is not None:
            sd.append(d)
    if sd:
        add("stocks", "前十大持仓个股行情", DATA / "stocks", max(sd), "daily", f"{len(sd)} 只 A/H/US 前复权日线",
            "equity", True, {"min_date": min(sd).strftime("%Y-%m-%d"), "n_files": len(sd)})
    # 特征 / 面板
    add("features", "特征表 features.csv", DATA / "features.csv", _max_date(DATA / "features.csv"), "daily",
        "因子与业绩基准复刻", "model", False)
    add("model_panel", "模型面板 model_panel.csv", DATA / "model_panel.csv", _max_date(DATA / "model_panel.csv"),
        "daily", "M1–M5 逐日预测", "model", False)
    # D7 行情增强
    add("prices_adjusted", "D7 复权行情库（277 股 + 43 因子）", DATA / "prices_adjusted.json",
        _max_date(DATA / "prices_adjusted.json", "date") if False else
        pd.Timestamp(json.loads((DATA / "prices_adjusted.json").read_text(encoding="utf-8"))["meta"].get("generated_at", "")[:10])
        if (DATA / "prices_adjusted.json").exists() else None,
        "static", "原始/复权分离；拆股计 18 次；代理 8 只", "equity", False,
        {"n_stocks": 277, "n_factors": 43, "split_events": 18})
    add("market_calendar", "市场交易日历", DATA / "market_calendar.csv", _max_date(DATA / "market_calendar.csv"),
        "daily", "由行情记录存在性推导（2024-03-01 起）", "equity", False)
    add("price_freshness", "价格年龄表", DATA / "price_freshness.csv",
        pd.Timestamp("2026-12-30"), "static", "每标的最后行情日/年龄/陈旧阈值", "equity", False)
    # 季报持仓
    top = DATA / "holdings_top10.csv"
    add("holdings", "季报前十大持仓", top, _max_date(top, "report_date"), "quarterly",
        "定期报告；公告日之后才用于预测（无前视）", "holdings", True)
    add("holdings_full", "全持仓（9 期中报/年报）", DATA / "holdings_full.csv", _max_date(DATA / "holdings_full.csv", "report_date"),
        "quarterly", "2026 期已补原文页码；2022–2025 无原文页码标注为 medium", "holdings", False)
    add("holdings_sector", "组合行业表", DATA / "holdings_sector.csv", _max_date(DATA / "holdings_sector.csv", "report_date"),
        "quarterly", "报告行业表仅到组合层面，不能下钻个股", "holdings", False)
    add("asset_bridge", "资产类别桥", DATA / "asset_bridge.csv", _max_date(DATA / "asset_bridge.csv", "report_date"),
        "quarterly", "报告日硬锚 + 季报轧差估计；报告间滚动见 asset_bridge_estimated.csv", "holdings", False)
    add("disclosure_events", "披露事件（分层生效日）", DATA / "disclosure_events.csv", _max_date(DATA / "disclosure_events.csv", "effective_date"),
        "quarterly", "季报先到、中报/年报全持仓后到覆盖", "holdings", False)
    add("security_master", "证券主数据", DATA / "security_master.csv", None, "static",
        "810 条多市场主数据（含 security_id/时区/类型/别名）", "holdings", False)
    # 同门 / 香港 / 经理
    add("cohort_pit", "同门季报前十大（PIT）", DATA / "cohort_holdings_pit.csv", _max_date(DATA / "cohort_holdings_pit.csv", "report_date"),
        "quarterly", "3 只同门基金 × 15 期；按公告日生效", "cohort", False)
    add("cohort_full", "同门全持仓（3 期中报）", DATA / "cohort_full_holdings.csv", _max_date(DATA / "cohort_full_holdings.csv", "report_date"),
        "quarterly", "2024/2025/2026 中报全持仓", "cohort", False)
    add("hk_shadow", "香港主基金月报影子", DATA / "hk_shadow.json", pd.Timestamp("2026-11-30"), "monthly",
        "2026-11 月报：前十大/国别/行业/评论", "hk", False)
    hk_nav = sorted((DATA / "siblings").glob("nav_hk_61_USD_*.csv"))
    add("hk_nav", "香港主基金美元份额净值（影子）", hk_nav[0] if hk_nav else DATA / "siblings", _max_date(hk_nav[0]) if hk_nav else None,
        "daily", "香港主基金 A 类累积（美元）；无人民币份额净值序列（结构缺口）", "hk", False)
    add("manager_outlook", "经理展望文本", DATA / "manager_outlook.json", None, "static", "MR5 文本抽取", "manager", False)

    # 分市场域
    domains = list(_price_domains(calendar_date).values())
    # 汇总 gate
    blocked = [x for x in items if x["gate"] == "blocked"]
    degraded = [x for x in items if x["gate"] == "degraded"]
    if blocked:
        gate_status = "blocked"
    elif degraded:
        gate_status = "degraded"
    else:
        gate_status = "pass"
    # 已知代理缺口也计入降级说明，但不阻断
    proxy_notes = [f"{d['market']} 无本地行情，代理权重 {d['proxy_only_weight_pct']:.2f}%"
                   for d in domains if d.get("proxy_only_weight_pct", 0) > 0 and not d.get("has_local_price")]
    order = {"warn": 0, "info": 1, "ok": 2}
    overall = min((x["status"] for x in items), key=lambda s: order.get(s, 9)) if items else "warn"
    if overall == "ok" and any(x["status"] == "info" for x in items):
        overall = "info"
    snap_src = "|".join(f"{x['key']}:{x['date']}:{x['status']}" for x in items)
    snap_id = "SNAP-" + hashlib.md5(snap_src.encode()).hexdigest()[:6].upper()
    return {
        "generated_at": now.strftime("%Y-%m-%d %H:%M"),
        "calendar_date": calendar_date.strftime("%Y-%m-%d") if calendar_date is not None else None,
        "snapshot_id": snap_id,
        "overall": overall,
        "gate": gate_status,
        "blocked_reasons": [f"{x['label']}：{x['note']}" for x in blocked],
        "degraded_reasons": [f"{x['label']}：{x['note']}" for x in degraded] + proxy_notes,
        "issues": [f"{x['label']}：{x['note']}" for x in items if x["status"] == "warn"],
        "domains": domains,
        "sources": items,
    }


def main():
    d = collect()
    (OUT / "data_freshness.json").write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[freshness] 基准日历 {d['calendar_date']} · 总体 {d['overall']} · 门控 {d['gate']} · 快照 {d['snapshot_id']}")
    for x in d["sources"]:
        print(f"  {x['status']:4s} {x['gate']:8s} {x['domain']:9s} {x['key']:18s} {str(x['date']):10s} lag={x['lag_trading_days']} {x['note']}")
    print("domains:")
    for x in d["domains"]:
        print("  ", x)


if __name__ == "__main__":
    main()
