#!/usr/bin/env python3
"""Unit tests for generation-keyed archives, modified-date retention/adoption, and in-place playlist updates."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for _p in (str(ROOT / "src"), str(ROOT / "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import _hermetic  # noqa: F401
import jellyfin_client
import jellyfin_playlists
import navidrome_client
import plex_client
from dj import archive_index, playlist_archive
from pulse import retention_jellyfin


class GenerationArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.archive_dir = Path(self.tmp.name) / "playlist_archive"
        self.archive_dir.mkdir(parents=True, exist_ok=True)
        self.p_dir = mock.patch.object(playlist_archive, "get_archive_dir", return_value=self.archive_dir)
        self.p_dir.start()
        self.addCleanup(self.p_dir.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_in_place_refreshes_preserve_prior_generation_snapshots(self):
        gen1 = playlist_archive.archive_pushed_playlist(
            playlist_id="rk_100",
            title="[Cadence] - Continuous",
            tracks=[{"rating_key": 1, "title": "Song One", "artist": "Artist A"}],
            summary="First run",
            model="gemini",
        )
        gen2 = playlist_archive.archive_pushed_playlist(
            playlist_id="rk_100",
            title="[Cadence] - Continuous",
            tracks=[{"rating_key": 2, "title": "Song Two", "artist": "Artist B"}],
            summary="Second run",
            model="gemini",
        )
        self.assertIsNotNone(gen1)
        self.assertIsNotNone(gen2)
        self.assertNotEqual(gen1, gen2)

        # Older generation_id still returns the original tracklist
        old_snap = playlist_archive.get_archived_playlist(gen1)
        self.assertIsNotNone(old_snap)
        self.assertEqual(old_snap["tracks"][0]["title"], "Song One")

        # Live server playlist_id resolves to the latest generation via _id_map.json
        latest = playlist_archive.get_archived_playlist("rk_100")
        self.assertIsNotNone(latest)
        self.assertEqual(latest["tracks"][0]["title"], "Song Two")
        self.assertEqual(latest["generation_id"], gen2)

        # Both immutable generation snapshots exist on disk
        self.assertTrue((self.archive_dir / f"{gen1}.json").exists())
        self.assertTrue((self.archive_dir / f"{gen2}.json").exists())

        # list_archived_playlists ignores _id_map.json and returns collapsed entry
        listed = playlist_archive.list_archived_playlists(limit=10)
        self.assertEqual(len(listed), 1)
        self.assertTrue(all(item["archive_id"] != "_id_map" for item in listed))

    def test_legacy_playlist_id_file_still_loads(self):
        legacy_path = self.archive_dir / "legacy_999.json"
        legacy_path.write_text(json.dumps({
            "playlist_id": "legacy_999",
            "title": "[Cadence AI] - Legacy",
            "tracks": [{"rating_key": 10, "title": "Classic", "artist": "Old"}],
        }), encoding="utf-8")
        loaded = playlist_archive.get_archived_playlist("legacy_999")
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded["tracks"][0]["title"], "Classic")


class InPlaceServerPushTests(unittest.TestCase):
    def test_navidrome_in_place_updates_existing_slot_and_preserves_id(self):
        calls = []

        def fake_req(endpoint, params=None, **kwargs):
            calls.append((endpoint, dict(params or {})))
            return True, {"playlist": {"id": "nd_existing"}}, None

        with mock.patch("config.get_config", side_effect=lambda k, d="": "true" if k == "IN_PLACE_PLAYLIST_UPDATES" else d), \
             mock.patch.object(navidrome_client, "resolve_tracks_to_navidrome", return_value=["s1", "s2"]), \
             mock.patch.object(navidrome_client, "get_navidrome_playlists", return_value={
                 "success": True,
                 "playlists": [{"id": "nd_existing", "name": "[Cadence] - Continuous · Morning"}],
             }), \
             mock.patch.object(navidrome_client, "_send_subsonic_request", side_effect=fake_req), \
             mock.patch.object(navidrome_client, "delete_navidrome_playlist") as mock_del, \
             mock.patch("dj.playlist_archive.archive_pushed_playlist", return_value="gen_1"):
            res = navidrome_client.push_playlist_to_navidrome(
                title="[Cadence] - Continuous",
                tracks=[{"title": "T1", "artist": "A1"}],
                comment="Updated arc",
                base_url="http://127.0.0.1:4533",
                username="u",
                password="p",
            )

        self.assertTrue(res["success"])
        self.assertTrue(res.get("updated_in_place"))
        self.assertEqual(res["playlist_id"], "nd_existing")
        mock_del.assert_not_called()
        self.assertEqual(calls[0][0], "createPlaylist")
        self.assertEqual(calls[0][1]["playlistId"], "nd_existing")
        self.assertEqual(calls[1][0], "updatePlaylist")
        self.assertEqual(calls[1][1]["name"], "[Cadence] - Continuous")

    def test_plex_in_place_updates_existing_rating_key_and_falls_back_on_error(self):
        sent = []

        def fake_send(url, headers=None, method="GET", data=b"", **kwargs):
            sent.append((method, url))
            if method == "PUT" and "/items?" in url:
                return json.dumps({"MediaContainer": {"Metadata": [{"ratingKey": "555", "leafCount": 2}]}}).encode(), "http://127.0.0.1:32400"
            return b"{}", "http://127.0.0.1:32400"

        with mock.patch("config.get_config", side_effect=lambda k, d="": "true" if k == "IN_PLACE_PLAYLIST_UPDATES" else d), \
             mock.patch.object(plex_client, "list_ai_playlists", return_value={
                 "success": True,
                 "playlists": [{"rating_key": "555", "title": "[Cadence] - Continuous"}],
             }), \
             mock.patch.object(plex_client, "_send_resilient_request", side_effect=fake_send), \
             mock.patch.object(plex_client, "delete_playlist") as mock_del, \
             mock.patch.object(plex_client, "enforce_ai_roster_limit"):
            res = plex_client.create_audio_playlist(
                title="[Cadence] - Continuous",
                rating_keys=[101, 102],
                summary="Fresh mix",
                machine_id="mid_1",
                base_url="http://127.0.0.1:32400",
                token="tok",
            )

        self.assertTrue(res["success"])
        self.assertTrue(res.get("updated_in_place"))
        self.assertEqual(res["rating_key"], "555")
        mock_del.assert_not_called()
        self.assertEqual(sent[0][0], "DELETE")
        self.assertIn("/playlists/555/items", sent[0][1])

        # Fallback to create-new + delete-old if in-place PUT fails
        def failing_in_place_send(url, headers=None, method="GET", data=b"", **kwargs):
            if method == "DELETE" and "/playlists/555/items" in url:
                raise RuntimeError("boom")
            return json.dumps({"MediaContainer": {"Metadata": [{"ratingKey": "777", "leafCount": 2}]}}).encode(), "http://127.0.0.1:32400"

        with mock.patch("config.get_config", side_effect=lambda k, d="": "true" if k == "IN_PLACE_PLAYLIST_UPDATES" else d), \
             mock.patch.object(plex_client, "list_ai_playlists", return_value={
                 "success": True,
                 "playlists": [{"rating_key": "555", "title": "[Cadence] - Continuous"}],
             }), \
             mock.patch.object(plex_client, "_send_resilient_request", side_effect=failing_in_place_send), \
             mock.patch.object(plex_client, "delete_playlist") as mock_del_fb, \
             mock.patch.object(plex_client, "enforce_ai_roster_limit"):
            res_fb = plex_client.create_audio_playlist(
                title="[Cadence] - Continuous",
                rating_keys=[101, 102],
                summary="Fresh mix",
                machine_id="mid_1",
                base_url="http://127.0.0.1:32400",
                token="tok",
            )
        self.assertTrue(res_fb["success"])
        self.assertEqual(res_fb["rating_key"], "777")
        mock_del_fb.assert_called_once_with("555", base_url="http://127.0.0.1:32400", token="tok")

    def test_jellyfin_in_place_updates_existing_id(self):
        reqs = []

        def fake_jf(method, path, **kwargs):
            reqs.append((method, path))
            if method == "GET" and path.endswith("/Items"):
                return True, {"Items": [{"PlaylistItemId": "e1"}]}, None
            return True, {}, None

        with mock.patch("config.get_config", side_effect=lambda k, d="": "true" if k == "IN_PLACE_PLAYLIST_UPDATES" else d), \
             mock.patch.object(jellyfin_client, "resolve_user_id", return_value=("u1", None)), \
             mock.patch.object(jellyfin_client, "resolve_tracks_to_jellyfin", return_value=["j1", "j2"]), \
             mock.patch.object(jellyfin_playlists, "get_jellyfin_playlists", return_value={
                 "success": True,
                 "playlists": [{"Id": "jf_99", "Name": "[Cadence] - Continuous"}],
             }), \
             mock.patch.object(jellyfin_client, "jellyfin_request", side_effect=fake_jf), \
             mock.patch.object(jellyfin_playlists, "delete_jellyfin_playlist") as mock_del:
            res = jellyfin_playlists.push_playlist_to_jellyfin(
                title="[Cadence] - Continuous",
                tracks=[{"title": "T1", "artist": "A1"}],
                base_url="http://127.0.0.1:8096",
                api_key="k",
                archive=False,
                record_history=False,
            )

        self.assertTrue(res["success"])
        self.assertTrue(res.get("updated_in_place"))
        self.assertEqual(res["playlist_id"], "jf_99")
        mock_del.assert_not_called()
        self.assertEqual([r[0] for r in reqs], ["GET", "DELETE", "POST", "POST"])


class ModifiedDateRetentionTests(unittest.TestCase):
    def test_jellyfin_prune_non_daily_uses_date_last_saved(self):
        deleted_ids = []
        playlists = [
            {"Id": "old_id_but_refreshed", "Name": "[Cadence AI] - Refreshed", "DateCreated": "2026-01-01T00:00:00Z", "DateLastSaved": "2026-12-22T08:00:00Z"},
            {"Id": "older_untouched", "Name": "[Cadence AI] - Untouched", "DateCreated": "2026-06-01T00:00:00Z", "DateLastSaved": "2026-06-01T00:00:00Z"},
        ]
        with mock.patch.object(jellyfin_playlists, "get_jellyfin_playlists", return_value={"success": True, "playlists": playlists}), \
             mock.patch.object(jellyfin_playlists, "delete_jellyfin_playlist", side_effect=lambda pid: deleted_ids.append(pid) or {"success": True}):
            retention_jellyfin.prune_non_daily(retention_cap=1)
        self.assertEqual(deleted_ids, ["older_untouched"])


if __name__ == "__main__":
    unittest.main()
