# -*- coding: utf-8 -*-
"""V0.7.0 实时估值引擎测试：23/5 会话、行情解析、复权对齐、双锚、命名与当前快照。"""
import json
import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import gn_models as G  # noqa: E402
import realtime_quotes as RQ  # noqa: E402
import realtime_estimator as E  # noqa: E402

BJ = ZoneInfo("Asia/Shanghai")
US = ZoneInfo("America/New_York")


class TestSessions(unittest.TestCase):
    def test_us_overnight_belongs_next_trade_date(self):
        # 2026-12-30 22:00 ET（周四？2026-12-30 是周三）→ 夜盘归属 2026-12-31
        s = RQ.us_session_at(datetime(2026, 12, 30, 22, 0, tzinfo=US))
        self.assertEqual(s["session"], "overnight")
        self.assertEqual(s["trade_date"], "2026-12-31")
        # 北京时间 2026-12-31 11:00 同一时刻
        s2 = RQ.us_session_at(datetime(2026, 12, 31, 11, 0, tzinfo=BJ))
        self.assertEqual(s2["session"], "overnight")
        self.assertEqual(s2["trade_date"], "2026-12-31")

    def test_us_235_session_boundaries(self):
        # V0.8.0：用正常交易日 2026-12-30（周三，次日 12-31 交易）测边界；
        # 12-31 为假日前一晚 21:00 后按官方规则不开夜盘（见下一条测试）。
        def st(h, m, day=30):
            return RQ.us_session_at(datetime(2026, 12, day, h, m, tzinfo=US))["session"]
        self.assertEqual(st(3, 59), "overnight")
        self.assertEqual(st(4, 0), "pre")
        self.assertEqual(st(9, 29), "pre")
        self.assertEqual(st(9, 30), "regular")
        self.assertEqual(st(15, 59), "regular")
        self.assertEqual(st(16, 0), "post")
        self.assertEqual(st(19, 59), "post")
        self.assertEqual(st(20, 0), "pause")
        self.assertEqual(st(20, 59), "pause")
        self.assertEqual(st(21, 0), "overnight")
        self.assertEqual(st(23, 0), "overnight")
        self.assertEqual(RQ.us_session_at(datetime(2026, 12, 30, 23, 0, tzinfo=US))["trade_date"], "2026-12-31")

    def test_us_weekend_and_holiday_closed(self):
        # V0.8.0：2026-12-31（周四）为 2027-01-01 假日前一晚，21:00 ET 后不开夜盘
        s = RQ.us_session_at(datetime(2026, 12, 31, 23, 0, tzinfo=US))
        self.assertEqual(s["session"], "closed")
        # 周六中午休市
        self.assertEqual(RQ.us_session_at(datetime(2027, 1, 2, 12, 0, tzinfo=US))["session"], "closed")
        # 美股假日 2027-01-01 全天休市
        self.assertEqual(RQ.us_session_at(datetime(2027, 1, 1, 12, 0, tzinfo=US))["session"], "closed")
        # 周日 21:00 ET 进入周一（2027-01-04）夜盘
        sun = RQ.us_session_at(datetime(2027, 1, 3, 21, 0, tzinfo=US))
        self.assertEqual(sun["session"], "overnight")
        self.assertEqual(sun["trade_date"], "2027-01-04")
        # 感恩节前晚（2026-11-25 周三 21:00）不开；感恩节当晚（11-26 周四 21:00）恢复周五 11-27 夜盘
        self.assertEqual(RQ.us_session_at(datetime(2026, 11, 25, 21, 0, tzinfo=US))["session"], "closed")
        thx = RQ.us_session_at(datetime(2026, 11, 26, 21, 0, tzinfo=US))
        self.assertEqual(thx["session"], "overnight")
        self.assertEqual(thx["trade_date"], "2026-11-27")
        # 提前收盘日 13:00 ET 常规结束，13:01 转盘后
        self.assertEqual(RQ.us_session_at(datetime(2026, 11, 27, 12, 59, tzinfo=US))["session"], "regular")
        self.assertEqual(RQ.us_session_at(datetime(2026, 11, 27, 13, 1, tzinfo=US))["session"], "post")
        # 假期前夜 20:00-21:00 不应显示“时段间隔”暗示 21:00 有夜盘
        eve = RQ.us_session_at(datetime(2026, 12, 31, 20, 30, tzinfo=US))
        self.assertEqual(eve["session"], "pause")
        self.assertIn("假日前夜盘不开", eve["label"])
        self.assertTrue(eve["label"].startswith("美股盘后"), eve["label"])
        self.assertFalse(eve["overnight_upcoming"])
        after = RQ.us_session_at(datetime(2026, 12, 31, 21, 0, tzinfo=US))
        self.assertEqual(after["session"], "closed")
        self.assertIn("假日前夜盘不开", after["label"])
        self.assertTrue(after["label"].startswith("美股盘后"), after["label"])
        normal_pause = RQ.us_session_at(datetime(2026, 12, 30, 20, 30, tzinfo=US))
        self.assertEqual(normal_pause["label"], "美股时段间隔")
        self.assertTrue(normal_pause["overnight_upcoming"])
        fri = RQ.us_session_at(datetime(2027, 1, 8, 20, 30, tzinfo=US))
        self.assertIn("周末夜盘不开", fri["label"])
        # 官方 Good Friday 2027-03-26 休市；旧硬编码的 2027-04-02 是正常交易日
        self.assertEqual(RQ.us_session_at(datetime(2027, 3, 26, 12, 0, tzinfo=US))["session"], "closed")
        self.assertEqual(RQ.us_session_at(datetime(2027, 4, 2, 12, 0, tzinfo=US))["session"], "regular")

    def test_us_dst_shift(self):
        # 夏令时（7 月）美东 09:30 = 北京 21:30
        now_bj = datetime(2027, 7, 1, 21, 45, tzinfo=BJ)
        s = RQ.us_session_at(now_bj)
        self.assertEqual(s["session"], "regular")
        self.assertEqual(s["trade_date"], "2027-07-01")

    def test_a_share_and_hk_sessions(self):
        self.assertEqual(RQ.a_session_at(datetime(2026, 12, 31, 9, 20, tzinfo=BJ), True)["session"], "auction")
        self.assertEqual(RQ.a_session_at(datetime(2026, 12, 31, 10, 0, tzinfo=BJ), True)["session"], "live")
        self.assertEqual(RQ.a_session_at(datetime(2026, 12, 31, 12, 0, tzinfo=BJ), True)["session"], "lunch")
        self.assertEqual(RQ.a_session_at(datetime(2026, 12, 31, 15, 1, tzinfo=BJ), True)["session"], "closed")
        self.assertEqual(RQ.a_session_at(datetime(2027, 1, 1, 10, 0, tzinfo=BJ), False)["session"], "closed")
        self.assertEqual(RQ.hk_session_at(datetime(2026, 12, 30, 15, 0, tzinfo=BJ), True)["session"], "live")
        self.assertEqual(RQ.hk_session_at(datetime(2026, 12, 30, 16, 1, tzinfo=BJ), True)["session"], "closed")

    def test_hk_calendar_official_holidays_and_half_days(self):
        cal = E.load_hk_calendar()
        self.assertGreaterEqual(len(cal), 730)
        self.assertFalse(cal["2026-01-01"]["is_trading"])
        self.assertFalse(cal["2026-02-17"]["is_trading"])
        self.assertTrue(cal["2026-12-31"]["is_trading"])
        self.assertTrue(cal["2026-12-31"]["is_half_day"])
        self.assertFalse(cal["2027-01-01"]["is_trading"])
        self.assertFalse(cal["2027-02-08"]["is_trading"])
        self.assertTrue(cal["2027-02-05"]["is_trading"] and cal["2027-02-05"]["is_half_day"])
        self.assertTrue(cal["2027-12-24"]["is_half_day"] and cal["2027-12-31"]["is_half_day"])
        self.assertFalse(cal["2027-12-27"]["is_trading"])
        # 半日市：12:00 前交易，12:00-12:10 收市竞价，12:10 后收盘
        for hh, mm, sess in ((11, 59, "live"), (12, 0, "closing"), (12, 10, "closed")):
            got = RQ.hk_session_at(datetime(2027, 2, 5, hh, mm, tzinfo=BJ), True, True)
            self.assertEqual(got["session"], sess)
            self.assertTrue(got["is_half_day"])
        # 正常交易日午休 12:00-13:00，下午 13:00 恢复
        self.assertEqual(RQ.hk_session_at(datetime(2027, 1, 4, 12, 30, tzinfo=BJ), True, False)["session"], "lunch")
        self.assertEqual(RQ.hk_session_at(datetime(2027, 1, 4, 13, 1, tzinfo=BJ), True, False)["session"], "live")
        # 2026-12-31 A 股正常交易、港股半日市：阶段详情应准确标出港股半日市交易
        now = datetime(2026, 12, 31, 11, 0, tzinfo=BJ)
        ph = E.resolve_phase(now, E.resolve_valuation_date(now))
        self.assertIn("港股半日市交易", ph["detail"])


