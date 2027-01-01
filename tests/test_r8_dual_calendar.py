# -*- coding: utf-8 -*-
"""V0.8.0 双地/三地交易日实时估值测试（CN∪HK∪US 驱动、目标累计、closed_zero、死区 carry）."""
import json
import sys
import tempfile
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
import market_calendar as MC  # noqa: E402
import realtime_quotes as RQ  # noqa: E402
import realtime_estimator as E  # noqa: E402
import realtime_r8 as R8  # noqa: E402

BJ = ZoneInfo("Asia/Shanghai")
US = ZoneInfo("America/New_York")


def _mk_market(key: str, market: str) -> str:
    if key.startswith("US:") or key.startswith("IDX_US_"):
        return "US"
    if key.startswith("CH:") or key == "IDX:399006" or key == "IDX_399006":
        return "CH"
    if key.startswith("HK:") or key in ("IDX:HSI", "IDX:HSTECH"):
        return "HK"
    return {"US": "US", "A": "CH", "CH": "CH", "HK": "HK"}.get(str(market).upper(), "IDX")


def make_bundle(now_bj: datetime, P: str, T: str, moves: dict = None, fx_quotes: bool = False) -> dict:
    """用历史日线（P 日收盘）构造可控行情包，按 moves 施加各键涨跌幅用于单测。"""
    moves = moves or {}
    now_bj = now_bj.astimezone(BJ)
    today = now_bj.date().isoformat()
    us_st = RQ.us_session_at(now_bj)
    eval_date = R8.resolve_r8_state(now_bj).get("eval_date") or today
    cn_info = MC.cn_day_info(eval_date)
    hk_info = MC.hk_day_info(eval_date)
    keys = set()
    for d in (T, P):
        ev = G.snapshot_at(d)
        if ev:
            for h in ev["weights"]:
                keys.add(h["key"])
    keys.update(["US:SMH", "US:QQQ", "US:SPY", "IDX:399006", "IDX:HSI", "IDX:HSTECH"])
    past_eval = eval_date < today
    cn_live = bool(cn_info["is_trading"] and (past_eval or now_bj.time() >= datetime.strptime("09:15", "%H:%M").time()))
    hk_live = bool(hk_info["is_trading"] and (past_eval or now_bj.time() >= datetime.strptime("09:30", "%H:%M").time()))
    us_ext_post = bool(R8.resolve_r8_state(now_bj).get("us_ext_post"))
    quotes = {}
    for key in keys:
        ref_px, _ = E.last_daily_close(key, P)
        if ref_px is None:
            continue
        adj = E.price_factor(key, P) or 1.0
        raw0 = float(ref_px) / adj
        mv = float(moves.get(key, 0.0))
        raw = raw0 * (1.0 + mv)
        mk = _mk_market(key, "")
        if mk == "US":
            sess = us_st.get("session")
            td = us_st.get("trade_date") or P
            ext_case = (sess in ("pre", "post", "overnight", "pause")
                        or (sess == "closed" and us_ext_post))
            if ext_case:
                q = {"market": "US", "price": raw0, "regular_price": raw0, "ext_price": raw,
                     "prev_close": raw0, "trade_date": td, "ext_date": td,
                     "quote_time": now_bj, "regular_time": now_bj}
            else:
                q = {"market": "US", "price": raw, "regular_price": raw, "ext_price": None,
                     "prev_close": raw0, "trade_date": td,
                     "quote_time": now_bj, "regular_time": now_bj}
        elif mk == "CH":
            td = eval_date if cn_live else P
            q = {"market": "CH", "price": raw, "regular_price": raw, "ext_price": None,
                 "prev_close": raw0, "trade_date": td, "quote_time": now_bj, "regular_time": now_bj}
        elif mk == "HK":
            td = eval_date if hk_live else P
            q = {"market": "HK", "price": raw, "regular_price": raw, "ext_price": None,
                 "prev_close": raw0, "trade_date": td, "quote_time": now_bj, "regular_time": now_bj}
        else:
            q = {"market": "IDX", "price": raw, "regular_price": raw, "ext_price": None,
                 "prev_close": raw0, "trade_date": P, "quote_time": now_bj, "regular_time": now_bj}
        q["key"] = key
        q["source"] = "test"
        quotes[key] = q
    b = {"quotes": quotes, "futures": {}, "fx": {}, "errors": [],
         "generated_at": now_bj.isoformat(timespec="seconds"), "now": now_bj}
    if fx_quotes:
        b["fx"] = {
            "USDCNY": {"price": 6.7, "trade_date": today, "quote_time": now_bj},
            "USDHKD": {"price": 7.8, "trade_date": today, "quote_time": now_bj},
        }
    return b


