#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成主推模型健康度检查（只读）：PYTHONPATH=src python3 scripts/model_health.py"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from fundcore.model_health import write_model_health  # noqa: E402

if __name__ == "__main__":
    ws = write_model_health()
    print(json.dumps({c: json.loads(p.read_text(encoding="utf-8"))["status"] for c, p in ws.items()}, ensure_ascii=False))
