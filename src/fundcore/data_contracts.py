# -*- coding: utf-8 -*-
"""数据读入即校验（pandera DataFrameSchema）。

覆盖：fee_schedule（旧长表 + 新宽表，UTF-8 with BOM）、security_master、nav、model_panel
（legacy 012920 + V3 新基金两套 schema）。所有 loader 统一用 utf-8-sig 读入，BOM 不再污染列名。
校验失败抛 pandera.errors.SchemaError，错误信息包含缺失列/错误列名。
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

import pandas as pd
import pandera.pandas as pa
from pandera.errors import SchemaError, SchemaErrors


class DataContractError(ValueError):
    """读入数据不符合已注册 schema（错误信息包含文件与列名）。"""

# ---------------------------------------------------------------- 基础类型
_STR = pa.Column(str, nullable=True, coerce=False)
_NUM = pa.Column(float, nullable=True, coerce=True)
_DATE_STR = pa.Column(str, nullable=False, coerce=True)


def _check_yyyymmdd_series(s: pd.Series) -> bool:
    return s.dropna().astype(str).str.match(r"^\d{4}-\d{2}-\d{2}$").all()


def _base_cols(*names: str) -> dict:
    return {n: pa.Column(nullable=True) for n in names}


# ---------------------------------------------------------------- fee_schedule
FEE_LONG_SCHEMA = pa.DataFrameSchema(
    {
        "share_class": pa.Column(str, nullable=False),
        "share_codes": pa.Column(str, nullable=True),
        "fee_item": pa.Column(str, nullable=False),
        "annual_rate": pa.Column(float, nullable=False, checks=pa.Check.in_range(0, 0.2), coerce=True),
        "effective_from": pa.Column(str, nullable=False),
        "effective_to": pa.Column(str, nullable=True),
        "note": pa.Column(nullable=True),
    },
    strict=False,
    coerce=True,
    name="fee_schedule_long",
)

FEE_WIDE_SCHEMA = pa.DataFrameSchema(
    {
        "fund_code": pa.Column(str, nullable=False),
        "fee_annual": pa.Column(float, nullable=False, checks=pa.Check.in_range(0, 0.2), coerce=True),
        # 以下列在完整宽表中存在；允许最小契约（fund_code,fee_annual），存在时仍逐列校验
        "effective_from": pa.Column(str, nullable=True, required=False),
        "management_fee": pa.Column(float, nullable=True, checks=pa.Check.in_range(0, 0.2), coerce=True, required=False),
        "custody_fee": pa.Column(float, nullable=True, checks=pa.Check.in_range(0, 0.2), coerce=True, required=False),
        "sales_service_fee": pa.Column(float, nullable=True, checks=pa.Check.in_range(0, 0.2), coerce=True, required=False),
        "source": pa.Column(nullable=True, required=False),
    },
    strict=False,
    coerce=True,
    name="fee_schedule_wide",
)

# ---------------------------------------------------------------- security_master
SECURITY_MASTER_SCHEMA = pa.DataFrameSchema(
    {
        "security_id": pa.Column(str, nullable=False),
        "code": pa.Column(str, nullable=True),
        "market": pa.Column(str, nullable=False),
        "asset_type": pa.Column(str, nullable=True),
        "quote_key": pa.Column(str, nullable=True),
        "updated_at": pa.Column(nullable=True),
    },
    strict=False,
    unique=["security_id"],
    coerce=True,
    name="security_master",
)

# ---------------------------------------------------------------- nav
NAV_SCHEMA = pa.DataFrameSchema(
    {
        "date": pa.Column(str, nullable=False, checks=[pa.Check.str_matches(r"^\d{4}-\d{2}-\d{2}$")]),
        "nav": pa.Column(float, nullable=False, checks=pa.Check.gt(0), coerce=True),
        "pct_chg": pa.Column(float, nullable=True, coerce=True),
    },
    strict=False,
    unique=["date"],
    coerce=True,
    name="nav",
)

# ---------------------------------------------------------------- model_panel
# 012920 旧 panel 列（model_panel / model_g_panel 的前 14 列子集）
PANEL_LEGACY_SCHEMA = pa.DataFrameSchema(
    {
        "date": pa.Column(str, nullable=False, checks=[pa.Check.str_matches(r"^\d{4}-\d{2}-\d{2}$")]),
        "y": pa.Column(float, nullable=True, coerce=True),
        "m0_zero": pa.Column(float, nullable=True, coerce=True),
        "m1_bench": pa.Column(float, nullable=True, coerce=True),
        "m2_hold": pa.Column(float, nullable=True, coerce=True),
        "m3_factor": pa.Column(float, nullable=True, coerce=True),
        "m4_aug": pa.Column(float, nullable=True, coerce=True),
        "m5_ensemble": pa.Column(float, nullable=True, coerce=True),
    },
    strict=False,
    unique=["date"],
    coerce=True,
    name="model_panel_legacy",
)

# V3 新基金 panel 列
PANEL_V3_SCHEMA = pa.DataFrameSchema(
    {
        "date": pa.Column(str, nullable=False, checks=[pa.Check.str_matches(r"^\d{4}-\d{2}-\d{2}$")]),
        "d0": pa.Column(nullable=True),
        "nav": pa.Column(float, nullable=True, coerce=True),
        "ret_pct": pa.Column(float, nullable=True, coerce=True),
        "core_ret": pa.Column(float, nullable=True, coerce=True),
        "g3_pct": pa.Column(float, nullable=True, coerce=True),
        "g4_pct": pa.Column(float, nullable=True, coerce=True),
        "g5_pct": pa.Column(float, nullable=True, coerce=True),
        "pred_main_pct": pa.Column(float, nullable=True, coerce=True),
        "m3_pct": pa.Column(float, nullable=True, coerce=True),
        "m5_pct": pa.Column(float, nullable=True, coerce=True),
    },
    strict=False,
    unique=["date"],
    coerce=True,
    name="model_panel_v3",
)

# 012920 的 model_g_panel（15 列旧结构）
PANEL_LEGACY_G_SCHEMA = pa.DataFrameSchema(
    {
        "date": pa.Column(str, nullable=False, checks=[pa.Check.str_matches(r"^\d{4}-\d{2}-\d{2}$")]),
        "y": pa.Column(float, nullable=True, coerce=True),
        "core": pa.Column(float, nullable=True, coerce=True),
        "g3_core": pa.Column(float, nullable=True, coerce=True),
        "g4_calib": pa.Column(float, nullable=True, coerce=True),
        "g5_ridge": pa.Column(float, nullable=True, coerce=True),
    },
    strict=False,
    unique=["date"],
    coerce=True,
    name="model_g_panel_legacy",
)

PANEL_SCHEMAS = {
    "legacy": PANEL_LEGACY_SCHEMA,
    "legacy_g": PANEL_LEGACY_G_SCHEMA,
    "v3": PANEL_V3_SCHEMA,
}


def _raise_schema_error_message(exc: Exception, path: Path) -> str:
    msg = str(exc)
    return f"{path}: {msg}"


def load_fee_schedule(path: Path | str) -> pd.DataFrame:
    """读取并校验 fee_schedule；BOM 用 utf-8-sig 根治；自动识别长/宽两套 schema。"""
    p = Path(path)
    df = pd.read_csv(p, encoding="utf-8-sig")
    cols = set(df.columns)
    if "fee_item" in cols and "annual_rate" in cols:
        schema, kind = FEE_LONG_SCHEMA, "long"
    elif "fee_annual" in cols and "fund_code" in cols:
        schema, kind = FEE_WIDE_SCHEMA, "wide"
    elif "fee_item" in cols:
        schema, kind = FEE_LONG_SCHEMA, "long"
    elif "fee_annual" in cols or "fund_code" in cols:
        schema, kind = FEE_WIDE_SCHEMA, "wide"
    else:
        raise DataContractError(
            f"fee_schedule schema error ({p}): 无法识别列集合 {sorted(cols)}，"
            "需包含 [share_class, fee_item, annual_rate] 或 [fund_code, fee_annual, ...]"
        )
    if len(df) == 0:
        raise SchemaError(f"fee_schedule schema error ({p}): empty dataframe")
    try:
        return schema.validate(df, lazy=False)
    except (SchemaError, SchemaErrors) as exc:
        raise DataContractError(_raise_schema_error_message(exc, p)) from exc


def load_security_master(path: Path | str) -> pd.DataFrame:
    p = Path(path)
    df = pd.read_csv(p, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    if len(df) == 0:
        raise SchemaError(f"security_master schema error ({p}): empty dataframe")
    try:
        return SECURITY_MASTER_SCHEMA.validate(df, lazy=False)
    except (SchemaError, SchemaErrors) as exc:
        raise DataContractError(_raise_schema_error_message(exc, p)) from exc


def load_nav(path: Path | str, parse_dates: bool = False) -> pd.DataFrame:
    p = Path(path)
    df = pd.read_csv(p, encoding="utf-8-sig", dtype={"date": str})
    if len(df) == 0:
        raise SchemaError(f"nav schema error ({p}): empty dataframe")
    try:
        out = NAV_SCHEMA.validate(df, lazy=False)
    except (SchemaError, SchemaErrors) as exc:
        raise DataContractError(_raise_schema_error_message(exc, p)) from exc
    if parse_dates:
        out = out.copy()
        out["date"] = pd.to_datetime(out["date"])
    return out


def panel_schema_name(df: pd.DataFrame) -> str:
    cols = set(df.columns)
    if "g4_calib" in cols or "g3_core" in cols or "g5_ridge" in cols:
        return "legacy_g"
    if "m0_zero" in cols or "m1_bench" in cols or "m5_ensemble" in cols:
        return "legacy"
    if "ret_pct" in cols or "g4_pct" in cols or "pred_main_pct" in cols:
        return "v3"
    return "unknown"


def load_model_panel(path: Path | str, parse_dates: bool = False) -> pd.DataFrame:
    p = Path(path)
    df = pd.read_csv(p, encoding="utf-8-sig", dtype={"date": str})
    if len(df) == 0:
        raise SchemaError(f"model_panel schema error ({p}): empty dataframe")
    kind = panel_schema_name(df)
    if kind == "unknown":
        raise DataContractError(
            f"model_panel schema error ({p}): 无法识别 panel schema，列={sorted(df.columns)[:12]}"
        )
    schema = PANEL_SCHEMAS[kind]
    try:
        out = schema.validate(df, lazy=False)
    except (SchemaError, SchemaErrors) as exc:
        raise DataContractError(_raise_schema_error_message(exc, p)) from exc
    if parse_dates:
        out = out.copy()
        out["date"] = pd.to_datetime(out["date"])
    return out


__all__ = [
    "FEE_LONG_SCHEMA", "FEE_WIDE_SCHEMA", "SECURITY_MASTER_SCHEMA", "NAV_SCHEMA",
    "PANEL_LEGACY_SCHEMA", "PANEL_LEGACY_G_SCHEMA", "PANEL_V3_SCHEMA", "PANEL_SCHEMAS", "DataContractError",
    "load_fee_schedule", "load_security_master", "load_nav", "load_model_panel",
]
