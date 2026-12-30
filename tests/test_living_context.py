"""
tests/test_living_context.py
Unit tests verifying Living Context Matrix freshness, 'how calculated' basis blurb,
workout alignment recency, and wake-time-anchored circadian daypart calculations.
"""
from datetime import date, datetime, timedelta
import os
import sys
import tempfile
import unittest

SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import readiness
import hevy_alignment
from pulse.context import parse_wake_dt, resolve_circadian_biometric_profile


class TestLivingContextMatrix(unittest.TestCase):
    def test_explain_text_per_tier_and_rules(self):
        # 1. High tier
        ctx_high = {
            "source_label": "Oura",
            "readiness": "high",
            "readiness_score": 84,
            "readiness_adjusted": 84,
            "sleep_hours": 7.1,
            "low_sleep": False,
        }
        exp_high = readiness.explain(ctx_high)
        self.assertEqual(exp_high, "Oura readiness 84 (High: 82+). Sleep 7.1h.")

        # 2. Normal tier
        ctx_norm = {
            "source_label": "Equilibrium",
            "readiness": "normal",
            "readiness_score": 74,
            "readiness_adjusted": 74,
            "sleep_hours": 7.2,
            "low_sleep": False,
        }
        exp_norm = readiness.explain(ctx_norm)
        self.assertEqual(exp_norm, "Equilibrium readiness 74 (Normal: 68–81). Sleep 7.2h.")

        # 3. Recovery tier
        ctx_rec = {
            "source_label": "Oura",
            "readiness": "recovery",
            "readiness_score": 62,
            "readiness_adjusted": 62,
            "sleep_hours": 6.5,
            "low_sleep": False,
        }
        exp_rec = readiness.explain(ctx_rec)
        self.assertEqual(exp_rec, "Oura readiness 62 (Recovery: <68). Sleep 6.5h.")

        # 4. Short-sleep cap on high score
        ctx_cap = {
            "source_label": "Shortcut",
            "readiness": "normal",
            "readiness_score": 85,
            "readiness_adjusted": 85,
            "sleep_hours": 5.4,
            "low_sleep": True,
        }
        exp_cap = readiness.explain(ctx_cap)
        self.assertEqual(exp_cap, "Shortcut readiness 85 → Normal (short sleep <6h caps High). Sleep 5.4h.")

        # 5. Trend nudge
        ctx_trend = {
            "source_label": "Garmin",
            "readiness": "high",
            "readiness_score": 80,
            "readiness_adjusted": 83.0,
            "sleep_hours": 8.0,
            "low_sleep": False,
        }
        exp_trend = readiness.explain(ctx_trend)
        self.assertIn("trend +3.0 → 83", exp_trend)

    def test_csv_wake_time_and_sleep_start_parsing(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            today = date.today()
            # Row dated today
            csv_path = os.path.join(tmp_dir, "readiness.shortcut.csv")
            with open(csv_path, "w", encoding="utf-8") as f:
                f.write("date,readiness,sleep_hours,last_trained_date,sleep_start,wake_time\n")
                f.write(f"{today.isoformat()},75,7.0,{today.isoformat()},23:30,06:45\n")

            ctx = readiness.resolve(folder=tmp_dir, today=today)
            self.assertIsNotNone(ctx)
            self.assertEqual(ctx["wake_time"], "06:45")
            self.assertEqual(ctx["sleep_start"], "23:30")
            self.assertEqual(ctx["source_age_days"], 0)
            self.assertIn("Shortcut readiness 75", ctx["basis"])

    def test_yesterday_csv_wake_time_ignored(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            today = date.today()
            yesterday = today - timedelta(days=1)
            csv_path = os.path.join(tmp_dir, "readiness.shortcut.csv")
            with open(csv_path, "w", encoding="utf-8") as f:
                f.write("date,readiness,sleep_hours,last_trained_date,sleep_start,wake_time\n")
                f.write(f"{yesterday.isoformat()},75,7.0,{yesterday.isoformat()},23:30,06:45\n")

            ctx = readiness.resolve(folder=tmp_dir, today=today)
            self.assertIsNotNone(ctx)
            self.assertEqual(ctx["source_age_days"], 1)
            # Wake time from yesterday must be ignored
            self.assertIsNone(ctx["wake_time"])
            self.assertIsNone(ctx["sleep_start"])

    def test_workout_alignment_fallback_to_readiness(self):
        # When Hevy has no workouts, fallback to readiness context
        now = datetime(2026, 11, 5, 14, 0, 0)
        readiness_ctx_today = {
            "source_label": "Equilibrium",
            "trained_today": True,
            "days_since_trained": 0,
            "last_trained_date": "2026-11-05",
        }
        res_today = hevy_alignment.get_today_workout_alignment(dt=now, readiness_ctx=readiness_ctx_today)
        self.assertEqual(res_today["status"], "completed")
        self.assertTrue(res_today["is_trained_today"])
        self.assertEqual(res_today["title"], "Trained today")
        self.assertEqual(res_today["subtitle"], "Via Equilibrium")
        self.assertEqual(res_today["tint"], "green")

        readiness_ctx_yesterday = {
            "source_label": "Equilibrium",
            "trained_today": False,
            "days_since_trained": 1,
            "last_trained_date": "2026-11-04",
        }
        res_yest = hevy_alignment.get_today_workout_alignment(dt=now, readiness_ctx=readiness_ctx_yesterday)
        self.assertEqual(res_yest["status"], "last_trained")
        self.assertFalse(res_yest["is_trained_today"])
        self.assertEqual(res_yest["title"], "Last trained: Yesterday")
        self.assertIn("2026-11-04", res_yest["subtitle"])

    def test_circadian_wake_time_shifting(self):
        now_date = datetime(2026, 11, 5, 13, 0, 0) # 1:00 PM

        # Early riser (6:00 AM): 1:00 PM is 7h after wake -> Afternoon
        wake_6am = datetime(2026, 11, 5, 6, 0, 0)
        profile_6am = resolve_circadian_biometric_profile(
            readiness_level="high",
            dt=now_date,
            wake_dt=wake_6am,
        )
        self.assertEqual(profile_6am["circadian_phase"], "afternoon")

        # Late riser (9:00 AM): 1:00 PM is 4h after wake (<5h morning phase) -> Morning
        wake_9am = datetime(2026, 11, 5, 9, 0, 0)
        profile_9am = resolve_circadian_biometric_profile(
            readiness_level="high",
            dt=now_date,
            wake_dt=wake_9am,
        )
        self.assertEqual(profile_9am["circadian_phase"], "morning")

        # Evening remains clock-anchored (e.g. 7:00 PM) regardless of wake time
        eve_dt = datetime(2026, 11, 5, 19, 0, 0)
        profile_eve = resolve_circadian_biometric_profile(
            readiness_level="normal",
            dt=eve_dt,
            wake_dt=wake_9am,
        )
        self.assertEqual(profile_eve["circadian_phase"], "evening")

    def test_parse_wake_dt_clamping(self):
        ref = datetime(2026, 11, 5, 12, 0, 0)
        # 03:00 AM clamped to 04:00 AM
        w_early = parse_wake_dt("03:00", ref)
        self.assertEqual(w_early.hour, 4)
        self.assertEqual(w_early.minute, 0)

        # 14:00 (2:00 PM) clamped to 12:00 PM
        w_late = parse_wake_dt("14:00", ref)
        self.assertEqual(w_late.hour, 12)
        self.assertEqual(w_late.minute, 0)

        # Invalid
        self.assertIsNone(parse_wake_dt("invalid", ref))
        self.assertIsNone(parse_wake_dt(None, ref))


if __name__ == "__main__":
    unittest.main()