class TestParsers(unittest.TestCase):
    now = datetime(2027, 1, 1, 8, 15, tzinfo=BJ)

    def test_parse_a_quote(self):
        f = ("生益科技,55.220,55.630,56.310,56.370,54.930,56.300,56.310,35319142,"
             "1968747565.000,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,2026-12-31,15:34:58,00").split(",")
        q = RQ.parse_a_quote("CH:600183", "sh600183", f, self.now)
        self.assertEqual(q["trade_date"], "2026-12-31")
        self.assertAlmostEqual(q["price"], 56.31)
        self.assertAlmostEqual(q["prev_close"], 55.63)

    def test_parse_hk_quote(self):
        f = ("TENCENT,腾讯控股,350.000,352.800,354.400,346.400,350.600,-2.200,-0.624,350.400,350.600,"
             "3980608732.420,11393768,12.750,0.000,631.641,333.000,2026/12/31,12:08:36").split(",")
        q = RQ.parse_hk_quote("HK:00700", "rt_hk00700", f, self.now)
        self.assertEqual(q["trade_date"], "2026-12-31")
        self.assertAlmostEqual(q["price"], 350.6)
        self.assertAlmostEqual(q["prev_close"], 352.8)

    def test_parse_us_quote(self):
        f = ("台积电,339.0900,-0.67,2027-01-01 08:15:40,-2.2900,341.8300,343.0312,336.6700,486.4100,307.6650,"
             "7410522,10387980,1758681127874,15.55,21.810000,0.00,0.00,0.00,0.00,5186472995,20,"
             "338.7500,-0.10,-0.34,Dec 31 07:15PM EST,Dec 31 04:00PM EST,341.3800,113034,1,2026").split(",")
        q = RQ.parse_us_quote("US:TSM", "gb_tsm", f, self.now)
        self.assertEqual(q["trade_date"], "2026-12-31")
        self.assertEqual(q["ext_date"], "2026-12-31")
        self.assertAlmostEqual(q["regular_price"], 339.09)
        self.assertAlmostEqual(q["ext_price"], 338.75)
        self.assertAlmostEqual(q["prev_close"], 341.38)

    def test_parse_fx_and_futures(self):
        fx = "02:59:01,6.6650000000,6.6675000000,6.6650000000,111.0000000000,6.6639000000,6.6741000000,6.6630000000,6.6650000000,在岸人民币,0.0000,0.0000,0.0111,说明,0.0000,0.0000,,2027-01-01".split(",")
        q = RQ.parse_fx_quote("USDCNY", fx, self.now)
        self.assertAlmostEqual(q["price"], 6.66625, places=5)
        self.assertEqual(q["trade_date"], "2027-01-01")
        fut = "27452.640,,27471.250,27473.000,27884.000,27267.000,05:59:57,27819.250,27810.500,0,1,1,2027-01-01,纳斯达克指数期货,0".split(",")
        fq = RQ.parse_futures_quote("HF_NQ", fut, self.now)
        self.assertAlmostEqual(fq["price"], 27452.64)
        self.assertAlmostEqual(fq["prev_close"], 27819.25)

    def test_symbol_mapping(self):
        self.assertEqual(RQ.sina_symbol_for_key("US:NVDA"), "gb_nvda")
        self.assertEqual(RQ.sina_symbol_for_key("CH:600183"), "sh600183")
        self.assertEqual(RQ.sina_symbol_for_key("CH:300308"), "sz300308")
        self.assertEqual(RQ.sina_symbol_for_key("HK:148"), "rt_hk00148")
        self.assertEqual(RQ.sina_symbol_for_key("IDX:399006"), "sz399006")
        self.assertEqual(RQ.sina_symbol_for_key("IDX:HSTECH"), "rt_hkHSTECH")

    def test_enrich_quotes_eod_vs_live_ext(self):
        now = datetime(2026, 12, 31, 17, 0, tzinfo=US)  # 盘后 17:00 ET
        q = {"market": "US", "regular_price": 100.0, "ext_price": 101.0, "price": 100.0,
             "trade_date": "2026-12-31", "ext_date": "2026-12-31",
             "regular_time": datetime(2026, 12, 31, 16, 0, tzinfo=US),
             "quote_time": datetime(2026, 12, 31, 17, 0, tzinfo=US)}
        a = {"market": "CH", "price": 50.0, "trade_date": "2026-12-31",
             "quote_time": datetime(2026, 12, 31, 15, 0, tzinfo=BJ)}
        bundle = {"quotes": {"US:TSM": q, "CH:600183": a}, "fx": {}, "futures": {}}
        out = RQ.enrich_quotes(bundle, "2026-12-31", "live", now)
        self.assertAlmostEqual(out["quotes"]["US:TSM"]["used_price"], 101.0)
        self.assertEqual(out["quotes"]["US:TSM"]["price_basis"], "post")
        self.assertAlmostEqual(out["quotes"]["CH:600183"]["used_price"], 50.0)
        bundle2 = {"quotes": {"US:TSM": dict(q), "CH:600183": dict(a)}, "fx": {}, "futures": {}}
        out2 = RQ.enrich_quotes(bundle2, "2026-12-31", "eod", now)
        self.assertAlmostEqual(out2["quotes"]["US:TSM"]["used_price"], 100.0)
        self.assertEqual(out2["quotes"]["US:TSM"]["price_basis"], "regular_close")


