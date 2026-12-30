"""plex_playlists.py is a pure move: plex_client still exposes every playlist function, unchanged."""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

import plex_client  # noqa: F401  (import plex_client before plex_playlists: see the module docstring)
import plex_playlists

NAMES = ("create_audio_playlist", "delete_playlist", "enforce_ai_roster_limit",
         "get_playlist_items", "list_ai_playlists", "push_staged_playlist")


class PlexPlaylistsSplitTests(unittest.TestCase):
    def test_reexports_are_the_same_objects(self):
        for name in NAMES:
            self.assertIs(getattr(plex_client, name), getattr(plex_playlists, name), name)
        self.assertIs(plex_client.get_ai_playlists, plex_client.list_ai_playlists)

    def test_internal_calls_honour_patches_on_plex_client(self):
        with patch("plex_client.list_ai_playlists", return_value={"success": True, "playlists": []}) as lst, \
             patch("plex_client.delete_playlist") as dele:
            from plex_roster import roster_victims  # noqa: F401
            plex_client.enforce_ai_roster_limit(max_limit=5)
        lst.assert_called_once()
        dele.assert_not_called()


if __name__ == "__main__":
    unittest.main()
