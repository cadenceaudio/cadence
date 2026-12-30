#!/usr/bin/env python3
"""Tests for Ratings Sync preview changes, ambiguous items list, conflicts, and persisted status."""
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

import ratings_sync
import ratings_sync_plan as rp


class _FakeMatcher:
    def __init__(self, mapping):
        self.mapping = mapping

    def match_plex_track(self, t):
        hit = self.mapping.get(str(t.get("ratingKey")))
        return (hit, "canonical_relative_path") if hit else (None, "none")


class TestRatingsSyncPreview(unittest.TestCase):
    def test_plan_collects_ambiguous_items_and_to_plex_artists(self):
        nav_good = {"id": "n1", "title": "Clean Hit", "artist": "Good Artist", "album": "LP1", "userRating": 4}
        plex_good = {"ratingKey": "77", "title": "Clean Hit", "grandparentTitle": "Good Artist", "parentTitle": "LP1", "userRating": 0}
        nav_amb = {"id": "n2", "title": "Levitating", "artist": "Dua Lipa", "album": "FN", "userRating": 5}
        plex_wrong = {"ratingKey": "5", "title": "Levitating (Remix)", "grandparentTitle": "Dua Lipa", "userRating": 0}

        def search_plex(title, artist):
            return plex_good if title == "Clean Hit" else plex_wrong

        plan = rp.build_plan(
            [], _FakeMatcher({}), [nav_good, nav_amb], [nav_good, nav_amb], [], {}, search_plex
        )
        self.assertEqual(plan["ambiguous"], 1)
        self.assertEqual(len(plan["ambiguous_items"]), 1)
        self.assertEqual(plan["ambiguous_items"][0]["plex_title"], "Levitating (Remix)")
        self.assertEqual(plan["ambiguous_items"][0]["navidrome_stars"], 5)

        stats = {"plex_to_navidrome_updated": 0, "navidrome_to_plex_updated": 1, "errors": 0}
        _, changes = rp.describe(plan, stats, 1.0, dry_run=True)
        self.assertEqual(changes, [{"direction": "to_plex", "artist": "Good Artist", "title": "Clean Hit", "stars": 4.0}])

    def test_dry_run_preview_and_apply_persists_conflicts_and_ambiguous(self):
        with tempfile.TemporaryDirectory() as cache:
            state_file = os.path.join(cache, "state.json")
            nav_fill = {"id": "a", "title": "Fill Song", "artist": "Band A", "userRating": 0}
            nav_conf = {"id": "b", "title": "Night Moves", "artist": "Roosevelt", "userRating": 3}
            nav_amb = {"id": "c", "title": "Intro", "artist": "M83", "album": "HUWD", "userRating": 5}
            plex_fill = {"ratingKey": "1", "title": "Fill Song", "grandparentTitle": "Band A", "userRating": 8.0}
            plex_conf = {"ratingKey": "2", "title": "Night Moves", "grandparentTitle": "Roosevelt", "userRating": 8.0}
            plex_wrong = {"ratingKey": "9", "title": "Intro (Live)", "grandparentTitle": "M83", "userRating": 0}

            nav = MagicMock()
            nav.get_all_navidrome_songs.return_value = [nav_fill, nav_conf, nav_amb]
            nav.get_navidrome_rated_tracks.return_value = [nav_conf, nav_amb]
            nav.get_navidrome_starred_tracks.return_value = []
            nav.get_navidrome_library_stats.return_value = {"rated_tracks": 2, "starred_tracks": 0}
            nav.set_navidrome_track_rating.return_value = {"success": True}

            plex = MagicMock()
            plex.get_rated_tracks.return_value = [plex_fill, plex_conf]
            plex.search_track.return_value = plex_wrong

            with patch.object(ratings_sync, "check_sync_readiness", return_value=(True, "", {})), \
                 patch.object(ratings_sync, "APP_SUPPORT_CACHE_DIR", cache), \
                 patch.object(ratings_sync, "RATINGS_SYNC_STATE_FILE", state_file), \
                 patch.object(ratings_sync, "navidrome_client", nav), \
                 patch.object(ratings_sync, "plex_client", plex), \
                 patch.object(ratings_sync, "CanonicalTrackMatcher", lambda songs: _FakeMatcher({"1": nav_fill, "2": nav_conf})):
                preview = ratings_sync.sync_bidirectional_ratings(dry_run=True, verbose=False)
                self.assertTrue(preview["dry_run"])
                self.assertEqual(preview["plex_to_navidrome_updated"], 1)
                self.assertEqual(len(preview["changes"]), 1)
                self.assertEqual(len(preview["conflicts"]), 1)
                self.assertEqual(preview["ambiguous_skipped"], 1)
                self.assertEqual(len(preview["ambiguous_items"]), 1)
                nav.set_navidrome_track_rating.assert_not_called()
                self.assertFalse(os.path.exists(state_file))

                applied = ratings_sync.sync_bidirectional_ratings(dry_run=False, verbose=False)
                self.assertFalse(applied["dry_run"])
                nav.set_navidrome_track_rating.assert_called_once()
                status = ratings_sync.get_ratings_sync_status()
                self.assertEqual(len(status["last_conflicts"]), 1)
                self.assertEqual(len(status["last_ambiguous"]), 1)
                self.assertEqual(status["last_ambiguous"][0]["title"], "Intro")


if __name__ == "__main__":
    unittest.main()
