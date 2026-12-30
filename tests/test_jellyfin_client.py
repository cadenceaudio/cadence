#!/usr/bin/env python3
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import jellyfin_client as jc

GUID = "5ae74f8709b04f83bbad793212b1e25b"
USERS = [{"Name": "Chris", "Id": "u1"}, {"Name": "Guest", "Id": "u2"}]


def audio(item_id="a" * 32, **extra):
    item = {"Id": item_id, "Name": "Song", "Artists": ["Artist"], "Album": "Album", "ProductionYear": 2001,
            "RunTimeTicks": 2_100_000_000, "Genres": ["Rock", "Pop"], "UserData": {"PlayCount": 3}}
    item.update(extra)
    return item


class TestIdsAndMapping(unittest.TestCase):
    def test_rating_key_is_stable_and_in_range(self):
        rk = jc.jellyfin_id_to_rating_key(GUID)
        self.assertEqual(rk, jc.jellyfin_id_to_rating_key(GUID.upper()))
        self.assertEqual(rk, jc.jellyfin_id_to_rating_key("5ae74f87-09b0-4f83-bbad-793212b1e25b"))
        self.assertGreaterEqual(rk, jc.JELLYFIN_RATING_KEY_OFFSET)
        self.assertNotEqual(rk, jc.jellyfin_id_to_rating_key("b" * 32))

    def test_is_jellyfin_id(self):
        self.assertTrue(jc.is_jellyfin_id(GUID))
        self.assertTrue(jc.is_jellyfin_id("5ae74f87-09b0-4f83-bbad-793212b1e25b"))
        self.assertFalse(jc.is_jellyfin_id("12345"))
        self.assertFalse(jc.is_jellyfin_id("Kq9zXw1mP3aB7cD2eF4gH5"))
        self.assertFalse(jc.is_jellyfin_id(""))

    def test_item_to_track_row(self):
        row = jc.item_to_track_row(audio())
        self.assertEqual((row["title"], row["artist"], row["album"], row["year"]), ("Song", "Artist", "Album", 2001))
        self.assertEqual(row["duration_ms"], 210_000)
        self.assertEqual(row["genres"], "Rock; Pop")
        self.assertEqual(row["view_count"], 3)
        self.assertEqual(row["user_rating"], 0.0)

    def test_item_to_track_row_artist_fallback_and_skips(self):
        self.assertEqual(jc.item_to_track_row(audio(Artists=[], AlbumArtist="Band"))["artist"], "Band")
        self.assertIsNone(jc.item_to_track_row(audio(Name="")))
        self.assertIsNone(jc.item_to_track_row({"Name": "No Id"}))

    def test_web_url(self):
        self.assertEqual(jc.jellyfin_web_url("abc", "http://h:8096/"), "http://h:8096/web/index.html#!/details?id=abc")
        self.assertEqual(jc.jellyfin_web_url("", "http://h:8096"), "")


@patch.dict(jc._USER_ID_CACHE, {}, clear=True)
class TestConnectionAndUser(unittest.TestCase):
    @patch("jellyfin_client.jellyfin_request")
    def test_resolve_user_by_name_case_insensitive(self, req):
        req.return_value = (True, USERS, "")
        self.assertEqual(jc.resolve_user_id("chris", "http://h", "k"), ("u1", ""))

    @patch("jellyfin_client.jellyfin_request")
    def test_resolve_user_defaults_to_first_and_reports_missing(self, req):
        req.return_value = (True, USERS, "")
        self.assertEqual(jc.resolve_user_id("", "http://h", "k"), ("u1", ""))
        uid, err = jc.resolve_user_id("nobody", "http://h", "k")
        self.assertEqual(uid, "")
        self.assertIn("nobody", err)

    @patch("jellyfin_client.jellyfin_request")
    def test_connection_success(self, req):
        req.side_effect = [
            (True, {"ServerName": "synology", "Version": "12.4.0"}, ""),
            (True, USERS, ""),
            (True, {"TotalRecordCount": 4321}, ""),
        ]
        res = jc.test_connection("http://h", "key", "Chris")
        self.assertTrue(res["success"])
        self.assertEqual((res["server_name"], res["version"], res["track_count"]), ("synology", "12.4.0", 4321))

    @patch("jellyfin_client.jellyfin_request")
    def test_connection_unreachable_and_missing_key(self, req):
        req.return_value = (False, None, "Cannot reach Jellyfin")
        res = jc.test_connection("http://h", "key", "Chris")
        self.assertFalse(res["success"])
        self.assertIn("Cannot reach", res["error"])
        req.return_value = (True, {"ServerName": "s"}, "")
        res = jc.test_connection("http://h", "", "Chris")
        self.assertFalse(res["success"])
        self.assertIn("API key", res["error"])

    @patch("jellyfin_client.jellyfin_request")
    def test_connection_bad_key(self, req):
        req.side_effect = [(True, {"ServerName": "s"}, ""), (False, None, "Jellyfin rejected the API key (HTTP 401)")]
        res = jc.test_connection("http://h", "bad", "Chris")
        self.assertFalse(res["success"])
        self.assertIn("rejected", res["error"])


