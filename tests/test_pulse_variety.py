#!/usr/bin/env python3
"""Variety across days: genres over 35% of the last 7 mixes get down-weighted; repeats are noted."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from pulse import variety


def entry(arch, genres):
    return {"archetype": arch, "mix_profile": {"genres": genres, "moods": {}}}


class TestVariety(unittest.TestCase):
    def test_no_history_is_neutral(self):
        out = variety.resolve_variety("Golden Hour", entries=[])
        self.assertEqual((out["downweight_genres"], out["notes"], out["prompt_line"]), ([], [], None))

    def test_heavy_genre_is_downweighted_with_one_prompt_line(self):
        hist = [entry("A", {"folk": 0.5, "rock": 0.3}) for _ in range(7)]
        out = variety.resolve_variety("Golden Hour", entries=hist)
        self.assertEqual(out["downweight_genres"], ["folk"])
        self.assertIn("folk", out["prompt_line"])
        self.assertEqual(out["prompt_line"].count("Variety:"), 1)

    def test_balanced_history_changes_nothing(self):
        hist = [entry("A", {"folk": 0.2, "rock": 0.2, "jazz": 0.2}) for _ in range(7)]
        self.assertEqual(variety.resolve_variety("X", entries=hist)["downweight_genres"], [])

    def test_only_last_seven_and_ignores_entries_without_profile(self):
        hist = [{"archetype": "A"}] + [entry("A", {"folk": 0.9}) for _ in range(3)] + [entry("A", {"rock": 0.9}) for _ in range(20)]
        out = variety.resolve_variety("Z", entries=hist)
        self.assertIn("rock", out["downweight_genres"])  # window is 7 profiled mixes: 3 folk + 4 rock

    def test_archetype_repeat_noted(self):
        hist = [entry("Quiet Sanctuary", {}), entry("Quiet Sanctuary", {}), entry("Golden Hour", {})]
        out = variety.resolve_variety("Quiet Sanctuary", entries=hist)
        self.assertTrue(out["archetype_repeat"])
        self.assertTrue(any("Quiet Sanctuary" in n for n in out["notes"]))
        self.assertFalse(variety.resolve_variety("Golden Hour", entries=hist)["archetype_repeat"])


if __name__ == "__main__":
    unittest.main()
