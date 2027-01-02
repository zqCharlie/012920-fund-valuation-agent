# -*- coding: utf-8 -*-
"""引擎适配器：上层只依赖统一接口，不直接识别 legacy/v3 实现。"""
from .legacy_012920 import Legacy012920Adapter
from .v3_fund import V3FundAdapter

__all__ = ["Legacy012920Adapter", "V3FundAdapter"]
