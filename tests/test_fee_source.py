# -*- coding: utf-8 -*-
"""S1-06：费率单源与 lockbox 一致性。"""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from fundcore.model_engine import FEE_FALLBACK, fee_annual
from fundcore.registry import get_registry

ROOT = Path(__file__).resolve().parents[1]


class TestFeeSource(unittest.TestCase):
    def test_three_funds_match_lockbox(self):
        for ctx in get_registry().values():
            val, src = fee_annual(ctx)
            lock = json.loads((ROOT / "data" / "funds" / ctx.code / "lockbox.json").read_text(encoding="utf-8"))
            self.assertEqual(src, "fee_schedule", ctx.code)
            self.assertAlmostEqual(val, float(lock["frozen_params"]["fee_annual"]), places=12)

    def test_mock_fee_schedule_0015(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "fee_schedule.csv"
            p.write_text("fund_code,fee_annual\nMOCK,0.015\n", encoding="utf-8-sig")
            ctx = SimpleNamespace(data_dir=Path(td), code="MOCK")
            self.assertEqual(fee_annual(ctx), (0.015, "fee_schedule"))

    def test_long_format_012920_a_class_sum(self):
        val, src = fee_annual(SimpleNamespace(data_dir=ROOT / "data" / "funds" / "012920", code="012920"))
        self.assertEqual(src, "fee_schedule")
        self.assertAlmostEqual(val, 0.014, places=10)

    def test_fallback_when_missing(self):
        with tempfile.TemporaryDirectory() as td:
            ctx = SimpleNamespace(data_dir=Path(td), code="MOCK")
            self.assertEqual(fee_annual(ctx), (FEE_FALLBACK, "fallback"))


if __name__ == "__main__":
    unittest.main()