class TestRequest(unittest.TestCase):
    def test_missing_url(self):
        with patch("jellyfin_client.get_config", return_value=""):
            ok, _data, err = jc.jellyfin_request("GET", "/x")
        self.assertFalse(ok)
        self.assertIn("not configured", err)

    @patch("jellyfin_client.requests.request")
    def test_status_mapping(self, req):
        class R:
            def __init__(self, code, body=b"{}"):
                self.status_code, self.content, self.text = code, body, body.decode()

            def json(self):
                import json
                return json.loads(self.content)

        req.return_value = R(401)
        self.assertIn("rejected", jc.jellyfin_request("GET", "/x", base_url="http://h", api_key="k")[2])
        req.return_value = R(500, b"boom")
        self.assertIn("HTTP 500", jc.jellyfin_request("GET", "/x", base_url="http://h", api_key="k")[2])
        req.return_value = R(204, b"")
        self.assertEqual(jc.jellyfin_request("DELETE", "/x", base_url="http://h", api_key="k"), (True, {}, ""))
        req.return_value = R(200, b'{"a": 1}')
        self.assertEqual(jc.jellyfin_request("GET", "/x", base_url="http://h", api_key="k")[1], {"a": 1})
        req.side_effect = OSError("down")
        ok, _d, err = jc.jellyfin_request("GET", "/x", base_url="http://h", api_key="k")
        self.assertFalse(ok)
        self.assertIn("Cannot reach", err)

    @patch("jellyfin_client.requests.request")
    def test_sends_api_key_headers(self, req):
        req.return_value = type("R", (), {"status_code": 200, "content": b"{}", "text": "{}", "json": lambda self: {}})()
        jc.jellyfin_request("GET", "/x", base_url="http://h", api_key="secret")
        headers = req.call_args.kwargs["headers"]
        self.assertEqual(headers["X-Emby-Token"], "secret")
        self.assertIn('Token="secret"', headers["Authorization"])


@patch.dict(jc._USER_ID_CACHE, {}, clear=True)
class TestResolveAndSync(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cache_path = os.path.join(self.tmp.name, "jf_cache.json")

    @patch("jellyfin_client.resolve_user_id", return_value=("u1", ""))
    @patch("jellyfin_client.jellyfin_request")
    def test_resolve_tracks_matches_dedupes_and_caches(self, req, _uid):
        req.return_value = (True, {"Items": [
            {"Id": "id-wrong", "Name": "Song", "Artists": ["Someone Else"]},
            {"Id": "id-right", "Name": "Song", "Artists": ["Artist"]},
        ]}, "")
        tracks = [{"artist": "Artist", "title": "Song"}, {"artist": "ARTIST", "title": "song"}, {"artist": "x", "title": ""}]
        with patch("config.JELLYFIN_URI_CACHE_JSON", self.cache_path):
            ids = jc.resolve_tracks_to_jellyfin(tracks, base_url="http://h", api_key="k")
            self.assertEqual(ids, ["id-right"])
            self.assertEqual(req.call_count, 1)  # second lookup came from the cache
            req.reset_mock()
            self.assertEqual(jc.resolve_tracks_to_jellyfin(tracks[:1], base_url="http://h", api_key="k"), ["id-right"])
            req.assert_not_called()  # persisted cache

    @patch("jellyfin_client.resolve_user_id", return_value=("", "no users"))
    def test_resolve_tracks_without_user(self, _uid):
        self.assertEqual(jc.resolve_tracks_to_jellyfin([{"artist": "a", "title": "t"}]), [])

    @patch("jellyfin_client.resolve_user_id", return_value=("u1", ""))
    @patch("jellyfin_client.iter_audio_items")
    def test_sync_writes_rows_and_watermark(self, it, _uid):
        import library_db
        it.return_value = iter([([audio("a" * 32), audio("b" * 32, Name="Other")], 2), ([{"Id": "c" * 32}], 3)])
        db = os.path.join(self.tmp.name, "jf.sqlite")
        res = jc.sync_jellyfin_library(force_full=True, db_path=db)
        self.assertTrue(res["success"])
        self.assertEqual(res["tracks_updated"], 2)
        self.assertEqual(library_db.get_library_stats(db_path=db)["total_tracks"], 2)
        self.assertGreater(library_db.get_sync_watermark(jc.SYNC_SECTION_ID, db_path=db)["last_sync_epoch"], 0)

    @patch("jellyfin_client.resolve_user_id", return_value=("u1", ""))
    @patch("jellyfin_client.iter_audio_items", side_effect=RuntimeError("Jellyfin returned HTTP 500"))
    def test_sync_reports_failure(self, _it, _uid):
        res = jc.sync_jellyfin_library(db_path=os.path.join(self.tmp.name, "jf2.sqlite"))
        self.assertFalse(res["success"])
        self.assertIn("500", res["error"])

    @patch("jellyfin_client.jellyfin_request")
    def test_iter_audio_items_pages_until_total(self, req):
        req.side_effect = [(True, {"Items": [audio("a" * 32)] * 2, "TotalRecordCount": 3}, ""),
                           (True, {"Items": [audio("b" * 32)], "TotalRecordCount": 3}, "")]
        pages = list(jc.iter_audio_items("u1", batch_size=2, modified_since=1_700_000_000, base_url="http://h", api_key="k"))
        self.assertEqual([len(p[0]) for p in pages], [2, 1])
        first_params = req.call_args_list[0].kwargs["params"]
        self.assertEqual((first_params["StartIndex"], first_params["Limit"]), (0, 2))
        self.assertTrue(first_params["MinDateLastSaved"].startswith("2023-11-14"))
        self.assertEqual(req.call_args_list[1].kwargs["params"]["StartIndex"], 2)


if __name__ == "__main__":
    unittest.main()
