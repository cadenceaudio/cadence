"""
tests/test_profile_baselines.py
Unit tests verifying Athlete Profile & Diurnal Baselines configuration and circadian fallback behavior.
"""
from datetime import datetime
import os
import sys
import unittest
from unittest.mock import patch

SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import config
from pulse.context import resolve_circadian_biometric_profile, compose_daily_pulse_prompt


class TestProfileBaselines(unittest.TestCase):
    def test_baseline_wake_time_anchors_circadian_when_no_live_wake(self):
        ref_day = datetime(2026, 11, 5, 8, 0, 0) # 8:00 AM

        with patch.object(config, "BASELINE_WAKE_TIME", "09:00"):
            # 8:00 AM is before 9:00 AM wake -> Night
            profile_before_wake = resolve_circadian_biometric_profile(
                readiness_level="normal",
                dt=ref_day,
                wake_dt=None,
            )
            self.assertEqual(profile_before_wake["circadian_phase"], "night")

        ref_day_morn = datetime(2026, 11, 5, 10, 0, 0) # 10:00 AM
        with patch.object(config, "BASELINE_WAKE_TIME", "09:00"):
            # 10:00 AM is within 5h after 9:00 AM wake -> Morning
            profile_after_wake = resolve_circadian_biometric_profile(
                readiness_level="normal",
                dt=ref_day_morn,
                wake_dt=None,
            )
            self.assertEqual(profile_after_wake["circadian_phase"], "morning")

    def test_live_wake_overrides_baseline_wake_time(self):
        ref_day = datetime(2026, 11, 5, 7, 0, 0) # 7:00 AM
        live_wake = datetime(2026, 11, 5, 6, 0, 0) # 6:00 AM live wake

        with patch.object(config, "BASELINE_WAKE_TIME", "09:00"):
            # Even though baseline is 9:00 AM, live wake is 6:00 AM.
            # At 7:00 AM, live wake makes it Morning!
            profile = resolve_circadian_biometric_profile(
                readiness_level="normal",
                dt=ref_day,
                wake_dt=live_wake,
            )
            self.assertEqual(profile["circadian_phase"], "morning")

    def test_baseline_bedtime_shifts_night_boundary(self):
        ref_day_eve = datetime(2026, 11, 5, 21, 30, 0) # 9:30 PM

        # Default bedtime is 22:00 -> 9:30 PM is evening
        with patch.object(config, "BASELINE_BEDTIME", "23:00"):
            profile_eve = resolve_circadian_biometric_profile(
                readiness_level="normal",
                dt=ref_day_eve,
            )
            self.assertEqual(profile_eve["circadian_phase"], "evening")

        # Custom bedtime at 21:00 -> 9:30 PM is night
        with patch.object(config, "BASELINE_BEDTIME", "21:00"):
            profile_night = resolve_circadian_biometric_profile(
                readiness_level="normal",
                dt=ref_day_eve,
            )
            self.assertEqual(profile_night["circadian_phase"], "night")

    @patch("pulse.context.weather_context.get_current_weather", return_value={"temp_f": 68, "condition": "Clear", "season": "Autumn", "vibe_hint": "Warm afternoon"})
    def test_compose_prompt_includes_athlete_name_when_configured(self, mock_weather):
        dt = datetime(2026, 11, 5, 10, 0, 0)
        with patch.object(config, "ATHLETE_NAME", "Chris"):
            res = compose_daily_pulse_prompt(dt)
            self.assertIn("Daily Soundtrack for Chris", res["prompt"])
            self.assertEqual(res["athlete_name"], "Chris")

        with patch.object(config, "ATHLETE_NAME", ""):
            res_anon = compose_daily_pulse_prompt(dt)
            self.assertNotIn("Daily Soundtrack for Chris", res_anon["prompt"])
            self.assertEqual(res_anon["athlete_name"], "")


if __name__ == "__main__":
    unittest.main()
