"""
tests/test_ratings_sync.py
Unit tests for Bidirectional Ratings Sync and CanonicalTrackMatcher.
"""
import unittest
from unittest.mock import MagicMock, patch

from ratings_sync import CanonicalTrackMatcher, check_sync_readiness, get_ratings_sync_status


class TestCanonicalTrackMatcher(unittest.TestCase):
    def setUp(self):
        self.nav_songs = [
            {
                "id": "nav-101",
                "title": "Song A",
                "artist": "Artist One",
                "album": "Album X",
                "path": "/lidarr/music/Artist One/Album X/01 - Song A.flac",
                "rating": 5,
            },
            {
                "id": "nav-102",
                "title": "Song B",
                "artist": "Artist Two",
                "album": "Album Y",
                "path": "/nfs_music/Artist Two/Album Y/02 - Song B.mp3",
                "rating": 0,
            },
            {
                "id": "nav-103",
                "title": "Intro",
                "artist": "Artist Three",
                "album": "Album Alpha",
                "path": "/music/Artist Three/Album Alpha/01 - Intro.flac",
                "rating": 4,
            },
            {
                "id": "nav-104",
                "title": "Intro",
                "artist": "Artist Four",
                "album": "Album Beta",
                "path": "/music/Artist Four/Album Beta/01 - Intro.flac",
                "rating": 0,
            },
        ]
        self.matcher = CanonicalTrackMatcher(self.nav_songs)

    def test_relpath_normalization(self):
        self.assertEqual(
            CanonicalTrackMatcher._normalize_relpath("/lidarr/music/Artist One/Album X/01 - Song A.flac"),
            "artist one/album x/01 - song a.flac",
        )
        self.assertEqual(
            CanonicalTrackMatcher._normalize_relpath("/nfs_music/Artist Two/Album Y/02 - Song B.mp3"),
            "artist two/album y/02 - song b.mp3",
        )
        self.assertEqual(
            CanonicalTrackMatcher._normalize_relpath("music/Artist Three/Album Alpha/01 - Intro.flac"),
            "artist three/album alpha/01 - intro.flac",
        )

    def test_match_by_canonical_relative_path(self):
        plex_track = {
            "title": "Song A",
            "grandparentTitle": "Artist One",
            "parentTitle": "Album X",
            "Media": [{"Part": [{"file": "/mnt/music/lidarr/music/Artist One/Album X/01 - Song A.flac"}]}],
        }
        match, method = self.matcher.match_plex_track(plex_track)
        self.assertIsNotNone(match)
        self.assertEqual(match["id"], "nav-101")
        self.assertEqual(method, "canonical_relative_path")

    def test_match_by_unique_filename(self):
        # Plex path is completely different root but filename is unique
        plex_track = {
            "title": "Song B",
            "grandparentTitle": "Artist Two",
            "parentTitle": "Album Y",
            "Media": [{"Part": [{"file": "/external/mount/custom_dir/02 - Song B.mp3"}]}],
        }
        match, method = self.matcher.match_plex_track(plex_track)
        self.assertIsNotNone(match)
        self.assertEqual(match["id"], "nav-102")
        self.assertEqual(method, "unique_filename")

    def test_match_disambiguation_by_filename_and_album(self):
        # Both nav-103 and nav-104 have filename "01 - Intro.flac"
        plex_track = {
            "title": "Intro",
            "grandparentTitle": "Artist Four",
            "parentTitle": "Album Beta",
            "Media": [{"Part": [{"file": "/some_store/01 - Intro.flac"}]}],
        }
        match, method = self.matcher.match_plex_track(plex_track)
        self.assertIsNotNone(match)
        self.assertEqual(match["id"], "nav-104")
        self.assertEqual(method, "filename_and_album")

    def test_match_by_metadata_fallback(self):
        # No file path available on Plex track
        plex_track = {
            "title": "Song A",
            "grandparentTitle": "Artist One",
            "parentTitle": "Album X",
        }
        match, method = self.matcher.match_plex_track(plex_track)
        self.assertIsNotNone(match)
        self.assertEqual(match["id"], "nav-101")
        self.assertEqual(method, "exact_metadata")

    def test_unmatched_track(self):
        plex_track = {
            "title": "Nonexistent Track",
            "grandparentTitle": "Unknown Artist",
            "parentTitle": "Unknown Album",
        }
        match, method = self.matcher.match_plex_track(plex_track)
        self.assertIsNone(match)
        self.assertEqual(method, "unmatched")


class TestRatingsSyncReadiness(unittest.TestCase):
    @patch("ratings_sync.is_ratings_sync_enabled", return_value=False)
    def test_readiness_disabled(self, _):
        ready, msg, telemetry = check_sync_readiness()
        self.assertFalse(ready)
        self.assertIn("disabled", msg)

    @patch("ratings_sync.is_ratings_sync_enabled", return_value=True)
    @patch("ratings_sync.get_config")
    def test_readiness_plex_unconfigured(self, mock_get_cfg, _):
        mock_get_cfg.side_effect = lambda k, default=None: {
            "ENABLE_PLEX": "true",
            "PLEX_URL": "",
            "PLEX_TOKEN": "",
        }.get(k, default)
        ready, msg, telemetry = check_sync_readiness()
        self.assertFalse(ready)
        self.assertIn("Plex is disabled or unconfigured", msg)


if __name__ == "__main__":
    unittest.main()
