# -*- coding: utf-8 -*-
"""fundcore — 多基金共享内核（路径、注册表、数据接入、影子模型、观测台数据包）。"""
from .paths import ROOT, COMMON_DATA, FUNDS_DATA, COMMON_OUT, FUNDS_OUT, FUNDS_CONFIG
from .registry import FundRegistry, FundContext, get_registry

__all__ = ["ROOT", "COMMON_DATA", "FUNDS_DATA", "COMMON_OUT", "FUNDS_OUT",
           "FUNDS_CONFIG", "FundRegistry", "FundContext", "get_registry"]
