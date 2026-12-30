"""
tests/test_oura_activity.py
Unit tests verifying Oura Ring exercise minutes capture, daily activity and workout
normalization, and living workout alignment fallback when readiness CSV is not updated.
"""
from datetime import date, datetime, timedelta
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import hevy_alignment
import oura_activity
import oura_telemetry
from providers.biometrics_summary import get_oura_summary
from pulse.context import compose_daily_pulse_prompt


class TestOuraActivityNormalization(unittest.TestCase):
    def test_fetch_activity_data_success_and_error_handling(self):
        """Verifies that fetch_activity_data calls endpoints and catches errors gracefully."""
        mock_client = MagicMock()
        mock_client._request.side_effect = [
            {"data": [{"day": "2026-11-11", "score": 88}]},
            Exception("Rate limit 429"),
        ]
        act_resp, w_resp = oura_activity.fetch_activity_data(mock_client, {"start_date": "2026-11-01"})
        self.assertEqual(len(act_resp), 1)
        self.assertEqual(act_resp[0]["score"], 88)
        self.assertEqual(w_resp, [])

    def test_merge_activity_and_workout_collections(self):
        """Verifies daily_activity seconds map to exercise minutes and discrete workouts are captured."""
        days_map = {}
        activity_resp = [
            {
                "day": "2026-11-11",
                "score": 85,
                "active_calories": 420,
                "high_activity_time": 1200,   # 20m
                "medium_activity_time": 1500, # 25m -> 45m exercise
                "low_activity_time": 7200,
                "steps": 10500,
            }
        ]
        workout_resp = [
            {
                "id": "wk-123",
                "day": "2026-11-11",
                "activity": "running",
                "start_datetime": "2026-11-11T14:30:00-05:00",
                "end_datetime": "2026-11-11T15:15:00-05:00",
                "calories": 450,
                "intensity": "high",
                "source": "workout_heart_rate",
            }
        ]
        oura_activity.merge_activity_into_days(days_map, activity_resp, workout_resp)

        entry = days_map.get("2026-11-11")
        self.assertIsNotNone(entry)
        self.assertEqual(entry["exercise_minutes"], 45)
        self.assertEqual(entry["active_calories"], 420)
        self.assertEqual(entry["steps"], 10500)
        self.assertEqual(len(entry["workouts"]), 1)
        self.assertEqual(entry["workouts"][0]["activity"], "running")
        self.assertEqual(entry["workouts"][0]["duration_minutes"], 45)

    def test_workout_duration_reconciles_missing_activity_time(self):
        """Verifies that workouts backfill exercise_minutes when daily_activity is 0 or absent."""
        days_map = {}
        workout_resp = [
            {
                "id": "wk-456",
                "day": "2026-11-11",
                "activity": "strength_training",
                "start_datetime": "2026-11-11T09:00:00Z",
                "end_datetime": "2026-11-11T09:40:00Z",
            }
        ]
        oura_activity.merge_activity_into_days(days_map, None, workout_resp)
        entry = days_map.get("2026-11-11")
        self.assertIsNotNone(entry)
        self.assertEqual(entry["exercise_minutes"], 40)

    def test_compute_7d_baselines_with_exercise(self):
        """Verifies rolling averages across readiness, sleep, and exercise minutes."""
        history = [
            {"readiness_score": 80, "sleep_score": 75, "exercise_minutes": 30},
            {"readiness_score": 84, "sleep_score": 85, "exercise_minutes": 50},
        ]
        baselines = oura_activity.compute_7d_baselines(history)
        self.assertEqual(baselines["readiness_score"], 82.0)
        self.assertEqual(baselines["sleep_score"], 80.0)
        self.assertEqual(baselines["exercise_minutes"], 40.0)


