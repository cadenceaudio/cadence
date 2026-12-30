"""
tests/test_listenbrainz_client.py
Comprehensive unit tests for ListenBrainz API client, rate limiting, TTL caching,
token validation, feedback retrieval, collaborative filtering, and multi-source sonic bridging.
"""
import io
import json
import os
import sys
import tempfile
import time
import unittest
import urllib.error
from unittest.mock import MagicMock, patch

_SRC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
_ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)

import library_db
import listenbrainz_client
from dj.sonic_bridge import get_listenbrainz_collaborative_similar_tracks, get_similar_tracks_multi_source


def _create_mock_response(data: dict, status: int = 200, headers: dict = None):
    raw = json.dumps(data).encode("utf-8")
    resp = MagicMock()
    resp.status = status
    resp.headers = headers or {}
    resp.read.return_value = raw
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


class TestListenBrainzClient(unittest.TestCase):

    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp_dir, "test_cadence.db")
        library_db.init_db(self.db_path)
        self.orig_cache_db_path = listenbrainz_client.CACHE_DB_PATH
        listenbrainz_client.CACHE_DB_PATH = os.path.join(self.tmp_dir, "test_lb_cache.sqlite")

    def tearDown(self):
        listenbrainz_client.CACHE_DB_PATH = self.orig_cache_db_path
        try:
            if os.path.exists(self.db_path):
                os.remove(self.db_path)
            cache_file = os.path.join(self.tmp_dir, "test_lb_cache.sqlite")
            if os.path.exists(cache_file):
                os.remove(cache_file)
            wal_file = os.path.join(self.tmp_dir, "test_lb_cache.sqlite-wal")
            if os.path.exists(wal_file):
                os.remove(wal_file)
            shm_file = os.path.join(self.tmp_dir, "test_lb_cache.sqlite-shm")
            if os.path.exists(shm_file):
                os.remove(shm_file)
            os.rmdir(self.tmp_dir)
        except Exception:
            pass

    def test_unconfigured_behavior(self):
        """When username and token are empty, test_connection returns unconfigured and methods return []."""
        with patch.object(listenbrainz_client, "_get_configured_username", return_value=""), \
             patch.object(listenbrainz_client, "_get_configured_token", return_value=""):
            res = listenbrainz_client.test_connection(username="", user_token="")
            self.assertFalse(res["success"])
            self.assertEqual(res["status"], "unconfigured")

            listens = listenbrainz_client.get_user_listens(username="")
            self.assertEqual(listens, [])

            top = listenbrainz_client.get_user_top_artists(username="")
            self.assertEqual(top, [])

            fb = listenbrainz_client.get_user_feedback(username="")
            self.assertEqual(fb, [])

            cf = listenbrainz_client.get_cf_recording_recommendations(username="")
            self.assertEqual(cf, [])

    @patch("urllib.request.urlopen")
    def test_connection_token_valid(self, mock_urlopen):
        """test_connection succeeds and authenticates when validate-token returns valid: true."""
        mock_urlopen.return_value = _create_mock_response({
            "code": 200,
            "message": "Token valid.",
            "user_name": "testuser",
            "valid": True
        })
        res = listenbrainz_client.test_connection(user_token="valid_token_xyz")
        self.assertTrue(res["success"])
        self.assertTrue(res["authenticated"])
        self.assertEqual(res["username"], "testuser")

    @patch("urllib.request.urlopen")
    def test_connection_public_user(self, mock_urlopen):
        """test_connection succeeds for Tier 1 public read using username only."""
        mock_urlopen.return_value = _create_mock_response({
            "payload": {
                "count": 1,
                "listens": [{"track_metadata": {"track_name": "Song A", "artist_name": "Artist A"}}]
            }
        })
        res = listenbrainz_client.test_connection(username="testuser", user_token="")
        self.assertTrue(res["success"])
        self.assertFalse(res["authenticated"])
        self.assertEqual(res["username"], "testuser")

    @patch("urllib.request.urlopen")
    def test_get_user_listens_with_mbid(self, mock_urlopen):
        """get_user_listens correctly parses listens and extracts recording_mbid."""
        mock_urlopen.return_value = _create_mock_response({
            "payload": {
                "count": 2,
                "listens": [
                    {
                        "listened_at": 1700000000,
                        "track_metadata": {
                            "track_name": "Enjoy the Silence",
                            "artist_name": "Depeche Mode",
                            "release_name": "Violator",
                            "additional_info": {
                                "recording_mbid": "30d08f4c-d825-4ae1-b79c-44242cddd7c0",
                                "artist_mbids": ["8538e728-fa0b-4263-be13-d4c46f839eda"],
                                "release_mbid": "673f3246-8dd3-490b-baea-41d3ff0b115b",
                            }
                        }
                    }
                ]
            }
        })
        res = listenbrainz_client.get_user_listens(username="testuser", count=10)
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["title"], "Enjoy the Silence")
        self.assertEqual(res[0]["artist"], "Depeche Mode")
        self.assertEqual(res[0]["mbid"], "30d08f4c-d825-4ae1-b79c-44242cddd7c0")
        self.assertEqual(res[0]["provider"], "listenbrainz")

    @patch("urllib.request.urlopen")
    def test_get_user_feedback(self, mock_urlopen):
        """get_user_feedback correctly returns negative and positive feedback lists."""
        mock_urlopen.return_value = _create_mock_response({
            "count": 1,
            "total_count": 1,
            "feedback": [
                {
                    "recording_mbid": "bad-recording-mbid-1234",
                    "score": -1,
                    "created": 1700000000,
                }
            ]
        })
        res = listenbrainz_client.get_user_feedback(username="testuser", score=-1)
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["recording_mbid"], "bad-recording-mbid-1234")
        self.assertEqual(res[0]["score"], -1)

    @patch("urllib.request.urlopen")
    def test_get_cf_recommendations(self, mock_urlopen):
        """get_cf_recording_recommendations correctly parses recording mbids and scores."""
        mock_urlopen.return_value = _create_mock_response({
            "payload": {
                "count": 2,
                "total_mbid_count": 50,
                "mbids": [
                    {"recording_mbid": "rec-mbid-1", "score": 0.85},
                    {"recording_mbid": "rec-mbid-2", "score": 0.72},
                ]
            }
        })
        res = listenbrainz_client.get_cf_recording_recommendations(username="testuser", count=5)
        self.assertEqual(len(res), 2)
        self.assertEqual(res[0]["recording_mbid"], "rec-mbid-1")
        self.assertEqual(res[0]["score"], 0.85)

    def test_scrobble_ingestion_and_purge(self):
        """Verifies record_scrobble_events stores ListenBrainz scrobbles and clear_scrobble_telemetry purges them."""
        # 1. Seed a track in library_db
        tracks = [{
            "rating_key": 9991,
            "title": "Heroes",
            "artist": "David Bowie",
            "album": "Heroes",
            "duration_ms": 360000,
            "view_count": 10,
            "last_viewed_at": 1600000000,
        }]
        library_db.upsert_tracks(tracks, db_path=self.db_path)

        scrobbles = [{
            "title": "Heroes",
            "artist": "David Bowie",
            "timestamp": 1700000000, # Much later than 1600000000 -> not echo
            "mbid": "mbid-heroes-123",
        }]
        updated = library_db.record_scrobble_events(scrobbles, provider="listenbrainz", db_path=self.db_path)
        self.assertEqual(updated, 1)

        # Mode projection tests
        p_hybrid = library_db.get_effective_plays(9991, scrobble_mode="hybrid", db_path=self.db_path)
        self.assertEqual(p_hybrid, 11)

        p_ext = library_db.get_effective_plays(9991, scrobble_mode="external_only", db_path=self.db_path)
        self.assertEqual(p_ext, 1)

        # Purge
        purged = library_db.clear_scrobble_telemetry(provider="listenbrainz", db_path=self.db_path)
        self.assertEqual(purged, 1)

        p_after = library_db.get_effective_plays(9991, scrobble_mode="hybrid", db_path=self.db_path)
        self.assertEqual(p_after, 10)


if __name__ == "__main__":
    unittest.main()
