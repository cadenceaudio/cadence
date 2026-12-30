#!/usr/bin/env python3
"""Prompt-named artist detection and candidate pool seeding tests."""
import json
import os
import random
import sys
import tempfile
import unittest

SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import library_db
from dj import cohesion, neighborhoods, pool_rank, prompt_artists
from dj.candidates import extract_musical_taxonomy_from_prompt


class TestPromptArtistSeeding(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = os.path.join(cls.tmp.name, "lib.sqlite")
        library_db.init_db(cls.db)

        rows = []
        # 44 tracks by DJ Krush (including a collab track)
        for i in range(44):
            artist = "DJ Krush feat. Toshinori Kondo" if i == 43 else "DJ Krush"
            rows.append({
                "rating_key": 1000 + i,
                "title": f"Krush Track {i}",
                "artist": artist,
                "album": f"Meiso {i // 10}",
                "year": 1995 + (i % 10),
                "duration_ms": 240000,
                "genres": json.dumps(["Electronic"]),
                "styles": json.dumps(["Trip-Hop"]),
                "moods": json.dumps(["Hypnotic", "Nocturnal"]),
                "user_rating": 8.0 if i < 12 else 0.0,
                "organic_plays": 10 - (i % 5),
                "acoustic_energy_score": 0.45,
            })

        # Generic word artists to ensure zero false positives when unanchored
        for idx, name in enumerate(("Air", "Low", "Portishead")):
            rows.append({
                "rating_key": 2000 + idx,
                "title": f"{name} Song",
                "artist": name,
                "album": f"{name} Album",
                "year": 1998,
                "duration_ms": 210000,
                "genres": json.dumps(["Electronic" if name != "Low" else "Rock"]),
                "styles": json.dumps(["Slowcore" if name == "Low" else "Trip-Hop"]),
                "moods": json.dumps(["Dreamy"]),
                "user_rating": 8.0,
            })

        # 500 background tracks from other artists
        rng = random.Random(42)
        for i in range(500):
            rows.append({
                "rating_key": 3000 + i,
                "title": f"Filler {i}",
                "artist": f"Other Artist {i % 120}",
                "album": f"Album {i % 80}",
                "year": 1995 + (i % 25),
                "duration_ms": 210000,
                "genres": json.dumps(["Electronic" if i % 2 == 0 else "Jazz"]),
                "styles": json.dumps(["Trip-Hop" if i % 3 == 0 else "Ambient"]),
                "moods": json.dumps(["Hypnotic" if i % 2 == 0 else "Calm/Peaceful"]),
                "acoustic_energy_score": round(rng.uniform(0.2, 0.8), 2),
            })
        library_db.upsert_tracks_batch(rows, db_path=cls.db)
        prompt_artists.clear_artist_cache()

    @classmethod
    def tearDownClass(cls):
        prompt_artists.clear_artist_cache()
        cls.tmp.cleanup()

    def test_centered_on_dj_krush_extracts_and_seeds_pool_past_cooldown(self):
        prompt = "centered on DJ Krush"
        tax = extract_musical_taxonomy_from_prompt(prompt, db_path=self.db)
        self.assertEqual(tax.get("seed_artists"), ["DJ Krush"])
        self.assertTrue(cohesion.plan(prompt, None, tax).enabled)

        pool = library_db.query_candidate_pool(
            keywords=tax.get("clean_keywords"),
            genres=tax.get("genres"),
            styles=tax.get("styles"),
            moods=tax.get("moods"),
            seed_artists=tax.get("seed_artists"),
            exclude_artists=["DJ Krush"],  # cooldown must NOT drop explicit prompt artist
            max_per_artist_in_pool=1,
            pool_limit=400,
            db_path=self.db,
        )
        krush_tracks = [t for t in pool if "dj krush" in str(t.get("artist", "")).lower()]
        self.assertGreaterEqual(len(krush_tracks), 6)

        shortlist, _ = pool_rank.rank_pool(pool, None, tax, prompt, keep=200)
        shortlist_krush = [t for t in shortlist if "dj krush" in str(t.get("artist", "")).lower()]
        self.assertGreaterEqual(len(shortlist_krush), 6)

        prof = pool_rank.target_profile(None, tax, prompt=prompt)
        seeds = neighborhoods._seed_pool(shortlist, prof)
        self.assertTrue(seeds and "dj krush" in str(seeds[0].get("artist", "")).lower())

    def test_generic_word_artists_require_explicit_anchor(self):
        self.assertEqual(prompt_artists.extract_prompt_artists("fresh air morning focus workout low energy", db_path=self.db), [])
        self.assertEqual(prompt_artists.extract_prompt_artists("centered on Air", db_path=self.db), ["Air"])
        self.assertEqual(prompt_artists.extract_prompt_artists("late night trip-hop like Portishead", db_path=self.db), ["Portishead"])


if __name__ == "__main__":
    unittest.main()