class TestOuraWorkoutAlignment(unittest.TestCase):
    def test_oura_alignment_with_workouts_today(self):
        """When Oura has discrete workouts today, returns green completed alignment with activity name and duration."""
        now = datetime(2026, 11, 11, 16, 0, 0)
        payload = {
            "latest": {
                "day": "2026-11-11",
                "exercise_minutes": 45,
                "workouts": [
                    {
                        "activity": "cycling",
                        "start_datetime": "2026-11-11T14:00:00",
                        "end_datetime": "2026-11-11T14:45:00",
                        "duration_minutes": 45,
                    }
                ],
            }
        }
        align = oura_activity.get_oura_workout_alignment(dt=now, payload=payload)
        self.assertIsNotNone(align)
        self.assertEqual(align["status"], "completed")
        self.assertTrue(align["is_trained_today"])
        self.assertEqual(align["tint"], "green")
        self.assertEqual(align["icon"], "checkmark.circle.fill")
        self.assertIn("Trained today", align["title"])
        self.assertIn("2:00 PM", align["title"])
        self.assertEqual(align["routine_title"], "Cycling")
        self.assertIn("Cycling • 45m • Via Oura", align["subtitle"])
        self.assertEqual(align["days_since_trained"], 0)
        self.assertEqual(align["minutes_since_workout"], 75)  # 16:00 - 14:45 = 75m

    def test_oura_alignment_with_exercise_minutes_above_threshold(self):
        """When Oura has accumulated exercise minutes >= threshold without discrete workout items, counts as trained today."""
        now = datetime(2026, 11, 11, 16, 0, 0)
        payload = {
            "latest": {
                "day": "2026-11-11",
                "exercise_minutes": 35,
                "workouts": [],
            }
        }
        align = oura_activity.get_oura_workout_alignment(dt=now, payload=payload, threshold_minutes=20)
        self.assertIsNotNone(align)
        self.assertEqual(align["status"], "completed")
        self.assertTrue(align["is_trained_today"])
        self.assertEqual(align["title"], "Trained today")
        self.assertEqual(align["subtitle"], "35m exercise • Via Oura")
        self.assertEqual(align["tint"], "green")
        self.assertEqual(align["days_since_trained"], 0)

    def test_oura_alignment_below_threshold_returns_none(self):
        """When Oura exercise minutes are below threshold (e.g. 10m < 20m), returns None."""
        now = datetime(2026, 11, 11, 16, 0, 0)
        payload = {
            "latest": {
                "day": "2026-11-11",
                "exercise_minutes": 10,
                "workouts": [],
            }
        }
        align = oura_activity.get_oura_workout_alignment(dt=now, payload=payload, threshold_minutes=20)
        self.assertIsNone(align)

    def test_oura_past_workout_alignment(self):
        """When not trained today, finds newest previous day in history with exercise or workouts."""
        now = datetime(2026, 11, 11, 16, 0, 0)
        payload = {
            "latest": {"day": "2026-11-11", "exercise_minutes": 5, "workouts": []},
            "history": [
                {
                    "day": "2026-11-10",
                    "exercise_minutes": 40,
                    "workouts": [
                        {
                            "activity": "running",
                            "start_datetime": "2026-11-10T17:30:00",
                            "end_datetime": "2026-11-10T18:10:00",
                            "duration_minutes": 40,
                        }
                    ],
                }
            ],
        }
        past = oura_activity.get_oura_past_workout_alignment(dt=now, payload=payload)
        self.assertIsNotNone(past)
        self.assertEqual(past["status"], "last_trained")
        self.assertFalse(past["is_trained_today"])
        self.assertIn("Yesterday", past["title"])
        self.assertEqual(past["days_since_trained"], 1)
        self.assertIn("Running", past["subtitle"])