def _blk(out: dict) -> dict:
    return out["today_live"]


class TestR8StateAndGating(unittest.TestCase):
    def _st(self, s: str):
        now = datetime.fromisoformat(s).replace(tzinfo=BJ)
        st = R8.resolve_r8_state(now)
        ph = R8.resolve_phase_r8(now, st)
        return now, st, ph

    def test_t1_2025_1001_us_live_cn_hk_zero(self):
        now, st, ph = self._st("2025-10-01 22:30")
        self.assertEqual(st["target_date"], "2025-10-09")
        self.assertEqual(st["ref_date"], "2025-09-30")
        self.assertEqual(ph["phase"], "live")
        self.assertEqual(st["active_markets"], ["US"])
        self.assertTrue(st["traded_since_ref"]["US"])
        self.assertFalse(st["traded_since_ref"]["CN"])
        self.assertFalse(st["traded_since_ref"]["HK"])
        bundle = make_bundle(now, "2025-09-30", "2025-10-09",
                             {"US:SMH": 0.02, "US:QQQ": 0.015})
        out = R8.build_live_now_r8(now=now, fetch=False, bundle=bundle)
        t = _blk(out)
        self.assertEqual(t["calc_basis"], "target_settlement")
        self.assertEqual(t["valuation_date"], "2025-10-09")
        self.assertEqual(t["ref_date"], "2025-09-30")
        self.assertEqual(t["window_days"], 9)
        # 因子：SMH 计入，CN 休市=0
        self.assertEqual(t["factor_detail"]["CN"]["quality"], "closed_zero")
        self.assertEqual(t["factor_detail"]["CN"]["local_ret_pct"], 0.0)
        self.assertAlmostEqual(t["factor_detail"]["SMH"]["local_ret_pct"], 2.0, places=2)
        # 目标日 T 在未来（长假后）时，实时美股行情仍应为 ok，而不是相对 T 误判 stale
        self.assertEqual(t["factor_detail"]["SMH"]["quality"], "ok")
        self.assertGreater(t["quality"]["usable_weight_pct"], 95.0)
        self.assertLess(t["quality"]["stale_weight_pct"], 0.01)
        # 分市场：CN/HK closed_zero，贡献为 0（CNY 无 FX）
        self.assertEqual(t["by_market"]["CN"]["status"], "closed_zero")
        self.assertEqual(t["by_market"]["HK"]["status"], "closed_zero")
        self.assertGreater(t["by_market"]["CN"]["weight_pct"], 0)
        self.assertEqual(t["by_market"]["CN"]["core_contrib_pct"], 0.0)
        self.assertEqual(t["by_market"]["HK"]["core_contrib_pct"], 0.0)
        self.assertEqual(t["by_market"]["US"]["status"], "live")
        for p in t["positions"]:
            if p["effective_market"] == "CN":
                self.assertEqual(p["market_status"], "closed_zero")
                self.assertEqual(p["local_ret_pct"], 0.0)
                self.assertEqual(p["ret_cny_pct"], 0.0)
        # α 只作用一次：g4 闭合，且跨休市日窗口费用按 9 天
        self.assertAlmostEqual(sum(t["g4_contrib_pct"].values()), t["g4_pct"], delta=0.002)
        self.assertEqual(t["fee_days"], 9)
        self.assertGreater(t["fee_pct"], 0.03)
        self.assertLess(t["by_market_bridge"]["closure_error"], 0.002)

    def test_t2_1002_hk_and_us_live_window_includes_both(self):
        now, st, ph = self._st("2025-10-02 22:30")
        self.assertEqual(st["target_date"], "2025-10-09")
        self.assertEqual(st["ref_date"], "2025-09-30")
        # 22:30 北京（10:30 ET）港股已收盘、美股常规盘中；港股当日 10-02 交易日已计入目标累计
        self.assertEqual(set(st["active_markets"]), {"US"})
        self.assertTrue(st["traded_since_ref"]["HK"])
        self.assertFalse(st["traded_since_ref"]["CN"])
        bundle = make_bundle(now, "2025-09-30", "2025-10-09", {"US:SMH": 0.031, "IDX:HSI": 0.012})
        out = R8.build_live_now_r8(now=now, fetch=False, bundle=bundle)
        t = _blk(out)
        self.assertEqual(t["calc_basis"], "target_settlement")
        self.assertEqual(t["by_market"]["HK"]["status"], "traded")
        self.assertEqual(t["by_market"]["CN"]["status"], "closed_zero")
        self.assertAlmostEqual(t["factor_detail"]["SMH"]["local_ret_pct"], 3.1, places=2)
        self.assertAlmostEqual(t["factor_detail"]["HSI"]["local_ret_pct"], 1.2, places=2)
        self.assertEqual(t["factor_detail"]["CN"]["quality"], "closed_zero")
        self.assertEqual(t["factor_detail"]["SMH"]["quality"], "ok")
        self.assertEqual(t["factor_detail"]["HSI"]["quality"], "ok")
        self.assertLess(t["quality"]["stale_weight_pct"], 0.01)

    def test_t3_1009_cn_reopens(self):
        now, st, ph = self._st("2025-10-09 14:00")
        self.assertEqual(st["target_date"], "2025-10-09")
        self.assertEqual(st["ref_date"], "2025-09-30")
        self.assertTrue(set(st["active_markets"]) >= {"CN", "HK"})
        self.assertTrue(st["traded_since_ref"]["CN"])
        bundle = make_bundle(now, "2025-09-30", "2025-10-09", {"IDX:399006": 0.015})
        out = R8.build_live_now_r8(now=now, fetch=False, bundle=bundle)
        t = _blk(out)
        self.assertEqual(t["by_market"]["CN"]["status"], "live")
        self.assertAlmostEqual(t["factor_detail"]["CN"]["local_ret_pct"], 1.5, places=2)

    def test_t4_us_thanksgiving_closed_zero(self):
        now, st, ph = self._st("2026-11-26 10:00")
        self.assertEqual(st["target_date"], "2026-11-26")
        self.assertEqual(st["ref_date"], "2026-11-25")
        self.assertTrue(st["markets"]["US"]["is_trading_day"] is False)
        self.assertEqual(set(st["active_markets"]), {"CN", "HK"})
        self.assertFalse(st["traded_since_ref"]["US"])
        bundle = make_bundle(now, "2026-11-25", "2026-11-26", {"US:SMH": 0.01, "US:QQQ": 0.01})
        out = R8.build_live_now_r8(now=now, fetch=False, bundle=bundle)
        t = _blk(out)
        self.assertEqual(t["by_market"]["US"]["status"], "closed_zero")
        self.assertFalse(t["factor_detail"]["SMH"]["quality"] == "ok")
        self.assertEqual(t["factor_detail"]["SMH"]["market_status"], "closed_zero")
        self.assertEqual(t["factor_detail"]["SMH"]["local_ret_pct"], 0.0)
        self.assertEqual(t["factor_detail"]["QQQ"]["local_ret_pct"], 0.0)
        for p in t["positions"]:
            if p["effective_market"] == "US":
                self.assertEqual(p["market_status"], "closed_zero")
                self.assertEqual(p["local_ret_pct"], 0.0)

    def test_t5_2026_1128_early_close_post_live_target(self):
        # 23/5：感恩节次日提前收盘后的盘后延长时段也是实时行情，计入下一目标日
        s = RQ.us_session_at(datetime(2026, 11, 27, 13, 30, tzinfo=US))
        self.assertEqual(s["session"], "post")
        now, st, ph = self._st("2026-11-28 02:30")
        self.assertEqual(st["target_date"], "2026-11-30")
        self.assertEqual(st["ref_date"], "2026-11-27")
        self.assertTrue(st["us_ext_post"])
        self.assertEqual(ph["phase"], "live")
        self.assertEqual(st["active_markets"], ["US"])
        bundle = make_bundle(now, "2026-11-27", "2026-11-30", {"US:SMH": 0.02})
        out = R8.build_live_now_r8(now=now, fetch=False, bundle=bundle)
        t = _blk(out)
        self.assertEqual(t["calc_basis"], "target_settlement")
        self.assertEqual(t["valuation_date"], "2026-11-30")
        self.assertTrue(t["is_live"])
        self.assertEqual(t["by_market"]["US"]["status"], "live")
        self.assertEqual(t["by_market"]["CN"]["status"], "closed_zero")
        self.assertAlmostEqual(t["factor_detail"]["SMH"]["local_ret_pct"], 2.0, places=2)
        self.assertEqual(t["factor_detail"]["SMH"]["market_status"], "live")

    def test_t6_2026_0701_hk_holiday(self):
        now, st, ph = self._st("2026-07-01 10:30")
        self.assertFalse(st["markets"]["HK"]["is_trading_day"])
        self.assertFalse(st["traded_since_ref"]["HK"])
        self.assertNotIn("HK", st["active_markets"])
        bundle = make_bundle(now, "2026-06-30", "2026-07-01", {"IDX:HSI": 0.02})
        out = R8.build_live_now_r8(now=now, fetch=False, bundle=bundle)
        t = _blk(out)
        self.assertEqual(t["by_market"]["HK"]["status"], "closed_zero")
        self.assertEqual(t["factor_detail"]["HSI"]["quality"], "closed_zero")
        self.assertEqual(t["factor_detail"]["HSI"]["local_ret_pct"], 0.0)

    def test_t7_t8_2027_new_year_extended_post_target(self):
        # 12-31 美股盘后（BJ 01-01 08:35 = ET 12-31 19:35）与盘后已收空窗/周末
        # 均以 12-31 常规收盘为锚、用延长时段最新价计入 01-04 目标累计；不再回退 carry。
        cases = [("2027-01-01 08:35", "live", "US"),
                 ("2027-01-01 09:35", "closed", None),
                 ("2027-01-03 10:00", "closed", None)]
        for s, exp_phase, exp_active in cases:
            now, st, ph = self._st(s)
            self.assertEqual(st["target_date"], "2027-01-04")
            self.assertEqual(st["ref_date"], "2026-12-31")
            self.assertEqual(ph["phase"], exp_phase, s)
            self.assertTrue(st["us_ext_post"], s)
            self.assertTrue(st["sessions_since_ref"], s)
            self.assertTrue(st["traded_since_ref"]["US"], s)
            self.assertFalse(st["traded_since_ref"]["CN"], s)
            self.assertEqual(st["active_markets"], [exp_active] if exp_active else [], s)
            # 盘后交易与盘后结束后的延长时段空窗统一显示“盘后”，不再区分“盘后已收/盘前”
            self.assertTrue(st["markets"]["US"]["short_label"].startswith("盘后"), s)
            if s.startswith("2027-01-01 09:35"):
                self.assertEqual(ph["detail"].split("美股：")[1].split("（")[0], "美股盘后", s)
            bundle = make_bundle(now, "2026-12-31", "2027-01-04", {"US:SMH": 0.02})
            out = R8.build_live_now_r8(now=now, fetch=False, bundle=bundle)
            t = _blk(out)
            self.assertEqual(out["schema_version"], "r8.live_now.v1")
            self.assertEqual(out["target_date"], "2027-01-04")
            self.assertEqual(out["ref_date"], "2026-12-31")
            self.assertEqual(out["valuation_date"], "2027-01-04")
            self.assertEqual(t["calc_basis"], "target_settlement")
            self.assertIsNone(t["carry_from"])
            self.assertEqual(t["mode"], "live")
            self.assertEqual(t["by_market"]["CN"]["status"], "closed_zero")
            self.assertEqual(t["by_market"]["HK"]["status"], "closed_zero")
            self.assertEqual(t["by_market"]["US"]["status"], "live" if exp_active else "traded")
            self.assertAlmostEqual(t["factor_detail"]["SMH"]["local_ret_pct"], 2.0, places=2)
            self.assertEqual(t["factor_detail"]["SMH"]["quality"], "ok")
            self.assertTrue(t["by_market"]["US"].get("ext_post"))
            us_basis = t["by_market"]["US"].get("price_basis")
            self.assertIn(us_basis, ("post", "pause", "extended_close"), s)
            self.assertEqual(t["factor_detail"]["SMH"].get("price_basis"), us_basis)
            first_us = next(p for p in t["positions"] if p["effective_market"] == "US")
            self.assertEqual(first_us.get("price_basis"), us_basis)
            self.assertEqual(t["is_live"], exp_phase == "live")
            if exp_phase == "closed":
                self.assertIn("盘后延长时段行情已计入", t["phase_detail"])
            chain = t["target_meta"]["anchor_chain"]
            self.assertEqual(chain[0]["kind"], "official")
            self.assertEqual(chain[0]["date"], "2026-12-30")
            self.assertTrue(any(x["kind"] == "eod_provisional" and x["date"] == "2026-12-31" for x in chain))

    def test_t7c_post_close_base_uses_provider_regular_close_not_prev_close(self):
        # 日频 PM 尚未写入 P 日美股收盘时，基准必须是报价自带的 P 日常规收盘（431.04），
        # 不能用 prev_close（前一日收盘，否则重复计入 P 日涨跌）
        now, st, ph = self._st("2027-01-01 09:35")
        bundle = make_bundle(now, "2026-12-31", "2027-01-04", {"US:SMH": 0.02})
        q = bundle["quotes"]["US:SMH"]
        q["prev_close"] = float(q["regular_price"]) * 0.5
        out = R8.build_live_now_r8(now=now, fetch=False, bundle=bundle)
        fd = _blk(out)["factor_detail"]["SMH"]
        self.assertEqual(fd["ref_date_used"], "provider_regular_close")
        self.assertAlmostEqual(fd["ref_price"], q["regular_price"], places=4)
        self.assertAlmostEqual(fd["local_ret_pct"], 2.0, places=2)
        self.assertEqual(fd["quality"], "ok")

    def test_t7d_weekday_pre_open_uses_extended_post_target(self):
        # 普通交易日 09:05 北京 = 前一美东交易日 20:05（盘后已收、夜盘未开）：
        # 盘前 stage 仍用前一美股交易日的延长时段价按今日目标累计展示，而非沿用上日收盘
        now, st, ph = self._st("2027-01-04 09:05")
        self.assertEqual(st["target_date"], "2027-01-04")
        self.assertEqual(st["ref_date"], "2026-12-31")
        self.assertTrue(st["us_ext_post"])
        self.assertEqual(ph["phase"], "pre_open")
        self.assertEqual(ph["mode"], "live")
        bundle = make_bundle(now, "2026-12-31", "2027-01-04", {"US:SMH": 0.03})
        out = R8.build_live_now_r8(now=now, fetch=False, bundle=bundle)
        t = _blk(out)
        self.assertEqual(t["calc_basis"], "target_settlement")
        self.assertEqual(t["by_market"]["US"]["status"], "traded")
        self.assertEqual(t["by_market"]["CN"]["status"], "closed_zero")
        self.assertAlmostEqual(t["factor_detail"]["SMH"]["local_ret_pct"], 3.0, places=2)

    def test_t7b_after_midnight_us_regular_stays_on_prev_nav_day(self):
        # 北京时间 2027-01-01 00:30 = 美东 12-31 11:30（美股常规盘中）：
        # 估值日仍为 12-31（官方净值日），不能因北京跨零点跳到 01-04 并把美股判为未开市
        now, st, ph = self._st("2027-01-01 00:30")
        self.assertEqual(st["today"], "2027-01-01")
        self.assertEqual(st["eval_date"], "2026-12-31")
        self.assertEqual(st["target_date"], "2026-12-31")
        self.assertEqual(st["ref_date"], "2026-12-30")
        self.assertTrue(st["hold_prev_nav"])
        self.assertEqual(ph["phase"], "live")
        self.assertEqual(st["active_markets"], ["US"])
        self.assertTrue(st["traded_since_ref"]["US"])
        self.assertTrue(st["traded_since_ref"]["CN"])
        self.assertTrue(st["traded_since_ref"]["HK"])
        bundle = make_bundle(now, "2026-12-30", "2026-12-31",
                             {"US:SMH": 0.02, "US:QQQ": 0.015, "IDX:399006": 0.005, "IDX:HSI": 0.004})
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            with mock.patch.object(E, "RT_OUT", tmp), mock.patch.object(R8, "RT_OUT", tmp), \
                 mock.patch.object(E, "load_eod_block", lambda d: None), \
                 mock.patch.object(E, "_eod_path", lambda d: tmp / f"eod_{d.replace('-', '')}.json"), \
                 mock.patch.object(E, "freeze_eod", lambda *a, **k: None):
                out = R8.build_live_now_r8(now=now, fetch=False, bundle=bundle)
        t = _blk(out)
        self.assertEqual(out["phase"], "live")
        self.assertEqual(t["calc_basis"], "target_settlement")
        self.assertEqual(t["valuation_date"], "2026-12-31")
        self.assertEqual(t["target_date"], "2026-12-31")
        self.assertEqual(t["ref_date"], "2026-12-30")
        self.assertTrue(t["is_live"])
        self.assertEqual(t["by_market"]["US"]["status"], "live")
        self.assertEqual(t["by_market"]["CN"]["status"], "traded")
        self.assertEqual(t["by_market"]["HK"]["status"], "traded")
        self.assertEqual(t["factor_detail"]["CN"]["quality"], "ok")
        self.assertEqual(t["factor_detail"]["HSI"]["quality"], "ok")
        self.assertEqual(t["factor_detail"]["SMH"]["quality"], "ok")
        self.assertGreater(t["quality"]["usable_weight_pct"], 95.0)
        # 05:15 北京（美股 12-31 收盘+10 分钟已过）推进到下一官方日 01-04；
        # 但美东仍是 12-31 16:15 盘后延长时段，继续按 01-04 目标累计实时展示
        now2, st2, ph2 = self._st("2027-01-01 05:15")
        self.assertEqual(st2["eval_date"], "2027-01-01")
        self.assertEqual(st2["target_date"], "2027-01-04")
        self.assertEqual(st2["ref_date"], "2026-12-31")
        self.assertFalse(st2["hold_prev_nav"])
        self.assertTrue(st2["us_ext_post"])
        self.assertEqual(ph2["phase"], "live")
        self.assertEqual(st2["active_markets"], ["US"])

    def test_normal_weekday_after_midnight_us_regular_live(self):
        # 普通周二 00:30 北京 = 周一 11:30 ET：目标仍应是周一（美股盘中），而非周二
        now, st, ph = self._st("2026-12-29 00:30")
        self.assertEqual(st["eval_date"], "2026-12-28")
        self.assertEqual(st["target_date"], "2026-12-28")
        self.assertEqual(st["ref_date"], "2026-12-25")
        self.assertEqual(ph["phase"], "live")
        self.assertEqual(st["active_markets"], ["US"])
        self.assertTrue(st["traded_since_ref"]["US"])
        # 05:15 北京 = 16:15 ET，12-28 收盘完成 -> 不再延续
        now2, st2, ph2 = self._st("2026-12-29 05:15")
        self.assertEqual(st2["eval_date"], "2026-12-29")
        self.assertFalse(st2["hold_prev_nav"])

    def test_t8b_2027_0104_live_target_anchor_chain(self):
        now, st, ph = self._st("2027-01-04 10:30")
        self.assertEqual(st["target_date"], "2027-01-04")
        self.assertEqual(st["ref_date"], "2026-12-31")
        self.assertEqual(ph["phase"], "live")
        self.assertEqual(set(st["active_markets"]), {"CN", "HK", "US"})
        bundle = make_bundle(now, "2026-12-31", "2027-01-04", {"US:SMH": 0.01, "IDX:399006": 0.005})
        out = R8.build_live_now_r8(now=now, fetch=False, bundle=bundle)
        t = _blk(out)
        self.assertEqual(t["calc_basis"], "target_settlement")
        self.assertEqual(t["valuation_date"], "2027-01-04")
        self.assertEqual(t["anchor"]["kind"], "provisional_eod_chain")
        self.assertAlmostEqual(t["anchor"]["effective_nav"], 3.166, places=4)
        self.assertEqual(len(t["anchor"]["chain"]), 2)
        self.assertEqual(t["window_days"], 4)
        self.assertEqual(t["fee_days"], 4)
        # 周末无新时段：目标累计与单日口径仅差 3 天费用
        self.assertAlmostEqual(t["g4_pct"] - t["day_delta"]["g4_pct"], -3 * 0.014 / 365 * 100, delta=0.005)

    def test_t9_good_friday_and_april2(self):
        now, st, ph = self._st("2027-03-26 22:30")  # 美东 10:30 Good Friday
        self.assertEqual(RQ.us_session_at(now)["session"], "closed")
        self.assertFalse(st["traded_since_ref"]["US"])
        self.assertNotIn("US", st["active_markets"])
        now2, st2, ph2 = self._st("2027-04-02 22:30")  # 美东 10:30 正常交易日
        self.assertEqual(RQ.us_session_at(now2)["session"], "regular")
        self.assertIn("US", st2["active_markets"])

    def test_t10_2026_1231_1600_target_today(self):
        now, st, ph = self._st("2026-12-31 16:00")
        self.assertEqual(st["target_date"], "2026-12-31")
        self.assertEqual(st["ref_date"], "2026-12-30")
        self.assertIn("US", st["active_markets"])
        bundle = make_bundle(now, "2026-12-30", "2026-12-31", {"US:SMH": 0.01})
        out = R8.build_live_now_r8(now=now, fetch=False, bundle=bundle)
        t = _blk(out)
        self.assertEqual(t["calc_basis"], "target_settlement")
        self.assertEqual(t["anchor"]["kind"], "official_prev")
        self.assertAlmostEqual(t["anchor"]["effective_nav"], 3.1786, places=4)
        self.assertEqual(t["valuation_date"], "2026-12-31")
        self.assertEqual(t["fee_days"], 1)

    def test_t11_2025_1001_0800_extended_post_fx_carried(self):
        # 10-01 08:00 北京 = 09-30 20:00 ET（美股盘后刚结束）：延长时段已计入目标累计，
        # 但 A/HK 长假休市计 0，汇率仍按参考日 PBOC 中间价（FX 贡献 0）
        now, st, ph = self._st("2025-10-01 08:00")
        self.assertEqual(st["target_date"], "2025-10-09")
        self.assertEqual(st["ref_date"], "2025-09-30")
        self.assertTrue(st["sessions_since_ref"])
        self.assertTrue(st["us_ext_post"])
        self.assertEqual(ph["phase"], "closed")
        self.assertEqual(ph["mode"], "live")
        fx = R8.resolve_fx_r8("2025-10-09", "2025-09-30", {"fx": {}}, now, st)
        self.assertEqual(fx["_meta"]["source"], "pboc_mid_carried")
        self.assertEqual(fx["USD"]["move_pct"], 0.0)
        self.assertEqual(fx["HKD"]["move_pct"], 0.0)
        bundle = make_bundle(now, "2025-09-30", "2025-10-09", {"US:SMH": 0.02})
        out = R8.build_live_now_r8(now=now, fetch=False, bundle=bundle)
        t = _blk(out)
        self.assertEqual(t["calc_basis"], "target_settlement")
        self.assertEqual(t["valuation_date"], "2025-10-09")
        self.assertEqual(t["target_meta"]["target_date"], "2025-10-09")
        self.assertEqual(t["by_market"]["US"]["status"], "traded")
        self.assertEqual(t["by_market"]["CN"]["status"], "closed_zero")
        self.assertAlmostEqual(t["factor_detail"]["SMH"]["local_ret_pct"], 2.0, places=2)

    def test_t12_regular_day_target_equals_day_delta(self):
        now, st, ph = self._st("2026-04-10 14:00")
        self.assertEqual(st["target_date"], "2026-04-10")
        self.assertEqual(st["ref_date"], "2026-04-09")
        self.assertEqual(st["active_markets"], ["CN", "HK", "US"])
        bundle = make_bundle(now, "2026-04-09", "2026-04-10",
                             {"US:SMH": 0.012, "IDX:399006": -0.004, "US:NVDA": 0.02})
        out = R8.build_live_now_r8(now=now, fetch=False, bundle=bundle)
        t = _blk(out)
        self.assertEqual(t["calc_basis"], "target_settlement")
        self.assertAlmostEqual(t["g4_pct"], t["day_delta"]["g4_pct"], delta=1e-6)
        self.assertAlmostEqual(t["g3_pct"], t["day_delta"]["g3_pct"], delta=1e-6)
        self.assertAlmostEqual(t["g5_pct"], t["day_delta"]["g5_pct"], delta=1e-6)
        self.assertEqual(len(t["anchor"]["chain"]), 1)

    def test_t13_freeze_gating_historical(self):
        nav_dates = [d for d in G.DATES if d <= "2025-10-08"]
        navs = {d: G.NAV[d] for d in nav_dates}
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            with mock.patch.object(E, "RT_OUT", tmp), mock.patch.object(R8, "RT_OUT", tmp), \
                 mock.patch.object(G, "NAV", navs), mock.patch.object(G, "DATES", nav_dates):
                # 10-01 / 10-02 / 10-08 期间均为 live 或早盘，不冻结目标 EOD
                for s in ("2025-10-01 22:30", "2025-10-02 22:30", "2025-10-08 22:30"):
                    now = datetime.fromisoformat(s).replace(tzinfo=BJ)
                    st = R8.resolve_r8_state(now)
                    b = make_bundle(now, st["ref_date"], st["target_date"], {"US:SMH": 0.01})
                    R8.build_live_now_r8(now=now, fetch=False, bundle=b)
                for d in ("2025-10-01", "2025-10-02", "2025-10-08", "2025-10-09"):
                    self.assertFalse((tmp / f"eod_{d.replace('-', '')}.json").exists(), d)
                # 10-10 04:30 北京：10-09 相关市场常规收盘完成 -> 构建并冻结 10-09 EOD
                now = datetime.fromisoformat("2025-10-10 04:30").replace(tzinfo=BJ)
                st = R8.resolve_r8_state(now)
                self.assertEqual(st["target_date"], "2025-10-10")
                self.assertEqual(st["ref_date"], "2025-10-09")
                self.assertTrue(R8.eod_complete("2025-10-09", now))
                self.assertFalse(R8.eod_complete("2025-10-09", datetime(2025, 10, 10, 4, 5, tzinfo=BJ)))
                b = make_bundle(now, "2025-10-09", "2025-10-10", {"US:SMH": 0.01})
                out = R8.build_live_now_r8(now=now, fetch=False, bundle=b)
                self.assertTrue((tmp / "eod_20251009.json").exists())
                self.assertEqual(out["prev_close"]["valuation_date"], "2025-10-09")
                # 再次调用不覆盖已冻结 EOD
                frozen = json.loads((tmp / "eod_20251009.json").read_text(encoding="utf-8"))
                out2 = R8.build_live_now_r8(now=datetime(2025, 10, 10, 5, 0, tzinfo=BJ),
                                            fetch=False, bundle=b)
                again = json.loads((tmp / "eod_20251009.json").read_text(encoding="utf-8"))
                self.assertEqual(frozen["est_nav_g4"], again["est_nav_g4"])
                self.assertEqual(out2["prev_close"]["valuation_date"], "2025-10-09")

    def test_eod_calendar_helpers(self):
        # 官方日历 2022-2027：法定披露非交易日仅 2022-12-31 / 2023-12-31 / 2024-06-30
        days, _ = MC.load_official_calendar()
        self.assertEqual(days[0], "2022-01-04")  # 2022-01-01 为周六，非官方净值日
        stat = [d for d in days if MC.cn_day_info(d)["is_trading"] is False and (d.endswith("06-30") or d.endswith("12-31"))]
        self.assertEqual(stat, ["2022-12-31", "2023-12-31", "2024-06-30"])
        self.assertTrue(MC.is_official_nav_day("2027-06-30"))
        self.assertTrue(MC.is_official_nav_day("2027-12-31"))
        self.assertFalse(MC.is_official_nav_day("2027-01-01"))
        # 2025-10-01 三地：CN/HK 休、US 交易（与官方日历一致）
        self.assertFalse(MC.cn_day_info("2025-10-01")["is_trading"])
        self.assertFalse(MC.hk_day_info("2025-10-01")["is_trading"])
        self.assertTrue(MC.us_day_info("2025-10-01")["is_trading"])
        # 2026-12-31 港股半日市
        self.assertTrue(MC.hk_day_info("2026-12-31")["is_half_day"])


if __name__ == "__main__":
    unittest.main()
