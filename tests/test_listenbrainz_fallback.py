"""
tests/test_listenbrainz_fallback.py
Hermetic offline tests for custom ListenBrainz server URLs, Koito Web API adapter,
multi-tier fallback cascade, stale-primary failover, unsupported endpoint fail-open,
and host-isolated SQLite caching.
"""
import json
import os
import tempfile
import time
import unittest
import urllib.error
from unittest.mock import MagicMock, patch

import config
import library_db
import listenbrainz_client
import listenbrainz_fallback
import play_ledger
import scrobble_health
from core import vault_io

FIX_DIR = os.path.join(os.path.dirname(__file__), "fixtures", "listenbrainz")


def _load_fixture(name):
    with open(os.path.join(FIX_DIR, name), "r", encoding="utf-8") as f:
        return json.load(f)


def _mock_resp(payload):
    raw = json.dumps(payload).encode("utf-8")
    resp = MagicMock()
    resp.status = 200
    resp.headers = {}
    resp.read.return_value = raw
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


class TestListenBrainzFallback(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig_cache = listenbrainz_client.CACHE_DB_PATH
        listenbrainz_client.CACHE_DB_PATH = os.path.join(self.tmp.name, "lb_cache.sqlite")
        self.db_path = os.path.join(self.tmp.name, "library.sqlite")
        library_db.init_db(self.db_path)
        listenbrainz_fallback.reset_runtime_caches()

    def tearDown(self):
        listenbrainz_client.CACHE_DB_PATH = self.orig_cache
        listenbrainz_fallback.reset_runtime_caches()
        self.tmp.cleanup()

    def test_backup_token_is_vault_secret(self):
        self.assertTrue(vault_io.is_secret_key("LISTENBRAINZ_BACKUP_TOKEN"))

    def test_primary_success_records_non_fallback_provenance(self):
        now_ts = int(time.time()) - 60
        primary_payload = {
            "payload": {
                "listens": [
                    {
                        "listened_at": now_ts,
                        "track_metadata": {
                            "track_name": "Idioteque",
                            "artist_name": "Radiohead",
                            "release_name": "Kid A",
                            "additional_info": {"recording_mbid": "rec-1"},
                        },
                    }
                ]
            }
        }
        with patch.dict(os.environ, {"LISTENBRAINZ_BACKUP_URL": "http://koito.test:4110"}), \
             patch("urllib.request.urlopen", return_value=_mock_resp(primary_payload)):
            rows = listenbrainz_client.get_user_listens(username="tester", count=5, use_cache=False)

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["provider_source"], "listenbrainz")
        prov = listenbrainz_fallback.get_provenance()
        self.assertFalse(prov["fallback_active"])
        self.assertEqual(prov["provider_source"], "listenbrainz")

    def test_primary_5xx_falls_back_to_koito_web_api(self):
        koito_listens = _load_fixture("koito_web_listens.json")

        def _urlopen(req, timeout=None):
            url = req.full_url
            if "api.listenbrainz.org" in url:
                raise urllib.error.HTTPError(url, 503, "Service Unavailable", {}, None)
            if "/apis/listenbrainz/1/user/" in url or "/1/user/" in url:
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
            if "/apis/web/v1/listens" in url:
                return _mock_resp(koito_listens)
            raise AssertionError(f"Unexpected URL: {url}")

        with patch.dict(os.environ, {"LISTENBRAINZ_BACKUP_URL": "http://koito.test:4110"}), \
             patch("urllib.request.urlopen", side_effect=_urlopen):
            rows = listenbrainz_client.get_user_listens(username="tester", count=5, use_cache=False)

        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["title"], "Everybody Move")
        self.assertEqual(rows[0]["artist"], "Cathy Dennis")
        self.assertEqual(rows[0]["provider"], "listenbrainz")
        self.assertEqual(rows[0]["provider_source"], "koito_backup")
        self.assertGreater(rows[0]["uts"], 1700000000)

        prov = listenbrainz_fallback.get_provenance()
        self.assertTrue(prov["fallback_active"])
        self.assertEqual(prov["provider_source"], "koito_backup")

    def test_stale_primary_triggers_koito_fallback(self):
        stale_ts = int(time.time()) - (48 * 3600)
        fresh_ts = int(time.time()) - 120
        primary_payload = {
            "payload": {
                "listens": [
                    {
                        "listened_at": stale_ts,
                        "track_metadata": {"track_name": "Old Song", "artist_name": "Old Artist"},
                    }
                ]
            }
        }
        koito_payload = {
            "items": [
                {
                    "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(fresh_ts)),
                    "track": {"id": 9, "title": "Fresh Track", "artists": [{"id": 1, "name": "Fresh Artist"}]},
                }
            ]
        }

        def _urlopen(req, timeout=None):
            url = req.full_url
            if "api.listenbrainz.org" in url:
                return _mock_resp(primary_payload)
            if "/1/user/" in url:
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
            if "/apis/web/v1/listens" in url:
                return _mock_resp(koito_payload)
            raise AssertionError(f"Unexpected URL: {url}")

        with patch.dict(os.environ, {"LISTENBRAINZ_BACKUP_URL": "http://koito.test:4110", "SCROBBLE_STALE_HOURS": "24"}), \
             patch("urllib.request.urlopen", side_effect=_urlopen):
            rows = listenbrainz_client.get_user_listens(username="tester", count=5, use_cache=False)

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "Fresh Track")
        prov = listenbrainz_fallback.get_provenance()
        self.assertTrue(prov["fallback_active"])
        self.assertEqual(prov["fallback_reason"], "primary_stale")

    def test_koito_top_artists_and_unsupported_endpoints_graceful(self):
        koito_top = _load_fixture("koito_web_top_artists.json")

        def _urlopen(req, timeout=None):
            url = req.full_url
            if "api.listenbrainz.org" in url:
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
            if "/stats/user/" in url:
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
            if "/apis/web/v1/top/artists" in url:
                return _mock_resp(koito_top)
            raise AssertionError(f"Unexpected URL: {url}")

        with patch.dict(os.environ, {"LISTENBRAINZ_BACKUP_URL": "http://koito.test:4110"}), \
             patch("urllib.request.urlopen", side_effect=_urlopen):
            top = listenbrainz_client.get_user_top_artists(username="tester", time_range="this_week", count=5)
            cf = listenbrainz_client.get_cf_recording_recommendations(username="tester", count=5)
            fb = listenbrainz_client.get_user_feedback(username="tester", score=-1)

        self.assertEqual(len(top), 1)
        self.assertEqual(top[0]["artist"], "Cathy Dennis")
        self.assertEqual(top[0]["playcount"], 3)
        self.assertEqual(cf, [])
        self.assertEqual(fb, [])

    def test_cache_key_isolation_between_primary_and_custom_mirror(self):
        p_primary = {"payload": {"listens": [{"listened_at": int(time.time()), "track_metadata": {"track_name": "Primary Song", "artist_name": "Artist P"}}]}}
        p_mirror = {"payload": {"listens": [{"listened_at": int(time.time()), "track_metadata": {"track_name": "Mirror Song", "artist_name": "Artist M"}}]}}

        def _urlopen(req, timeout=None):
            if "mirror.test" in req.full_url:
                return _mock_resp(p_mirror)
            return _mock_resp(p_primary)

        with patch("urllib.request.urlopen", side_effect=_urlopen):
            r1 = listenbrainz_client.get_user_listens(username="tester", count=1, server_url="https://api.listenbrainz.org/1/")
            r2 = listenbrainz_client.get_user_listens(username="tester", count=1, server_url="http://mirror.test:8080/1/")

        self.assertEqual(r1[0]["title"], "Primary Song")
        self.assertEqual(r2[0]["title"], "Mirror Song")

    def test_backup_connection_koito_token_validation(self):
        tok_ok = _load_fixture("koito_validate_token.json")
        koito_listens = _load_fixture("koito_web_listens.json")

        def _urlopen(req, timeout=None):
            url = req.full_url
            if "/apis/listenbrainz/1/validate-token" in url:
                return _mock_resp(tok_ok)
            if "/1/user/" in url:
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
            if "/apis/web/v1/listens" in url:
                return _mock_resp(koito_listens)
            raise AssertionError(f"Unexpected URL: {url}")

        with patch("urllib.request.urlopen", side_effect=_urlopen):
            res = listenbrainz_fallback.test_backup_connection(
                backup_url="http://koito.test:4110", username="koito_test", user_token="secret-tok"
            )
        self.assertTrue(res["success"])
        self.assertEqual(res["mode"], "koito_backup")
        self.assertTrue(res["authenticated"])

    def test_tier3_local_plex_history_fallback(self):
        conn = library_db.get_connection(self.db_path)
        play_ledger.init_ledger_tables(conn)
        conn.execute(
            "INSERT INTO tracks (rating_key, title, artist, album) VALUES (?, ?, ?, ?);",
            (101, "Local Track", "Local Artist", "Local Album"),
        )
        conn.execute(
            "INSERT INTO play_events (track_id, artist, played_at, source, origin) VALUES (?, ?, ?, ?, ?);",
            (101, "Local Artist", int(time.time()) - 30, "plex", "history"),
        )
        conn.commit()
        conn.close()

        def _fail(req, timeout=None):
            raise urllib.error.URLError("offline")

        with patch.object(config, "get_active_db_path", return_value=self.db_path), \
             patch("urllib.request.urlopen", side_effect=_fail):
            rows = listenbrainz_client.get_user_listens(username="tester", count=5, use_cache=True)

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "Local Track")
        self.assertEqual(rows[0]["provider_source"], "local_cache")

    def test_koito_as_optional_primary_without_username_or_fallback_flag(self):
        tok_ok = _load_fixture("koito_validate_token.json")
        koito_listens = _load_fixture("koito_web_listens.json")
        koito_top = _load_fixture("koito_web_top_artists.json")

        def _urlopen(req, timeout=None):
            url = req.full_url
            if "/apis/listenbrainz/1/validate-token" in url:
                return _mock_resp(tok_ok)
            if "/1/validate-token" in url or "/1/user/" in url or "/1/stats/" in url or "/1/cf/" in url or "/1/feedback/" in url:
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
            if "/apis/web/v1/listens" in url:
                return _mock_resp(koito_listens)
            if "/apis/web/v1/top/artists" in url:
                return _mock_resp(koito_top)
            raise AssertionError(f"Unexpected URL: {url}")

        with patch.dict(os.environ, {"LISTENBRAINZ_SERVER_URL": "http://koito.test:4110", "ENABLE_LISTENBRAINZ": "true"}), \
             patch.object(listenbrainz_client, "_get_configured_username", return_value=""), \
             patch.object(listenbrainz_client, "_get_configured_token", return_value="secret-tok"), \
             patch("urllib.request.urlopen", side_effect=_urlopen):
            conn_res = listenbrainz_client.test_connection()
            listens = listenbrainz_client.get_user_listens(count=5, use_cache=False)
            top = listenbrainz_client.get_user_top_artists(time_range="this_week", count=5)
            cf = listenbrainz_client.get_cf_recording_recommendations(count=5)
            enabled = scrobble_health.enabled_providers()

        self.assertTrue(conn_res["success"])
        self.assertEqual(conn_res["mode"], "koito_primary")
        self.assertTrue(conn_res["authenticated"])
        self.assertEqual(len(listens), 3)
        self.assertEqual(listens[0]["provider_source"], "koito_primary")
        self.assertEqual(len(top), 1)
        self.assertEqual(top[0]["provider_source"], "koito_primary")
        self.assertEqual(cf, [])
        self.assertEqual(enabled, ["listenbrainz"])

        prov = listenbrainz_fallback.get_provenance()
        self.assertFalse(prov["fallback_active"])
        self.assertEqual(prov["provider_source"], "koito_primary")


if __name__ == "__main__":
    unittest.main()
