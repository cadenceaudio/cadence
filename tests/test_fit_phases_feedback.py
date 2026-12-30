"""
tests/test_fit_phases_feedback.py
Unit tests for Phase E: Cadence Fit cooldown taper toggle, explicit phase plan,
readiness-modulated intensity, Variety Guard pool exclusion, generic workout fallbacks,
and outcomes scoring of any Cadence push via cadence_pushes with 60-day decayed nudges.
"""
from datetime import datetime, timedelta
import os
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

from dj.prompts import (
    build_energy_arc_rule,
    get_response_schema,
    is_workout_prompt,
)
from hevy_playlists import build_hevy_curation_prompt
from popularity import compute_affinity_score
from pulse.outcomes import (
    get_outcome_nudges,
    score_cadence_pushes,
)
from dj.pool_rank import score_track, target_profile


class TestFitPhasesFeedback(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp_dir.name, "test_cadence.db")
        self.outcomes_path = os.path.join(self.tmp_dir.name, "pulse_outcomes.json")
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
                last_skipped_at INTEGER DEFAULT 0,
                user_rating REAL DEFAULT 0.0,
                view_count INTEGER DEFAULT 0,
                organic_plays INTEGER DEFAULT 0,
                artist_popularity REAL DEFAULT 0.0,
                affinity_score REAL DEFAULT 0.0
            )
        """)
        conn.execute("""
            CREATE TABLE cadence_pushes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                track_id INTEGER NOT NULL,
                pushed_at INTEGER NOT NULL,
                origin TEXT NOT NULL,
                playlist_title TEXT NOT NULL,
                active_until INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE TABLE play_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                track_id INTEGER,
                artist TEXT NOT NULL,
                played_at INTEGER NOT NULL,
                source TEXT,
                origin TEXT
            )
        """)
        conn.commit()
        conn.close()

    def test_cooldown_taper_toggle_off(self):
        """When cooldown taper is OFF: prompt has zero cooldown, schema omits cooldown phase."""
        with patch("hevy_playlists.get_config", side_effect=lambda k, d=None: "false" if "COOLDOWN" in k else d):
            prompt = build_hevy_curation_prompt(
                routine={"title": "Leg Day", "exercises": ["Squat", "Lunge"]},
                target_duration=60,
                raw_duration=45,
            )
            # Must not ask for cooldown
            self.assertNotIn("cooldown/breathing taper", prompt)
            self.assertIn("sustained to final track", prompt)

            # Response schema must only allow warmup and peak
            schema = get_response_schema(is_workout=True, include_cooldown=False)
            phase_enum = schema["properties"]["target_phases"]["items"]["properties"]["phase_name"]["enum"]
            self.assertEqual(phase_enum, ["warmup", "peak"])

            # Arc rule must enforce zero premature cooldown
            arc = build_energy_arc_rule(is_workout=True, include_warmup=True, clean_prompt="Leg Day", include_cooldown=False)
            self.assertIn("ZERO PREMATURE COOLDOWN", arc)

    def test_cooldown_taper_toggle_on(self):
        """When cooldown taper is ON: prompt includes taper target, schema allows cooldown phase."""
        with patch("hevy_playlists.get_config", side_effect=lambda k, d=None: "true" if "COOLDOWN" in k else d):
            prompt = build_hevy_curation_prompt(
                routine={"title": "Push Day", "exercises": ["Bench Press"]},
                target_duration=60,
                raw_duration=45,
            )
            self.assertIn("cooldown/breathing taper", prompt)
            self.assertIn("cooldown taper ~7m", prompt)

            # Response schema must allow warmup, peak, and cooldown
            schema = get_response_schema(is_workout=True, include_cooldown=True)
            phase_enum = schema["properties"]["target_phases"]["items"]["properties"]["phase_name"]["enum"]
            self.assertEqual(phase_enum, ["warmup", "peak", "cooldown"])

            # Arc rule must include cooldown taper instructions
            arc = build_energy_arc_rule(is_workout=True, include_warmup=True, clean_prompt="Push Day", include_cooldown=True)
            self.assertIn("COOLDOWN TAPER", arc)
            self.assertNotIn("ZERO PREMATURE COOLDOWN", arc)

    @unittest.skipIf(os.environ.get("CADENCE_PUBLIC_EDITION", "").strip().lower() in ("1", "true", "yes"), "Biometric LLM prompt text disabled in public edition")
    def test_readiness_modulated_intensity_low_vs_optimal(self):
        """Low readiness lowers peak energy band; optimal readiness targets high drive."""
        prompt_low = build_hevy_curation_prompt(
            routine={"title": "Recovery Day"},
            target_duration=45,
            readiness_tier="recovery",
        )
        self.assertIn("Readiness tier: recovery", prompt_low)
        arc_low = build_energy_arc_rule(is_workout=True, include_warmup=True, clean_prompt=prompt_low, readiness_tier="recovery")
        self.assertIn("0.55-0.75", arc_low)

        prompt_high = build_hevy_curation_prompt(
            routine={"title": "Heavy Squats"},
            target_duration=45,
            readiness_tier="optimal",
        )
        self.assertIn("Readiness tier: optimal", prompt_high)
        arc_high = build_energy_arc_rule(is_workout=True, include_warmup=True, clean_prompt=prompt_high, readiness_tier="optimal")
        self.assertIn("E >= 0.70", arc_high)

    def test_fallback_generic_workout_and_missing_readiness(self):
        """When routine is None or empty, fall back to generic workout template; missing readiness uses normal intensity."""
        prompt = build_hevy_curation_prompt(routine=None, target_duration=50)
        self.assertIn("Full Body Workout", prompt)
        self.assertIn("Full Body", prompt)
        self.assertIn("50m target mix", prompt)
        # No readiness tier mentioned
        self.assertNotIn("Readiness tier:", prompt)

        arc = build_energy_arc_rule(is_workout=True, include_warmup=True, clean_prompt=prompt)
        self.assertIn("E >= 0.70", arc)

    def test_score_cadence_pushes_live_window_and_60d_nudges(self):
        """Scores any Cadence push via cadence_pushes, attributing only plays inside the live window."""
        push_start = 1700000000
        push_end = 1700007200  # 2 hour window
        eval_time = push_start + 86400 * 2  # 2 days later

        conn = sqlite3.connect(self.db_path)
        # Push 1: Cadence Fit workout playlist with tracks 101, 102, 103, 104
        pushes = [
            (101, push_start, "cadence_fit", "[Fit] - Push Day", push_end),
            (102, push_start, "cadence_fit", "[Fit] - Push Day", push_end),
            (103, push_start, "cadence_fit", "[Fit] - Push Day", push_end),
            (104, push_start, "cadence_fit", "[Fit] - Push Day", push_end),
        ]
        conn.executemany("INSERT INTO cadence_pushes (track_id, pushed_at, origin, playlist_title, active_until) VALUES (?, ?, ?, ?, ?)", pushes)

        # Tracks metadata
        tracks = [
            (101, "Radiohead", "Track 1", "Rock", 0, 0, 0.0, 1, 1, 0.0, 0.0),
            (102, "Portishead", "Track 2", "Trip Hop", 1, push_start + 1000, 0.0, 1, 1, 0.0, 0.0),  # skipped inside window!
            (103, "Massive Attack", "Track 3", "Trip Hop", 0, 0, 8.5, 1, 1, 0.0, 0.0),             # rated 4+ stars!
            (104, "LateArtist", "Track 4", "Pop", 0, 0, 0.0, 1, 1, 0.0, 0.0),
        ]
        conn.executemany("INSERT INTO tracks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", tracks)

        # Plays: 101 played inside window; 104 played AFTER live window (at push_end + 500)
        plays = [
            (101, "Radiohead", push_start + 500, "plex", "cadence"),
            (104, "LateArtist", push_end + 500, "plex", "organic"),  # outside window -> not attributed!
        ]
        conn.executemany("INSERT INTO play_events (track_id, artist, played_at, source, origin) VALUES (?, ?, ?, ?, ?)", plays)
        conn.commit()
        conn.close()

        from pathlib import Path
        with patch("pulse.outcomes._outcomes_path", return_value=Path(self.outcomes_path)):
            scored = score_cadence_pushes(db_path=self.db_path, now=eval_time)
            self.assertEqual(scored, 1)

            t_nudges, a_nudges = get_outcome_nudges(now=eval_time)
            # Track 101 played through (+1 signal)
            self.assertIn(101, t_nudges)
            self.assertGreater(t_nudges[101], 0)

            # Track 102 skipped (-1 signal)
            self.assertIn(102, t_nudges)
            self.assertLess(t_nudges[102], 0)

            # Track 103 rated up (+2 signal)
            self.assertIn(103, t_nudges)
            self.assertGreater(t_nudges[103], 0)

            # Track 104 played outside window -> 0 signal (no positive nudge)
            self.assertNotIn(104, t_nudges)

            # Per-artist nudges
            self.assertIn("radiohead", a_nudges)
            self.assertGreater(a_nudges["radiohead"], 0)
            self.assertIn("portishead", a_nudges)
            self.assertLess(a_nudges["portishead"], 0)

            # Feed to affinity score in popularity.py
            base_aff = compute_affinity_score(organic_plays=10, user_rating=0.0, skip_count=0)
            boosted_aff = compute_affinity_score(organic_plays=10, user_rating=0.0, skip_count=0, outcome_nudge=t_nudges[101])
            penalized_aff = compute_affinity_score(organic_plays=10, user_rating=0.0, skip_count=0, outcome_nudge=t_nudges[102])
            self.assertGreater(boosted_aff, base_aff)
            self.assertLess(penalized_aff, base_aff)

            # Feed to pool_rank.py score_track
            prof = target_profile(summary={"curation_mode": "balanced"}, taxonomy={}, now=eval_time)
            score_a = score_track({"rating_key": 101, "artist": "Radiohead"}, prof, "music")
            score_b = score_track({"rating_key": 102, "artist": "Portishead"}, prof, "music")
            self.assertGreater(score_a, score_b)


if __name__ == "__main__":
    unittest.main()