class TestEstimator(unittest.TestCase):
    def test_split_factor_alignment(self):
        self.assertEqual(E.price_factor("US:NVDA", "2026-12-30"), 10.0)
        self.assertEqual(E.price_factor("US:SMH", "2026-12-30"), 1.0)

    def test_g4_g5_fit_reproduces_legacy_1230(self):
        rows_prev = G.series(end="2026-12-29")
        all_rows = G.series(end="2026-12-30")
        r = all_rows[-1]
        factors = {k: G.f_ret(k, r) for k in ("SMH", "QQQ", "CN", "HSI")}
        fit = E._fit_g4_g5(rows_prev, "2026-12-29", r["core"], factors, r["fee"])
        legacy = json.loads((ROOT / "output" / "live_estimate_g_20261230.json").read_text(encoding="utf-8"))
        self.assertAlmostEqual(fit["g4_pct"], legacy["g4_calib_pct"], delta=0.002)
        self.assertAlmostEqual(fit["g5_pct"], legacy["g5_ridge_pct"], delta=0.002)
        for k, v in legacy["g4_coef"].items():
            self.assertAlmostEqual(fit["g4_coef"][k], v, places=3)

    def test_valuation_date_holiday_and_next_trading_day(self):
        v1 = E.resolve_valuation_date(datetime(2027, 1, 1, 8, 15, tzinfo=BJ))
        self.assertEqual(v1["valuation_date"], "2026-12-31")
        self.assertFalse(v1["is_trading_today"])
        self.assertEqual(v1["calendar_last"], "2027-12-31")
        ph1 = E.resolve_phase(datetime(2027, 1, 1, 8, 15, tzinfo=BJ), v1)
        self.assertFalse(ph1["is_live"])
        v2 = E.resolve_valuation_date(datetime(2027, 1, 4, 10, 0, tzinfo=BJ))
        self.assertEqual(v2["valuation_date"], "2027-01-04")
        self.assertTrue(v2["is_trading_today"])
        ph2 = E.resolve_phase(datetime(2027, 1, 4, 10, 0, tzinfo=BJ), v2)
        self.assertEqual(ph2["phase"], "live")
        self.assertTrue(ph2["is_live"])

    def test_anchor_provisional_bridge(self):
        # 模拟官方 NAV 只更新到 12-29：T=12-31 时前一交易日 12-30 尚无官方 NAV，应用 12-30 EOD 桥接
        dates = [d for d in G.DATES if d <= "2026-12-29"]
        navs = {d: G.NAV[d] for d in dates}
        with mock.patch.object(E.G, "NAV", navs), mock.patch.object(E.G, "DATES", dates):
            a = E.resolve_anchor("2026-12-31")
        self.assertEqual(a["kind"], "provisional_eod_bridge")
        self.assertIsNotNone(a["provisional"])
        self.assertAlmostEqual(a["effective_nav"], 3.1599, places=3)
        self.assertEqual(a["official_nav_date"], "2026-12-29")

    def test_anchor_official_prev(self):
        a = E.resolve_anchor("2026-12-31")
        self.assertEqual(a["kind"], "official_prev")
        self.assertEqual(a["official_nav_date"], "2026-12-30")
        self.assertAlmostEqual(a["effective_nav"], 3.1786, places=4)

    def test_live_now_contract_and_naming(self):
        p = ROOT / "output" / "realtime" / "live_now.json"
        self.assertTrue(p.exists(), "先运行 python src/realtime_estimator.py --once")
        d = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(d["naming"]["live"], "今日实时")
        self.assertEqual(d["naming"]["prev_close"], "上日收盘")
        self.assertEqual(d["today_live"]["display_name"], "今日实时")
        self.assertEqual(d["prev_close"]["display_name"], "上日收盘")
        self.assertEqual(d["prev_close"]["display_role"], "prev_close_eod")
        self.assertEqual(d["prev_close"]["legacy_name"], "实时估值")
        self.assertEqual(d["display_order"], ["今日实时", "上日收盘"])
        self.assertIn("g4_pct", d["today_live"])
        self.assertIn("est_nav_g4", d["today_live"])
        self.assertIn("g4_pct", d["prev_close"])
        self.assertIn(d["prev_close"]["official"]["status"], ("published", "pending"))
        self.assertIn("curve_24h", d)
        self.assertEqual(d["curve_24h"]["window_hours"], 24)
        self.assertGreaterEqual(d["curve_24h"]["count"], 1)
        self.assertIn("hk_calendar", d)
        self.assertIn("is_half_day", d["quote_summary"]["hk_session"])
        self.assertFalse(d["hk_calendar"]["stale"])
        self.assertEqual(d["hk_calendar"]["calendar_last"], "2027-12-31")
        # 2027-01-01 快照：美股 12-31 盘后延长时段计入 01-04 目标累计（非亏 carry）
        self.assertEqual(d["valuation_date"], "2027-01-04")
        self.assertEqual(d["phase"], "closed")
        self.assertTrue(d.get("us_ext_post"))
        self.assertEqual(d["prev_close"]["display_name"], "上日收盘")
        self.assertFalse(d["today_live"]["is_live"])
        self.assertEqual(d["today_live"]["calc_basis"], "target_settlement")
        self.assertNotEqual(d["today_live"]["g4_pct"], d["prev_close"]["g4_pct"])
        self.assertGreater(d["today_live"]["quality"]["usable_weight_pct"], 95)
        self.assertAlmostEqual(d["prev_close"]["weights_covered_pct"], 88.32, places=2)
        # 不允许旧长名称出现在界面展示名
        for blk in (d["today_live"], d["prev_close"]):
            self.assertNotIn("前一交易日收盘估值", blk["display_name"])
            self.assertNotIn("原实时估值", blk["display_name"])

    def test_run_daily_has_realtime_optional_step(self):
        import run_daily
        rows = [x for x in run_daily.STEPS if x[0] == "realtime"]
        self.assertEqual(len(rows), 1)
        name, script, sargs, desc, optional = rows[0]
        self.assertTrue(optional)
        self.assertIn("--once", sargs)
        self.assertEqual(script, "src/realtime_estimator.py")

    def test_current_estimates_reasonable(self):
        d = json.loads((ROOT / "output" / "realtime" / "live_now.json").read_text(encoding="utf-8"))
        pc = d["prev_close"]
        self.assertTrue(-5.0 < pc["g4_pct"] < 5.0)
        self.assertTrue(-5.0 < pc["g3_pct"] < 5.0)
        self.assertAlmostEqual(pc["anchor"]["effective_nav"], 3.1786, places=4)
        self.assertAlmostEqual(pc["est_nav_g4"], 3.1786 * (1 + pc["g4_pct"] / 100.0), delta=0.002)
        self.assertEqual(pc["factor_detail"]["SMH"]["quality"], "ok")
        self.assertAlmostEqual(pc["factor_returns_pct"]["CN"], 1.451, places=2)
        # g4 闭合自检
        self.assertAlmostEqual(sum(pc["g4_contrib_pct"].values()), pc["g4_pct"], delta=0.002)


if __name__ == "__main__":
    unittest.main()
