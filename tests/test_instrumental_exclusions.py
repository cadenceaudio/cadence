#!/usr/bin/env python3
"""Tests for '(Instrumental)' title-variant and genre exclusions across pools, bridges, and Smart DJ."""
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(ROOT_DIR, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import library_db
import smart_dj
from dj import bass_curation, clap_seed, curation_methods, sonic_bridge, track_filters


class TestInstrumentalExclusions(unittest.TestCase):
    def test_is_instrumental_title_variants(self):
        for title in (
            "Circus (Instrumental)",
            "Push It (instrumental)",
            "Sexual Healing [Instrumental]",
            "I Need a Man (instrumental disco mix)",
            "Sorry (instrumental version)",
            "Track Name - Instrumental",
            "Track Name - Instrumental Edit",
        ):
            self.assertTrue(track_filters.is_instrumental_title(title), title)

        for title in (
            "Until The Morning",
            "Instrumental Breakdown",
            "My Instrumental Love",
            "Ladyfingers",
        ):
            self.assertFalse(track_filters.is_instrumental_title(title), title)

    def test_is_instrumental_excluded_title_and_genre_rules(self):
        karaoke = {"title": "Circus (Instrumental)", "genres": '["Dance-Pop", "Pop"]', "styles": "[]"}
        jazz = {"title": "Same Old Thing", "genres": '["R&B", "Instrumental Rock"]', "styles": '["Funk"]'}

        # Default: EXCLUDE_INSTRUMENTAL_VERSIONS=True drops title variant, keeps genuine instrumental genre
        with patch("dj.track_filters.exclude_instrumental_versions_enabled", return_value=True):
            self.assertTrue(track_filters.is_instrumental_excluded(karaoke, excluded_genres=[]))
            self.assertFalse(track_filters.is_instrumental_excluded(jazz, excluded_genres=[]))
            self.assertFalse(track_filters.is_instrumental_excluded(karaoke, allow_instrumental=True))

        # When 'instrumental' is in EXCLUDED_GENRES, both genre-tagged and title-tagged tracks drop
        # even if version toggle is off
        with patch("dj.track_filters.exclude_instrumental_versions_enabled", return_value=False):
            self.assertFalse(track_filters.is_instrumental_excluded(karaoke, excluded_genres=[]))
            self.assertTrue(track_filters.is_instrumental_excluded(karaoke, excluded_genres=["instrumental"]))
            self.assertTrue(track_filters.is_instrumental_excluded(jazz, excluded_genres=["instrumental"]))

    def test_candidate_pool_bass_clap_and_smart_dj_filter_instrumental_versions(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "instr.db")
            library_db.init_db(db_path)
            conn = library_db.get_connection(db_path)
            try:
                conn.executemany(
                    """
                    INSERT INTO tracks
                    (rating_key, title, artist, album, genres, moods, styles, lra_lu, loudness_lufs, user_rating, view_count, duration_ms)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (101, "Circus (Instrumental)", "Britney Spears", "Circus", '["Pop"]', '["Upbeat"]', '["Dance-Pop"]', 6.0, -10.0, 8.0, 5, 210000),
                        (102, "Angel", "Massive Attack", "Mezzanine", '["Electronic"]', '["Dark"]', '["Trip-Hop"]', 9.5, -12.0, 9.0, 8, 250000),
                        (103, "Ladyfingers", "Herb Alpert", "Whipped Cream", '["Jazz"]', '["Chill"]', '["Instrumental Pop"]', 8.0, -13.0, 8.0, 4, 170000),
                    ],
                )
                conn.commit()
            finally:
                conn.close()

            with patch.object(library_db, "get_active_db_path", return_value=db_path), \
                 patch.object(library_db, "get_config", side_effect=lambda k, d="": "true" if k == "EXCLUDE_INSTRUMENTAL_VERSIONS" else d), \
                 patch("dj.track_filters.exclude_instrumental_versions_enabled", return_value=True):
                pool = library_db.query_candidate_pool(keywords=[], genres=None, styles=None, pool_limit=50, db_path=db_path)
                rks = {r["rating_key"] for r in pool}
                self.assertNotIn(101, rks)
                self.assertIn(102, rks)
                self.assertIn(103, rks)

                steered, _ = curation_methods.enrich_and_steer_candidates(
                    [{"rating_key": 101, "title": "Circus (Instrumental)", "artist": "Britney Spears", "genres": '["Pop"]', "styles": '["Dance-Pop"]', "lra_lu": 6.0, "loudness_lufs": -10.0}],
                    method="bass_showcase",
                    db_path=db_path,
                )
                self.assertIn(102, {r["rating_key"] for r in steered})
                # SQLite injection skips 101; also verify direct steer_bass_showcase / query_bass_candidates skips 101
                direct_bass = bass_curation.query_bass_candidates(db_path=db_path)
                self.assertNotIn(101, {r["rating_key"] for r in direct_bass})
                self.assertIn(102, {r["rating_key"] for r in direct_bass})

                cands = []
                clap_seed.inject(
                    cands,
                    "Bass showcase morning",
                    search_fn=lambda q, limit=40: [
                        {"item_id": "101", "similarity": 0.9},
                        {"item_id": "102", "similarity": 0.8},
                    ],
                    track_fn=lambda k: library_db.get_track_by_rating_key(k, db_path=db_path),
                )
                self.assertEqual([c["rating_key"] for c in cands], [102])

            # With EXCLUDED_GENRES=instrumental, both 101 and 103 are filtered
            with patch.object(library_db, "get_active_db_path", return_value=db_path), \
                 patch.object(library_db, "get_config", side_effect=lambda k, d="": "instrumental" if k == "EXCLUDED_GENRES" else d), \
                 patch("dj.track_filters.exclude_instrumental_versions_enabled", return_value=False):
                pool_ex = library_db.query_candidate_pool(keywords=[], genres=None, styles=None, pool_limit=50, db_path=db_path)
                self.assertEqual({r["rating_key"] for r in pool_ex}, {102})

            # Bridge midpoint fallback respects instrumental title exclusion
            orig_get = library_db.get_track_by_rating_key
            with patch.object(library_db, "get_track_by_rating_key", side_effect=lambda k: orig_get(k, db_path=db_path)), \
                 patch("dj.track_filters.exclude_instrumental_versions_enabled", return_value=True):
                b = sonic_bridge.find_theme_guarded_local_bridge(
                    {"rating_key": 901, "loudness_lufs": -11.0},
                    {"rating_key": 902, "loudness_lufs": -12.0},
                    [101, 102],
                    set(),
                    set(),
                )
                self.assertIsNotNone(b)
                self.assertEqual(b["rating_key"], 102)

            # Smart DJ respects instrumental exclusion
            with patch.object(smart_dj, "get_config", side_effect=lambda k, d="": "instrumental" if k == "EXCLUDED_GENRES" else d), \
                 patch("dj.track_filters.exclude_instrumental_versions_enabled", return_value=True), \
                 patch("library_db.query_candidate_pool", return_value=[
                     {"rating_key": 101, "title": "Circus (Instrumental)", "artist": "Britney", "genres": '["Pop"]', "styles": "[]", "duration_ms": 210000, "user_rating": 8.0},
                     {"rating_key": 102, "title": "Angel", "artist": "Massive Attack", "genres": '["Electronic"]', "styles": '["Trip-Hop"]', "duration_ms": 250000, "user_rating": 9.0},
                     {"rating_key": 103, "title": "Ladyfingers", "artist": "Herb Alpert", "genres": '["Jazz"]', "styles": '["Instrumental Pop"]', "duration_ms": 170000, "user_rating": 8.0},
                 ]):
                res = smart_dj.generate_workout_playlist(15, prompt="Morning bass mix")
                self.assertEqual([t["rating_key"] for t in res["tracks"]], [102])


if __name__ == "__main__":
    unittest.main()
