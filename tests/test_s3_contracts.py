# -*- coding: utf-8 -*-
"""S3-02：pydantic payload 契约 + pandera 数据读入契约。"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from fundcore.contracts import ConsolePayload, assert_valid, validate_console_payload  # noqa: E402
from fundcore.data_contracts import (  # noqa: E402
    DataContractError, load_fee_schedule, load_model_panel, load_nav, load_security_master,
)
from fundcore.payload.v1_builder import build_v1_payload  # noqa: E402
from fundcore.console_adapter import build_all_console_data  # noqa: E402


class TestPayloadContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payloads = build_all_console_data(codes=["539002", "002891"])
        cls.legacy = json.loads((ROOT / "site" / "site_data.json").read_text(encoding="utf-8"))

    def test_all_three_payloads_validate_strictly(self):
        for code in ("539002", "002891"):
            v1 = build_v1_payload(code, self.payloads[code])
            model = assert_valid(v1)
            self.assertIsInstance(model, ConsolePayload)
        v1 = build_v1_payload("012920", self.legacy, None)
        self.assertIsInstance(assert_valid(v1), ConsolePayload)
        self.assertEqual(validate_console_payload(v1), [])

    def test_bad_payload_raises_validation_error_with_field_path(self):
        v1 = build_v1_payload("539002", self.payloads["539002"])
        broken = json.loads(json.dumps(v1))
        broken["realtime"]["today_live"]["status"] = "bogus"
        with self.assertRaises(ValidationError) as cm:
            assert_valid(broken)
        locs = [".".join(str(x) for x in e["loc"]) for e in cm.exception.errors()]
        self.assertIn("realtime.today_live.status", locs)
        errs = validate_console_payload(broken)
        self.assertTrue(any("realtime.today_live.status" in e for e in errs))
        # 顶层缺 key
        broken2 = json.loads(json.dumps(v1))
        broken2.pop("manager")
        with self.assertRaises(ValidationError) as cm2:
            assert_valid(broken2)
        self.assertTrue(any(e["loc"] == ("manager",) for e in cm2.exception.errors()))


class TestDataContracts(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="s3_dc_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_fee_schedule_both_schemas_and_bom(self):
        long_p = ROOT / "data" / "funds" / "012920" / "fee_schedule.csv"
        wide_p = ROOT / "data" / "funds" / "539002" / "fee_schedule.csv"
        dl = load_fee_schedule(long_p)
        dw = load_fee_schedule(wide_p)
        self.assertIn("annual_rate", dl.columns)
        self.assertIn("fee_annual", dw.columns)
        self.assertFalse(str(dw.columns[0]).startswith("\ufeff"))
        # 宽表 BOM 文件复制后删列 → 错误包含列名
        p = self.tmp / "fee_bad.csv"
        shutil.copy(wide_p, p)
        df = pd.read_csv(p, encoding="utf-8-sig")
        df.drop(columns=["fund_code"]).to_csv(p, index=False, encoding="utf-8-sig")
        with self.assertRaises(DataContractError) as cm:
            load_fee_schedule(p)
        self.assertIn("fund_code", str(cm.exception))
        # 长表删 annual_rate
        p2 = self.tmp / "fee_long_bad.csv"
        df2 = pd.read_csv(long_p, encoding="utf-8-sig")
        df2.drop(columns=["annual_rate"]).to_csv(p2, index=False)
        with self.assertRaises(DataContractError) as cm2:
            load_fee_schedule(p2)
        self.assertIn("annual_rate", str(cm2.exception))

    def test_nav_security_panel_validation(self):
        nav = load_nav(ROOT / "data" / "funds" / "539002" / "nav.csv")
        self.assertGreater(len(nav), 1000)
        bad_nav = self.tmp / "nav_bad.csv"
        df = pd.DataFrame({"date": ["2027-01-01", "2027-01-01"], "nav": [-1.0, 2.0], "pct_chg": [0.0, 0.0]})
        df.to_csv(bad_nav, index=False)
        with self.assertRaises(DataContractError):
            load_nav(bad_nav)
        sm = load_security_master(ROOT / "data" / "common" / "security_master.csv")
        self.assertGreater(len(sm), 1000)
        for f in ("data/funds/012920/model_panel.csv", "data/funds/012920/model_g_panel.csv",
                  "data/funds/539002/model_panel.csv", "data/funds/002891/model_panel.csv"):
            panel = load_model_panel(ROOT / f)
            self.assertGreater(len(panel), 100)
        bad_panel = self.tmp / "panel_bad.csv"
        pd.DataFrame({"date": ["2027-01-01"], "ret_pct": [0.1]}).to_csv(bad_panel, index=False)
        with self.assertRaises(DataContractError) as cm:
            load_model_panel(bad_panel)
        self.assertIn("not in dataframe", str(cm.exception))
        self.assertIn("column", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
