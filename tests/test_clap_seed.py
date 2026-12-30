import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from dj import clap_seed

PROMPT = ("Daily Soundtrack for Tuesday (Nov 10, 2026). Time of day: Morning session — describe and pace it as a morning. "
          "Atmosphere: Crisp, clear autumn day (45°F, clear sky) inspiring a balanced, melodic, and engaging sonic journey. "
          "Vibe Archetype: Analog Warmth — Analog Warmth: rich acoustic resonance, warm vintage mid-bass, vinyl texture and "
          "analog synth warmly layered. Day Mood: Deep rhythmic flow. Energy target: balanced — progressive listening arc. "
          "Strict exclusions: Absolutely no country, classical, holiday.")

# Shape of a real /api/clap/search response (Nov 2026 fixture)
HITS = [
    {"item_id": "51752", "similarity": 0.40, "title": "A", "author": "X", "album": "Z"},
    {"item_id": "61853", "similarity": 0.20, "title": "B", "author": "Y", "album": "Z"},
    {"item_id": "70001", "similarity": 0.30, "title": "Live", "author": "Y", "album": "Z"},
    {"item_id": "bad", "similarity": 0.9},
    {"item_id": "99999", "similarity": 0.35},
]
ROWS = {51752: {"rating_key": 51752}, 61853: {"rating_key": 61853}, 70001: {"rating_key": 70001, "is_live": 1}}


class ClapSeedTests(unittest.TestCase):
    def test_query_reads_as_music_terms_not_weather(self):
        q = clap_seed.clap_query(PROMPT)
        self.assertIn("vinyl crackle", q.lower())
        self.assertIn("fresh", q.lower())
        self.assertNotIn("45", q)
        self.assertNotIn("autumn", q.lower())

    def test_inject_scores_excludes_and_tags(self):
        pool = [{"rating_key": 61853, "title": "B"}]
        n = clap_seed.inject(pool, PROMPT, exclude_keys={99999}, search_fn=lambda q, limit: HITS, track_fn=ROWS.get)
        keys = [c["rating_key"] for c in pool]
        self.assertEqual(keys, [51752, 61853])          # live track, unknown row, bad id and excluded key skipped
        self.assertEqual(pool[0]["clap_similarity"], 1.0)  # best hit scales to 1
        self.assertEqual(pool[1]["clap_similarity"], 0.5)  # existing pool entry tagged in place
        self.assertEqual(n, 2)

    def test_empty_response_changes_nothing(self):
        pool = [{"rating_key": 1}]
        self.assertEqual(clap_seed.inject(pool, PROMPT, search_fn=lambda q, limit: [], track_fn=ROWS.get), 0)
        self.assertEqual(pool, [{"rating_key": 1}])


if __name__ == "__main__":
    unittest.main()