class TestHevyOuraFallbackIntegration(unittest.TestCase):
    @patch("hevy_bridge.get_recent_hevy_workouts", return_value=[])
    def test_hevy_alignment_falls_back_to_oura_when_csv_not_updated(self, mock_hevy):
        """When Hevy has no workouts today and CSV has trained_today=False, Oura exercise minutes set trained today."""
        now = datetime(2026, 11, 11, 15, 0, 0)
        csv_stale_morning = {
            "source_label": "Equilibrium",
            "trained_today": False,
            "days_since_trained": 1,
            "last_trained_date": "2026-11-10",
        }
        mock_oura_align = {
            "status": "completed",
            "is_trained_today": True,
            "title": "Trained today, 1:30 PM",
            "routine_title": "Strength Training",
            "duration_minutes": 45,
            "subtitle": "Strength Training • 45m • Via Oura",
            "icon": "checkmark.circle.fill",
            "tint": "green",
            "last_trained_at": int(now.timestamp()),
            "days_since_trained": 0,
            "minutes_since_workout": 45,
            "source": "oura",
        }
        with patch("oura_activity.get_oura_workout_alignment", return_value=mock_oura_align):
            res = hevy_alignment.get_today_workout_alignment(dt=now, readiness_ctx=csv_stale_morning)
            self.assertEqual(res["status"], "completed")
            self.assertTrue(res["is_trained_today"])
            self.assertEqual(res["tint"], "green")
            self.assertEqual(res["title"], "Trained today, 1:30 PM")
            self.assertEqual(res["subtitle"], "Strength Training • 45m • Via Oura")

    @patch("hevy_bridge.get_recent_hevy_workouts", return_value=[])
    def test_hevy_alignment_prefers_csv_when_csv_already_trained_today(self, mock_hevy):
        """When CSV reports trained_today=True and wearable has no workout, CSV is used."""
        now = datetime(2026, 11, 11, 15, 0, 0)
        csv_trained = {
            "source_label": "Equilibrium",
            "trained_today": True,
            "days_since_trained": 0,
            "last_trained_date": "2026-11-11",
        }
        res = hevy_alignment.get_today_workout_alignment(dt=now, readiness_ctx=csv_trained)
        self.assertEqual(res["status"], "completed")
        self.assertTrue(res["is_trained_today"])
        self.assertEqual(res["subtitle"], "Via Equilibrium")

    @patch("hevy_bridge.get_recent_hevy_workouts", return_value=[])
    def test_hevy_alignment_prefers_oura_over_csv_when_both_present(self, mock_hevy):
        """When Oura reports trained today, Oura live sensor data takes precedence over coarse CSV flag."""
        now = datetime(2026, 11, 11, 15, 0, 0)
        csv_trained = {
            "source_label": "Equilibrium",
            "trained_today": True,
            "days_since_trained": 0,
            "last_trained_date": "2026-11-11",
        }
        mock_oura_align = {
            "status": "completed",
            "is_trained_today": True,
            "title": "Trained today, 1:30 PM",
            "routine_title": "Strength Training",
            "duration_minutes": 45,
            "subtitle": "Strength Training • 45m • Via Oura",
            "icon": "checkmark.circle.fill",
            "tint": "green",
            "last_trained_at": int(now.timestamp()),
            "days_since_trained": 0,
            "minutes_since_workout": 45,
            "source": "oura",
        }
        with patch("oura_activity.get_oura_workout_alignment", return_value=mock_oura_align):
            res = hevy_alignment.get_today_workout_alignment(dt=now, readiness_ctx=csv_trained)
            self.assertEqual(res["status"], "completed")
            self.assertTrue(res["is_trained_today"])
            self.assertEqual(res["source"], "oura")
            self.assertEqual(res["subtitle"], "Strength Training • 45m • Via Oura")

    @patch("hevy_bridge.get_recent_hevy_workouts", return_value=[])
    @patch("oura_activity.get_oura_workout_alignment", return_value=None)
    @patch("whoop_telemetry.get_whoop_workout_alignment", return_value=None)
    @patch("whoop_telemetry.get_whoop_past_workout_alignment", return_value=None)
    def test_oura_readiness_ctx_without_training_keys_still_checks_csv(self, _wp, _wt, _ot, _hv):
        """Oura readiness_ctx lacks last_trained_date; CSV's fresher Sunday workout must beat Saturday Oura fallback."""
        now = datetime(2026, 11, 24, 9, 0, 0)  # Tuesday
        oura_readiness_ctx = {
            "available": True,
            "source": "oura",
            "readiness": "HIGH",
            "readiness_score": 89,
        }
        csv_ctx = {
            "source_label": "Equilibrium",
            "trained_today": False,
            "days_since_trained": 2,
            "last_trained_date": "2026-11-22",
        }
        oura_past_sat = {
            "status": "last_trained",
            "is_trained_today": False,
            "title": "Last trained: Sat",
            "duration_minutes": 20,
            "subtitle": "20m exercise • Via Oura",
            "days_since_trained": 3,
            "source": "oura",
        }
        with patch("readiness.get_living_readiness", return_value=csv_ctx), \
             patch("oura_activity.get_oura_past_workout_alignment", return_value=oura_past_sat):
            res = hevy_alignment.get_today_workout_alignment(dt=now, readiness_ctx=oura_readiness_ctx)
        self.assertEqual(res["status"], "last_trained")
        self.assertEqual(res["title"], "Last trained: Sun")
        self.assertEqual(res["subtitle"], "2026-11-22 • Equilibrium")
        self.assertEqual(res["days_since_trained"], 2)
        self.assertEqual(res["source"], "readiness_csv")

        # Same-day tie: Oura still wins over CSV
        oura_past_sun = dict(oura_past_sat, title="Last trained: Sun", days_since_trained=2)
        with patch("readiness.get_living_readiness", return_value=csv_ctx), \
             patch("oura_activity.get_oura_past_workout_alignment", return_value=oura_past_sun):
            tied = hevy_alignment.get_today_workout_alignment(dt=now, readiness_ctx=oura_readiness_ctx)
        self.assertEqual(tied["source"], "oura")

        # Today trained in CSV when Oura readiness_ctx has no training keys
        csv_today = {"source_label": "Equilibrium", "trained_today": True, "days_since_trained": 0, "last_trained_date": "2026-11-24"}
        with patch("readiness.get_living_readiness", return_value=csv_today):
            today_res = hevy_alignment.get_today_workout_alignment(dt=now, readiness_ctx=oura_readiness_ctx)
        self.assertTrue(today_res["is_trained_today"])
        self.assertEqual(today_res["source"], "readiness_csv")


