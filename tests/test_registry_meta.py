"""Playlist creates pass registry metadata (source, routine_id) through to the registry record."""
import json
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

import plex_client
from core import playlist_registry


class RegistryMetaTests(unittest.TestCase):
    def test_plex_create_records_source_and_routine_id(self):
        reply = json.dumps({"MediaContainer": {"Metadata": [{"ratingKey": "42", "leafCount": 3}]}}).encode(), "http://plex.test"
        with patch("plex_client._send_resilient_request", return_value=reply), \
             patch("plex_client.list_ai_playlists", return_value={"success": True, "playlists": []}), \
             patch("plex_client.enforce_ai_roster_limit"), \
             patch.object(playlist_registry, "record") as rec:
            res = plex_client.create_audio_playlist(
                "[Cadence Fit] - Leg Day Power", ["1"], machine_id="m", base_url="http://plex.test", token="t",
                registry_meta={"source": "hevy", "routine_id": "r-1"})
        self.assertTrue(res["success"])
        rec.assert_called_once_with("plex", "42", "[Cadence Fit] - Leg Day Power", source="hevy", routine_id="r-1")

    def test_record_keeps_source_and_meta(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d, patch.object(playlist_registry, "_path", return_value=os.path.join(d, "r.json")):
            playlist_registry.record("plex", "9", "[Cadence Fit] - X", source="hevy", routine_id="r-9")
            entry = playlist_registry.lookup("plex", "9")
        self.assertEqual((entry["source"], entry["routine_id"], entry["kind"]), ("hevy", "r-9", "managed"))


if __name__ == "__main__":
    unittest.main()
