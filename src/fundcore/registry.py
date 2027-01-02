# -*- coding: utf-8 -*-
"""产品注册表：扫描 funds/<code>/product.json，给每条管线提供 FundContext。"""
from __future__ import annotations

import logging
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from .paths import ROOT, COMMON_DATA, COMMON_OUT, FUNDS_CONFIG, FUNDS_DATA, FUNDS_OUT, fund_config_dir, fund_data_dir, fund_output_dir
LOG = logging.getLogger(__name__)


class RegistryError(RuntimeError):
    """产品注册表配置错误。"""


@dataclass(frozen=True)
class FundContext:
    code: str
    spec: dict
    root: Path = ROOT

    @property
    def name(self) -> str:
        return str(self.spec.get("name", self.code))

    @property
    def short_name(self) -> str:
        return str(self.spec.get("short_name", self.name))

    @property
    def config_dir(self) -> Path:
        return fund_config_dir(self.code)

    @property
    def data_dir(self) -> Path:
        return fund_data_dir(self.code)

    @property
    def output_dir(self) -> Path:
        return fund_output_dir(self.code)

    @property
    def model_dir(self) -> Path:
        return self.data_dir / "model"

    @property
    def common_data(self) -> Path:
        return COMMON_DATA

    @property
    def common_out(self) -> Path:
        return COMMON_OUT

    def path(self, *parts: str) -> Path:
        return self.data_dir.joinpath(*parts)

    def out(self, *parts: str) -> Path:
        return self.output_dir.joinpath(*parts)

    def ensure_dirs(self) -> None:
        for p in (self.data_dir, self.model_dir, self.output_dir, self.output_dir / "realtime", self.common_data, self.common_out):
            p.mkdir(parents=True, exist_ok=True)


def _load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
        raise RegistryError(f"读取产品配置失败 {path}: {e}") from e


def _validate(spec: dict, path: Path) -> None:
    missing = [k for k in ("code", "name", "markets") if not spec.get(k)]
    if missing:
        raise RegistryError(f"{path} 缺少必需字段: {missing}")
    if str(spec["code"]) != path.parent.name:
        raise RegistryError(f"{path} code={spec['code']} 与目录名不一致")


class FundRegistry:
    def __init__(self, root: Optional[Path] = None):
        self.root = Path(root) if root else ROOT
        self._funds: Dict[str, FundContext] = {}
        self.reload()

    def reload(self) -> None:
        self._funds = {}
        base = self.root / "funds"
        if not base.exists():
            return
        for p in sorted(base.glob("*/product.json")):
            spec = _load_json(p)
            _validate(spec, p)
            self._funds[str(spec["code"])] = FundContext(code=str(spec["code"]), spec=spec, root=self.root)

    def codes(self) -> List[str]:
        return list(self._funds.keys())

    def values(self) -> List[FundContext]:
        return sorted(self._funds.values(), key=lambda x: (int(x.spec.get("ui", {}).get("order", 99)), x.code))

    def get(self, code: str) -> FundContext:
        code = str(code)
        if code not in self._funds:
            raise RegistryError(f"未注册基金: {code}; 已注册: {self.codes()}")
        return self._funds[code]

    def __contains__(self, code: str) -> bool:
        return str(code) in self._funds

    def __iter__(self) -> Iterable[FundContext]:
        return iter(self.values())


def get_registry(root: Optional[Path] = None) -> FundRegistry:
    return FundRegistry(root=root)