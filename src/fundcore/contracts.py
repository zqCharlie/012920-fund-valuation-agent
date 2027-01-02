# -*- coding: utf-8 -*-
"""console_payload.v1 / block 状态校验。"""
from __future__ import annotations
import json
from pathlib import Path
from typing import Any, Dict, List

SCHEMA_PATH = Path(__file__).resolve().parent / "payload" / "schemas" / "console_payload.v1.json"
REQUIRED = ["schema_version", "fund", "meta", "overview", "realtime", "backtest", "adjust",
            "fund_detail", "rules", "manager", "governance", "quality"]
STATUS_ENUM = {"not_configured", "not_applicable", "pending", "partial", "available"}


def validate_console_payload(payload: Dict[str, Any], strict_blocks: bool = True) -> List[str]:
    errs: List[str] = []
    if not isinstance(payload, dict):
        return ["payload is not an object"]
    for k in REQUIRED:
        if k not in payload:
            errs.append(f"missing required top-level key: {k}")
    if payload.get("schema_version") != "console_payload.v1":
        errs.append("schema_version must be console_payload.v1")
    # 基本类型检查
    for k in ("fund", "meta", "overview", "realtime", "backtest", "adjust", "fund_detail",
              "rules", "manager", "governance", "quality"):
        if k in payload and not isinstance(payload.get(k), dict):
            errs.append(f"{k} must be object")
    fund = payload.get("fund") or {}
    for fk in ("code", "name", "share_classes", "inception_date", "company", "managers"):
        if fk not in fund:
            errs.append(f"fund missing {fk}")
    if not isinstance(fund.get("share_classes", []), list):
        errs.append("fund.share_classes must be list")
    meta = payload.get("meta") or {}
    for mk in ("champion", "sample", "capabilities"):
        if mk not in meta:
            errs.append(f"meta missing {mk}")
    sample = meta.get("sample") or {}
    pub = sample.get("public") or {}
    for sk in ("start", "end", "n"):
        if sk not in pub:
            errs.append(f"meta.sample.public missing {sk}")
    rt = payload.get("realtime") or {}
    if strict_blocks:
        for name in ("today_live", "prev_close"):
            b = rt.get(name)
            if not isinstance(b, dict):
                errs.append(f"realtime.{name} must be block object")
                continue
            if "available" not in b or "status" not in b:
                errs.append(f"realtime.{name} missing available/status")
            if b.get("status") not in STATUS_ENUM:
                errs.append(f"realtime.{name}.status invalid: {b.get('status')}")
    for k in ("overview", "backtest", "adjust", "fund_detail", "rules", "manager", "governance", "quality"):
        if k in payload and not isinstance(payload.get(k), dict):
            errs.append(f"{k} must be object")
    return errs


def assert_valid(payload: Dict[str, Any]) -> None:
    errs = validate_console_payload(payload)
    if errs:
        raise ValueError("console_payload.v1 validation failed: " + "; ".join(errs))
