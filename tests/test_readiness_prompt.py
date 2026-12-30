#!/usr/bin/env python3
"""Readiness flags reach the Daily Pulse prompt only as fixed phrases, never as values."""
import os
import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

SRC_DIR = Path(__file__).resolve().parent.parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import daily_pulse

DAY = datetime(2026, 10, 25)


class ReadinessPromptTests(unittest.TestCase):
    @patch("daily_pulse.readiness.get_living_readiness")
    @unittest.skipIf(os.environ.get("CADENCE_PUBLIC_EDITION", "").strip().lower() in ("1", "true", "yes"), "Biometric LLM prompt text disabled in public edition")
    def test_flags_become_fixed_phrases_without_values(self, mock_bio):
        mock_bio.return_value = {"available": True, "readiness": "normal", "low_sleep": True, "rested_days": True,
                                 "sleep_hours": 5.4, "readiness_score": 71.0, "days_since_trained": 4}
        prompt = daily_pulse.compose_daily_pulse_prompt(DAY)["prompt"]
        self.assertIn("low-cognitive-load", prompt)
        self.assertIn("Well rested after several days off", prompt)
        for leaked in ("5.4", "71", "days_since", "4 days"):
            self.assertNotIn(leaked, prompt)

    @patch("daily_pulse.readiness.get_living_readiness")
    def test_rested_phrase_is_suppressed_in_recovery(self, mock_bio):
        mock_bio.return_value = {"available": True, "readiness": "recovery", "rested_days": True}
        self.assertNotIn("Well rested", daily_pulse.compose_daily_pulse_prompt(DAY)["prompt"])


def setUpModule():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import _hermetic
    _hermetic.offline_weather()


if __name__ == "__main__":
    unittest.main()
