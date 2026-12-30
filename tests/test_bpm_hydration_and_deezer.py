"""Hermetic unit tests for Multi-Source BPM/Camelot hydration and isolated Deezer fallback."""
from __future__ import annotations

import io
import os
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

import bpm_deezer
import config
import library_bpm
import library_db
import library_db_streams


class TestBpmHydrationAndDeezer(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "plex.sqlite")
        self.nav_db_path = os.path.join(self.tmp.name, "navidrome.sqlite")
        library_db.init_db(self.db_path)
        library_db.init_db(self.nav_db_path)
        self.orig_cache = config.APP_SUPPORT_CACHE_DIR
        self.orig_nav_db = config.NAVIDROME_DB_PATH
        config.APP_SUPPORT_CACHE_DIR = self.tmp.name
        config.NAVIDROME_DB_PATH = self.nav_db_path
        self.p_act = patch("config.get_active_db_path", return_value=self.db_path)
        self.p_ldb = patch("library_db.get_active_db_path", return_value=self.db_path)
        self.p_act.start()
        self.p_ldb.start()

    def tearDown(self):
        self.p_ldb.stop()
        self.p_act.stop()
        config.APP_SUPPORT_CACHE_DIR = self.orig_cache
        config.NAVIDROME_DB_PATH = self.orig_nav_db
        self.tmp.cleanup()

    def test_camelot_mapping_and_bpm_sanitization(self):
        self.assertEqual(library_bpm.to_camelot("C", "major"), "8B")
        self.assertEqual(library_bpm.to_camelot("A", "minor"), "8A")
        self.assertEqual(library_bpm.to_camelot("A#", "minor"), "3A")
        self.assertEqual(library_bpm.to_camelot("Bb", "minor"), "3A")
        self.assertEqual(library_bpm.to_camelot("F#", "major"), "2B")
        self.assertEqual(library_bpm.to_camelot("Gb", "major"), "2B")
        self.assertIsNone(library_bpm.to_camelot("H", "major"))

        self.assertIsNone(library_bpm.sanitize_bpm(1))
        self.assertIsNone(library_bpm.sanitize_bpm(999))
        self.assertIsNone(library_bpm.sanitize_bpm("bad"))
        self.assertEqual(library_bpm.sanitize_bpm(125.0), 125.0)
        self.assertEqual(library_bpm.sanitize_bpm(40), 40.0)
        self.assertEqual(library_bpm.sanitize_bpm(240), 240.0)

    def test_audiomuse_precedence_delta_and_navidrome_refinement(self):
        library_db_streams.upsert_tracks_batch([
            {"rating_key": 101, "title": "Around the World", "artist": "Daft Punk", "album": "Homework", "duration_ms": 240000, "bpm": 121.0, "bpm_source": "navidrome_tag"},
            {"rating_key": 102, "title": "On Hold", "artist": "The xx", "album": "I See You", "duration_ms": 224000},
        ], db_path=self.db_path)

        with patch("library_bpm.audiomuse_client._get_settings", return_value=("http://am.local:8000", "tok", True)), \
             patch("library_bpm.audiomuse_client._request_json") as mock_req:
            mock_req.return_value = {
                "has_more": False,
                "tracks": [
                    {"id": "101", "tempo": 125.0, "key": "C", "scale": "major", "fp": "fp1", "other_features": "danceable:0.81"},
                    {"id": "102", "tempo": 125.0, "key": "A", "scale": "minor", "fp": "fp2", "other_features": "danceable:0.74"},
                ],
            }
            res = library_bpm.sync_audiomuse_bpm(db_path=self.db_path)
        self.assertEqual(res["updated"], 2)
        self.assertEqual(res["mode"], "full")

        t101 = library_db.get_track_by_rating_key(101, db_path=self.db_path)
        t102 = library_db.get_track_by_rating_key(102, db_path=self.db_path)
        # 121 vs 125 is within 8%, so exact Navidrome integer is preserved as audiomuse+navidrome
        self.assertEqual(t101["bpm"], 121.0)
        self.assertEqual(t101["bpm_source"], "audiomuse+navidrome")
        self.assertEqual(t101["camelot_key"], "8B")
        self.assertAlmostEqual(t101["danceability"], 0.81, places=2)
        self.assertEqual(t102["bpm"], 125.0)
        self.assertEqual(t102["bpm_source"], "audiomuse")
        self.assertEqual(t102["camelot_key"], "8A")

        # Upsert with navidrome_tag must NOT overwrite existing audiomuse BPM
        library_db_streams.upsert_tracks_batch([
            {"rating_key": 102, "title": "On Hold", "artist": "The xx", "album": "I See You", "duration_ms": 224000, "bpm": 99.0, "bpm_source": "navidrome_tag"},
        ], db_path=self.db_path)
        t102_after = library_db.get_track_by_rating_key(102, db_path=self.db_path)
        self.assertEqual(t102_after["bpm"], 125.0)
        self.assertEqual(t102_after["bpm_source"], "audiomuse")

    def test_cross_fill_from_navidrome_cache(self):
        library_db_streams.upsert_tracks_batch([
            {"rating_key": 201, "title": "The Lebanon (Extended Version)", "artist": "The Human League", "album": "Hysteria", "duration_ms": 300000},
            {"rating_key": 202, "title": "Sea", "artist": "Roosevelt", "album": "Roosevelt", "duration_ms": 210000, "bpm": 125.0, "bpm_source": "audiomuse"},
        ], db_path=self.db_path)
        library_db_streams.upsert_tracks_batch([
            {"rating_key": 2000000001, "title": "The Lebanon", "artist": "The Human League", "album": "Hysteria", "duration_ms": 298000, "bpm": 124.0, "bpm_source": "navidrome_tag"},
            {"rating_key": 2000000002, "title": "Sea", "artist": "Roosevelt", "album": "Roosevelt", "duration_ms": 210000, "bpm": 122.0, "bpm_source": "navidrome_tag"},
        ], db_path=self.nav_db_path)

        with patch("library_bpm.config.get_active_db_path", return_value=self.db_path):
            filled = library_bpm.cross_fill_from_navidrome_cache(db_path=self.db_path)
        self.assertEqual(filled, 2)
        self.assertEqual(library_db.get_track_by_rating_key(201, db_path=self.db_path)["bpm"], 124.0)
        self.assertEqual(library_db.get_track_by_rating_key(201, db_path=self.db_path)["bpm_source"], "navidrome_tag")
        self.assertEqual(library_db.get_track_by_rating_key(202, db_path=self.db_path)["bpm"], 122.0)
        self.assertEqual(library_db.get_track_by_rating_key(202, db_path=self.db_path)["bpm_source"], "audiomuse+navidrome")

    def test_deezer_match_validation_zero_cache_and_circuit_breaker(self):
        calls = []

        def mock_fetch_ok(url, _timeout):
            calls.append(url)
            if "/search?" in url and "Latch" in url:
                return 200, {"data": [
                    {"id": 10, "title": "Latch (Club Remix)", "artist": {"name": "Disclosure"}, "duration": 255},
                    {"id": 11, "title": "Latch", "artist": {"name": "Disclosure"}, "duration": 256},
                ]}
            if "/track/11" in url:
                return 200, {"id": 11, "bpm": 122.0, "duration": 256}
            if "/search?" in url and "Levitating" in url:
                return 200, {"data": [{"id": 12, "title": "Levitating", "artist": {"name": "Dua Lipa"}, "duration": 203}]}
            if "/track/12" in url:
                return 200, {"id": 12, "bpm": 0, "duration": 203}
            return 200, {"data": []}

        tracks = [
            {"rating_key": 301, "title": "Latch", "artist": "Disclosure", "album": "Settle", "duration_ms": 256000},
            {"rating_key": 302, "title": "Levitating", "artist": "Dua Lipa", "album": "Future Nostalgia", "duration_ms": 203000},
        ]
        library_db_streams.upsert_tracks_batch(tracks, db_path=self.db_path)

        with patch("bpm_deezer.config.get_config", return_value="true"):
            out = bpm_deezer.lookup_tracks_lazy(tracks, max_items=5, budget_s=5.0, fetch_json_fn=mock_fetch_ok)
        self.assertEqual(out[301], 122.0)
        self.assertIsNone(out[302])
        self.assertEqual(bpm_deezer.get_health()["lifetime_hits"], 1)
        self.assertEqual(bpm_deezer.get_health()["lifetime_zero_bpm"], 1)

        # Lazy DB hydration should skip 302 on second pass because bpm_checked_at is fresh
        with patch("library_bpm.bpm_deezer.lookup_tracks_lazy", return_value=out) as mock_lk, \
             patch("library_bpm.bpm_deezer.is_enabled", return_value=True):
            hits = library_bpm.lazy_hydrate_candidates_deezer(tracks, db_path=self.db_path)
            self.assertEqual(hits, 1)
            self.assertEqual(mock_lk.call_count, 1)
            # Second call: 301 has bpm, 302 was recently checked -> 0 lookups
            hits2 = library_bpm.lazy_hydrate_candidates_deezer(tracks, db_path=self.db_path)
            self.assertEqual(hits2, 0)
            self.assertEqual(mock_lk.call_count, 1)

        # Test 3x 429 trips 1h breaker and logs warning once
        def mock_429(_url, _timeout):
            raise urllib.error.HTTPError("https://api.deezer.com", 429, "Too Many Requests", {}, io.BytesIO(b""))

        with patch("bpm_deezer.config.get_config", return_value="true"), \
             patch.object(bpm_deezer.logger, "warning") as mock_warn:
            bpm_deezer.lookup_tracks_lazy([{"rating_key": i, "title": f"Song {i}", "artist": "Artist"} for i in range(1, 6)], fetch_json_fn=mock_429)
            self.assertEqual(bpm_deezer.get_health()["status"], "tripped")
            self.assertEqual(mock_warn.call_count, 1)
            # Subsequent call while tripped makes 0 requests and emits 0 extra logs
            res_while_tripped = bpm_deezer.lookup_tracks_lazy([{"rating_key": 99, "title": "More", "artist": "Artist"}], fetch_json_fn=mock_429)
            self.assertEqual(res_while_tripped, {})
            self.assertEqual(mock_warn.call_count, 1)

        # Test 403 hard-trip flags needs_attention=True immediately
        os.remove(os.path.join(self.tmp.name, bpm_deezer.HEALTH_FILENAME))

        def mock_403(_url, _timeout):
            raise urllib.error.HTTPError("https://api.deezer.com", 403, "Forbidden", {}, io.BytesIO(b""))

        with patch("bpm_deezer.config.get_config", return_value="true"), \
             patch.object(bpm_deezer.logger, "warning") as mock_warn:
            bpm_deezer.lookup_tracks_lazy([{"rating_key": 55, "title": "Blocked", "artist": "Artist"}], fetch_json_fn=mock_403)
            h = bpm_deezer.get_health()
            self.assertEqual(h["status"], "tripped")
            self.assertEqual(h["last_error_kind"], "http_403_blocked")
            self.assertTrue(h["needs_attention"])
            self.assertEqual(mock_warn.call_count, 1)

    def test_live_navidrome_bpm_hydration_stops_at_zero_and_reconciles_octave(self):
        library_db_streams.upsert_tracks_batch([
            {"rating_key": 401, "title": "Black Cherry", "artist": "Goldfrapp", "album": "Black Cherry", "duration_ms": 295000, "bpm": 78.12, "bpm_source": "audiomuse"},
            {"rating_key": 402, "title": "Blue Monday", "artist": "New Order", "album": "Power, Corruption & Lies", "duration_ms": 449000},
        ], db_path=self.db_path)

        pages_seen = []

        class FakeResp:
            def __init__(self, status_code, payload):
                self.status_code = status_code
                self._payload = payload

            def json(self):
                return self._payload

        def fake_get(url, headers=None, timeout=10.0):
            pages_seen.append(url)
            if "_start=0&" in url:
                return FakeResp(200, [
                    {"id": "nd1", "artist": "Goldfrapp", "title": "Black Cherry", "duration": 295, "bpm": 158},
                    {"id": "nd2", "artist": "New Order", "title": "Blue Monday", "duration": 449, "bpm": 130},
                    {"id": "nd3", "artist": "Anyone", "title": "Untagged", "duration": 200, "bpm": 0},
                    {"id": "nd4", "artist": "Anyone", "title": "Untagged2", "duration": 210, "bpm": None},
                ])
            return FakeResp(200, [{"id": "nd5", "artist": "ShouldNotFetch", "title": "Extra", "duration": 180, "bpm": 120}])

        def fake_cfg(key, default=""):
            return {
                "ENABLE_NAVIDROME": "true",
                "NAVIDROME_USER": "admin",
                "NAVIDROME_PASSWORD": "pw",
            }.get(key, default)

        with patch("bpm_navidrome.config.get_config", side_effect=fake_cfg), \
             patch("bpm_navidrome.navidrome_client._get_base_url", return_value="http://nav.local:4533"), \
             patch("bpm_navidrome.navidrome_client.get_navidrome_jwt_token", return_value="jwt-tok"), \
             patch("bpm_navidrome.navidrome_client.requests.get", side_effect=fake_get):
            updated = library_bpm.cross_fill_from_navidrome_cache(db_path=self.db_path)

        self.assertEqual(len(pages_seen), 1)
        self.assertIn("_sort=bpm&_order=DESC", pages_seen[0])
        self.assertEqual(updated, 2)

        t401 = library_db.get_track_by_rating_key(401, db_path=self.db_path)
        t402 = library_db.get_track_by_rating_key(402, db_path=self.db_path)
        self.assertEqual(t401["bpm"], 158.0)
        self.assertEqual(t401["bpm_source"], "audiomuse+navidrome")
        self.assertEqual(t402["bpm"], 130.0)
        self.assertEqual(t402["bpm_source"], "navidrome_tag")

        # Subsequent AudioMuse delta sync reporting 78.12 must preserve 158.0 + audiomuse+navidrome
        with patch("library_bpm.audiomuse_client._get_settings", return_value=("http://am.local:8000", "tok", True)), \
             patch("library_bpm.audiomuse_client._request_json") as mock_am:
            mock_am.return_value = {
                "has_more": False,
                "tracks": [{"id": "401", "tempo": 78.12, "key": "E", "scale": "minor", "fp": "fp401"}],
            }
            library_bpm.sync_audiomuse_bpm(db_path=self.db_path, force_full=True)

        t401_after = library_db.get_track_by_rating_key(401, db_path=self.db_path)
        self.assertEqual(t401_after["bpm"], 158.0)
        self.assertEqual(t401_after["bpm_source"], "audiomuse+navidrome")
        self.assertEqual(t401_after["camelot_key"], "9A")


if __name__ == "__main__":
    unittest.main()
