"""
tests/test_audiomuse_deep.py
Tests for AudioMuse-AI deep integrations:
- CLAP Semantic Audio Search
- Sonic Depth Exploration (Roots, Niche, Similar)
- Song Path & Shared Roots Journeys
- Acoustic Artist Similarity
- Offline Fallback Cascade to Multi-Source Graphs
"""
from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from dj import audiomuse_client, sonic_journey


class TestAudioMuseDeep(unittest.TestCase):

    @patch("dj.audiomuse_client._request_json")
    def test_search_clap_semantic(self, mock_req):
        mock_req.return_value = {
            "count": 2,
            "results": [
                {"item_id": "17185", "title": "Song A", "similarity": 0.88, "top_mood": "danceable"},
                {"item_id": "29584", "title": "Song B", "similarity": 0.82, "top_mood": "happy"},
            ]
        }
        res = audiomuse_client.search_clap_semantic("late night chill", limit=2)
        self.assertEqual(len(res), 2)
        self.assertEqual(res[0]["item_id"], "17185")
        mock_req.assert_called_once_with(
            "/api/clap/search",
            method="POST",
            payload={"query": "late night chill", "limit": 2},
            timeout=6.0,
        )

    @patch("dj.audiomuse_client._request_json")
    def test_get_hyperbolic_similar(self, mock_req):
        mock_req.return_value = {
            "count": 2,
            "results": [
                {"item_id": "1001", "hyperbolic_radius": 0.35, "mode": "roots"},
                {"item_id": "1002", "hyperbolic_radius": 0.40, "mode": "roots"},
            ]
        }
        res = audiomuse_client.get_hyperbolic_similar(500, mode="roots", limit=2, radial_spread=0.5)
        self.assertEqual(len(res), 2)
        self.assertEqual(res[0]["hyperbolic_radius"], 0.35)
        mock_req.assert_called_once_with(
            "/api/hyperbolic/similar",
            method="POST",
            payload={"item_id": "500", "mode": "roots", "limit": 2, "radial_spread": 0.5},
            timeout=6.0,
        )

    @patch("dj.audiomuse_client._request_json")
    def test_find_sonic_path(self, mock_req):
        mock_req.return_value = {
            "path": [
                {"item_id": "101", "key": "A", "scale": "minor", "tempo": 128.0},
                {"item_id": "102", "key": "C", "scale": "major", "tempo": 128.0},
            ]
        }
        path = audiomuse_client.find_sonic_path(start_song_id=101, end_song_id=102, max_steps=2)
        self.assertEqual(len(path), 2)
        self.assertEqual(path[0]["key"], "A")
        self.assertEqual(path[1]["tempo"], 128.0)

    @patch("dj.audiomuse_client._request_json")
    def test_find_hyperbolic_journey(self, mock_req):
        mock_req.return_value = {
            "apex": {"region": {"label": "Electronic / Indie"}},
            "count": 3,
            "results": [{"item_id": "101"}, {"item_id": "102"}, {"item_id": "103"}],
        }
        res = audiomuse_client.find_hyperbolic_journey(101, 103, length=3, ancestry_dive=0.4)
        self.assertEqual(res["apex"]["region"]["label"], "Electronic / Indie")
        self.assertEqual(len(res["results"]), 3)

    @patch("dj.audiomuse_client._request_json")
    def test_get_acoustic_similar_artists(self, mock_req):
        mock_req.return_value = [
            {"artist": "Stereolab", "artist_id": "123", "divergence": 0.05},
            {"artist": "Broadcast", "artist_id": "456", "divergence": 0.07},
        ]
        artists = audiomuse_client.get_acoustic_similar_artists("Radiohead", limit=2)
        self.assertEqual(len(artists), 2)
        self.assertEqual(artists[0]["artist"], "Stereolab")

    @patch("dj.audiomuse_client._request_json")
    def test_get_dashboard_summary(self, mock_req):
        mock_req.return_value = {
            "content": {
                "clap_indexed": 42119,
                "distinct_artists": 3029,
                "tempo_profile": {"avg_tempo": 118.4},
            }
        }
        summary = audiomuse_client.get_dashboard_summary()
        self.assertEqual(summary["clap_indexed"], 42119)
        self.assertEqual(summary["distinct_artists"], 3029)

    @patch("library_db.get_track_by_rating_key")
    @patch("dj.audiomuse_client.find_sonic_path")
    def test_generate_song_path_journey_audiomuse(self, mock_path, mock_meta):
        mock_meta.side_effect = lambda k: {
            "rating_key": k,
            "title": f"Track {k}",
            "artist": f"Artist {k}",
            "album": "Album",
            "duration_ms": 180000,
        }
        mock_path.return_value = [
            {"item_id": "101", "key": "A", "scale": "minor", "tempo": 125.0},
            {"item_id": "102", "key": "C", "scale": "major", "tempo": 126.0},
        ]
        with patch("config.AUDIOMUSE_ENABLED", True):
            res = sonic_journey.generate_song_path_journey(start_key=101, end_key=102, steps=2)
        self.assertTrue(res["success"])
        self.assertEqual(res["track_count"], 2)
        self.assertIn("Song Path", res["title"])

    @patch("library_db.get_track_by_rating_key")
    @patch("dj.sonic_journey.get_similar_tracks_multi_source")
    def test_generate_song_path_fallback_when_offline(self, mock_multi, mock_meta):
        mock_meta.side_effect = lambda k: {
            "rating_key": k,
            "title": f"Track {k}",
            "artist": f"Artist {k}",
            "album": "Album",
            "duration_ms": 200000,
        }
        mock_multi.return_value = ([103, 104], ["Plex", "Last.fm"])
        with patch("config.AUDIOMUSE_ENABLED", False):
            res = sonic_journey.generate_song_path_journey(start_key=101, end_key=102, steps=3)
        self.assertTrue(res["success"])
        self.assertGreaterEqual(res["track_count"], 2)

    @patch("library_db.get_track_by_rating_key")
    @patch("dj.audiomuse_client.get_hyperbolic_similar")
    def test_generate_sonic_depth_classic_roots(self, mock_hyper, mock_meta):
        mock_meta.side_effect = lambda k: {
            "rating_key": k,
            "title": f"Track {k}",
            "artist": f"Artist {k}",
            "album": "Album",
            "duration_ms": 220000,
        }
        mock_hyper.return_value = [
            {"item_id": "201", "hyperbolic_radius": 0.32},
            {"item_id": "202", "hyperbolic_radius": 0.38},
        ]
        with patch("config.AUDIOMUSE_ENABLED", True):
            res = sonic_journey.generate_sonic_depth_mix(seed_key=200, depth_mode="classic_roots", limit=3)
        self.assertTrue(res["success"])
        self.assertEqual(res["track_count"], 3)
        self.assertIn("Classic Roots", res["title"])


if __name__ == "__main__":
    unittest.main()
