"""navidrome_playlists.py / navidrome_ratings.py are pure moves: navidrome_client still exposes every function."""
import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

import navidrome_client  # noqa: F401  (import navidrome_client first: see the module docstrings)
import navidrome_playlists
import navidrome_ratings

PLAYLIST_NAMES = ("get_navidrome_playlists", "get_navidrome_playlist_tracks", "delete_navidrome_playlist",
                  "resolve_navidrome_playlist_web_url", "list_navidrome_pulse_playlists",
                  "push_playlist_to_navidrome", "push_staged_playlist_to_navidrome", "prune_navidrome_daily_playlists")
RATING_NAMES = ("set_navidrome_track_rating", "star_navidrome_track", "get_navidrome_rated_tracks", "get_navidrome_starred_tracks")


class NavidromeSplitTests(unittest.TestCase):
    def test_reexports_are_the_same_objects(self):
        for name in PLAYLIST_NAMES:
            self.assertIs(getattr(navidrome_client, name), getattr(navidrome_playlists, name), name)
        for name in RATING_NAMES:
            self.assertIs(getattr(navidrome_client, name), getattr(navidrome_ratings, name), name)


if __name__ == "__main__":
    unittest.main()
