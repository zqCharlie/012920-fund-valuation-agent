# -*- coding: utf-8 -*-
"""V0.8.0 T14 长假窗口回放脚本与附件一致性测试."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import r8_holiday_replay as HR  # noqa: E402


class TestR8HolidayReplay(unittest.TestCase):
    def test_artifact_and_windows(self):
        path = ROOT / "output" / "r8_holiday_replay.json"
        self.assertTrue(path.exists())
        d = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(d["schema"], "r8.holiday_replay.v1")
        self.assertEqual(len(d["rows"]), 7)
        self.assertEqual([r["T"] for r in d["rows"]], [t for t, _ in HR.WINDOWS])
        self.assertEqual(d["summary"]["over_2pp_count"], 2)
        self.assertAlmostEqual(d["summary"]["mae_g4_pp"], 1.191, places=2)

    def test_replay_one_window_reproducible(self):
        r = HR.replay_window("2025-10-09", "2025 国庆后首个官方日")
        self.assertEqual(r["P"], "2025-09-30")
        self.assertAlmostEqual(r["official_ret_pct"], 2.847, places=2)
        self.assertAlmostEqual(r["g4_pct"], 3.385, places=2)
        self.assertAlmostEqual(r["err_g4_pp"], 0.538, places=2)
        self.assertFalse(r["over_2pp"])
        self.assertGreater(r["weights_effective_pct"], 90)


if __name__ == "__main__":
    unittest.main()
