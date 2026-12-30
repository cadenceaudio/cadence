#!/usr/bin/env python3
"""Unit tests for Plex/Sonos & Navidrome Now Playing lookup and 1-5 star rating."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

BASE_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = BASE_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import library_db
import now_playing
from commands import cli_staging
from web import actions as web_actions


class TestNowPlaying(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.plex_db = os.path.join(self.tmp.name, "plex.sqlite")
        self.nav_db = os.path.join(self.tmp.name, "nav.sqlite")
        library_db.init_db(self.plex_db)
        library_db.init_db(self.nav_db)
        with now_playing._live_rating_lock:
            now_playing._live_rating_cache.clear()
            now_playing._prev_active_keys.clear()

    def tearDown(self):
        self.tmp.cleanup()

    def _insert_track(self, db_path, rk, title, artist, album="Album", rating=0.0):
        conn = library_db.get_connection(db_path)
        try:
            conn.execute(
                "INSERT INTO tracks (rating_key, title, artist, album, user_rating) VALUES (?, ?, ?, ?, ?);",
                (rk, title, artist, album, rating),
            )
            conn.commit()
        finally:
            conn.close()

    def test_plex_sessions_prioritizes_playing_sonos_and_hydrates_recent(self):
        self._insert_track(self.plex_db, 101, "Headlock", "Imogen Heap", "Speak for Yourself", rating=8.0)
        self._insert_track(self.plex_db, 102, "Midnight City", "M83", "Hurry Up", rating=10.0)
        self._insert_track(self.plex_db, 103, "Teardrop", "Massive Attack", "Mezzanine", rating=6.0)

        sessions_payload = {
            "MediaContainer": {
                "Metadata": [
                    {
                        "type": "track",
                        "ratingKey": "102",
                        "title": "Midnight City",
                        "grandparentTitle": "M83",
                        "parentTitle": "Hurry Up",
                        "Player": {"product": "Plexamp", "title": "MacBook", "state": "paused"},
                    },
                    {
                        "type": "track",
                        "ratingKey": "101",
                        "title": "Headlock",
                        "grandparentTitle": "Imogen Heap",
                        "parentTitle": "Speak for Yourself",
                        "userRating": 10.0,
                        "Player": {"product": "Sonos", "title": "Living Room", "state": "playing"},
                    },
                    {"type": "episode", "ratingKey": "999", "title": "Ignore Video"},
                ]
            }
        }
        history_payload = {
            "MediaContainer": {
                "Metadata": [
                    {"type": "track", "ratingKey": "101", "title": "Headlock", "grandparentTitle": "Imogen Heap", "viewedAt": 1700000200},
                    {"type": "track", "ratingKey": "103", "title": "Teardrop", "grandparentTitle": "Massive Attack", "parentTitle": "Mezzanine", "viewedAt": 1700000100},
                ]
            }
        }

        def fake_req(url, **kwargs):
            if "/status/sessions/history/all" in url:
                return json.dumps(history_payload).encode("utf-8"), None
            return json.dumps(sessions_payload).encode("utf-8"), None

        cfg = {"ENABLE_PLEX": "true", "PLEX_URL": "http://plex.test:32400", "PLEX_TOKEN": "tok", "ENABLE_NAVIDROME": "false"}
        with patch("config.get_config", side_effect=lambda k, d="": cfg.get(k, d)), \
             patch("config.DB_PATH", self.plex_db), \
             patch("plex_client._send_resilient_request", side_effect=fake_req):
            res = now_playing.get_now_playing(allow_live=True)

        self.assertTrue(res["success"])
        self.assertEqual(len(res["active"]), 2)
        first = res["active"][0]
        self.assertEqual(first["rating_key"], 101)
        self.assertEqual(first["player_label"], "Sonos • Living Room")
        self.assertEqual(first["rating_stars"], 5)
        self.assertEqual(len(res["recent"]), 1)
        self.assertEqual(res["recent"][0]["rating_key"], 103)
        self.assertEqual(res["recent"][0]["rating_stars"], 3)

    def test_navidrome_now_playing_resolves_key_and_dedupes_against_plex(self):
        self._insert_track(self.plex_db, 101, "Headlock", "Imogen Heap", rating=8.0)
        self._insert_track(self.nav_db, 2_000_000_055, "Nautilus", "Anna Meredith", rating=8.0)

        plex_sessions = {
            "MediaContainer": {
                "Metadata": [{
                    "type": "track", "ratingKey": "101", "title": "Headlock",
                    "grandparentTitle": "Imogen Heap", "Player": {"product": "Sonos", "title": "Kitchen", "state": "playing"},
                }]
            }
        }
        nav_resp = {
            "nowPlaying": {
                "entry": [
                    {"title": "Headlock", "artist": "Imogen Heap", "minutesAgo": 0, "playerName": "Sonos"},
                    {"title": "Nautilus", "artist": "Anna Meredith", "album": "Varmints", "minutesAgo": 1, "playerName": "Office", "userRating": 5},
                ]
            }
        }
        cfg = {
            "ENABLE_PLEX": "true", "PLEX_URL": "http://plex.test:32400", "PLEX_TOKEN": "tok",
            "ENABLE_NAVIDROME": "true", "NAVIDROME_URL": "http://nav.test:4533", "NAVIDROME_USER": "u",
        }
        with patch("config.get_config", side_effect=lambda k, d="": cfg.get(k, d)), \
             patch("config.DB_PATH", self.plex_db), \
             patch("config.NAVIDROME_DB_PATH", self.nav_db), \
             patch("plex_client._send_resilient_request", return_value=(json.dumps(plex_sessions).encode("utf-8"), None)), \
             patch("navidrome_client._send_subsonic_request", return_value=(True, nav_resp, None)):
            res = now_playing.get_now_playing(include_recent=False, allow_live=True)

        self.assertEqual([a["title"] for a in res["active"]], ["Headlock", "Nautilus"])
        self.assertEqual(res["active"][1]["source"], "navidrome")
        self.assertEqual(res["active"][1]["rating_key"], 2_000_000_055)
        self.assertEqual(res["active"][1]["rating_stars"], 5)
        self.assertEqual(res["active"][1]["player_label"], "Navidrome • Office")

    def test_run_rate_track_supports_navidrome_only_key(self):
        self._insert_track(self.nav_db, 2_000_000_055, "Nautilus", "Anna Meredith", rating=0.0)
        cfg = {"ENABLE_PLEX": "false", "ENABLE_NAVIDROME": "true"}
        emitted = []
        args = SimpleNamespace(rate_track=["2000000055", "10.0"], rating_scale="10")
        with patch("config.get_config", side_effect=lambda k, d="": cfg.get(k, d)), \
             patch("config.DB_PATH", self.plex_db), \
             patch("config.NAVIDROME_DB_PATH", self.nav_db), \
             patch("navidrome_client.set_navidrome_track_rating", return_value={"success": True}) as nav_mock, \
             patch("commands.cli_staging.emit_json", side_effect=emitted.append):
            cli_staging.run_rate_track(args)

        nav_mock.assert_called_once_with(artist="Anna Meredith", title="Nautilus", rating_10=10.0)
        self.assertTrue(emitted[0]["success"])
        row = library_db.get_track_by_rating_key(2_000_000_055, db_path=self.nav_db)
        self.assertEqual(row["user_rating"], 10.0)

    def test_hermetic_test_env_makes_zero_network_calls(self):
        with patch("plex_client._send_resilient_request", side_effect=AssertionError("Must not call Plex in test env")), \
             patch("navidrome_client._send_subsonic_request", side_effect=AssertionError("Must not call Navidrome in test env")):
            res = now_playing.get_now_playing()
        self.assertEqual(res, {"success": True, "active": [], "recent": []})

    def test_web_action_registered_with_read_permission(self):
        self.assertIn("now_playing", web_actions.ACTIONS)
        perm, fn, _ = web_actions.ACTIONS["now_playing"]
        self.assertEqual(perm, "read")
        self.assertEqual(fn({}), ["--now-playing"])

    def test_plex_live_rating_refresh_picks_up_external_rating_and_persists_db(self):
        self._insert_track(self.plex_db, 101, "Hold Tight", "Jamie xx", "In Colour", rating=0.0)
        self._insert_track(self.plex_db, 102, "Reunion", "The xx", "Coexist", rating=0.0)

        meta_calls = []
        state = {"playing_rk": "101", "playing_title": "Hold Tight", "meta_101_rating": None, "history": []}

        def fake_req(url, **kwargs):
            if "/library/metadata/" in url:
                meta_calls.append(url)
                items = []
                if "101" in url:
                    m = {"ratingKey": "101", "title": "Hold Tight"}
                    if state["meta_101_rating"] is not None:
                        m["userRating"] = state["meta_101_rating"]
                    items.append(m)
                if "102" in url:
                    items.append({"ratingKey": "102", "title": "Reunion"})
                return json.dumps({"MediaContainer": {"Metadata": items}}).encode("utf-8"), None
            if "/status/sessions/history/all" in url:
                return json.dumps({"MediaContainer": {"Metadata": state["history"]}}).encode("utf-8"), None
            sess = [{
                "type": "track",
                "ratingKey": state["playing_rk"],
                "title": state["playing_title"],
                "grandparentTitle": "Jamie xx" if state["playing_rk"] == "101" else "The xx",
                "Player": {"product": "Plexamp", "title": "iPhone", "state": "playing"},
            }]
            return json.dumps({"MediaContainer": {"Metadata": sess}}).encode("utf-8"), None

        cfg = {"ENABLE_PLEX": "true", "PLEX_URL": "http://plex.test:32400", "PLEX_TOKEN": "tok", "ENABLE_NAVIDROME": "false"}
        with patch("config.get_config", side_effect=lambda k, d="": cfg.get(k, d)), \
             patch("config.DB_PATH", self.plex_db), \
             patch("plex_client._send_resilient_request", side_effect=fake_req):
            # Poll 1: Hold Tight starts playing unrated -> queries /library/metadata/101
            r1 = now_playing.get_now_playing(allow_live=True)
            self.assertEqual(r1["active"][0]["rating_stars"], 0)
            self.assertEqual(len(meta_calls), 1)

            # Poll 2 (within 12s TTL): throttled -> no extra /library/metadata call
            now_playing.get_now_playing(allow_live=True)
            self.assertEqual(len(meta_calls), 1)

            # User rates Hold Tight 4★ in Plexamp, song finishes -> Reunion plays, Hold Tight moves to recent
            state["playing_rk"] = "102"
            state["playing_title"] = "Reunion"
            state["meta_101_rating"] = 8.0
            state["history"] = [{"type": "track", "ratingKey": "101", "title": "Hold Tight", "grandparentTitle": "Jamie xx", "viewedAt": 1700000300}]

            # Poll 3: finished track 101 bypasses TTL immediately and picks up 4★ + persists to SQLite
            r3 = now_playing.get_now_playing(allow_live=True)
            self.assertEqual(len(meta_calls), 2)
            self.assertEqual(r3["recent"][0]["rating_key"], 101)
            self.assertEqual(r3["recent"][0]["rating_stars"], 4)
            row = library_db.get_track_by_rating_key(101, db_path=self.plex_db)
            self.assertEqual(row["user_rating"], 8.0)

            # record_live_rating immediately updates cache for local Cadence clicks
            now_playing.record_live_rating(101, 10.0, base_url="http://plex.test:32400")
            r4 = now_playing.get_now_playing(allow_live=True)
            self.assertEqual(r4["recent"][0]["rating_stars"], 5)


if __name__ == "__main__":
    unittest.main()
