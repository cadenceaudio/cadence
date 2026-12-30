"""Targeted regression tests for the curation & playlist generation audit fixes (Waves 1-4)."""
import json
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import hevy_bridge
import library_db
import plex_client
from dj import backfill, history, pick_guards, pool_plan, sonic_bridge, sonic_graph
from dj.llm_clients import build_curation_json_schema
from web import actions as web_actions


class TestAuditRegressions(unittest.TestCase):
    def test_llm_schema_cooldown_phase_optional(self):
        schema_no_cd = build_curation_json_schema(is_workout=True, include_warmup=True, include_cooldown=False)
        enum_no_cd = schema_no_cd["properties"]["target_phases"]["items"]["properties"]["phase_name"]["enum"]
        self.assertNotIn("cooldown", enum_no_cd)

        schema_cd = build_curation_json_schema(is_workout=True, include_warmup=True, include_cooldown=True)
        enum_cd = schema_cd["properties"]["target_phases"]["items"]["properties"]["phase_name"]["enum"]
        self.assertIn("cooldown", enum_cd)

    def test_web_actions_jellyfin_keys_and_rating_scale(self):
        argv = web_actions.build("rate_track", {"rating_key": 10_000_000_000_123, "rating": 4})[1]
        self.assertEqual(argv, ["--rate-track", "10000000000123", "4.0", "--rating-scale=10"])
        add_argv = web_actions.build("add_track", {"rating_key": 10_000_000_000_123})[1]
        self.assertIn("--stage-add=10000000000123", add_argv)
        del_argv = web_actions.build("delete_playlist", {"id": "123", "title": "[Cadence AI] - Mix"})[1]
        self.assertIn("--playlist-title=[Cadence AI] - Mix", del_argv)

    def test_explicit_ten_point_rating_preserves_two_stars(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "lib.db")
            library_db.init_db(db)
            conn = sqlite3.connect(db)
            conn.execute("INSERT INTO tracks (rating_key, title, artist, album, duration_ms, user_rating) VALUES (101, 'Song', 'Artist', 'Album', 200000, 0.0)")
            conn.commit()
            conn.close()
            library_db.update_track_user_rating(101, 4.0, db_path=db, is_ten_point=True)
            conn = sqlite3.connect(db)
            row = conn.execute("SELECT user_rating FROM tracks WHERE rating_key=101").fetchone()
            conn.close()
            self.assertEqual(row[0], 4.0)

    def test_fit_exclusion_text_stripped_before_taxonomy_search(self):
        raw = "Heavy Lifting. Strictly exclude tracks in genres: Jazz, Classical. Variety Guard active: do not repeat tracks."
        cleaned = pool_plan.search_text(raw)
        self.assertNotIn("Jazz", cleaned)
        self.assertNotIn("Variety Guard", cleaned)
        self.assertIn("Heavy Lifting", cleaned)

    def test_sonic_graph_cache_refetches_when_higher_limit_exceeds_saturated_cap(self):
        with tempfile.TemporaryDirectory() as tmp, patch("config.APP_SUPPORT_CACHE_DIR", tmp):
            sonic_graph._mem.clear()
            sonic_graph._merged.clear()
            calls = []

            def fake_fetch(rk, limit):
                calls.append(limit)
                return [(1000 + i, 0.1) for i in range(limit)]

            with patch.dict(sonic_graph._FETCHERS, {"plex": fake_fetch}):
                small = sonic_graph.provider_neighbors("plex", 42, limit=5)
                self.assertEqual(len(small), 5)
                big = sonic_graph.provider_neighbors("plex", 42, limit=20)
                self.assertEqual(len(big), 20)
                self.assertEqual(calls, [5, 20])

    def test_backfill_preserves_trailing_cooldown_and_zero_lufs(self):
        staged = [
            {"rating_key": 1, "title": "A", "artist": "Art1", "duration_ms": 200_000, "phase": "peak", "loudness_lufs": 0.0},
            {"rating_key": 2, "title": "Z", "artist": "Art2", "duration_ms": 200_000, "phase": "cooldown", "loudness_lufs": -12.0},
        ]
        pool = [
            {"rating_key": 3, "title": "Mid", "artist": "Art3", "duration_ms": 200_000, "genres": '["Rock"]', "user_rating": 8.0, "loudness_lufs": -6.0},
        ]
        with patch("dj.pick_guards.get_max_per_artist", return_value=2):
            out, _ = backfill.backfill_duration_gap(staged, 400_000, 1_500_000, 25, pool, {1, 2}, set(), {})
        self.assertEqual([t["phase"] for t in out], ["peak", "flow", "cooldown"])

        smoothed = sonic_bridge.smooth_loudness_transitions([
            {"rating_key": 1, "loudness_lufs": 0.0, "phase": "flow"},
            {"rating_key": 2, "loudness_lufs": -18.0, "phase": "flow"},
            {"rating_key": 3, "loudness_lufs": -1.0, "phase": "flow"},
        ])
        self.assertEqual([t["rating_key"] for t in smoothed], [1, 3, 2])

    def test_corrupt_history_preserved_not_silently_wiped(self):
        with tempfile.TemporaryDirectory() as tmp:
            hpath = os.path.join(tmp, "ai_dj_history.json")
            with open(hpath, "w", encoding="utf-8") as f:
                f.write("{corrupt-json")
            history.record_used_tracks([{"rating_key": 55, "artist": "X", "title": "Y"}], history_file=hpath)
            backups = [n for n in os.listdir(tmp) if n.startswith("ai_dj_history.json.corrupt.")]
            self.assertEqual(len(backups), 1)

    def test_hevy_alias_ids_and_workout_count(self):
        with tempfile.TemporaryDirectory() as tmp, \
             patch("hevy_bridge.get_hevy_api_key", return_value="k"), \
             patch("hevy_bridge.load_cached_routines", return_value=[
                 {"id": "r-new", "title": "Upper", "updated_at": "2026-11-10T10:00:00Z", "exercises": []},
                 {"id": "r-old", "title": "Upper", "updated_at": "2026-11-01T10:00:00Z", "exercises": []},
             ]), \
             patch("hevy_bridge.load_cached_folders", return_value=[]), \
             patch("hevy_bridge.get_hevy_routine_folders", return_value=[]), \
             patch("hevy_bridge.get_recent_hevy_workouts", return_value=[
                 {"id": "w1", "routine_id": "r-old", "title": "Upper", "start_time": "2026-11-05T10:00:00Z", "exercises": []},
                 {"id": "w2", "routine_id": "custom1", "title": "Hill Sprints", "start_time": "2026-11-06T10:00:00Z", "exercises": []},
                 {"id": "w3", "routine_id": "custom1", "title": "Hill Sprints", "start_time": "2026-11-07T10:00:00Z", "exercises": []},
             ]), \
             patch("hevy_bridge.enrich_routines_with_sync_status", side_effect=lambda x: x):
            routines = hevy_bridge.get_all_hevy_routines()
        by_title = {r["title"]: r for r in routines}
        self.assertEqual(len(routines), 2)
        self.assertEqual(by_title["Upper"]["times_completed"], 1)
        self.assertEqual(by_title["Hill Sprints"]["times_completed"], 2)

    def test_plex_create_failure_preserves_existing_playlist(self):
        with patch("plex_client.list_ai_playlists", return_value={"success": True, "playlists": [{"rating_key": "50", "title": "[Cadence AI] - Mix"}]}), \
             patch("plex_client.delete_playlist") as mock_del, \
             patch("plex_client.enforce_ai_roster_limit") as mock_roster, \
             patch("plex_client._send_resilient_request", side_effect=RuntimeError("boom")):
            res = plex_client.create_audio_playlist("[Cadence AI] - Mix", [1, 2], machine_id="m", replace_rating_key="50")
        self.assertFalse(res["success"])
        mock_del.assert_not_called()
        mock_roster.assert_not_called()


if __name__ == "__main__":
    unittest.main()
