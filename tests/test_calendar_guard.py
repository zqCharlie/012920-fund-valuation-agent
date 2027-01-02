# -*- coding: utf-8 -*-
"""官方净值日历不可用时必须显式报错，禁止回落 today。"""
import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fundcore import realtime_engine as RT  # noqa: E402


class _Ctx:
    code = "TEST"


class CalendarGuardTest(unittest.TestCase):
    def _resolve(self, cal, nav_dates, now="2027-01-02T14:00:00+08:00"):
        with patch.object(RT, "_official_calendar", return_value=cal), \
             patch.object(RT, "_load_nav_dates", return_value=nav_dates):
            return RT.resolve_target(_Ctx(), datetime.fromisoformat(now))

    def test_empty_calendar_raises(self):
        with self.assertRaises(RT.CalendarUnavailable):
            self._resolve([], ["2026-12-30", "2026-12-31"])

    def test_calendar_ending_yesterday_raises(self):
        cal = [{"date": "2026-12-30", "is_official_nav_day": 1},
               {"date": "2026-12-31", "is_official_nav_day": 1}]
        with self.assertRaises(RT.CalendarUnavailable):
            self._resolve(cal, ["2026-12-31"])

    def test_weekend_rolls_to_next_official_nav_day(self):
        cal = [{"date": "2026-12-31", "is_official_nav_day": 1},
               {"date": "2027-01-04", "is_official_nav_day": 1},
               {"date": "2027-01-05", "is_official_nav_day": 1}]
        out = self._resolve(cal, ["2026-12-30", "2026-12-31"])
        self.assertEqual(out["today"], "2027-01-02")
        self.assertEqual(out["target_date"], "2027-01-04")
        self.assertEqual(out["ref_date"], "2026-12-31")

    def test_normal_calendar_unchanged(self):
        cal = [{"date": "2026-12-31", "is_official_nav_day": 1},
               {"date": "2027-01-04", "is_official_nav_day": 1}]
        out = self._resolve(cal, ["2026-12-31"])
        self.assertEqual(out["target_date"], "2027-01-04")
        self.assertEqual(out["calendar"], "official_nav_calendar")

    def test_inspect_fund_marks_calendar_missing(self):
        from fundcore import realtime_refresh as RR
        fund = {"code": "TEST", "name": "TEST", "kind": "v3", "ctx": _Ctx()}
        with patch.object(RR, "expected_state", side_effect=RT.CalendarUnavailable("missing cal")), \
             patch.object(RR, "_read_json", return_value=None):
            item = RR.inspect_fund(Path("."), fund, datetime(2027, 1, 2, 14, tzinfo=ZoneInfo("Asia/Shanghai")))
        self.assertFalse(item["valid"])
        self.assertEqual(item["reason"], "calendar_unavailable")
        self.assertEqual(item["expected"]["calendar_source"], "missing")


if __name__ == "__main__":
    unittest.main()
