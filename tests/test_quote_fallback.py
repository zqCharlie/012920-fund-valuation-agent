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
             mock.patch.object(RQ, "_fetch_robinhood_raw", return_value={}), \
             mock.patch.object(RQ, "_fetch_cnbc_raw", return_value={}), \
             mock.patch.object(RQ, "_fetch_tencent_raw", return_value={"gb_qqq": us, "sh600183": cn}):
            b = RQ.fetch_quotes(["US:QQQ", "CH:600183"], self.now)
        self.assertTrue(b["fallback"]["used"])
        self.assertEqual(b["fallback"]["providers"]["tencent"] >= 2, True)
        self.assertEqual(b["quotes"]["US:QQQ"]["source"], "tencent")
        self.assertEqual(b["quotes"]["CH:600183"]["source"], "tencent")
        self.assertEqual(b["warnings"], ["HTTP 403"])
        # 其他未覆盖键进入缺口语义，而不是把错误悄悄清空
        self.assertTrue(any("备用源未覆盖" in e for e in b["errors"]))


class TestUsBackupSources(unittest.TestCase):
    """V1.0.2：新浪优先；美股缺失/缺延长价时回落 Robinhood（延长时段主源）+ CNBC（官方常规收盘备用）。"""

    @staticmethod
    def _sina_us_fields(ext=338.75, ext_time="Dec 31 07:15PM EST"):
        f = ["0"] * 32
        f[0] = "台积电"
        f[1] = "339.09"
        f[2] = "-0.67"
        f[3] = "2027-01-01 06:00:00"
        f[5] = "341.83"
        f[6] = "343.03"
        f[7] = "336.67"
        f[21] = str(ext)
        f[22] = "-0.1"
        f[23] = "-0.34"
        f[24] = ext_time
        f[25] = "Dec 31 04:00PM EST"
        f[26] = "341.38"
        return f

    @staticmethod
    def _rh_row(symbol="TSM", regular=339.305, ext=338.7629,
                reg_time="2026-12-31T20:59:58.884116765Z",
                ext_time="2027-01-01T00:59:55.598742806Z", prev=341.38):
        return {
            "symbol": symbol,
            "last_trade_price": f"{regular:.6f}",
            "venue_last_trade_time": reg_time,
            "last_non_reg_trade_price": f"{ext:.6f}" if ext is not None else None,
            "last_extended_hours_trade_price": f"{ext:.6f}" if ext is not None else None,
            "venue_last_non_reg_trade_time": ext_time,
            "previous_close": f"{prev:.6f}",
            "previous_close_date": "2026-12-30",
            "last_non_reg_trade_price_source": "consolidated",
            "trading_halted": False,
        }

    @staticmethod
    def _cnbc_obj(symbol="TSM", last=339.09, ext=338.76, ext_time="2026-12-31",
                  ext_timedate="12/31/26 EST", ext_type="POST_MKT", last_time="2026-12-31"):
        return {
            "symbol": symbol, "shortName": "TSM", "last": f"{last:.2f}",
            "last_time": last_time, "previous_day_closing": "341.38",
            "open": "341.83", "high": "343.03", "low": "336.67",
            "curmktstatus": ext_type,
            "ExtendedMktQuote": {
                "last": f"{ext:.2f}" if ext is not None else None,
                "last_time": ext_time, "last_timedate": ext_timedate,
                "type": ext_type, "source": "Last NASDAQ LS, VOL From CTA",
            },
        }

    def _now_holiday_closed(self):
        return datetime(2027, 1, 1, 19, 0, tzinfo=RQ.BJ_TZ)

    def test_sina_priority_never_calls_the_two_new_backups(self):
        now = datetime(2026, 12, 31, 17, 0, tzinfo=RQ.US_TZ)
        sina_raw = {s: self._sina_us_fields() for s in ("gb_qqq", "gb_smh", "gb_spy", "gb_tsm")}
        with mock.patch.object(RQ, "_fetch_sina_raw", return_value=dict(sina_raw)), \
             mock.patch.object(RQ, "_fetch_robinhood_raw", side_effect=AssertionError("不应在美股已有新浪报价时调用 Robinhood")), \
             mock.patch.object(RQ, "_fetch_cnbc_raw", side_effect=AssertionError("不应在美股已有新浪报价时调用 CNBC")), \
             mock.patch.object(RQ, "_fetch_tencent_raw", return_value={}):
            b = RQ.fetch_quotes(["US:QQQ", "US:SMH", "US:SPY", "US:TSM"], now)
        self.assertEqual(b["quotes"]["US:TSM"]["source"], "sina")
        self.assertFalse(b["fallback"]["us_backup_attempted"])
        self.assertFalse(b["fallback"]["used"])
        self.assertEqual(b["fallback"]["providers"], {"robinhood": 0, "cnbc": 0, "tencent": 0})

    def test_parse_robinhood_and_cnbc_holiday_extended_close(self):
        now = self._now_holiday_closed()
        us = RQ.us_session_at(now)
        rh = RQ.parse_robinhood_us_quote("US:TSM", "gb_tsm", self._rh_row(), now, us)
        cn = RQ.parse_cnbc_us_quote("US:TSM", "gb_tsm", self._cnbc_obj(), now, us)
        self.assertEqual(rh["source"], "robinhood")
        self.assertEqual(rh["regular_price_kind"], "last_trade")
        self.assertAlmostEqual(rh["regular_price"], 339.305)
        self.assertAlmostEqual(rh["ext_price"], 338.7629)
        self.assertEqual(rh["ext_date"], "2026-12-31")
        self.assertEqual(rh["trade_date"], "2026-12-31")
        self.assertEqual(cn["source"], "cnbc")
        self.assertEqual(cn["regular_price_kind"], "official_close")
        self.assertAlmostEqual(cn["regular_price"], 339.09)
        self.assertAlmostEqual(cn["ext_price"], 338.76)
        self.assertEqual(cn["ext_date"], "2026-12-31")
        # CNBC 对高价股返回千分位逗号（如 1,354.29），必须正确解析
        self.assertAlmostEqual(RQ._safe_float("1,354.29"), 1354.29)
        cn_comma = dict(self._cnbc_obj(symbol="ASML", last=1354.29), last="1,354.29")
        q_asml = RQ.parse_cnbc_us_quote("US:ASML", "gb_asml", cn_comma, now, us)
        self.assertAlmostEqual(q_asml["regular_price"], 1354.29)

    def test_fetch_quotes_composes_us_backup_holiday(self):
        now = self._now_holiday_closed()
        with mock.patch.object(RQ, "_fetch_sina_raw", return_value={"__errors__": ["HTTP 403"]}), \
             mock.patch.object(RQ, "_fetch_robinhood_raw", return_value={"TSM": self._rh_row()}), \
             mock.patch.object(RQ, "_fetch_cnbc_raw", return_value={"TSM": self._cnbc_obj()}), \
             mock.patch.object(RQ, "_fetch_tencent_raw", return_value={}):
            b = RQ.fetch_quotes(["US:TSM"], now)
        q = b["quotes"]["US:TSM"]
        self.assertEqual(q["source"], "robinhood+cnbc")
        self.assertEqual(q["regular_source"], "cnbc")
        self.assertEqual(q["ext_source"], "robinhood")
        self.assertAlmostEqual(q["regular_price"], 339.09)   # 常规收盘优先 CNBC 官方 last
        self.assertAlmostEqual(q["ext_price"], 338.7629)     # 延长时段优先 Robinhood
        self.assertEqual(q["trade_date"], "2026-12-31")
        self.assertEqual(q["ext_date"], "2026-12-31")
        self.assertEqual(q["regular_price_kind"], "official_close")
        self.assertTrue(b["fallback"]["used"])
        self.assertEqual(b["fallback"]["providers"]["robinhood"], 1)
        self.assertEqual(b["fallback"]["providers"]["cnbc"], 1)
        self.assertEqual(b["warnings"], ["HTTP 403"])
        RQ.enrich_quotes(b, "2027-01-04", "live", now, target_date="2027-01-04")
        q = b["quotes"]["US:TSM"]
        self.assertAlmostEqual(q["used_price"], 338.7629)
        self.assertEqual(q["price_basis"], "extended_close")
        self.assertEqual(q["quality"], "ok")
        self.assertEqual(q["session_trade_date"], "2026-12-31")

    def test_partial_sina_quote_only_fills_missing_ext(self):
        now = self._now_holiday_closed()
        fields = self._sina_us_fields(ext=0, ext_time="")
        with mock.patch.object(RQ, "_fetch_sina_raw", return_value={"gb_tsm": fields}), \
             mock.patch.object(RQ, "_fetch_robinhood_raw", return_value={"TSM": self._rh_row()}), \
             mock.patch.object(RQ, "_fetch_cnbc_raw", return_value={"TSM": self._cnbc_obj()}), \
             mock.patch.object(RQ, "_fetch_tencent_raw", return_value={}):
            b = RQ.fetch_quotes(["US:TSM"], now)
        q = b["quotes"]["US:TSM"]
        self.assertEqual(q["source"], "sina")
        self.assertEqual(q["regular_source"] if "regular_source" in q else "sina", "sina")
        self.assertAlmostEqual(q["regular_price"], 339.09)
        self.assertAlmostEqual(q["ext_price"], 338.7629)
        self.assertEqual(q["ext_source"], "robinhood")
        self.assertEqual(q["trade_date"], "2026-12-31")
        self.assertTrue(b["fallback"]["used"])
        self.assertEqual(b["fallback"]["us_ext_fields_filled"], 1)
        self.assertEqual(b["fallback"]["providers"]["robinhood"], 1)

    def test_ext_freshness_gate_overnight_and_date_only_cnbc(self):
        # 2026-12-30 21:30 ET 夜盘归属 12-31；19:59 ET 的盘后价必须被过滤
        now = datetime(2026, 12, 30, 21, 30, tzinfo=RQ.US_TZ)
        us = RQ.us_session_at(now)
        self.assertEqual(us["session"], "overnight")
        self.assertEqual(us["trade_date"], "2026-12-31")
        self.assertFalse(RQ.us_ext_price_is_fresh(
            datetime(2026, 12, 30, 19, 59, tzinfo=RQ.US_TZ), "2026-12-30", us, now))
        self.assertFalse(RQ.us_ext_price_is_fresh(
            None, "2026-12-30", us, now, ext_type="POST_MKT"), "夜盘不能用无时刻的 CNBC 日期价")
        self.assertTrue(RQ.us_ext_price_is_fresh(
            datetime(2026, 12, 30, 21, 5, tzinfo=RQ.US_TZ), "2026-12-30", us, now))
        stale_rh = self._rh_row(ext_time="2026-12-31T00:59:55Z")  # 12-30 19:59 ET
        fresh_rh = self._rh_row(ext_time="2026-12-31T02:05:00Z")  # 12-30 21:05 ET
        q_stale = RQ.parse_robinhood_us_quote("US:TSM", "gb_tsm", stale_rh, now, us)
        q_fresh = RQ.parse_robinhood_us_quote("US:TSM", "gb_tsm", fresh_rh, now, us)
        self.assertIsNone(q_stale["ext_price"])
        self.assertAlmostEqual(q_fresh["ext_price"], 338.7629)
        # 未来时间必须拒绝
        self.assertFalse(RQ.us_ext_price_is_fresh(
            datetime(2026, 12, 30, 22, 0, tzinfo=RQ.US_TZ), "2026-12-30", us,
            datetime(2026, 12, 30, 21, 30, tzinfo=RQ.US_TZ)))

    def test_cnbc_date_only_post_allowed_but_not_overnight(self):
        post_now = datetime(2026, 12, 31, 17, 0, tzinfo=RQ.US_TZ)
        us_post = RQ.us_session_at(post_now)
        self.assertEqual(us_post["session"], "post")
        cn = RQ.parse_cnbc_us_quote("US:TSM", "gb_tsm", self._cnbc_obj(), post_now, us_post)
        self.assertAlmostEqual(cn["ext_price"], 338.76)
        self.assertIsNone(cn["ext_time"])
        self.assertEqual(cn["ext_date"], "2026-12-31")

    def test_all_us_backups_fail_leaves_explicit_missing_not_zero(self):
        now = self._now_holiday_closed()
        with mock.patch.object(RQ, "_fetch_sina_raw", return_value={"__errors__": ["HTTP 403"]}), \
             mock.patch.object(RQ, "_fetch_robinhood_raw", return_value={"__errors__": ["robinhood timeout"]}), \
             mock.patch.object(RQ, "_fetch_cnbc_raw", return_value={"__errors__": ["cnbc timeout"]}), \
             mock.patch.object(RQ, "_fetch_tencent_raw", return_value={"__errors__": ["tencent timeout"]}):
            b = RQ.fetch_quotes(["US:TSM"], now)
        self.assertNotIn("US:TSM", b["quotes"])
        self.assertTrue(any("备用源未覆盖" in e for e in b["errors"]))
        self.assertTrue(any("HTTP 403" in w for w in b["warnings"]))
        self.assertTrue(any("robinhood timeout" in w for w in b["warnings"]))
        self.assertTrue(any("cnbc timeout" in w for w in b["warnings"]))
        self.assertEqual(b["fallback"]["remaining_missing"] >= 1, True)


if __name__ == "__main__":
    unittest.main()
