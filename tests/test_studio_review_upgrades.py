import unittest
import tempfile
import os
import sys
import sqlite3
import json
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from state.models import StagedTrack, ModelCandidatePayload, StagedPlaylistEnvelope
from state.repository import StateRepository
import library_db
import plex_client
import hevy_bridge


class TestStudioReviewUpgrades(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp_dir.name, "test_pulse.db")
        library_db.init_db(self.db_path)

        # Seed sample tracks
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            INSERT INTO tracks (rating_key, title, artist, album, duration_ms, user_rating, view_count, skip_count, affinity_score)
            VALUES (101, 'Intro Riff', 'The Band', 'Album A', 180000, 0.0, 5, 0, 0.8),
                   (102, 'Heavy Drop', 'The Band', 'Album A', 240000, 8.0, 10, 0, 0.9),
                   (103, 'Cool Bridge', 'Artist B', 'Album B', 210000, 0.0, 2, 0, 0.5),
                   (104, 'Shared Anthem', 'Artist C', 'Album C', 200000, 6.0, 8, 0, 0.85)
        """)
        conn.commit()
        conn.close()

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_update_track_user_rating(self):
        # Initial rating is 0.0
        track = library_db.get_track_by_rating_key(101, db_path=self.db_path)
        self.assertIsNotNone(track)
        self.assertEqual(track["user_rating"], 0.0)

        # Rate 4 stars (mapped to 8.0)
        success = library_db.update_track_user_rating(101, 4.0, db_path=self.db_path)
        self.assertTrue(success)

        updated = library_db.get_track_by_rating_key(101, db_path=self.db_path)
        self.assertEqual(updated["user_rating"], 8.0)
        self.assertGreater(updated["affinity_score"], 0.0)

        # Clear rating (0.0)
        library_db.update_track_user_rating(101, 0.0, db_path=self.db_path)
        cleared = library_db.get_track_by_rating_key(101, db_path=self.db_path)
        self.assertEqual(cleared["user_rating"], 0.0)

    @patch("plex_client._send_resilient_request")
    def test_rate_track_plex(self, mock_req):
        mock_req.return_value = (b"<MediaContainer/>", "http://127.0.0.1:32400")
        res = plex_client.rate_track(101, rating=4.5, token="test_token")
        self.assertTrue(res["success"])
        self.assertEqual(res["user_rating"], 9.0)
        self.assertEqual(res["five_star_rating"], 4.5)
        self.assertTrue(mock_req.called)

    def test_staged_track_removal_and_swap(self):
        repo = StateRepository(state_dir=self.tmp_dir.name)
        cand_a = ModelCandidatePayload(
            model_id="gemini",
            provider="gemini",
            playlist_title="Workout Mix",
            rationale="High energy",
            tracks=[
                StagedTrack(rating_key=101, title="Intro Riff", artist="The Band", duration_ms=180000, phase="warmup"),
                StagedTrack(rating_key=102, title="Heavy Drop", artist="The Band", duration_ms=240000, phase="peak"),
            ]
        )
        env = StagedPlaylistEnvelope(
            candidate_a=cand_a,
            replace_playlist_id="999",
            routine_title="Heavy Bench Week 2"
        )
        repo.save_staged_playlist(env)

        # 1. Test remove track 101
        updated = repo.remove_staged_track(101)
        self.assertIsNotNone(updated)
        self.assertEqual(updated.candidate_a.track_count, 1)
        self.assertEqual(updated.candidate_a.tracks[0].rating_key, 102)

        # 2. Test swap track 102 with replacement
        with patch("library_db.DB_PATH", self.db_path), patch("library_db.get_connection", lambda path=self.db_path: sqlite3.connect(self.db_path)):
            swapped = repo.swap_staged_track(102)
            self.assertIsNotNone(swapped)
            self.assertEqual(swapped.candidate_a.track_count, 1)
            # Newly swapped track should not be 102
            self.assertNotEqual(swapped.candidate_a.tracks[0].rating_key, 102)

    def test_shared_picks_in_dual_shootout(self):
        cand_a = ModelCandidatePayload(
            model_id="gemini",
            provider="gemini",
            playlist_title="Gemini Mix",
            rationale="Peak focus",
            tracks=[
                StagedTrack(rating_key=101, title="Intro Riff", artist="The Band", duration_ms=180000),
                StagedTrack(rating_key=104, title="Shared Anthem", artist="Artist C", duration_ms=200000),
            ]
        )
        cand_b = ModelCandidatePayload(
            model_id="chatgpt",
            provider="openai",
            playlist_title="ChatGPT Mix",
            rationale="Rhythmic drive",
            tracks=[
                StagedTrack(rating_key=103, title="Cool Bridge", artist="Artist B", duration_ms=210000),
                StagedTrack(rating_key=104, title="Shared Anthem", artist="Artist C", duration_ms=200000),
            ]
        )
        env = StagedPlaylistEnvelope(
            candidate_a=cand_a,
            candidate_b=cand_b,
            replace_playlist_id="555"
        )
        wire = env.to_wire_dict()

        # Shared Anthem (104) should have is_shared_pick = True
        tracks_a = wire["candidate_a"]["tracks"]
        tracks_b = wire["candidate_b"]["tracks"]

        self.assertFalse(tracks_a[0]["is_shared_pick"])
        self.assertTrue(tracks_a[1]["is_shared_pick"])

        self.assertFalse(tracks_b[0]["is_shared_pick"])
        self.assertTrue(tracks_b[1]["is_shared_pick"])
        self.assertEqual(wire["replace_playlist_id"], "555")

    def test_auto_vibe_recommendation(self):
        # Deload -> low_tide_recovery
        rec_deload = hevy_bridge.recommend_vibe_for_routine("Week 4 Deload & Mobility", muscle_summary="Full Body")
        self.assertEqual(rec_deload["vibe_key"], "low_tide_recovery")

        # Heavy Barbell -> heavy_iron
        rec_heavy = hevy_bridge.recommend_vibe_for_routine("Push Day: Heavy Barbell Bench & Squat")
        self.assertEqual(rec_heavy["vibe_key"], "heavy_iron")

        # Cardio/Peloton -> cadence_tempo
        rec_cardio = hevy_bridge.recommend_vibe_for_routine("Peloton Spin & Interval Cardio")
        self.assertEqual(rec_cardio["vibe_key"], "cadence_tempo")

        # Cable Hypertrophy -> flow_state_focus
        rec_cable = hevy_bridge.recommend_vibe_for_routine("Arm Hypertrophy & Cable Curls")
        self.assertEqual(rec_cable["vibe_key"], "flow_state_focus")

    def test_prune_app_support_caches(self):
        from dj.playlist_archive import prune_app_support_caches
        import time
        from pathlib import Path

        # Create simulated archive and cache dir in tmp_dir
        archive_dir = Path(self.tmp_dir.name) / "playlist_archive"
        archive_dir.mkdir(parents=True, exist_ok=True)
        cache_dir = Path(self.tmp_dir.name) / "cache"
        cache_dir.mkdir(parents=True, exist_ok=True)

        # File 1: Fresh (1 day old)
        fresh_file = archive_dir / "fresh.json"
        fresh_file.write_text('{"title": "Fresh"}')
        # File 2: Old (45 days old)
        old_file = archive_dir / "old.json"
        old_file.write_text('{"title": "Old"}')
        old_mtime = time.time() - (45 * 86400)
        os.utime(old_file, (old_mtime, old_mtime))

        # File 3: Scratch cache file (>24h old)
        old_tmp = cache_dir / "stale.tmp"
        old_tmp.write_text("transient")
        tmp_mtime = time.time() - (2 * 86400)
        os.utime(old_tmp, (tmp_mtime, tmp_mtime))

        with patch("dj.playlist_archive.get_archive_dir", return_value=archive_dir), \
             patch("config.APP_SUPPORT_CACHE_DIR", str(cache_dir)):
            result = prune_app_support_caches(max_age_days=30)
            self.assertTrue(result["success"])
            self.assertEqual(result["pruned_archives_count"], 1)
            self.assertEqual(result["pruned_transient_count"], 1)
            self.assertTrue(fresh_file.exists())
            self.assertFalse(old_file.exists())
            self.assertFalse(old_tmp.exists())


if __name__ == "__main__":
    unittest.main()
