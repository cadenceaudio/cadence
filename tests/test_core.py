#!/usr/bin/env python3
"""
Unit Test Suite for Cadence Core.
Tests:
  - SQLite Database schema and FTS5 indexing
  - Zero-dependency configuration loader and env updater
  - Candidate pool querying and live/holiday exclusion guardrails
  - Safe Equilibrium context detection
"""
import json
import os
import sys
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(TESTS_DIR)
sys.path.insert(0, os.path.join(PROJECT_DIR, "src"))

import config
import library_db
import smart_dj
import readiness

class TestCadence(unittest.TestCase):
    def setUp(self):
        self.test_db = os.path.join(config.CACHE_DIR, "test_library.sqlite")
        if os.path.exists(self.test_db):
            os.remove(self.test_db)
        library_db.init_db(self.test_db)

    def tearDown(self):
        if os.path.exists(self.test_db):
            os.remove(self.test_db)

    def test_database_and_fts_indexing(self):
        sample_tracks = [
            {
                "rating_key": 101,
                "title": "Midnight City",
                "artist": "M83",
                "album": "Hurry Up, We're Dreaming",
                "year": 2011,
                "duration_ms": 243000,
                "genres": json.dumps(["Electronic", "Synthpop"]),
                "moods": json.dumps(["Energetic", "Driving", "Anthemic"]),
                "styles": json.dumps(["Indie Electronic"]),
                "user_rating": 10.0,
                "view_count": 42,
                "last_viewed_at": 1700000000,
                "has_sonic": 1,
                "is_live": 0,
                "is_holiday": 0,
            },
            {
                "rating_key": 102,
                "title": "Jingle Bells Rock",
                "artist": "Bobby Helms",
                "album": "Christmas Classics",
                "year": 1957,
                "duration_ms": 130000,
                "genres": json.dumps(["Holiday", "Pop"]),
                "moods": json.dumps(["Festive", "Joyful"]),
                "styles": json.dumps(["Holiday"]),
                "user_rating": 3.0,
                "view_count": 5,
                "last_viewed_at": 1690000000,
                "has_sonic": 0,
                "is_live": 0,
                "is_holiday": 1,
            },
            {
                "rating_key": 103,
                "title": "Midnight City (Live in Paris)",
                "artist": "M83",
                "album": "Live Sessions",
                "year": 2012,
                "duration_ms": 310000,
                "genres": json.dumps(["Electronic"]),
                "moods": json.dumps(["Energetic"]),
                "styles": json.dumps([]),
                "user_rating": 4.0,
                "view_count": 10,
                "last_viewed_at": 1700000000,
                "has_sonic": 1,
                "is_live": 1,
                "is_holiday": 0,
            }
        ]

        # Insert batch
        inserted = library_db.upsert_tracks_batch(sample_tracks, db_path=self.test_db)
        self.assertEqual(inserted, 3)

        # Check library stats
        stats = library_db.get_library_stats(db_path=self.test_db)
        self.assertEqual(stats["total_tracks"], 3)
        self.assertEqual(stats["total_artists"], 2)
        self.assertEqual(stats["sonic_tracks"], 2)
        self.assertAlmostEqual(stats["sonic_coverage_pct"], 66.7, places=1)

        # Query with default guardrails (excludes live and holiday tracks)
        pool = library_db.query_candidate_pool(
            keywords=["Midnight"],
            exclude_live=True,
            exclude_holiday=True,
            db_path=self.test_db
        )
        self.assertEqual(len(pool), 1)
        self.assertEqual(pool[0]["rating_key"], 101)
        self.assertEqual(pool[0]["title"], "Midnight City")

    def test_equilibrium_detection_safety(self):
        # Must execute without throwing exceptions regardless of environment
        avail = config.is_equilibrium_available()
        self.assertIsInstance(avail, bool)

    def test_smart_dj_heuristic_intent_and_scoring(self):
        # Test intent parsing
        intent = smart_dj.parse_prompt_intent("90s intense hiit sprint workout")
        self.assertEqual(intent["archetype_key"], "hiit_peak")
        self.assertEqual(intent["decade_range"], (1990, 1999))
        self.assertIn("sprint", intent["keywords"])

        # Test track scoring
        track = {
            "title": "Breathe",
            "artist": "The Prodigy",
            "year": 1996,
            "duration_ms": 233000,
            "genres": json.dumps(["Electronic", "Breakbeat"]),
            "moods": json.dumps(["Aggressive", "Energetic"]),
            "user_rating": 10.0,
            "view_count": 50,
        }
        affinity, energy = smart_dj.calculate_track_scores(track, intent)
        self.assertGreater(affinity, 0.4)
        self.assertGreater(energy, 0.6)

    def test_living_readiness_is_none_or_complete(self):
        # Must execute cleanly whether or not readiness CSV files exist
        ctx = readiness.get_living_readiness()
        if ctx is not None:
            for key in ("readiness", "summary", "trained_today", "basis"):
                self.assertIn(key, ctx)

if __name__ == "__main__":
    unittest.main()
