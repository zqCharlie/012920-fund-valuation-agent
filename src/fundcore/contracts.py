# -*- coding: utf-8 -*-
"""console_payload.v1 运行时契约（pydantic v2）。

- 运行时以本模块的 ConsolePayload 为准；payload/schemas/console_payload.v1.json
  仅保留为文档/外部消费用途。
- 校验失败抛出 pydantic.ValidationError，并给出字段路径（如 realtime.today_live.status）。
"""
from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

STATUS_ENUM = {"not_configured", "not_applicable", "pending", "partial", "available"}
REQUIRED = ["schema_version", "fund", "meta", "overview", "realtime", "backtest", "adjust",
            "fund_detail", "rules", "manager", "governance", "quality"]


class _OpenModel(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True)


class FundModel(_OpenModel):
    code: str = Field(min_length=1)
    name: str
    share_classes: List[Any]
    inception_date: str
    company: str
    managers: List[Any]


class SamplePublic(_OpenModel):
    start: Optional[str] = None
    end: Optional[str] = None
    n: Optional[int] = None


class MetaSample(_OpenModel):
    public: SamplePublic


class MetaModel(_OpenModel):
    champion: str = Field(min_length=1)
    sample: MetaSample
    capabilities: Dict[str, Any]


class BlockModel(_OpenModel):
    available: bool
    status: Literal["not_configured", "not_applicable", "pending", "partial", "available"]
    reason: Optional[str] = None
    data: Any = None


class RealtimeModel(_OpenModel):
    today_live: BlockModel
    prev_close: BlockModel
    ledger: Any
    eod_history: List[Any]


class OverviewModel(_OpenModel):
    hero: Any
    metrics: Any
    model_rows: Any
    series: Any
    recent: Any


class BacktestModel(_OpenModel):
    windows: Any
    models: Any
    metric_names: Any
    sample: Any


class AdjustModel(_OpenModel):
    weights: Any
    betas: Any
    experts: Any
    governance: Any
    alerts: Any
    weekly: Any


class FundDetailModel(_OpenModel):
    profile: Any
    quarters: Any
    alloc: Any
    holdings: Any
    events: Any
    sources: Any


class RulesModel(_OpenModel):
    pipeline: Any
    formulas: Any
    factor_sources: Any
    regulatory: Any
    limitations: Any
    reproduce: Any


class ManagerModel(_OpenModel):
    managers: Any
    tabs: Any
    manifest: Any


class GovernanceModel(_OpenModel):
    model_registry: Any
    lockbox: Any


class QualityModel(_OpenModel):
    blocks: List[Any]
    gate: Any
    reasons: Any
    # 其余质量指标（method_version/input_hash/positions_weight_pct 等）由 extra=allow 保留


class ConsolePayload(_OpenModel):
    schema_version: Literal["console_payload.v1"]
    fund: FundModel
    meta: MetaModel
    overview: OverviewModel
    realtime: RealtimeModel
    backtest: BacktestModel
    adjust: AdjustModel
    fund_detail: FundDetailModel
    rules: RulesModel
    manager: ManagerModel
    governance: GovernanceModel
    quality: QualityModel


def _format_errors(exc: ValidationError) -> List[str]:
    out: List[str] = []
    for e in exc.errors():
        loc = ".".join(str(x) for x in e.get("loc", ())) or "payload"
        out.append(f"{loc}: {e.get('msg', 'invalid')}")
    return out


def validate_console_payload(payload: Dict[str, Any], strict_blocks: bool = True) -> List[str]:
    """兼容旧接口：返回错误文本列表；校验核心由 ConsolePayload 执行。"""
    try:
        model = ConsolePayload.model_validate(payload)
    except ValidationError as exc:
        errs = _format_errors(exc)
        if not strict_blocks:
            errs = [e for e in errs if not e.startswith("realtime.today_live") and not e.startswith("realtime.prev_close")]
        return errs
    if not strict_blocks:
        # 非严格模式下补齐 block 检查语义：仍返回空，宽松调用方自行处理缺省块
        return []
    return []


def assert_valid(payload: Dict[str, Any]) -> ConsolePayload:
    """运行时严格校验：坏 payload 直接抛出 pydantic.ValidationError（带字段 loc）。"""
    return ConsolePayload.model_validate(payload)


def validate_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """返回规范化后的 payload dict（便于调用方读取默认值）。"""
    return assert_valid(payload).model_dump(mode="python")
