# -*- coding: utf-8 -*-
"""行情源兜底测试：新浪 403 时由腾讯补齐缺失报价，且不覆盖已成功的新浪报价。"""
import sys
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from zoneinfo import ZoneInfo

import requests

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import realtime_quotes as RQ  # noqa: E402

BJ = ZoneInfo("Asia/Shanghai")


def _fields(n, **kw):
    arr = ["0"] * n
    for k, v in kw.items():
        arr[int(k[1:])] = str(v)
    return arr


class TestTencentFallback(unittest.TestCase):
    now = datetime(2027, 1, 1, 16, 50, tzinfo=BJ)

    def test_symbol_mapping(self):
        self.assertEqual(RQ.tencent_symbol_for_sina("gb_nvda"), "usNVDA")
        self.assertEqual(RQ.tencent_symbol_for_sina("rt_hk00100"), "hk00100")
        self.assertEqual(RQ.tencent_symbol_for_sina("rt_hkHSI"), "hkHSI")
        self.assertEqual(RQ.tencent_symbol_for_sina("sh600183"), "sh600183")
        self.assertEqual(RQ.tencent_symbol_for_sina("fx_susdcny"), "whUSDCNY")
        self.assertEqual(RQ.tencent_symbol_for_sina("fx_susdhkd"), "whUSDHKD")
        self.assertEqual(RQ.tencent_symbol_for_sina("hf_ES"), "hf_ES")

    def test_parse_tencent_us(self):
        f = _fields(40, f0=200, f1="台积电", f3=339.09, f4=341.38, f5=341.83,
                    f30="2026-12-31 16:00:01", f33=343.03, f34=336.67)
        q = RQ.parse_tencent_quote("US:TSM", "gb_tsm", f, self.now)
        self.assertEqual(q["source"], "tencent")
        self.assertEqual(q["trade_date"], "2026-12-31")
        self.assertAlmostEqual(q["price"], 339.09)
        self.assertAlmostEqual(q["prev_close"], 341.38)
        self.assertEqual(q["quote_time"].tzinfo, RQ.US_TZ)

    def test_parse_tencent_a_hk_fx_futures(self):
        fa = _fields(40, f1="生益科技", f3=56.31, f4=55.63, f5=55.22,
                     f30="20261231150000", f33=56.37, f34=54.93)
        a = RQ.parse_tencent_quote("CH:600183", "sh600183", fa, self.now)
        self.assertEqual(a["market"], "CH")
        self.assertEqual(a["trade_date"], "2026-12-31")
        self.assertAlmostEqual(a["price"], 56.31)

        fh = _fields(40, f1="腾讯控股", f3=350.6, f4=352.8, f5=350.0,
                     f30="2026/12/31 11:59:59", f33=354.4, f34=346.4)
        h = RQ.parse_tencent_quote("HK:700", "rt_hk00700", fh, self.now)
        self.assertEqual(h["market"], "HK")
        self.assertEqual(h["trade_date"], "2026-12-31")
        self.assertAlmostEqual(h["price"], 350.6)

        ffx = _fields(22, f1="美元人民币", f2="USDCNY", f3=6.6650, f5="20270101030457",
                      f6=6.6620, f13=0.05, f21="2026-12-31")
        fx = RQ.parse_tencent_quote("USDCNY", "fx_susdcny", ffx, self.now)
        self.assertEqual(fx["market"], "FX")
        self.assertAlmostEqual(fx["price"], 6.665)
        self.assertEqual(fx["trade_date"], "2026-12-31")

        hf = "7303.28,-1.19,7305.75,7306.25,7393.50,7272.00,05:59:58,7391.50,7387.75,0,6,12,2027-01-01,标普500指数期货".split(",")
        fut = RQ.parse_tencent_quote("HF_ES", "hf_ES", hf, self.now)
        self.assertEqual(fut["source"], "tencent")
        self.assertAlmostEqual(fut["price"], 7303.28)
        self.assertAlmostEqual(fut["prev_close"], 7391.5)

    def test_sina_403_fails_fast_without_retry(self):
        err = requests.HTTPError(response=SimpleNamespace(status_code=403))
        with mock.patch.object(RQ.requests, "get", side_effect=err) as get:
            raw = RQ._fetch_sina_raw(["sh600183"], retries=2)
        self.assertEqual(get.call_count, 1)
        self.assertIn("__errors__", raw)

    def test_fetch_quotes_uses_tencent_when_sina_blocked(self):
        us = _fields(40, f1="QQQ", f3=662.52, f4=669.63, f5=668.32,
                     f30="2026-12-31 16:00:01", f33=669.53, f34=656.97)
        cn = _fields(40, f1="生益科技", f3=56.31, f4=55.63, f5=55.22,
                     f30="20261231150000", f33=56.37, f34=54.93)
        with mock.patch.object(RQ, "_fetch_sina_raw", return_value={"__errors__": ["HTTP 403"]}), \
             mock.patch.object(RQ, "_fetch_tencent_raw", return_value={"gb_qqq": us, "sh600183": cn}):
            b = RQ.fetch_quotes(["US:QQQ", "CH:600183"], self.now)
        self.assertTrue(b["fallback"]["used"])
        self.assertEqual(b["quotes"]["US:QQQ"]["source"], "tencent")
        self.assertEqual(b["quotes"]["CH:600183"]["source"], "tencent")
        self.assertEqual(b["warnings"], ["HTTP 403"])
        # 其他未覆盖键进入缺口语义，而不是把错误悄悄清空
        self.assertTrue(any("备用源未覆盖" in e for e in b["errors"]))


if __name__ == "__main__":
    unittest.main()
