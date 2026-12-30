"""sync_bidirectional_ratings end to end with fakes: lower propagates, then the second run writes nothing."""
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

import ratings_merge
import ratings_sync


class FakeMatcher:
    def __init__(self, songs):
        self.songs = songs

    def match_plex_track(self, t):
        return self.songs.get(str(t["ratingKey"])), "canonical_relative_path"


class SyncE2ETests(unittest.TestCase):
    def test_lowering_in_plex_propagates_once_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as cache:
            pairs_path = os.path.join(cache, "ratings_sync_pairs.json")
            ratings_merge.save_pairs(pairs_path, {"1": {"nav_id": "a", "r10": 10.0}})
            nav_song = {"id": "a", "title": "Song", "artist": "Artist", "userRating": 5}
            plex_track = {"ratingKey": "1", "title": "Song", "grandparentTitle": "Artist", "userRating": 4.0}
            nav = MagicMock()
            nav.get_all_navidrome_songs.return_value = [nav_song]
            nav.get_navidrome_rated_tracks.return_value = [nav_song]
            nav.get_navidrome_starred_tracks.return_value = []
            nav.get_navidrome_library_stats.return_value = {}

            def set_rating(song_id, rating_10):
                nav_song["userRating"] = int(rating_10 // 2 + (rating_10 % 2 >= 1))
                return {"success": True}

            nav.set_navidrome_track_rating.side_effect = set_rating
            plex = MagicMock()
            plex.get_rated_tracks.return_value = [plex_track]
            with patch.object(ratings_sync, "check_sync_readiness", return_value=(True, "", {})), \
                 patch.object(ratings_sync, "APP_SUPPORT_CACHE_DIR", cache), \
                 patch.object(ratings_sync, "RATINGS_SYNC_STATE_FILE", os.path.join(cache, "state.json")), \
                 patch.object(ratings_sync, "navidrome_client", nav), patch.object(ratings_sync, "plex_client", plex), \
                 patch.object(ratings_sync, "CanonicalTrackMatcher", lambda songs: FakeMatcher({"1": nav_song})):
                first = ratings_sync.sync_bidirectional_ratings(verbose=False)
                with open(os.path.join(cache, "state.json")) as f:
                    state = json.load(f)
                second = ratings_sync.sync_bidirectional_ratings(verbose=False)
                with open(os.path.join(cache, "state.json")) as f:
                    state2 = json.load(f)
            self.assertEqual(first["plex_to_navidrome_updated"], 1)
            self.assertEqual(nav.set_navidrome_track_rating.call_args.kwargs["rating_10"], 4.0)
            self.assertEqual(second["plex_to_navidrome_updated"] + second["navidrome_to_plex_updated"], 0)
            self.assertEqual(ratings_merge.load_pairs(pairs_path)["1"]["r10"], 4.0)
            plex.rate_track.assert_not_called()
            self.assertIn("1 → Navidrome, 0 → Plex", state["last_sync_summary"])
            self.assertEqual(state["last_changes"], [{"direction": "to_navidrome", "artist": "Artist", "title": "Song", "stars": 2.0}])
            self.assertEqual(state["last_counts"]["conflicts"], 0)
            self.assertTrue(state2["last_sync_summary"].startswith("No rating changes"))
            self.assertEqual(state2["last_changes"], [])


if __name__ == "__main__":
    unittest.main()
