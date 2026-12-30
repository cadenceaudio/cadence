#!/usr/bin/env python3
"""The Daily Pulse prompt names its daypart so curator copy matches the shift (no 'afternoon' at 7:30 PM)."""
import os
import sys
import unittest
from datetime import datetime
from unittest.mock import patch

SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import daily_pulse

BIO = {"available": True, "readiness": "normal", "sleep_hours": 7.5, "trained_today": True}
EVENING = datetime(2026, 11, 7, 19, 30)


def setUpModule():
    try:
        import _hermetic
    except ImportError:
        from tests import _hermetic
    _hermetic.no_ip_geolocation()


@patch("daily_pulse.readiness.get_living_readiness", return_value=dict(BIO))
class TestDaypartPrompt(unittest.TestCase):
    def test_evening_phase_named_in_prompt(self, _bio):
        ctx = daily_pulse.compose_daily_pulse_prompt(EVENING, phase="evening")
        self.assertIn("Time of day: Evening session", ctx["prompt"])
        self.assertNotIn("Afternoon session", ctx["prompt"])
        self.assertEqual(ctx["daypart"], "evening")

    def test_clock_fallback_without_phase(self, _bio):
        ctx = daily_pulse.compose_daily_pulse_prompt(EVENING)
        self.assertIn("Time of day: Evening session", ctx["prompt"])

    def test_scheduled_phase_overrides_clock(self, _bio):
        ctx = daily_pulse.compose_daily_pulse_prompt(EVENING, phase="afternoon")
        self.assertIn("Time of day: Afternoon session", ctx["prompt"])
        self.assertEqual(ctx["daypart"], "afternoon")

    @unittest.skipIf(os.environ.get("CADENCE_PUBLIC_EDITION", "").strip().lower() in ("1", "true", "yes"), "Biometric LLM prompt text disabled in public edition")
    def test_workout_clause_is_neutral(self, _bio):
        ctx = daily_pulse.compose_daily_pulse_prompt(EVENING, phase="evening")
        self.assertIn("let the energy target set the intensity", ctx["prompt"])
        for forced in ("cooldown", "parasympathetic", "strength workout"):
            self.assertNotIn(forced, ctx["prompt"])

    def test_morning_phase(self, _bio):
        ctx = daily_pulse.compose_daily_pulse_prompt(datetime(2026, 11, 7, 8, 0), phase="morning")
        self.assertIn("Time of day: Morning session", ctx["prompt"])


if __name__ == "__main__":
    unittest.main()
