"""A Plex playlist created with 0 playable tracks (stale rating keys) must be removed, not kept."""
import json
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

import plex_client
from core import playlist_registry


def _reply(leaf_count):
    meta = {"ratingKey": "999", "title": "[Cadence Fit] - Leg Day Power"}
    if leaf_count is not None:
        meta["leafCount"] = leaf_count
    return json.dumps({"MediaContainer": {"Metadata": [meta]}}).encode(), "http://plex.test"


class PlexEmptyCreatedTests(unittest.TestCase):
    def _create(self, leaf_count):
        with patch("plex_client._send_resilient_request", return_value=_reply(leaf_count)), \
             patch("plex_client.list_ai_playlists", return_value={"success": True, "playlists": []}), \
             patch("plex_client.enforce_ai_roster_limit"), \
             patch("plex_client.delete_playlist") as deleted, \
             patch.object(playlist_registry, "record") as recorded:
            res = plex_client.create_audio_playlist(
                "[Cadence Fit] - Leg Day Power", ["1", "2"], machine_id="m", base_url="http://plex.test", token="t")
        return res, deleted, recorded

    def test_zero_leafcount_is_removed_and_reported(self):
        res, deleted, recorded = self._create(0)
        self.assertFalse(res["success"])
        deleted.assert_called_once()
        self.assertEqual(deleted.call_args[0][0], "999")
        recorded.assert_not_called()

    def test_populated_playlist_is_kept(self):
        res, deleted, recorded = self._create(2)
        self.assertTrue(res["success"])
        self.assertEqual(res["track_count"], 2)
        deleted.assert_not_called()
        recorded.assert_called_once()

    def test_missing_leafcount_is_trusted(self):
        res, deleted, _ = self._create(None)
        self.assertTrue(res["success"])
        deleted.assert_not_called()


if __name__ == "__main__":
    unittest.main()
