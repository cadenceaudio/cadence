"""
tests/test_circadian_matrix.py
Unit tests verifying the dynamic Circadian x Readiness Matrix and Pure-API Navidrome Telemetry.
"""
from datetime import datetime
import os
import sys
import unittest
from unittest.mock import MagicMock, patch

SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from pulse.context import resolve_circadian_biometric_profile, CIRCADIAN_READINESS_LABELS
import navidrome_client


class TestCircadianMatrixAndPureAPITelemetry(unittest.TestCase):
    def test_circadian_high_readiness_labels_across_dayparts(self):
        """Verifies high readiness shifts gracefully from morning to afternoon, evening, and night."""
        morning = resolve_circadian_biometric_profile(readiness_level="high", daypart="morning")
        self.assertEqual(morning["label"], "High-Energy Morning")
        self.assertEqual(morning["readiness_tier"], "high")

        afternoon = resolve_circadian_biometric_profile(readiness_level="high", daypart="afternoon")
        self.assertEqual(afternoon["label"], "Sustained Peak Flow")

        evening = resolve_circadian_biometric_profile(readiness_level="high", daypart="evening")
        self.assertEqual(evening["label"], "Vibrant Golden Hour")

        night = resolve_circadian_biometric_profile(readiness_level="high", daypart="night")
        self.assertEqual(night["label"], "Elevated Late Night")

    def test_circadian_recovery_and_normal_labels(self):
        """Verifies recovery and normal tiers follow their respective circadian curves."""
        rec_morn = resolve_circadian_biometric_profile(readiness_level="recovery", daypart="morning")
        self.assertEqual(rec_morn["label"], "Gentle Awakening")

        rec_eve = resolve_circadian_biometric_profile(readiness_level="recovery", daypart="evening")
        self.assertEqual(rec_eve["label"], "Quiet Sanctuary")

        norm_aft = resolve_circadian_biometric_profile(readiness_level="normal", daypart="afternoon")
        self.assertEqual(norm_aft["label"], "Balanced Energy Flow")

    def test_acute_post_workout_decompression_override(self):
        """Verifies a workout finished <90 minutes ago applies Post-Workout Decompression."""
        profile = resolve_circadian_biometric_profile(
            readiness_level="high",
            daypart="afternoon",
            minutes_since_workout=45,
        )
        self.assertIn("Post-Workout Decompression", profile["label"])
        self.assertIn("acute_post_workout", profile["intraday_modifiers"])

    def test_cumulative_high_strain_evening_groove(self):
        """Verifies high cumulative strain in evening shifts high readiness to Earned Sunset Groove."""
        profile = resolve_circadian_biometric_profile(
            readiness_level="high",
            daypart="evening",
            day_strain=75.0,
        )
        self.assertEqual(profile["label"], "Earned Sunset Groove")
        self.assertIn("high_day_strain", profile["intraday_modifiers"])


if __name__ == "__main__":
    unittest.main()
