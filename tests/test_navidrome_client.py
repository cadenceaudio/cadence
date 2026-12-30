#!/usr/bin/env python3
import json
import os
import sys
import unittest
from unittest.mock import patch, MagicMock

SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import navidrome_client


class TestNavidromeClient(unittest.TestCase):
    @patch("navidrome_client._send_subsonic_request")
    def test_get_navidrome_artists(self, mock_send):
        mock_send.return_value = (
            True,
            {
                "artists": {
                    "index": [
                        {"name": "A", "artist": [{"name": "Austra", "id": "a1"}]},
                        {"name": "S", "artist": [{"name": "Soulwax", "id": "s1"}]},
                    ]
                }
            },
            None,
        )
        artists = navidrome_client.get_navidrome_artists()
        self.assertEqual(artists, ["Austra", "Soulwax"])

    def test_auth_params_subsonic_spec(self):
        params = navidrome_client._get_auth_params(username="testuser", password="secretpassword")
        self.assertEqual(params["u"], "testuser")
        self.assertEqual(params["v"], "1.16.1")
        self.assertEqual(params["c"], "Cadence")
        self.assertEqual(params["f"], "json")
        self.assertTrue(len(params["s"]) >= 12)
        import hashlib
        expected_token = hashlib.md5(("secretpassword" + params["s"]).encode("utf-8")).hexdigest()
        self.assertEqual(params["t"], expected_token)

    @patch("navidrome_client._send_subsonic_request")
    def test_check_navidrome_health_ok(self, mock_send):
        mock_send.return_value = (
            True,
            {"status": "ok", "version": "1.16.1", "serverVersion": "0.64.2", "type": "navidrome", "openSubsonic": True},
            None,
        )
        res = navidrome_client.check_navidrome_health(base_url="http://navidrome.test:4533")
        self.assertTrue(res["success"])
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["server_version"], "0.64.2")

    @patch("navidrome_client._send_subsonic_request")
    def test_check_navidrome_health_error(self, mock_send):
        mock_send.return_value = (False, {}, "Wrong username or password")
        res = navidrome_client.check_navidrome_health(base_url="http://navidrome.test:4533")
        self.assertFalse(res["success"])
        self.assertEqual(res["status"], "error")
        self.assertIn("Wrong username or password", res["message"])

    @patch("dj.playlist_archive.archive_pushed_playlist")
    @patch("navidrome_client.resolve_tracks_to_navidrome")
    @patch("navidrome_client.get_navidrome_playlists")
    @patch("navidrome_client._send_subsonic_request")
    def test_push_playlist_to_navidrome(self, mock_send, mock_get_pl, mock_resolve, mock_archive):
        mock_resolve.return_value = ["song1", "song2"]
        mock_get_pl.return_value = {"success": True, "playlists": []}
        mock_send.return_value = (True, {"playlist": {"id": "pl123", "name": "[Pulse Daily] Friday"}}, None)

        tracks = [{"title": "Song A", "artist": "Band A"}, {"title": "Song B", "artist": "Band B"}]
        res = navidrome_client.push_playlist_to_navidrome(title="[Pulse Daily] Friday", tracks=tracks)
        self.assertTrue(res["success"])
        self.assertEqual(res["playlist_id"], "pl123")
        self.assertEqual(res["matched_tracks"], 2)

    @patch("navidrome_client.get_navidrome_playlists")
    @patch("navidrome_client.delete_navidrome_playlist")
    def test_prune_navidrome_daily_playlists(self, mock_del, mock_get_pl):
        mock_get_pl.return_value = {
            "success": True,
            "playlists": [
                {"id": "pl1", "name": "[Pulse Daily] Monday", "created": "2026-10-20T08:00:00Z"},
                {"id": "pl2", "name": "[Pulse Daily] Tuesday", "created": "2026-10-21T08:00:00Z"},
                {"id": "pl3", "name": "[Pulse Daily] Wednesday", "created": "2026-10-22T08:00:00Z"},
                {"id": "pl4", "name": "[Pulse Daily] Thursday", "created": "2026-10-23T08:00:00Z"},
                {"id": "pl5", "name": "[Pulse Daily] Friday", "created": "2026-10-24T08:00:00Z"},
                {"id": "pl6", "name": "[Pulse Daily] Saturday", "created": "2026-10-25T08:00:00Z"},
                {"id": "pl_other", "name": "Favorites", "created": "2026-10-26T08:00:00Z"},
            ],
        }
        mock_del.return_value = {"success": True}

        deleted = navidrome_client.prune_navidrome_daily_playlists(keep_count=5)
        self.assertEqual(len(deleted), 1)
        self.assertEqual(deleted[0], "[Pulse Daily] Monday")
        mock_del.assert_called_once_with("pl1", base_url=None, username=None, password=None)

    @patch("pulse.history.record_daily_pulse_push")
    @patch("pulse.retention.get_config")
    @patch("pulse.retention.resolve_hook")
    @patch("navidrome_client.push_playlist_to_navidrome")
    @patch("navidrome_client.push_staged_playlist_to_navidrome")
    @patch("navidrome_client.prune_navidrome_daily_playlists")
    def test_standalone_navidrome_push_bypasses_plex(self, mock_prune, mock_push_staged, mock_push, mock_hook, mock_cfg, mock_record):
        """When ENABLE_PLEX is false and ENABLE_NAVIDROME is true, push directly and exclusively to Navidrome."""
        from pulse.retention import _execute_daily_pulse_push

        def cfg_side_effect(k, d=None):
            if k == "ENABLE_PLEX":
                return "false"
            if k == "ENABLE_NAVIDROME":
                return "true"
            if k == "LIBRARY_SOURCE":
                return "plex"  # Should auto-fallback to navidrome
            if k == "NAVIDROME_MIRROR_PUSH":
                return "false"
            return d

        mock_cfg.side_effect = cfg_side_effect
        mock_hook.side_effect = lambda name, default: default
        mock_push.return_value = {"success": True, "playlist_id": "nd_pl_99"}
        mock_push_staged.return_value = {"success": True, "playlist_id": "nd_pl_99"}
        mock_prune.return_value = []

        push_res, pruned = _execute_daily_pulse_push(title="[Pulse Daily] Friday")
        self.assertTrue(push_res["success"])
        self.assertEqual(push_res["playlist_id"], "nd_pl_99")

    @patch("navidrome_client.get_navidrome_playlists")
    def test_list_navidrome_pulse_playlists(self, mock_get_pl):
        mock_get_pl.return_value = {
            "success": True,
            "playlists": [
                {"id": "pl_1", "name": "[Pulse Daily] Kinetic Ignition • Friday", "songCount": 18, "duration": 3600, "comment": "High energy"},
                {"id": "pl_2", "name": "[Pulse AI] Workout Beats", "songCount": 12, "duration": 2400, "comment": "Cardio set"},
                {"id": "pl_3", "name": "Random Mix", "comment": "Old songs", "songCount": 5, "duration": 1000},
            ],
        }
        res = navidrome_client.list_navidrome_pulse_playlists(base_url="http://navidrome.test:4533")
        self.assertTrue(res["success"])
        self.assertEqual(len(res["playlists"]), 2)
        self.assertEqual(res["playlists"][0]["rating_key"], "pl_1")
        self.assertEqual(res["playlists"][0]["duration_ms"], 3600000)
        self.assertEqual(res["playlists"][0]["source"], "navidrome")
        self.assertEqual(res["playlists"][0]["web_url"], "http://navidrome.test:4533/app/#/playlist/pl_1/show")

    @patch("navidrome_client.resolve_navidrome_song_id")
    @patch("navidrome_client._send_subsonic_request")
    def test_set_navidrome_track_rating(self, mock_send, mock_resolve):
        mock_resolve.return_value = "song_abc_123"
        mock_send.return_value = (True, {"status": "ok"}, None)

        res = navidrome_client.set_navidrome_track_rating(
            artist="Daft Punk",
            title="One More Time",
            rating_10=8.0,
            base_url="http://navidrome.test:4533",
        )
        self.assertTrue(res["success"])
        self.assertEqual(res["rating_stars"], 4)
        mock_send.assert_called_once_with(
            "setRating",
            params={"id": "song_abc_123", "rating": 4},
            base_url="http://navidrome.test:4533",
            username=None,
            password=None,
        )

    @patch("pulse.history.record_daily_pulse_push")
    @patch("pulse.retention.get_config")
    @patch("pulse.retention.resolve_hook")
    @patch("navidrome_client.push_playlist_to_navidrome")
    @patch("navidrome_client.push_staged_playlist_to_navidrome")
    @patch("navidrome_client.prune_navidrome_daily_playlists")
    @patch("plex_client.create_audio_playlist")
    @patch("pulse.retention.prune_rolling_daily_playlists")
    def test_decoupled_multi_destination_push(
        self, mock_plex_prune, mock_plex_create, mock_nd_prune, mock_nd_push_staged, mock_nd_push, mock_hook, mock_cfg, mock_record
    ):
        """When PUSH_TO_PLEX is false and PUSH_TO_NAVIDROME is true, only Navidrome receives push even if Plex is enabled."""
        from pulse.retention import _execute_daily_pulse_push

        def cfg_side_effect(k, d=None):
            cfg_map = {
                "ENABLE_PLEX": "true",
                "ENABLE_NAVIDROME": "true",
                "PUSH_TO_PLEX": "false",
                "PUSH_TO_NAVIDROME": "true",
                "DAILY_PULSE_WINDOW": "7",
                "CADENCE_LIFECYCLE_MODEL": "rolling",
            }
            return cfg_map.get(k, d)

        mock_cfg.side_effect = cfg_side_effect
        mock_hook.side_effect = lambda name, default: default
        mock_nd_push.return_value = {"success": True, "playlist_id": "nav_exclusive_1"}
        mock_nd_push_staged.return_value = {"success": True, "playlist_id": "nav_exclusive_1"}
        mock_nd_prune.return_value = ["[Pulse Daily] Old"]

        push_res, pruned = _execute_daily_pulse_push(title="[Pulse Daily] Sunday")
        self.assertTrue(push_res["success"])
        self.assertEqual(push_res["playlist_id"], "nav_exclusive_1")
        mock_plex_create.assert_not_called()
        mock_nd_prune.assert_called_once_with(keep_count=7)

    @patch("dj.playlist_archive.archive_pushed_playlist")
    @patch("core.playlist_registry.record")
    @patch("navidrome_client.get_navidrome_playlists", return_value={"success": True, "playlists": []})
    @patch("navidrome_client.resolve_tracks_to_navidrome", return_value=["song_1", "song_2"])
    @patch("navidrome_client._send_subsonic_request")
    def test_push_playlist_sets_full_rich_description_via_update_playlist(
        self, mock_send, _mock_resolve, _mock_list, _mock_reg, _mock_arch
    ):
        rich_comment = (
            "Warm analog synth pulse opening into driving late-night basslines.\n\n"
            "Source Prompt: \"Late night drive through neon rain\"\n\n"
            "• Curator: Gemini (gemini-3-flash)\n"
            "• Method: Bass Showcase — Sub-bass depth and headroom\n"
            "• Generated: Nov 24, 2026 at 3:15 PM • Cadence\n"
            + ("Extra liner notes for length > 255 chars. " * 6)
        )
        self.assertGreater(len(rich_comment), 300)
        mock_send.side_effect = [
            (True, {"playlist": {"id": "nd_pl_42"}}, None),
            (True, {"status": "ok"}, None),
        ]

        res = navidrome_client.push_playlist_to_navidrome(
            title="[Cadence AI] - Neon Rain",
            tracks=[{"title": "Track 1", "artist": "Artist 1"}],
            comment=f"  {rich_comment}  ",
            base_url="http://navidrome.test:4533",
            username="u",
            password="p",
        )
        self.assertTrue(res["success"])
        self.assertEqual(res["playlist_id"], "nd_pl_42")
        self.assertEqual(len(mock_send.call_args_list), 2)

        create_call, update_call = mock_send.call_args_list
        self.assertEqual(create_call.args[0], "createPlaylist")
        self.assertNotIn("comment", create_call.kwargs["params"])
        self.assertEqual(update_call.args[0], "updatePlaylist")
        self.assertEqual(update_call.kwargs["method"], "POST")
        self.assertEqual(update_call.kwargs["params"], {
            "playlistId": "nd_pl_42",
            "comment": rich_comment.strip(),
        })

    @patch("dj.playlist_archive.archive_pushed_playlist")
    @patch("core.playlist_registry.record")
    @patch("navidrome_client.get_navidrome_playlists", return_value={"success": True, "playlists": []})
    @patch("navidrome_client.resolve_tracks_to_navidrome", return_value=["song_1"])
    @patch("navidrome_client._send_subsonic_request")
    def test_push_playlist_skips_update_when_comment_blank(
        self, mock_send, _mock_resolve, _mock_list, _mock_reg, _mock_arch
    ):
        mock_send.return_value = (True, {"playlist": {"id": "nd_pl_43"}}, None)
        res = navidrome_client.push_playlist_to_navidrome(
            title="[Cadence AI] - Blank Comment",
            tracks=[{"title": "Track 1", "artist": "Artist 1"}],
            comment="   \n  ",
            base_url="http://navidrome.test:4533",
            username="u",
            password="p",
        )
        self.assertTrue(res["success"])
        self.assertEqual(len(mock_send.call_args_list), 1)
        self.assertEqual(mock_send.call_args_list[0].args[0], "createPlaylist")

    @patch("dj.playlist_archive.archive_pushed_playlist")
    @patch("core.playlist_registry.record")
    @patch("navidrome_client.get_navidrome_playlists", return_value={"success": True, "playlists": []})
    @patch("navidrome_client.resolve_tracks_to_navidrome", return_value=["song_1"])
    @patch("navidrome_client._send_subsonic_request")
    def test_push_playlist_update_http_405_falls_back_to_get_and_failures_do_not_break_push(
        self, mock_send, _mock_resolve, _mock_list, _mock_reg, _mock_arch
    ):
        mock_send.side_effect = [
            (True, {"playlist": {"id": "nd_pl_44"}}, None),
            (False, {}, "HTTP 405: Method Not Allowed"),
            (False, {}, "HTTP 500: Server Error"),
        ]
        res = navidrome_client.push_playlist_to_navidrome(
            title="[Cadence AI] - Fallback",
            tracks=[{"title": "Track 1", "artist": "Artist 1"}],
            comment="Line 1\nLine 2",
            base_url="http://navidrome.test:4533",
            username="u",
            password="p",
        )
        self.assertTrue(res["success"])
        self.assertEqual([c.args[0] for c in mock_send.call_args_list], ["createPlaylist", "updatePlaylist", "updatePlaylist"])
        self.assertEqual(mock_send.call_args_list[1].kwargs.get("method"), "POST")
        self.assertIsNone(mock_send.call_args_list[2].kwargs.get("method"))

    def test_send_subsonic_request_post_encodes_form_body(self):
        fake_resp = MagicMock()
        fake_resp.read.return_value = json.dumps({"subsonic-response": {"status": "ok"}}).encode("utf-8")
        fake_resp.__enter__.return_value = fake_resp
        fake_resp.__exit__.return_value = False

        with patch("urllib.request.urlopen", return_value=fake_resp) as mock_open:
            ok, _resp, err = navidrome_client._send_subsonic_request(
                "updatePlaylist",
                params={"playlistId": "pl_9", "comment": "Line 1\n• Curator: Gemini"},
                base_url="http://navidrome.test:4533",
                username="u",
                password="p",
                method="POST",
            )
        self.assertTrue(ok, err)
        req = mock_open.call_args.args[0]
        self.assertEqual(req.get_method(), "POST")
        self.assertIn("/rest/updatePlaylist.view?", req.full_url)
        self.assertNotIn("comment=", req.full_url)
        self.assertEqual(req.get_header("Content-type"), "application/x-www-form-urlencoded")
        import urllib.parse
        parsed_body = urllib.parse.parse_qs(req.data.decode("utf-8"))
        self.assertEqual(parsed_body["playlistId"], ["pl_9"])
        self.assertEqual(parsed_body["comment"], ["Line 1\n• Curator: Gemini"])


if __name__ == "__main__":
    unittest.main()
