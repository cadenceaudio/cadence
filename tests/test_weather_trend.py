import os
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pulse import weather_trend as wt
from pulse.classifier import classify_vibe_archetype_with_reason


class WeatherTrendTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.object(wt, "TREND_FILE", Path(self.tmp.name) / "weather_trend.json")
        p.start()
        self.addCleanup(p.stop)
        h = mock.patch.object(wt, "_history_temps", return_value={})
        h.start()
        self.addCleanup(h.stop)

    def _seed(self, temps, today=date(2026, 11, 10)):
        for i, t in enumerate(temps, start=1):
            wt.record_temp(t, date.fromordinal(today.toordinal() - i))

    def test_baseline_needs_three_days(self):
        self._seed([50, 52])
        self.assertIsNone(wt.baseline_f(date(2026, 11, 10)))
        wt.record_temp(51, date(2026, 11, 7))
        self.assertAlmostEqual(wt.baseline_f(date(2026, 11, 10)), 51.0, places=3)

    def test_ordinary_cold_is_not_a_snap(self):
        self.assertFalse(wt.is_cold_snap(34.0, 33.0))   # a winter week: 34 F is normal
        self.assertTrue(wt.is_cold_snap(42.0, 55.0))    # a real drop
        self.assertFalse(wt.is_cold_snap(45.0, None))   # no baseline: only genuine cold
        self.assertTrue(wt.is_cold_snap(30.0, None))

    def test_no_repeat_and_weekly_cap(self):
        today = date(2026, 11, 10)
        wt.record_pick("analog_warmth", date(2026, 11, 8))
        self.assertIn("analog_warmth", wt.blocked_archetypes(today))        # 2 days ago
        self.assertNotIn("analog_warmth", wt.blocked_archetypes(date(2026, 11, 12)))  # 4 days ago
        wt.record_pick("analog_warmth", date(2026, 11, 7))
        self.assertIn("analog_warmth", wt.blocked_archetypes(date(2026, 11, 12)))     # twice this week
        wt.record_pick("analog_warmth", today)
        self.assertNotIn("analog_warmth", wt.blocked_archetypes(today))     # today's own pick stays usable

    def test_classifier_respects_trend(self):
        dt = datetime(2026, 11, 10, 7, 0)  # Tuesday morning
        w = {"condition": "Clear", "temp_f": 45}
        snap = {"baseline_f": 56.0, "blocked": set()}
        self.assertEqual(classify_vibe_archetype_with_reason(weather=w, dt=dt, weather_trend=snap)[0].key, "analog_warmth")
        blocked = {"baseline_f": 56.0, "blocked": {"analog_warmth"}}
        self.assertNotEqual(classify_vibe_archetype_with_reason(weather=w, dt=dt, weather_trend=blocked)[0].key, "analog_warmth")
        normal = {"baseline_f": 47.0, "blocked": set()}
        self.assertNotEqual(classify_vibe_archetype_with_reason(weather=w, dt=dt, weather_trend=normal)[0].key, "analog_warmth")


if __name__ == "__main__":
    unittest.main()
