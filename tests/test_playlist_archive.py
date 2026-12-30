"""
tests/test_playlist_archive.py
Unit tests for persistent playlist archiving and on-demand tracklist retrieval.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "src"))

import dj.playlist_archive as pa

class TestPlaylistArchive(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.archive_dir = Path(self.test_dir) / "playlist_archive"
        self.archive_dir.mkdir(parents=True, exist_ok=True)
        self.patcher = patch.object(pa, "get_archive_dir", return_value=self.archive_dir)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_archive_and_retrieve_pushed_playlist(self):
        tracks = [
            {
                "rating_key": 101,
                "title": "Cosmic Pulse",
                "artist": "Solaris",
                "album": "Nebula",
                "duration_ms": 240000,
                "phase": "warmup",
                "reason": "Gradual buildup",
                "is_sonic_bridge": False,
                "user_rating": 8.0,
            },
            {
                "rating_key": 102,
                "title": "Quantum Leap",
                "artist": "Vector",
                "album": "Kinetic",
                "duration_ms": 210000,
                "phase": "peak",
                "reason": "High velocity bridge",
                "is_sonic_bridge": True,
                "user_rating": 10.0,
            },
        ]

        pa.archive_pushed_playlist(
            playlist_id="99991",
            title="[Pulse Daily] Test Run",
            tracks=tracks,
            summary="Test summary",
            model="gemini-3.5-flash",
        )

        # Retrieve by playlist_id
        res_id = pa.get_archived_playlist("99991")
        self.assertIsNotNone(res_id)
        self.assertEqual(res_id["title"], "[Pulse Daily] Test Run")
        self.assertEqual(len(res_id["tracks"]), 2)
        self.assertEqual(res_id["tracks"][0]["user_rating"], 8.0)
        self.assertTrue(res_id["tracks"][1]["is_sonic_bridge"])

        # Retrieve by title slug
        res_title = pa.get_archived_playlist("unknown_id", title="[Pulse Daily] Test Run")
        self.assertIsNotNone(res_title)
        self.assertEqual(res_title["playlist_id"], "99991")

    @patch("library_db.get_track_by_rating_key")
    def test_get_playlist_tracks_hydrates_local_ratings(self, mock_get_track):
        mock_get_track.side_effect = lambda rk: {
            "title": "Cosmic Pulse Live",
            "artist": "Solaris",
            "album": "Nebula Live",
            "duration_ms": 245000,
            "user_rating": 8.0,
        } if rk == 101 else None

        tracks = [
            {
                "rating_key": 101,
                "title": "Cosmic Pulse",
                "artist": "Solaris",
                "phase": "warmup",
                "reason": "Atmospheric warmup",
                "is_sonic_bridge": False,
                "user_rating": 6.0, # older rating
            }
        ]

        pa.archive_pushed_playlist(
            playlist_id="99992",
            title="Hydration Test",
            tracks=tracks,
        )

        res = pa.get_playlist_tracks("99992")
        self.assertTrue(res["success"])
        self.assertEqual(res["source"], "archive")
        self.assertEqual(len(res["tracks"]), 1)
        # Should hydrate latest rating from library_db (8.0 instead of 6.0)
        self.assertEqual(res["tracks"][0]["user_rating"], 8.0)
        self.assertEqual(res["tracks"][0]["phase"], "warmup")
        self.assertEqual(res["tracks"][0]["reason"], "Atmospheric warmup")

    @patch("dj.playlist_archive.get_config", return_value="plex")
    @patch("plex_client.get_playlist_items")
    @patch("library_db.get_track_by_rating_key")
    def test_get_playlist_tracks_fallback_to_live_plex(self, mock_get_track, mock_get_items, mock_cfg):
        mock_get_items.return_value = {
            "success": True,
            "items": [
                {
                    "rating_key": 501,
                    "title": "Live Plex Song",
                    "artist": "Live Artist",
                    "album": "Live Album",
                    "duration_ms": 180000,
                    "user_rating": 10.0,
                }
            ],
        }
        mock_get_track.return_value = None

        res = pa.get_playlist_tracks("unarchived_123")
        self.assertTrue(res["success"])
        self.assertEqual(res["source"], "plex")
        self.assertEqual(len(res["tracks"]), 1)
        self.assertEqual(res["tracks"][0]["title"], "Live Plex Song")
        self.assertEqual(res["tracks"][0]["user_rating"], 10.0)
        self.assertIsNone(pa.get_archived_playlist("unarchived_123"))
        self.assertEqual(list(pa.get_archive_dir().glob("*.json")), [])

if __name__ == "__main__":
    unittest.main()
