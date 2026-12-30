"""
tests/test_shift_length_mixes.py
Unit tests for Phase D: Shift-length mixes, state delta diffing,
same-day feedback (skips excluded, genres downweighted, unplayed released),
and missed shift wake handling.
"""
from datetime import datetime, timedelta
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from pulse.context import compose_daily_pulse_prompt
from pulse.living import (
    calculate_shift_duration,
    evaluate_living_pulse_decision,
    get_phase_window,
)
from pulse.shift_feedback import (
    compute_signals_delta,
    get_same_day_shift_feedback,
)


class TestShiftLengthMixes(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp_dir.name, "test_cadence.db")
        self._init_db()

    def tearDown(self):
        self.tmp_dir.cleanup()

    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE tracks (
                rating_key INTEGER PRIMARY KEY,
                artist TEXT,
                title TEXT,
                genres TEXT,
                skip_count INTEGER DEFAULT 0,
                last_skipped_at INTEGER DEFAULT 0
            )
        """)
        conn.execute("""
            CREATE TABLE play_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                track_id INTEGER,
                artist TEXT,
                played_at INTEGER,
                source TEXT,
                origin TEXT
            )
        """)
        conn.commit()
        conn.close()

    def test_calculate_shift_duration_sizing_and_clamps(self):
        """Verifies shift duration is sized to gap until next shift and clamped to [45, DURATION]."""
        # Morning at 07:00, next shift Afternoon at 13:30 (390 min gap)
        # With DAILY_PULSE_DURATION=120, clamped to 120
        dt_morning = datetime(2026, 11, 11, 7, 0)
        dur = calculate_shift_duration("morning", now_dt=dt_morning, cfg_fn=lambda k, d=None: "120" if k == "DAILY_PULSE_DURATION" else d)
        self.assertEqual(dur, 120)

        # Afternoon running late at 18:30, Evening at 19:30 (60 min gap)
        # With DAILY_PULSE_DURATION=120, sizes down to 60 min gap!
        dt_afternoon_late = datetime(2026, 11, 11, 18, 30)
        dur_60 = calculate_shift_duration("afternoon", now_dt=dt_afternoon_late, cfg_fn=lambda k, d=None: "120" if k == "DAILY_PULSE_DURATION" else d)
        self.assertEqual(dur_60, 60)

        # Afternoon running at 19:10, Evening at 19:30 (20 min gap)
        # Clamped up to 45 min floor!
        dt_afternoon_very_late = datetime(2026, 11, 11, 19, 10)
        dur_floor = calculate_shift_duration("afternoon", now_dt=dt_afternoon_very_late, cfg_fn=lambda k, d=None: "120" if k == "DAILY_PULSE_DURATION" else d)
        self.assertEqual(dur_floor, 45)

        # Evening at 20:00, Bedtime at 23:00 (180 min gap)
        # With DAILY_PULSE_DURATION=90, clamped to 90
        dt_evening = datetime(2026, 11, 11, 20, 0)
        dur_eve = calculate_shift_duration("evening", now_dt=dt_evening, cfg_fn=lambda k, d=None: "90" if k == "DAILY_PULSE_DURATION" else d)
        self.assertEqual(dur_eve, 90)

    def test_missed_shift_wake_half_window_check(self):
        """Verifies missed shift runs if >50% window remains, and defers if <=50% remains."""
        # Afternoon window: 13:30 to 19:30 (6.0 hours, midpoint 16:30)
        state = {
            "last_completed_date": "2026-11-11",
            "phases_completed": ["morning"],
        }

        # Wake at 15:00 -> 4.5h remaining out of 6.0h (> 50%). Runs!
        dt_early = datetime(2026, 11, 11, 15, 0)
        dec_early = evaluate_living_pulse_decision(state, now=dt_early, force_retry=False)
        self.assertTrue(dec_early["should_run"])
        self.assertEqual(dec_early["phase"], "afternoon")

        # Wake at 17:00 -> 2.5h remaining out of 6.0h (< 50%). Defers!
        dt_late = datetime(2026, 11, 11, 17, 0)
        dec_late = evaluate_living_pulse_decision(state, now=dt_late, force_retry=False)
        self.assertFalse(dec_late["should_run"])
        self.assertIn("less_than_half_window_remains", dec_late["reason"])

        # Force retry runs even when < 50% remains
        dec_forced = evaluate_living_pulse_decision(state, now=dt_late, force_retry=True)
        self.assertTrue(dec_forced["should_run"])

    def test_compute_signals_delta_trained_weather_stress(self):
        """Verifies diffing snapshots detects training, weather swings, and elevated stress."""
        prev_snapshot = [
            {"name": "workout", "status": "fallback", "value": {"is_trained_today": False}},
            {"name": "weather", "status": "live", "value": {"temp_f": 68.0, "condition": "Sunny"}},
            {"name": "readiness", "status": "live", "value": {"stress_day": "calm", "stress_summary": "low"}},
        ]
        curr_snapshot = [
            {"name": "workout", "status": "live", "value": {"is_trained_today": True}},
            {"name": "weather", "status": "live", "value": {"temp_f": 58.0, "condition": "Rain"}},
            {"name": "readiness", "status": "live", "value": {"stress_day": "stressful", "stress_summary": "high"}},
        ]

        deltas = compute_signals_delta(prev_snapshot, curr_snapshot)
        self.assertEqual(len(deltas), 3)
        self.assertTrue(any("trained since" in d.lower() for d in deltas))
        self.assertTrue(any("weather turned" in d.lower() for d in deltas))
        self.assertTrue(any("stress elevated" in d.lower() for d in deltas))

    def test_same_day_shift_feedback_ledger_and_skips(self):
        """Verifies played tracks seed handoff, skipped tracks exclude artists/genres, and unplayed are released."""
        push_epoch = 1700000000.0

        # Populate tracks
        conn = sqlite3.connect(self.db_path)
        tracks_data = [
            (101, "Radiohead", "Karma Police", "Alternative, Rock", 0, 0),
            (102, "Portishead", "Glory Box", "Trip Hop, Electronic", 0, 0),
            (103, "Massive Attack", "Teardrop", "Trip Hop", 0, 0),
            (104, "BadArtist", "BadSong", "Disco", 2, int(push_epoch + 50)),  # skipped since push!
            (105, "UnplayedArtist", "UnplayedSong", "Ambient", 0, 0),          # unplayed
        ]
        conn.executemany("INSERT INTO tracks VALUES (?, ?, ?, ?, ?, ?)", tracks_data)

        # Populate play_events: 101 and 102 played since push_epoch
        plays_data = [
            (101, "Radiohead", int(push_epoch + 10), "plex", "cadence"),
            (102, "Portishead", int(push_epoch + 20), "plex", "cadence"),
        ]
        conn.executemany("INSERT INTO play_events (track_id, artist, played_at, source, origin) VALUES (?, ?, ?, ?, ?)", plays_data)
        conn.commit()
        conn.close()

        with patch("dj.history.release_keys_from_history") as mock_release:
            feedback = get_same_day_shift_feedback(
                previous_track_keys=[101, 102, 103, 104, 105],
                push_epoch=push_epoch,
                db_path=self.db_path,
            )

            # Handoff seed: last 3 played tracks from ledger -> [101, 102]
            self.assertEqual(feedback["handoff_seed"], [101, 102])
            self.assertEqual(feedback["played_track_keys"], [101, 102])

            # Skipped artist & genre
            self.assertIn("badartist", feedback["skipped_artists"])
            self.assertIn("disco", feedback["skipped_genres"])

            # Unplayed keys: 103, 105 (104 was skipped, 101 & 102 were played)
            self.assertIn(103, feedback["unplayed_keys"])
            self.assertIn(105, feedback["unplayed_keys"])
            self.assertNotIn(101, feedback["unplayed_keys"])
            self.assertNotIn(104, feedback["unplayed_keys"])

            # Verify unplayed released from cooldown
            mock_release.assert_called_once()
            released = mock_release.call_args[0][0]
            self.assertIn(103, released)
            self.assertIn(105, released)

    def test_compose_prompt_includes_shift_context_updates(self):
        """Verifies compose_daily_pulse_prompt incorporates state deltas when previous_signals is provided."""
        prev_signals = [
            {"name": "workout", "status": "fallback", "value": {"is_trained_today": False}},
        ]
        # Current signals will see trained=True
        mock_snapshot = [
            {"name": "workout", "status": "live", "value": {"is_trained_today": True}},
            {"name": "readiness", "status": "live", "value": {"readiness_score": 85}},
        ]
        with patch("pulse.signals.build_signal_snapshot", return_value=mock_snapshot):
            ctx = compose_daily_pulse_prompt(
                dt=datetime(2026, 11, 11, 14, 0),
                phase="afternoon",
                previous_signals=prev_signals,
            )
            self.assertIn("Shift context updates:", ctx["prompt"])
            self.assertIn("Athlete has trained since the earlier shift", ctx["prompt"])


if __name__ == "__main__":
    unittest.main()
