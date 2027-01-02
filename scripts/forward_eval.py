#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S1-07 预注册「前瞻 60 日」评估（只读台账与既有评估产物，不训练、不换模型）。

用法：
    python3 scripts/forward_eval.py                # 输出 JSON 到 stdout；满 60 日自动写 output/forward_eval_<date>.json
    python3 scripts/forward_eval.py --code 539002  # 单基金
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

BJ = timezone(timedelta(hours=8))
FUNDS = ("012920", "539002", "002891")
DEFAULT_PROTOCOL = ROOT / "config" / "eval_protocol.json"
MULTIPLIER = 1.25


def _load_protocol(path: Path) -> dict:
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        d = {}
    pros = d.get("prospective") or {}
    return {"start": str(pros.get("start") or "2027-01-04"),
            "min_n": int(pros.get("min_n") or 60)}


def _num(v):
    try:
        if v is None or v == "":
            return None
        x = float(v)
        return x if math.isfinite(x) else None
    except Exception:
        return None


def _evidence(row: dict) -> str:
    v = str(row.get("evidence") or row.get("record_kind") or "").strip()
    if v in ("replay", "shadow", "live_freeze"):
        return v
    src = str(row.get("source") or "").strip()
    if src == "replay":
        return "replay"
    if src == "live":
        return "live_freeze" if str(row.get("valuation_date") or "")[:10] >= "2026-12-31" else "shadow"
    return "shadow"


def load_live_freeze_rows(code: str, root: Path = ROOT) -> list:
    p = Path(root) / "output" / "funds" / code / "predictions_ledger.csv"
    if not p.exists():
        return []
    with p.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    out = [r for r in rows if _evidence(r) == "live_freeze"]
    out.sort(key=lambda r: str(r.get("valuation_date") or ""))
    return out


def _walk_forward_mae(code: str, root: Path = ROOT):
    for fn in (f"eval_protocol_{code}.json",):
        p = Path(root) / "output" / fn
        if p.exists():
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                v = (d.get("ranking") or {}).get("champion_mae")
                if v is not None:
                    return float(v), "eval_protocol.ranking.champion_mae"
            except Exception:
                pass
    return None, None


def evaluate_fund(code: str, root: Path = ROOT, protocol: dict | None = None) -> dict:
    protocol = protocol or _load_protocol(DEFAULT_PROTOCOL)
    start = protocol["start"]; min_n = protocol["min_n"]
    rows = load_live_freeze_rows(code, root)
    in_protocol = [r for r in rows if str(r.get("valuation_date") or "")[:10] >= start]
    labeled = [r for r in in_protocol if str(r.get("status") or "") == "backfilled" and _num(r.get("actual_ret_pct")) is not None]
    base = {"fund_code": code, "protocol_start": start, "min_n": min_n,
            "n": len(rows), "n_in_protocol": len(in_protocol), "n_labeled": len(labeled),
            "live_start": (str(rows[0].get("valuation_date") or "")[:10] if rows else None)}
    if len(labeled) < min_n or len(in_protocol) < min_n:
        return {**base, "status": "insufficient_sample",
                "note": "前瞻样本不足 min_n，不计算 MAE/显著性，不用历史回放数字凑报告"}
    errs, preds, acts, cov80, cov95 = [], [], [], [], []
    for r in labeled:
        pred = _num(r.get("pred_main")); act = _num(r.get("actual_ret_pct"))
        err = pred - act
        errs.append(err); preds.append(pred); acts.append(act)
        lo80, hi80 = _num(r.get("main_lo80")), _num(r.get("main_hi80"))
        lo95, hi95 = _num(r.get("main_lo95")), _num(r.get("main_hi95"))
        cov80.append(1.0 if (lo80 is not None and hi80 is not None and lo80 <= act <= hi80) else 0.0)
        cov95.append(1.0 if (lo95 is not None and hi95 is not None and lo95 <= act <= hi95) else 0.0)
    n = len(errs)
    mae = sum(abs(x) for x in errs) / n
    bias = sum(errs) / n
    wf_mae, wf_src = _walk_forward_mae(code, root)
    ratio = (mae / wf_mae) if (wf_mae and wf_mae > 0) else None
    trigger = bool(ratio is not None and ratio > MULTIPLIER)
    return {**base, "status": "complete", "n": len(rows), "n_in_protocol": len(in_protocol), "n_labeled": n,
            "mae": round(mae, 4), "bias": round(bias, 4),
            "coverage": {"0.8": round(sum(cov80) / n, 4), "0.95": round(sum(cov95) / n, 4)},
            "walk_forward_mae": wf_mae, "walk_forward_source": wf_src,
            "mae_ratio_vs_walk_forward": round(ratio, 4) if ratio is not None else None,
            "trigger_rule": f"prospective_mae > walk_forward_mae * {MULTIPLIER} -> model_review",
            "trigger_model_review": trigger,
            "action": "model_review" if trigger else "monitor",
            "note": "触发仅进入模型复核流程，不自动换模型、不改 lockbox 冻结参数"}


def build_report(root: Path = ROOT, codes=None, protocol_path: Path = DEFAULT_PROTOCOL,
                 now: datetime | None = None) -> dict:
    now = now or datetime.now(tz=BJ)
    protocol = _load_protocol(protocol_path)
    codes = list(codes or FUNDS)
    funds = {c: evaluate_fund(c, root, protocol) for c in codes}
    complete = any(v.get("status") == "complete" for v in funds.values())
    total_n = sum(int(v.get("n") or 0) for v in funds.values())
    if not complete:
        return {"schema": "forward_eval.v1", "generated_at": now.isoformat(timespec="seconds"),
                "status": "insufficient_sample", "n": total_n,
                "n_in_protocol": sum(int(v.get("n_in_protocol") or 0) for v in funds.values()),
                "n_labeled": sum(int(v.get("n_labeled") or 0) for v in funds.values()),
                "protocol_start": protocol["start"], "min_n": protocol["min_n"],
                "funds": funds, "note": "统一状态：样本不足；各基金分项见 funds"}
    return {"schema": "forward_eval.v1", "generated_at": now.isoformat(timespec="seconds"),
            "status": "complete", "n": total_n,
            "protocol_start": protocol["start"], "min_n": protocol["min_n"],
            "trigger_rule": f"prospective_mae > walk_forward_mae * {MULTIPLIER}",
            "funds": funds}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="预注册前瞻 60 日评估")
    ap.add_argument("--code", action="append", default=None, help="基金代码，可重复；默认三只")
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--no-write", action="store_true")
    args = ap.parse_args(argv)
    root = Path(args.root)
    rep = build_report(root, codes=args.code)
    if rep.get("status") == "complete" and not args.no_write:
        dates = [str(r.get("valuation_date") or "")[:10] for c in rep.get("funds", {}) for r in []]
        tag = datetime.now(tz=BJ).strftime("%Y%m%d")
        outp = root / "output" / f"forward_eval_{tag}.json"
        outp.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
