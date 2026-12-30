"""tests/test_whoop_workout_alignment.py
Unit tests for WHOOP workout alignment and fallback hierarchy in hevy_alignment.
"""
from datetime import datetime
import unittest
from unittest.mock import patch

import hevy_alignment
import whoop_telemetry


class TestWhoopWorkoutAlignment(unittest.TestCase):

    def test_whoop_workout_alignment_daily_strain(self):
        dt = datetime(2026, 11, 11, 16, 0, 0)
        payload = {
            "available": True,
            "day": "2026-11-11",
            "is_stale": False,
            "day_strain": 12.4,
            "workouts": [],
        }
        res = whoop_telemetry.get_whoop_workout_alignment(dt=dt, payload=payload)
        self.assertIsNotNone(res)
        self.assertTrue(res["is_trained_today"])
        self.assertEqual(res["status"], "completed")
        self.assertEqual(res["source"], "whoop")
        self.assertIn("Strain 12.4", res["subtitle"])
        self.assertEqual(res["tint"], "green")

    def test_whoop_workout_alignment_low_strain_no_workout(self):
        dt = datetime(2026, 11, 11, 16, 0, 0)
        payload = {
            "available": True,
            "day": "2026-11-11",
            "is_stale": False,
            "day_strain": 6.2,
            "workouts": [],
        }
        res = whoop_telemetry.get_whoop_workout_alignment(dt=dt, payload=payload)
        self.assertIsNone(res)

    def test_whoop_workout_alignment_discrete_workout(self):
        dt = datetime(2026, 11, 11, 16, 0, 0)
        payload = {
            "available": True,
            "day": "2026-11-11",
            "is_stale": False,
            "day_strain": 8.0,
            "workouts": [
                {
                    "sport_name": "Running",
                    "start": "2026-11-11T14:00:00Z",
                    "end": "2026-11-11T14:45:00Z",
                }
            ],
        }
        res = whoop_telemetry.get_whoop_workout_alignment(dt=dt, payload=payload)
        self.assertIsNotNone(res)
        self.assertTrue(res["is_trained_today"])
        self.assertEqual(res["routine_title"], "Running")
        self.assertEqual(res["duration_minutes"], 45)
        self.assertEqual(res["source"], "whoop")
        self.assertIn("Running • 45m • Via WHOOP", res["subtitle"])

    def test_whoop_past_workout_alignment(self):
        dt = datetime(2026, 11, 11, 16, 0, 0)
        payload = {
            "available": True,
            "day": "2026-11-10",
            "day_strain": 14.2,
            "workouts": [],
        }
        res = whoop_telemetry.get_whoop_past_workout_alignment(dt=dt, payload=payload)
        self.assertIsNotNone(res)
        self.assertFalse(res["is_trained_today"])
        self.assertEqual(res["days_since_trained"], 1)
        self.assertEqual(res["title"], "Last trained: Yesterday")
        self.assertEqual(res["source"], "whoop")


class TestHevyAlignmentWhoopFallback(unittest.TestCase):

    @patch("hevy_bridge.get_recent_hevy_workouts", return_value=[])
    @patch("oura_activity.get_oura_workout_alignment", return_value=None)
    def test_whoop_precedes_csv_when_hevy_and_oura_absent(self, mock_oura, mock_hevy):
        now = datetime(2026, 11, 11, 15, 0, 0)
        csv_trained = {
            "source_label": "Equilibrium",
            "trained_today": True,
            "days_since_trained": 0,
            "last_trained_date": "2026-11-11",
        }
        mock_whoop_align = {
            "status": "completed",
            "is_trained_today": True,
            "title": "Trained today",
            "routine_title": None,
            "duration_minutes": 45,
            "subtitle": "Strain 13.1 • Via WHOOP",
            "icon": "checkmark.circle.fill",
            "tint": "green",
            "last_trained_at": int(now.timestamp()),
            "days_since_trained": 0,
            "minutes_since_workout": None,
            "source": "whoop",
        }
        with patch("whoop_telemetry.get_whoop_workout_alignment", return_value=mock_whoop_align):
            res = hevy_alignment.get_today_workout_alignment(dt=now, readiness_ctx=csv_trained)
            self.assertEqual(res["status"], "completed")
            self.assertTrue(res["is_trained_today"])
            self.assertEqual(res["source"], "whoop")
            self.assertIn("Via WHOOP", res["subtitle"])


if __name__ == "__main__":
    unittest.main()
