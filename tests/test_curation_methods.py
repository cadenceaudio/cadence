#!/usr/bin/env python3
"""Tests for the unified Curation Methods, Signal Mining, Cadence Fit methods, Daily Pulse methods, and web settings."""
import ast
from contextlib import contextmanager
from datetime import datetime
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(ROOT_DIR, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import library_db
import play_ledger
import wearable_sync
from dj import curation_methods, signal_mining
import hevy_methods
from pulse import classifier, daily_context, living, methods as pulse_methods, outcomes
from web import app_settings


def _seed_library_and_plays(db_path: str, now_ts: float, play_hour: int = 10, count: int = 4) -> None:
    library_db.init_db(db_path)
    conn = library_db.get_connection(db_path)
    try:
        play_ledger.init_ledger_tables(conn)
        conn.execute(
            """
            INSERT OR REPLACE INTO tracks
            (rating_key, title, artist, album, genres, moods, styles, user_rating, view_count, duration_ms)
            VALUES (101, 'Morning Dawn', 'Tycho', 'Dive', '["Electronic"]', '["Dreamy"]', '["Downtempo"]', 9.0, 12, 260000);
            """
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO tracks
            (rating_key, title, artist, album, genres, moods, styles, user_rating, view_count, duration_ms)
            VALUES (102, 'Midnight Riot', 'Metallica', 'Ride', '["Metal"]', '["Aggressive"]', '["Thrash"]', 8.0, 20, 240000);
            """
        )
        base_dt = datetime.fromtimestamp(now_ts).replace(hour=play_hour, minute=15, second=0, microsecond=0)
        base_epoch = int(base_dt.timestamp())
        for i in range(count):
            conn.execute(
                "INSERT INTO play_events (track_id, artist, played_at, source, origin) VALUES (?, ?, ?, ?, ?);",
                (101, "Tycho", base_epoch - (i * 86400), "plex", "organic"),
            )
        # Non-matching hour + non-organic should not count toward hour 10 organic window
        night_epoch = int(datetime.fromtimestamp(now_ts).replace(hour=(play_hour + 12) % 24, minute=0, second=0).timestamp())
        conn.execute(
            "INSERT INTO play_events (track_id, artist, played_at, source, origin) VALUES (?, ?, ?, ?, ?);",
            (102, "Metallica", night_epoch - 86400, "plex", "organic"),
        )
        conn.execute(
            "INSERT INTO play_events (track_id, artist, played_at, source, origin) VALUES (?, ?, ?, ?, ?);",
            (102, "Metallica", base_epoch - 300, "cadence", "cadence"),
        )
        conn.commit()
    finally:
        conn.close()


class TestSignalMining(unittest.TestCase):
    def test_circadian_profile_filters_hour_and_origin(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "test.db")
            now_ts = datetime(2026, 5, 12, 10, 30).timestamp()
            _seed_library_and_plays(db_path, now_ts, play_hour=10, count=4)

            prof = signal_mining.circadian_profile(target_hour=10, window_hours=2, days=30, db_path=db_path, now=now_ts)
            self.assertGreaterEqual(prof["play_count"], 4)
            self.assertIn("Tycho", prof["top_artists"])
            self.assertNotIn("Metallica", prof["top_artists"])
            self.assertIn("Electronic", prof["top_genres"])
            self.assertIn(101, prof["seed_rating_keys"])

            sparse = signal_mining.circadian_profile(target_hour=22, window_hours=1, days=30, db_path=db_path, now=now_ts)
            self.assertEqual(sparse["play_count"], 1)
            self.assertEqual(sparse["top_artists"], [])

    def test_external_radar_collects_sqlite_consensus_without_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "test.db")
            library_db.init_db(db_path)
            conn = library_db.get_connection(db_path)
            try:
                conn.execute(
                    "INSERT INTO artist_similarity (artist_name, similar_artist_name, match_score, source) VALUES ('tycho', 'boards of canada', 0.9, 'lastfm,audiomuse');"
                )
                conn.commit()
            finally:
                conn.close()

            radar = signal_mining.collect_external_radar_signals(db_path=db_path, max_per_source=10)
            self.assertIn("boardsofcanada", radar["radar_artists"])
            self.assertIn("similarity_graph", radar["sources_used"])


class TestAICurationMethods(unittest.TestCase):
    def _make_candidates(self, count: int = 50):
        rows = []
        for i in range(1, count + 1):
            rows.append({
                "rating_key": i,
                "title": f"Track {i}",
                "artist": f"Artist {i % 10}",
                "album": "Greatest Hits Vol. 1" if i % 5 == 0 else f"Studio LP {i}",
                "release_format": "Compilation" if i % 5 == 0 else "Studio Album",
                "deep_cut_score": 0.9 if i % 2 == 0 else 0.1,
                "album_critic_rating": 9.0 if i % 2 == 0 else 4.0,
                "has_synced_lyrics": 1 if i % 4 == 0 else 0,
                "lra_lu": 9.5 if i % 2 == 0 else 3.5,
                "loudness_lufs": -14.0 if i % 2 == 0 else -7.5,
                "view_count": 15 if i % 5 == 0 else 1,
                "organic_plays": 15 if i % 5 == 0 else 1,
                "affinity_score": 0.6,
                "clap_similarity": 0.5,
            })
        return rows

    def test_album_vault_drops_compilations_and_boosts_deep_cuts(self):
        cands = self._make_candidates(55)
        steered, notes = curation_methods.enrich_and_steer_candidates(cands, method="album_vault")
        self.assertTrue(any("Album Vault" in n for n in notes))
        self.assertTrue(all(r["release_format"] != "Compilation" for r in steered))
        deep_row = next(r for r in steered if r["deep_cut_score"] == 0.9)
        shallow_row = next(r for r in steered if r["deep_cut_score"] == 0.1)
        self.assertGreater(deep_row["method_boost"], shallow_row["method_boost"])

    def test_flow_instrumental_prioritizes_lyric_free_high_lra(self):
        cands = self._make_candidates(55)
        steered, notes = curation_methods.enrich_and_steer_candidates(cands, method="flow_instrumental")
        self.assertTrue(any("Flow-Safe" in n for n in notes))
        self.assertTrue(all(int(r["has_synced_lyrics"]) == 0 for r in steered))
        airy = next(r for r in steered if r["lra_lu"] == 9.5)
        flat = next(r for r in steered if r["lra_lu"] == 3.5)
        self.assertGreater(airy["method_boost"], flat["method_boost"])

    def test_sonic_chain_injects_neighbors(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "lib.db")
            library_db.init_db(db_path)
            conn = library_db.get_connection(db_path)
            try:
                conn.execute(
                    "INSERT INTO tracks (rating_key, title, artist, album, user_rating) VALUES (999, 'Neighbor Song', 'SimArtist', 'LP', 8.5);"
                )
                conn.commit()
            finally:
                conn.close()

            cands = self._make_candidates(10)
            with patch("dj.sonic_graph.neighbors", return_value=[(2, 0.1), (999, 0.08)]):
                steered, notes = curation_methods.enrich_and_steer_candidates(
                    cands, method="sonic_chain", db_path=db_path
                )
            keys = {r["rating_key"] for r in steered}
            self.assertIn(999, keys)
            self.assertGreater(next(r for r in steered if r["rating_key"] == 999)["method_boost"], 1.0)
            self.assertTrue(any("Sonic Chain" in n for n in notes))

    def test_bass_showcase_scores_pillars_dynamics_and_injects_from_sqlite(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "bass.db")
            library_db.init_db(db_path)
            conn = library_db.get_connection(db_path)
            try:
                conn.executemany(
                    """
                    INSERT INTO tracks
                    (rating_key, title, artist, album, release_format, genres, styles, lra_lu, loudness_lufs, user_rating, view_count)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (701, "Angel", "Massive Attack", "Mezzanine", "Album", '["Electronic"]', '["Trip-Hop"]', 10.5, -12.0, 9.0, 8),
                        (702, "Gosh", "Jamie xx", "In Colour", "Album", '["Electronic"]', '["UK Garage"]', 6.2, -11.6, 8.0, 6),
                        (703, "So What", "Miles Davis", "Kind Of Blue", "Album", '["Jazz"]', '["Post-Bop"]', 13.8, -15.5, 9.0, 5),
                        (704, "Brickwalled Best Of", "LoudPop", "Greatest Hits", "Compilation", '["Pop"]', '["Dance-Pop"]', 1.8, -5.2, 6.0, 2),
                        (705, "Country Twang", "Twanger", "Rodeo", "Album", '["Country"]', '["Honky Tonk"]', 9.0, -12.0, 8.0, 4),
                    ],
                )
                conn.commit()
            finally:
                conn.close()

            cands = [{
                "rating_key": 704,
                "title": "Brickwalled Best Of",
                "artist": "LoudPop",
                "album": "Greatest Hits",
                "release_format": "Compilation",
                "genres": '["Pop"]',
                "styles": '["Dance-Pop"]',
                "lra_lu": 1.8,
                "loudness_lufs": -5.2,
                "user_rating": 6.0,
            }]
            steered, notes = curation_methods.enrich_and_steer_candidates(
                cands, method="bass_showcase", db_path=db_path, excluded_genres=["country"]
            )
            self.assertTrue(any("Bass Showcase" in n for n in notes))
            by_rk = {r["rating_key"]: r for r in steered}
            self.assertIn(701, by_rk)
            self.assertIn(702, by_rk)
            self.assertIn(703, by_rk)
            self.assertNotIn(705, by_rk)
            self.assertGreater(by_rk[701]["method_boost"], by_rk[704]["method_boost"])
            self.assertGreater(by_rk[703]["method_boost"], by_rk[704]["method_boost"])

    def test_ai_rotate_cycles_and_includes_bass_showcase(self):
        self.assertIn("bass_showcase", curation_methods.AI_ROTATION_ORDER)
        self.assertIn("bass_showcase", pulse_methods.DAILY_ROTATION_ORDER)
        with tempfile.TemporaryDirectory() as tmp:
            state_path = os.path.join(tmp, "ai_method_hist.json")
            curation_methods.record_ai_method_used("external_radar", path=state_path)
            cfg, picked, reason = curation_methods.resolve_ai_method_with_rotation(
                explicit="rotate", state_path=state_path
            )
            self.assertEqual(cfg, "rotate")
            self.assertNotEqual(picked, "external_radar")
            self.assertIn(picked, curation_methods.AI_ROTATION_ORDER)
            self.assertIn("Smart Rotate", reason)

            import smart_dj
            with patch.object(smart_dj, "get_config", return_value="bass_showcase"):
                bass_aff, _ = smart_dj.calculate_track_scores(
                    {"title": "Sub", "artist": "A", "genres": ["Electronic"], "styles": ["Trip-Hop"], "lra_lu": 10.0, "loudness_lufs": -12.0, "user_rating": 8.0},
                    {"keywords": [], "genres": [], "moods": [], "energy": None, "decade_range": None},
                )
                flat_aff, _ = smart_dj.calculate_track_scores(
                    {"title": "Flat", "artist": "B", "genres": ["Pop"], "styles": [], "lra_lu": 1.8, "loudness_lufs": -5.0, "user_rating": 8.0},
                    {"keywords": [], "genres": [], "moods": [], "energy": None, "decade_range": None},
                )
            self.assertGreater(bass_aff, flat_aff)


