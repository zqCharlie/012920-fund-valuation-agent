# -*- coding: utf-8 -*-
"""统一路径解析：公共数据与产品级数据物理隔离，旧顶层路径由迁移脚本保留兼容链接。"""
from __future__ import annotations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMMON_DATA = ROOT / "data" / "common"
FUNDS_DATA = ROOT / "data" / "funds"
COMMON_OUT = ROOT / "output" / "common"
FUNDS_OUT = ROOT / "output" / "funds"
FUNDS_CONFIG = ROOT / "funds"


def fund_data_dir(code: str) -> Path:
    return FUNDS_DATA / str(code)


def fund_output_dir(code: str) -> Path:
    return FUNDS_OUT / str(code)


def fund_config_dir(code: str) -> Path:
    return FUNDS_CONFIG / str(code)