class TestDailyPulseOuraTrainedToday(unittest.TestCase):
    @patch("daily_pulse.weather_context.get_current_weather", return_value={"temp_f": 68, "condition": "Sunny", "season": "Autumn", "vibe_hint": "Clear"})
    @patch("hevy_bridge.get_recent_hevy_workouts", return_value=[])
    def test_daily_pulse_incorporates_oura_trained_today_when_csv_is_false(self, mock_hevy, mock_weather):
        """Daily Pulse context prompt reflects trained today from Oura when CSV says false."""
        now = datetime(2026, 11, 11, 15, 0, 0)
        mock_oura_align = {
            "status": "completed",
            "is_trained_today": True,
            "title": "Trained today, 1:00 PM",
            "routine_title": "Running",
            "duration_minutes": 35,
            "subtitle": "Running • 35m • Via Oura",
            "icon": "checkmark.circle.fill",
            "tint": "green",
            "last_trained_at": int(now.timestamp()) - 1800,
            "days_since_trained": 0,
            "minutes_since_workout": 30,
            "source": "oura",
        }
        readiness_ctx = {
            "available": True,
            "readiness": "normal",
            "readiness_score": 75,
            "trained_today": False,
            "days_since_trained": 1,
            "last_trained_date": "2026-11-10",
            "source_label": "Equilibrium",
        }
        with patch("readiness.get_living_readiness", return_value=readiness_ctx), \
             patch("oura_activity.get_oura_workout_alignment", return_value=mock_oura_align), \
             patch("config.get_config", side_effect=lambda k, d="": "true" if "BIOMETRICS" in k else d):
            ctx = compose_daily_pulse_prompt(now)
            self.assertTrue(ctx["trained_today"])
            self.assertTrue(ctx["readiness"]["trained_today"])
            self.assertIn("Trained Today", ctx["readiness_summary"])
            self.assertIn("Athlete has trained today", ctx["prompt"])
            self.assertIn("The workout just ended, so ease in gently", ctx["prompt"])


class TestProviderSummaryOuraExercise(unittest.TestCase):
    def test_oura_summary_includes_exercise_chip(self):
        """Verifies get_oura_summary includes Activity & Exercise highlight when exercise_minutes present."""
        mock_oura_telemetry = {
            "day": "2026-11-11",
            "readiness_score": 85,
            "sleep_score": 78,
            "exercise_minutes": 42,
            "active_calories": 380,
            "workouts": [{"activity": "running"}],
            "source_age_hours": 0.5,
        }
        with patch("config.get_oura_config", return_value={"refresh_token": "tok"}), \
             patch("oura_telemetry.load_oura_telemetry", return_value=mock_oura_telemetry):
            res = get_oura_summary()
            self.assertEqual(res["status"], "connected")
            labels = {c["label"]: c["value"] for c in res["sample_highlights"]}
            self.assertIn("Activity & Exercise", labels)
            self.assertIn("42m active", labels["Activity & Exercise"])
            self.assertIn("380 kcal", labels["Activity & Exercise"])
            self.assertIn("1 workout", labels["Activity & Exercise"])


if __name__ == "__main__":
    unittest.main()