class TestFitMethods(unittest.TestCase):
    def test_auto_routine_and_rotate_with_recovery_safety(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_path = os.path.join(tmp, "fit_hist.json")
            _, res_deload, _ = hevy_methods.resolve_fit_method(
                routine={"title": "Post-Op Deload Mobility"}, readiness_tier="HIGH", explicit="auto_routine", state_path=state_path
            )
            self.assertEqual(res_deload, "deload_flow")

            _, res_hiit, _ = hevy_methods.resolve_fit_method(
                routine={"title": "Tabata Conditioning Circuit"}, readiness_tier="MEDIUM", explicit="auto_routine", state_path=state_path
            )
            self.assertEqual(res_hiit, "interval_wave")

            _, res_str, _ = hevy_methods.resolve_fit_method(
                routine={"title": "Heavy Barbell Squat"}, readiness_tier="HIGH", explicit="auto_routine", state_path=state_path
            )
            self.assertEqual(res_str, "pyramid_ramp")

            # Rotate sequence + safety override
            _, r1, _ = hevy_methods.resolve_fit_method(routine={"title": "Push"}, readiness_tier="HIGH", explicit="rotate", state_path=state_path)
            self.assertEqual(r1, "plateau")
            hevy_methods.record_fit_method_used(r1, path=state_path)

            _, r2, _ = hevy_methods.resolve_fit_method(routine={"title": "Push"}, readiness_tier="HIGH", explicit="rotate", state_path=state_path)
            self.assertEqual(r2, "interval_wave")
            hevy_methods.record_fit_method_used(r2, path=state_path)

            _, r3_safe, _ = hevy_methods.resolve_fit_method(routine={"title": "Push"}, readiness_tier="RECOVERY", explicit="rotate", state_path=state_path)
            self.assertEqual(r3_safe, "deload_flow")

    def test_apply_fit_pacing_interval_wave_and_pyramid(self):
        tracks = [
            {"rating_key": i, "title": f"T{i}", "moods": ["Driving"] if i % 2 == 0 else ["Chill"], "user_rating": 8.0}
            for i in range(1, 10)
        ]
        # Give tracks explicit energy tags to exercise deterministic sorting
        for idx, t in enumerate(tracks):
            t["genres"] = ["Metal"] if idx < 5 else ["Ambient"]
        pyr = hevy_methods.apply_fit_pacing(list(tracks), "pyramid_ramp")
        self.assertEqual(len(pyr), len(tracks))
        wav = hevy_methods.apply_fit_pacing(list(tracks), "interval_wave")
        self.assertEqual(len(wav), len(tracks))

    def test_fast_relay_builds_without_llm(self):
        sample = {"tracks": [{"rating_key": 10, "title": "Sprint"}], "dj_rationale": "Zero LLM fast mix"}
        with patch("smart_dj.generate_workout_playlist", return_value=sample) as mock_sdj:
            out = hevy_methods.generate_fast_relay("Upper Power", 45, "prompt", ["Bad Artist"], "Explicitly selected Fit method 'fast_relay'")
        mock_sdj.assert_called_once()
        self.assertEqual(out["rks"], [10])
        self.assertEqual(out["curation_provenance"]["sonic_engine"], "fast_relay")


class TestDailyPulseMethods(unittest.TestCase):
    def test_circadian_mirror_falls_back_when_plays_sparse_and_rotates(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_path = os.path.join(tmp, "pulse_hist.json")
            with patch.object(pulse_methods, "_safe_circadian", return_value={"play_count": 1}):
                _, resolved, reason, _ = pulse_methods.resolve_pulse_method(
                    explicit="circadian_mirror", now_dt=datetime(2026, 5, 12, 10, 0), state_path=state_path
                )
            self.assertEqual(resolved, "context_archetype")
            self.assertIn("Fewer than 3", reason)

            with patch.object(pulse_methods, "_safe_circadian", return_value={"play_count": 6, "top_artists": ["Tycho"]}):
                _, resolved_hit, _, _ = pulse_methods.resolve_pulse_method(
                    explicit="circadian_mirror", now_dt=datetime(2026, 5, 12, 10, 0), state_path=state_path
                )
            self.assertEqual(resolved_hit, "circadian_mirror")

            # Rotate skips circadian_mirror when sparse
            pulse_methods.record_pulse_method_used("context_archetype", path=state_path)
            with patch.object(pulse_methods, "_safe_circadian", return_value={"play_count": 0}):
                _, rot_next, _, _ = pulse_methods.resolve_pulse_method(
                    explicit="rotate", now_dt=datetime(2026, 5, 12, 10, 0), state_path=state_path
                )
            self.assertEqual(rot_next, "picks_hybrid")

    def test_classifier_weekday_tue_wed_default_alternation(self):
        tue_afternoon = datetime(2026, 5, 12, 14, 0)  # Tuesday
        wed_afternoon = datetime(2026, 5, 13, 14, 0)  # Wednesday
        a1 = classifier.classify_vibe_archetype(weather={"status": "missing"}, dt=tue_afternoon, daypart="afternoon")
        a2 = classifier.classify_vibe_archetype(weather={"status": "missing"}, dt=wed_afternoon, daypart="afternoon")
        self.assertNotEqual(a1.name, a2.name)

    def test_outcomes_aggregate_records_method_bucket(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_file = os.path.join(tmp, "pulse_outcomes.json")
            with patch.object(outcomes, "OUTCOMES_FILE", out_file):
                entry = {
                    "timestamp": datetime(2026, 5, 12, 10, 0).isoformat(),
                    "archetype": "golden_hour",
                    "pulse_context": {"daypart": "morning", "pulse_method": "circadian_mirror"},
                    "baseline": {"101": [8.0, 0, 1]},
                }
                result = {"status": "scored", "exposed": 1, "signals": {"101": 1}}
                outcomes.aggregate(entry, result, {101: {"rating": 8.0, "genres": ["Electronic"]}}, now=time.time())
                loaded = outcomes.load_outcomes()
            self.assertIn("method|circadian_mirror|morning", loaded["buckets"])

    def test_no_module_level_unittest_imports_in_src_and_mock_detection(self):
        # Any top-level `import unittest` in src/ loads unittest into production sys.modules,
        # disabling daily_pulse_history.json writes via history.py's test guard.
        for py in Path(SRC_DIR).rglob("*.py"):
            tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
            for node in tree.body:
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(alias.name.startswith("unittest"), str(py))
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertFalse(node.module.startswith("unittest"), str(py))

        self.assertTrue(wearable_sync._is_mock_obj(MagicMock()))
        self.assertFalse(wearable_sync._is_mock_obj(lambda *a, **kw: None))

    def test_picks_hybrid_uses_build_picks_and_defaults_to_adaptive_engine(self):
        import genre_picks
        ctx = {"prompt": "Daily Soundtrack", "weather": {}, "readiness": {"readiness": "normal"}}
        summary = {"pulse_context": {}}
        fake_picks = {
            "picks": [
                {"genre": "Electronic", "reason": "wildcard", "tracks": [{"rating_key": 99}]},
                {"genre": "Shoegaze", "reason": "fits right now", "tracks": [{"rating_key": 101}, {"rating_key": 102}]},
            ]
        }
        with patch.object(genre_picks, "build_picks", return_value=fake_picks) as mock_bp:
            plan = pulse_methods.apply_daily_method(
                ctx, summary, datetime(2026, 11, 15, 18, 0), "picks_hybrid", "rotate", "Smart Rotate -> picks_hybrid"
            )
        mock_bp.assert_called_once()
        self.assertEqual(plan["engine_method"], "adaptive")
        self.assertEqual(plan["seed_pool_genre"], "Shoegaze")
        self.assertEqual(plan["seed_pool_keys"], [101, 102])
        self.assertIn("Pick-of-the-Day anchor: weave 'Shoegaze'", ctx["prompt"])

        ctx2 = {"prompt": "Daily Soundtrack", "weather": {}, "readiness": {}}
        self.assertEqual(
            pulse_methods.apply_daily_method(ctx2, {"pulse_context": {}}, datetime(2026, 11, 15, 7, 0), "context_archetype", "context_archetype", "default")["engine_method"],
            "adaptive",
        )
        self.assertEqual(
            pulse_methods.apply_daily_method(ctx2, {"pulse_context": {}}, datetime(2026, 11, 15, 7, 0), "sonic_drift", "sonic_drift", "drift")["engine_method"],
            "sonic_chain",
        )
        self.assertEqual(
            pulse_methods.apply_daily_method(ctx2, {"pulse_context": {}}, datetime(2026, 11, 15, 20, 0), "bass_showcase", "rotate", "Smart Rotate -> bass_showcase")["engine_method"],
            "bass_showcase",
        )
        self.assertIn("sub-bass", ctx2["prompt"].lower())

    def test_sunday_and_borderline_short_sleep_vary_across_dayparts(self):
        bio_short = {"readiness": "normal", "sleep_hours": 5.7}
        sun_m = classifier.classify_vibe_archetype(readiness=bio_short, dt=datetime(2026, 11, 15, 7, 0), daypart="morning")
        sun_a = classifier.classify_vibe_archetype(readiness=bio_short, dt=datetime(2026, 11, 15, 13, 0), daypart="afternoon")
        sun_e = classifier.classify_vibe_archetype(readiness=bio_short, dt=datetime(2026, 11, 15, 18, 0), daypart="evening")
        self.assertEqual(sun_m.key, "low_tide_recovery")
        self.assertNotEqual(sun_a.key, "low_tide_recovery")
        self.assertNotEqual(sun_e.key, "low_tide_recovery")
        self.assertNotEqual(sun_a.key, sun_e.key)

        for day in (1, 8, 15):
            keys = [
                classifier.classify_vibe_archetype(dt=datetime(2026, 11, day, h, 0), daypart=dp).key
                for h, dp in ((7, "morning"), (13, "afternoon"), (18, "evening"))
            ]
            self.assertEqual(len(set(keys)), 3, (day, keys))

        self.assertEqual(
            classifier.classify_vibe_archetype(readiness={"readiness": "recovery", "sleep_hours": 5.7}, dt=datetime(2026, 11, 15, 13, 0), daypart="afternoon").key,
            "low_tide_recovery",
        )
        self.assertEqual(
            classifier.classify_vibe_archetype(readiness={"readiness": "normal", "sleep_hours": 4.5}, dt=datetime(2026, 11, 15, 13, 0), daypart="afternoon").key,
            "low_tide_recovery",
        )

    def test_same_day_shift_contrast_downweights_earlier_mix_genres(self):
        captured = {}

        def fake_gen(**kwargs):
            captured.update(kwargs)
            return {"success": True, "push_result": {"success": True}}

        same_day_ts = datetime(2026, 11, 15, 7, 2).astimezone().isoformat()
        hist = [{
            "timestamp": same_day_ts,
            "track_keys": [101],
            "mix_profile": {"genres": {"pop/rock": 0.4, "dream pop": 0.25, "ambient pop": 0.15}},
            "pulse_context": {"signals": []},
        }]
        state = {"last_completed_date": "2026-11-15", "phases_completed": ["morning"], "last_completed_title": "[Cadence] - Continuous · Morning"}

        @contextmanager
        def fake_lease(**_kw):
            yield {"in_flight_run_token": "tok"}

        with patch("pulse.scheduler.load_daily_pulse_state", return_value=state), \
             patch("pulse.scheduler.save_daily_pulse_state"), \
             patch("pulse.scheduler._is_pid_alive", return_value=True), \
             patch("pulse.living.is_active_playback_playing", return_value=False), \
             patch("pulse.scheduler.acquire_pulse_execution_lease", side_effect=fake_lease), \
             patch("pulse.living.get_daily_pulse_history", return_value=hist), \
             patch("pulse.shift_feedback.get_same_day_shift_feedback", return_value={"handoff_seed": [], "skipped_artists": [], "skipped_genres": []}), \
             patch("pulse.orchestrator.generate_daily_pulse", side_effect=fake_gen):
            living.execute_living_daypart_shift("afternoon", "2026-11-15")

        self.assertIn("dream pop", captured.get("same_day_downweight_genres") or [])
        self.assertIn("ambient pop", captured.get("same_day_downweight_genres") or [])
        self.assertNotIn("pop/rock", captured.get("same_day_downweight_genres") or [])

        ctx = {"prompt": "Daily Soundtrack.", "daypart": "afternoon", "readiness_tier": "NORMAL", "archetype": "Golden Hour", "weather": {}, "readiness": {}}
        with patch("pulse.daily_context.outcomes.load_feedback", return_value={"genres": {}, "unplayed_bias": 0.0, "downweight_genres": [], "notes": []}), \
             patch("pulse.daily_context.variety.resolve_variety", return_value={"downweight_genres": [], "archetype_repeat": False, "notes": [], "prompt_line": None}):
            daily_context.prepare(ctx, "balanced", datetime(2026, 11, 15, 13, 0), downweight_genres=["dream pop", "ambient pop"])
        self.assertIn("Shift contrast: earlier shifts today leaned on dream pop, ambient pop", ctx["prompt"])


class TestWebSettingsSpec(unittest.TestCase):
    def test_curation_method_keys_in_web_spec(self):
        for key in ("CURATION_METHOD", "DAILY_PULSE_METHOD", "CADENCE_FIT_METHOD"):
            self.assertIn(key, app_settings.SPEC)
            self.assertIn(key, app_settings.CATEGORIES)


if __name__ == "__main__":
    unittest.main()
