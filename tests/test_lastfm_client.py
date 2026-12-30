"""
tests/test_lastfm_client.py
Comprehensive unit tests for Last.fm API client, rate limiting, TTL caching,
resilience against network/rate limit errors, and collaborative graph integration.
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

import lastfm_client
import library_db
from dj.sonic_bridge import get_lastfm_collaborative_similar_tracks, get_similar_tracks_multi_source


def _create_mock_response(data: dict, status: int = 200):
    raw = json.dumps(data).encode("utf-8")
    resp = MagicMock()
    resp.status = status
    resp.read.return_value = raw
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


class TestLastFMClient(unittest.TestCase):

    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp_dir, "test_cadence.db")
        library_db.init_db(self.db_path)
        self.orig_cache_db_path = lastfm_client.CACHE_DB_PATH
        lastfm_client.CACHE_DB_PATH = os.path.join(self.tmp_dir, "test_lastfm_cache.sqlite")

    def tearDown(self):
        lastfm_client.CACHE_DB_PATH = self.orig_cache_db_path
        try:
            if os.path.exists(self.db_path):
                os.remove(self.db_path)
            cache_file = os.path.join(self.tmp_dir, "test_lastfm_cache.sqlite")
            if os.path.exists(cache_file):
                os.remove(cache_file)
            wal_file = os.path.join(self.tmp_dir, "test_lastfm_cache.sqlite-wal")
            if os.path.exists(wal_file):
                os.remove(wal_file)
            shm_file = os.path.join(self.tmp_dir, "test_lastfm_cache.sqlite-shm")
            if os.path.exists(shm_file):
                os.remove(shm_file)
            os.rmdir(self.tmp_dir)
        except Exception:
            pass

    def test_unconfigured_behavior(self):
        """When API key is empty, test_connection returns unconfigured and methods return []."""
        with patch.object(lastfm_client, "_get_api_key", return_value=""):
            res = lastfm_client.test_connection(api_key="")
            self.assertFalse(res["success"])
            self.assertEqual(res["status"], "unconfigured")

            sim_artists = lastfm_client.get_similar_artists("The Cure", api_key="")
            self.assertEqual(sim_artists, [])

            sim_tracks = lastfm_client.get_similar_tracks("Lovesong", "The Cure", api_key="")
            self.assertEqual(sim_tracks, [])

            recent = lastfm_client.get_user_recent_tracks(username="tester", api_key="")
            self.assertEqual(recent, [])

            top = lastfm_client.get_user_top_artists(username="tester", api_key="")
            self.assertEqual(top, [])

    @patch("urllib.request.urlopen")
    def test_connection_success(self, mock_urlopen):
        """test_connection succeeds when Last.fm returns valid artist data."""
        mock_urlopen.return_value = _create_mock_response({
            "similarartists": {
                "artist": [
                    {"name": "Joy Division", "match": "0.92"},
                    {"name": "Bauhaus", "match": "0.88"},
                ]
            }
        })
        res = lastfm_client.test_connection(api_key="valid_key_12345")
        self.assertTrue(res["success"])
        self.assertEqual(res["status"], "healthy")

    @patch("urllib.request.urlopen")
    def test_connection_invalid_key(self, mock_urlopen):
        """test_connection handles HTTP 403 / Last.fm error code 10 gracefully."""
        err_body = json.dumps({"error": 10, "message": "Invalid API key"}).encode("utf-8")
        err = urllib.error.HTTPError("https://ws.audioscrobbler.com/2.0/", 403, "Forbidden", {}, io.BytesIO(err_body))
        mock_urlopen.side_effect = err

        res = lastfm_client.test_connection(api_key="bad_key")
        self.assertFalse(res["success"])
        self.assertEqual(res["status"], "unauthorized")

    @patch("urllib.request.urlopen")
    def test_get_similar_artists_parsing(self, mock_urlopen):
        """Parses similar artists with numeric match_score and sorting."""
        mock_urlopen.return_value = _create_mock_response({
            "similarartists": {
                "artist": [
                    {"name": "New Order", "match": "0.95", "mbid": "mbid-1"},
                    {"name": "Depeche Mode", "match": "0.85", "mbid": "mbid-2"},
                ]
            }
        })
        res = lastfm_client.get_similar_artists("The Cure", api_key="valid_key", limit=10)
        self.assertEqual(len(res), 2)
        self.assertEqual(res[0]["artist"], "New Order")
        self.assertAlmostEqual(res[0]["match_score"], 0.95)
        self.assertEqual(res[1]["artist"], "Depeche Mode")
        self.assertAlmostEqual(res[1]["match_score"], 0.85)

    @patch("urllib.request.urlopen")
    def test_get_similar_tracks_parsing(self, mock_urlopen):
        """Parses similar tracks with match_score and artist info."""
        mock_urlopen.return_value = _create_mock_response({
            "similartracks": {
                "track": [
                    {
                        "name": "Blue Monday",
                        "artist": {"name": "New Order"},
                        "match": "0.89",
                        "duration": "449",
                    },
                    {
                        "name": "Enjoy the Silence",
                        "artist": {"name": "Depeche Mode"},
                        "match": "0.78",
                        "duration": "256",
                    }
                ]
            }
        })
        res = lastfm_client.get_similar_tracks("The Cure", "Just Like Heaven", api_key="valid_key", limit=5)
        self.assertEqual(len(res), 2)
        self.assertEqual(res[0]["title"], "Blue Monday")
        self.assertEqual(res[0]["artist"], "New Order")
        self.assertAlmostEqual(res[0]["match_score"], 0.89)

    @patch("urllib.request.urlopen")
    def test_get_user_recent_tracks(self, mock_urlopen):
        """Parses user recent tracks and filters out currently playing songs."""
        mock_urlopen.return_value = _create_mock_response({
            "recenttracks": {
                "track": [
                    {
                        "@attr": {"nowplaying": "true"},
                        "name": "Now Playing Song",
                        "artist": {"#text": "Current Artist"},
                        "album": {"#text": "Current Album"},
                    },
                    {
                        "name": "Scrobbled Song",
                        "artist": {"#text": "Past Artist"},
                        "album": {"#text": "Past Album"},
                        "date": {"uts": "1730500000"},
                    }
                ]
            }
        })
        res = lastfm_client.get_user_recent_tracks("tester", api_key="valid_key", limit=10)
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["title"], "Scrobbled Song")
        self.assertEqual(res[0]["artist"], "Past Artist")
        self.assertEqual(res[0]["timestamp"], 1730500000)

    @patch("urllib.request.urlopen")
    def test_get_user_top_artists(self, mock_urlopen):
        """Parses user top artists with rank and playcount."""
        mock_urlopen.return_value = _create_mock_response({
            "topartists": {
                "artist": [
                    {"name": "Radiohead", "playcount": "150", "@attr": {"rank": "1"}},
                    {"name": "Aphex Twin", "playcount": "120", "@attr": {"rank": "2"}},
                ]
            }
        })
        res = lastfm_client.get_user_top_artists("tester", period="7day", api_key="valid_key")
        self.assertEqual(len(res), 2)
        self.assertEqual(res[0]["artist"], "Radiohead")
        self.assertEqual(res[0]["playcount"], 150)
        self.assertEqual(res[0]["rank"], 1)

    def test_sqlite_cache_hit_and_miss(self):
        """Tests that cached responses are served without calling urlopen."""
        mock_data = {"test": "cached_data"}
        endpoint = "artist.getSimilar"
        params = {"artist": "The Smiths", "api_key": "k"}

        # Initial cache miss
        cached = lastfm_client._get_cached_response(endpoint, params)
        self.assertIsNone(cached)

        # Store cache entry
        lastfm_client._set_cached_response(endpoint, params, mock_data, ttl_seconds=60)

        # Cache hit
        cached_hit = lastfm_client._get_cached_response(endpoint, params)
        self.assertEqual(cached_hit, mock_data)

    def test_rate_limiter_token_bucket(self):
        """Tests that TokenBucketRateLimiter consumes tokens without hanging."""
        limiter = lastfm_client.TokenBucketRateLimiter(rate_per_sec=20.0, burst_capacity=5.0)
        t0 = time.time()
        for _ in range(5):
            limiter.acquire()
        t1 = time.time()
        # Burst should complete almost instantaneously (< 0.1s)
        self.assertLess(t1 - t0, 0.2)

    def test_collaborative_similar_tracks_local_resolution(self):
        """Tests get_lastfm_collaborative_similar_tracks matches against local library_db."""
        # Mock Last.fm track.getSimilar returning Disorder by Joy Division
        with patch.object(lastfm_client, "get_similar_tracks", return_value=[
            {"title": "Disorder", "artist": "Joy Division", "match_score": 0.95}
        ]):
            with patch("library_db.find_track_by_title_artist", return_value={"rating_key": 9901, "title": "Disorder", "artist": "Joy Division"}):
                keys = get_lastfm_collaborative_similar_tracks("Lovesong", "The Cure", limit=5)
                self.assertIn(9901, keys)

    def test_multi_source_sonic_bridge_integration(self):
        """Tests get_similar_tracks_multi_source combines Last.fm with local providers."""
        # Insert sample tracks into DB
        tracks = [
            {"rating_key": 101, "title": "Track A", "artist": "Artist A", "album": "Alb A", "duration_ms": 200000, "original_year": 2020},
            {"rating_key": 102, "title": "Track B", "artist": "Artist B", "album": "Alb B", "duration_ms": 200000, "original_year": 2020},
        ]
        library_db.upsert_tracks(tracks, db_path=self.db_path)

        with patch("library_db.DB_PATH", self.db_path):
            with patch("dj.sonic_bridge.get_lastfm_collaborative_similar_tracks", return_value=[101]):
                with patch("plex_client.get_sonically_similar_tracks", return_value=[102]):
                    with patch("config.lastfm_enabled", return_value=True):
                        with patch("config.LASTFM_API_KEY", "mock_key"):
                            keys, providers = get_similar_tracks_multi_source(
                                rating_key=999,
                                seed_meta={"title": "Seed", "artist": "Seed Artist"},
                                limit=5,
                                sources=("plex", "lastfm")
                            )
                            self.assertIn(101, keys)
                            self.assertIn(102, keys)
                            self.assertIn("Last.fm", providers)
                            self.assertIn("Plex", providers)

    def test_scrobble_telemetry_dynamic_projection_and_purge(self):
        """Tests that scrobble telemetry dynamically projects across modes without mutating view_count, and purges cleanly."""
        track = {
            "rating_key": 201,
            "title": "A Forest",
            "artist": "The Cure",
            "album": "Seventeen Seconds",
            "duration_ms": 355000,
            "original_year": 1980,
            "view_count": 10,
            "last_viewed_at": 1730500000,
        }
        library_db.upsert_tracks([track], db_path=self.db_path)

        # 1. Ingest an external scrobble with non-matching timestamp (e.g. an external player)
        external_scrobble = {"title": "A Forest", "artist": "The Cure", "timestamp": 1730000000}
        library_db.record_scrobble_events([external_scrobble], provider="lastfm", db_path=self.db_path)

        # 2. Ingest an echo scrobble with timestamp matching last_viewed_at within 300s
        echo_scrobble = {"title": "A Forest", "artist": "The Cure", "timestamp": 1730500100}
        library_db.record_scrobble_events([echo_scrobble], provider="lastfm", db_path=self.db_path)

        # Verify tracks.view_count was NEVER modified
        t_row = library_db.get_track_by_rating_key(201, db_path=self.db_path)
        self.assertEqual(t_row["view_count"], 10)

        # Hybrid mode: local (10) + external non-echo (1) = 11 (echo is dropped)
        self.assertEqual(library_db.get_effective_plays(201, scrobble_mode="hybrid", db_path=self.db_path), 11)

        # External only: external non-echo (1) = 1
        self.assertEqual(library_db.get_effective_plays(201, scrobble_mode="external_only", db_path=self.db_path), 1)

        # Full history: local (10) + raw total (2) = 12
        self.assertEqual(library_db.get_effective_plays(201, scrobble_mode="full", db_path=self.db_path), 12)

        # Purge scrobble telemetry
        deleted = library_db.clear_scrobble_telemetry(provider="lastfm", db_path=self.db_path)
        self.assertEqual(deleted, 1)

        # After purge, effective plays in hybrid mode revert cleanly to local view_count (10)
        self.assertEqual(library_db.get_effective_plays(201, scrobble_mode="hybrid", db_path=self.db_path), 10)

    def test_clear_cached_scrobbles(self):
        """Tests that clear_cached_scrobbles purges user methods from sqlite cache."""
        endpoint = "user.getRecentTracks"
        params = {"user": "tester", "api_key": "k"}
        lastfm_client._set_cached_response(endpoint, params, {"recenttracks": []}, ttl_seconds=600)

        # Verify cached
        self.assertIsNotNone(lastfm_client._get_cached_response(endpoint, params))

        # Purge
        purged = lastfm_client.clear_cached_scrobbles()
        self.assertGreaterEqual(purged, 1)

        # Verify gone
        self.assertIsNone(lastfm_client._get_cached_response(endpoint, params))

    @patch("urllib.request.urlopen")
    def test_connection_pro_required_error_33(self, mock_urlopen):
        """HTTP 403 / Last.fm error 33 returns status='pro_required', code=33, and clear message + error."""
        err_body = json.dumps({
            "message": "Pro Required - The owner of this API key must have an active Pro subscription to call this method",
            "error": 33,
        }).encode("utf-8")
        err = urllib.error.HTTPError("https://ws.audioscrobbler.com/2.0/", 403, "Forbidden", {}, io.BytesIO(err_body))
        mock_urlopen.side_effect = err

        res = lastfm_client.test_connection(api_key="free_key_123")
        self.assertFalse(res["success"])
        self.assertEqual(res["status"], "pro_required")
        self.assertEqual(res["code"], 33)
        self.assertIn("Pro Required", res["message"])
        self.assertEqual(res["message"], res["error"])
        self.assertIn("ListenBrainz", res["message"])


if __name__ == "__main__":
    unittest.main()
