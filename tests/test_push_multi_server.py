#!/usr/bin/env python3
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from commands import cli_push

STAGED = {"title": "[Cadence AI] - Run", "tracks": [{"rating_key": 1, "title": "T", "artist": "A"}], "rationale": "why"}


class TestPushAcrossServers(unittest.TestCase):
    def run_push(self, plan, results):
        with tempfile.TemporaryDirectory() as tmp:
            pending = os.path.join(tmp, "pending.json")
            with open(pending, "w", encoding="utf-8") as fh:
                json.dump(STAGED, fh)
            emitted = []
            with patch("config.PENDING_PLAYLIST_JSON", pending), \
                 patch("commands.cli_push.servers.push_plan", return_value=plan), \
                 patch("commands.cli_push.push_dispatch.push_to_server", side_effect=lambda s, p: results[s]), \
                 patch("commands.cli_push.emit_json", side_effect=emitted.append), \
                 patch("dj.playlist_archive.archive_pushed_playlist"), \
                 patch("commands.cli_push.hevy_bridge.save_routine_snapshot"):
                cli_push.run_push_playlist(object())
        return emitted[0]

    def test_main_result_is_primary_and_others_attach(self):
        out = self.run_push(("plex", ["plex", "jellyfin"]), {
            "plex": {"success": True, "rating_key": "11"},
            "jellyfin": {"success": True, "playlist_id": "jf1"},
        })
        self.assertEqual(out["rating_key"], "11")
        self.assertEqual(out["jellyfin_mirror"]["playlist_id"], "jf1")
        self.assertEqual(out["destinations"], ["Plex", "Jellyfin"])
        self.assertEqual(out["destination_summary"], "Plex & Jellyfin")

    def test_jellyfin_main_is_primary(self):
        out = self.run_push(("jellyfin", ["jellyfin", "plex"]), {
            "plex": {"success": True, "rating_key": "11"},
            "jellyfin": {"success": True, "playlist_id": "jf1"},
        })
        self.assertEqual(out["playlist_id"], "jf1")
        self.assertEqual(out["plex_target"]["rating_key"], "11")

    def test_failed_secondary_is_not_listed_as_destination(self):
        out = self.run_push(("plex", ["plex", "jellyfin"]), {
            "plex": {"success": True, "rating_key": "11"},
            "jellyfin": {"success": False, "error": "down"},
        })
        self.assertTrue(out["success"])
        self.assertEqual(out["destinations"], ["Plex"])
        self.assertEqual(out["jellyfin_mirror"]["error"], "down")

    def test_no_targets(self):
        out = self.run_push(("plex", []), {})
        self.assertFalse(out["success"])


if __name__ == "__main__":
    unittest.main()
