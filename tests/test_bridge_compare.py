import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from dj import bridge_compare as bc  # noqa: E402

LIB = {
    1: {"rating_key": 1, "title": "A", "artist": "x", "genres": ["indie"], "loudness_lufs": -10.0},
    2: {"rating_key": 2, "title": "P1", "artist": "y", "genres": ["indie"], "loudness_lufs": -11.0},
    3: {"rating_key": 3, "title": "S1", "artist": "z", "genres": ["metal"], "loudness_lufs": -5.0},
    4: {"rating_key": 4, "title": "B", "artist": "w", "genres": ["indie"], "loudness_lufs": -12.0},
}


class BridgeCompareTests(unittest.TestCase):
    def test_scores_both_methods_per_gap_and_never_writes(self):
        staged = [dict(LIB[1]), {**LIB[2], "is_sonic_bridge": True}, dict(LIB[4])]
        with patch.object(bc.library_db, "get_track_by_rating_key", side_effect=lambda rk: LIB.get(rk)), \
             patch.object(bc, "try_path_bridges", return_value=[dict(LIB[2])]), \
             patch.object(bc, "_similar", return_value=[dict(LIB[3])]):
            out = bc.compare_candidate(staged)
        self.assertEqual(out["summary"]["gaps"], 1)
        gap = out["gaps"][0]
        self.assertLess(gap["song_path"]["max_step"], gap["similar"]["max_step"])
        self.assertEqual(out["summary"]["song_path_smoother"], 1)
        self.assertEqual(gap["similar"]["on_theme"], "0/1")

    def test_missing_song_path_is_reported_not_fatal(self):
        staged = [dict(LIB[1]), {**LIB[2], "is_sonic_bridge": True}, dict(LIB[4])]
        with patch.object(bc.library_db, "get_track_by_rating_key", side_effect=lambda rk: LIB.get(rk)), \
             patch.object(bc, "try_path_bridges", return_value=[]), \
             patch.object(bc, "_similar", return_value=[dict(LIB[3])]):
            out = bc.compare_candidate(staged)
        self.assertIsNone(out["gaps"][0]["song_path"])
        self.assertEqual(out["summary"]["song_path_found"], 0)


if __name__ == "__main__":
    unittest.main()
