import os
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from library_db import (
    canonical_track_signature,
    FITNESS_EXCLUSION_WORDS,
    query_candidate_pool,
    init_db,
    get_sync_watermark,
    update_sync_watermark,
    get_library_stats,
)

class TestLibraryDB(unittest.TestCase):
    def test_canonical_signature_normalization(self):
        # Case, punctuation, and edition stripping
        sig1 = canonical_track_signature("Washed Out", "New Theory")
        sig2 = canonical_track_signature("washed out", "New Theory (Remastered 2021)")
        sig3 = canonical_track_signature("Washed Out", "New Theory [Deluxe Version]")
        self.assertEqual(sig1, sig2)
        self.assertEqual(sig1, sig3)
        self.assertEqual(sig1, "washedout::newtheory")

        # Nine Inch Nails test
        sig_nin1 = canonical_track_signature("Nine Inch Nails", "the hand that feeds")
        sig_nin2 = canonical_track_signature("Nine Inch Nails", "The Hand That Feeds (Remaster)")
        sig_nin3 = canonical_track_signature("Nine Inch Nails", "The Hand That Feeds")
        self.assertEqual(sig_nin1, sig_nin2)
        self.assertEqual(sig_nin1, sig_nin3)
        self.assertEqual(sig_nin1, "nineinchnails::thehandthatfeeds")

        # Featured artists stripping
        sig_feat1 = canonical_track_signature("Jamie xx", "Loud Places (feat. Romy)")
        sig_feat2 = canonical_track_signature("Jamie xx", "Loud Places")
        self.assertEqual(sig_feat1, sig_feat2)

    def test_fitness_exclusion_words(self):
        # Crucial: workout mechanics must not leak into musical FTS searches
        for word in ["post", "op", "bridge", "extremity", "deload", "dumbbell", "gym"]:
            self.assertIn(word, FITNESS_EXCLUSION_WORDS)

    def test_query_candidate_pool_artist_capping_and_deduplication(self):
        with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as tf:
            db_path = tf.name

        try:
            init_db(db_path)
            conn = sqlite3.connect(db_path)
            # Insert 3 tracks by Artist A (including 2 duplicate editions of Song 1)
            tracks_to_insert = [
                (1, "Song 1", "Artist A", "Album 1", 200000, "[]", "[]", 0, 10, 0, 0, 0),
                (2, "Song 1 (Remastered)", "Artist A", "Album 1 Deluxe", 200000, "[]", "[]", 0, 10, 0, 0, 0),
                (3, "Song 2", "Artist A", "Album 1", 210000, "[]", "[]", 0, 9, 0, 0, 0),
                # 3 tracks by Artist B
                (6, "Song 5", "Artist B", "Album 2", 180000, "[]", "[]", 0, 5, 0, 0, 0),
                (7, "Song 6", "Artist B", "Album 2", 190000, "[]", "[]", 0, 4, 0, 0, 0),
                (8, "Song 7", "Artist B", "Album 2", 200000, "[]", "[]", 0, 3, 0, 0, 0),
            ]
            conn.executemany("""
                INSERT INTO tracks (
                    rating_key, title, artist, album, duration_ms, genres, moods,
                    user_rating, view_count, has_sonic, is_live, is_holiday
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """, tracks_to_insert)
            conn.commit()
            conn.close()

            pool = query_candidate_pool(pool_limit=10, max_per_artist_in_pool=2, db_path=db_path)
            artist_a_tracks = [t for t in pool if t["artist"] == "Artist A"]

            # Max 2 tracks per artist rule:
            self.assertEqual(len(artist_a_tracks), 2)

            # Duplicate song edition check: Song 1 should only appear once (never both editions)
            song_1_tracks = [t for t in pool if "Song 1" in t["title"]]
            self.assertEqual(len(song_1_tracks), 1)

            # Option A Hard Exclusion Test: Exclude Artist A
            pool_ex_artist = query_candidate_pool(
                pool_limit=10,
                exclude_artists=["Artist A"],
                db_path=db_path
            )
            # In a small library with 6 tracks, Artist A is strictly blocked unless backfill relaxation is required
            # Artist B should be present
            self.assertTrue(any(t["artist"] == "Artist B" for t in pool_ex_artist))

            # Option A Signature Exclusion Test: Exclude canonical signature for Song 1
            pool_ex_sig = query_candidate_pool(
                pool_limit=10,
                exclude_signatures=["artista::song1"],
                db_path=db_path
            )
            self.assertFalse(any("Song 1" in t["title"] for t in pool_ex_sig))

        finally:
            if os.path.exists(db_path):
                os.remove(db_path)

    def test_under_three_stars_exclusion(self):
        """Verify songs rated under 3 stars (< 6.0 in Plex 10-point scale) are strictly excluded."""
        with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as tf:
            db_path = tf.name

        try:
            init_db(db_path)
            conn = sqlite3.connect(db_path)
            tracks_to_insert = [
                # Under 3 stars (disallowed: 1 star=2.0, 2 stars=4.0, 2.5 stars=5.0)
                (1, "One Star Track", "Artist Low", "Album 1", 200000, "[]", "[]", 2.0, 10, 0, 0, 0),
                (2, "Two Star Track", "Artist Low", "Album 1", 200000, "[]", "[]", 4.0, 10, 0, 0, 0),
                (3, "Two Point Five Star Track", "Artist Low", "Album 1", 200000, "[]", "[]", 5.0, 10, 0, 0, 0),
                # 3 stars and above (allowed: unrated=0.0, 3 stars=6.0, 4 stars=8.0, 5 stars=10.0)
                (4, "Unrated Track", "Artist Good", "Album 2", 200000, "[]", "[]", 0.0, 5, 0, 0, 0),
                (5, "Three Star Track", "Artist Good", "Album 2", 200000, "[]", "[]", 6.0, 5, 0, 0, 0),
                (6, "Four Star Track", "Artist Good", "Album 2", 200000, "[]", "[]", 8.0, 5, 0, 0, 0),
                (7, "Five Star Track", "Artist Good", "Album 2", 200000, "[]", "[]", 10.0, 5, 0, 0, 0),
            ]
            conn.executemany("""
                INSERT INTO tracks (
                    rating_key, title, artist, album, duration_ms, genres, moods,
                    user_rating, view_count, has_sonic, is_live, is_holiday
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """, tracks_to_insert)
            conn.commit()
            conn.close()

            pool = query_candidate_pool(pool_limit=20, max_per_artist_in_pool=10, db_path=db_path)
            titles = [t["title"] for t in pool]

            # Under 3 stars must be completely absent
            self.assertNotIn("One Star Track", titles)
            self.assertNotIn("Two Star Track", titles)
            self.assertNotIn("Two Point Five Star Track", titles)

            # 3 stars and above (and unrated) must be present
            self.assertIn("Unrated Track", titles)
            self.assertIn("Three Star Track", titles)
            self.assertIn("Four Star Track", titles)
            self.assertIn("Five Star Track", titles)

        finally:
            if os.path.exists(db_path):
                os.remove(db_path)

    def test_sync_watermark_tracking(self):
        with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as tf:
            db_path = tf.name

        try:
            init_db(db_path)
            # Initial watermark should be 0
            w0 = get_sync_watermark("1", db_path=db_path)
            self.assertEqual(w0["last_sync_epoch"], 0)

            # Update watermark
            update_sync_watermark("1", 1700000000, is_full=True, total_tracks=500, db_path=db_path)
            w1 = get_sync_watermark("1", db_path=db_path)
            self.assertEqual(w1["last_sync_epoch"], 1700000000)
            self.assertEqual(w1["last_full_sync_epoch"], 1700000000)
            self.assertEqual(w1["total_tracks"], 500)

            # Incremental update watermark
            update_sync_watermark("1", 1700005000, is_full=False, total_tracks=15, db_path=db_path)
            w2 = get_sync_watermark("1", db_path=db_path)
            self.assertEqual(w2["last_sync_epoch"], 1700005000)
            self.assertEqual(w2["last_full_sync_epoch"], 1700000000) # Full sync preserved
            self.assertEqual(w2["total_tracks"], 15)
        finally:
            if os.path.exists(db_path):
                os.remove(db_path)

    def test_genre_exclusion_filter(self):
        with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as tf:
            db_path = tf.name

        try:
            init_db(db_path)
            conn = sqlite3.connect(db_path)
            tracks = [
                (10, "Country Roads", "John Denver", "Album C", 200000, '["Country", "Folk"]', "[]", 0, 5, 0, 0, 0),
                (11, "Electro Groove", "Daft Punk", "Album D", 200000, '["Electronic", "Dance"]', "[]", 0, 5, 0, 0, 0),
            ]
            conn.executemany("""
                INSERT INTO tracks (
                    rating_key, title, artist, album, duration_ms, genres, moods,
                    user_rating, view_count, has_sonic, is_live, is_holiday
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """, tracks)
            conn.commit()
            conn.close()

            with patch("library_db.get_config", return_value="country"):
                pool = query_candidate_pool(pool_limit=10, db_path=db_path)
                titles = [t["title"] for t in pool]
                self.assertNotIn("Country Roads", titles)
                self.assertIn("Electro Groove", titles)
        finally:
            if os.path.exists(db_path):
                os.remove(db_path)

    def test_library_stats_track_and_album_genre_coverage(self):
        with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as tf:
            db_path = tf.name

        try:
            init_db(db_path)
            conn = sqlite3.connect(db_path)
            # 4 tracks across 2 albums:
            # Album 1 has 2 tracks, both with genres
            # Album 2 has 2 tracks: 1 with genres, 1 without
            # Album 3 has 1 track: without genres
            tracks = [
                (1, "Track 1", "Artist 1", "Album 1", 200000, '["Electronic"]', '["Intimate"]', 0, 5, 1, 0, 0),
                (2, "Track 2", "Artist 1", "Album 1", 200000, '["Electronic", "Dance"]', '["Kinetic"]', 0, 5, 1, 0, 0),
                (3, "Track 3", "Artist 2", "Album 2", 200000, '["Pop"]', '[]', 0, 2, 0, 0, 0),
                (4, "Track 4", "Artist 2", "Album 2", 200000, '[]', '[]', 0, 0, 0, 0, 0),
                (5, "Track 5", "Artist 3", "Album 3", 200000, '[]', '[]', 0, 0, 0, 0, 0),
            ]
            conn.executemany("""
                INSERT INTO tracks (
                    rating_key, title, artist, album, duration_ms, genres, moods,
                    user_rating, view_count, has_sonic, is_live, is_holiday
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """, tracks)
            conn.commit()
            conn.close()

            stats = get_library_stats(db_path=db_path)
            self.assertEqual(stats["total_tracks"], 5)
            self.assertEqual(stats["total_albums"], 3)
            self.assertEqual(stats["total_artists"], 3)
            # Track genres: 3 out of 5 tracks (60.0%)
            self.assertEqual(stats["genre_tracks"], 3)
            self.assertEqual(stats["genre_coverage_pct"], 60.0)
            self.assertEqual(stats["track_genre_coverage_pct"], 60.0)
            # Album genres: Album 1 and Album 2 have genres -> 2 out of 3 albums (66.7%)
            self.assertEqual(stats["genre_albums"], 2)
            self.assertEqual(stats["album_genre_coverage_pct"], 66.7)
            # Moods: 2 tracks have moods -> 40.0%
            self.assertEqual(stats["mood_tracks"], 2)
            self.assertEqual(stats["mood_coverage_pct"], 40.0)
            self.assertEqual(stats["mood_albums"], 1)
            self.assertEqual(stats["album_mood_coverage_pct"], 33.3)
        finally:
            if os.path.exists(db_path):
                os.remove(db_path)

    def test_era_parsing_and_partial_source_resilience(self):
        from library_db import parse_era_from_keywords
        self.assertEqual(parse_era_from_keywords(["80s", "dark"]), (1980, 1989))
        self.assertEqual(parse_era_from_keywords(["nineties", "rock"]), (1990, 1999))
        self.assertEqual(parse_era_from_keywords(["2000s", "indie"]), (2000, 2009))
        self.assertIsNone(parse_era_from_keywords(["rock", "metal"]))

        with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as tf:
            db_path = tf.name
        try:
            init_db(db_path)
            conn = sqlite3.connect(db_path)
            # Insert tracks with partial metadata (e.g. no AudioMuse LUFS, no Navidrome moods)
            test_rows = [
                (1, "Song 80s A", "The Anchor", "Album 80s", 1983, 200000, '["Goth", "Rock"]', 8.0, 5, 0, 0),
                (2, "Song 80s B", "The Anchor", "Album 80s", 1985, 210000, '["Goth", "Post-Punk"]', 8.0, 5, 0, 0),
                (3, "Song 80s C", "The Anchor", "Album 80s", 1987, 220000, '["Goth"]', 8.0, 5, 0, 0),
                (4, "Song 90s D", "Other Artist", "Album 90s", 1994, 230000, '["Grunge"]', 7.0, 3, 0, 0),
            ]
            conn.executemany("""
                INSERT INTO tracks (
                    rating_key, title, artist, album, year, duration_ms, genres,
                    user_rating, view_count, is_live, is_holiday
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """, test_rows)
            conn.commit()
            conn.close()

            # Query with max_per_artist_in_pool=2 - Anchor should supply up to 2 tracks cleanly
            pool = query_candidate_pool(keywords=["80s", "goth"], pool_limit=10, max_per_artist_in_pool=2, db_path=db_path)
            anchor_tracks = [t for t in pool if t["artist"] == "The Anchor"]
            self.assertEqual(len(anchor_tracks), 2)
            for t in anchor_tracks:
                self.assertIn(t["year"], (1983, 1985, 1987))
        finally:
            if os.path.exists(db_path):
                os.remove(db_path)

    def test_get_library_taxonomy_and_baseline_fallback(self):
        from library_db import get_library_taxonomy
        tax = get_library_taxonomy()
        self.assertIn("genres", tax)
        self.assertIn("styles", tax)
        self.assertIn("moods", tax)
        self.assertIn("punk", tax["genres"])
        self.assertIn("post-punk", tax["styles"])
        self.assertIn("energetic", tax["moods"])

    def test_extract_musical_taxonomy_from_natural_language_prompt(self):
        from dj.candidates import extract_musical_taxonomy_from_prompt

        # Prompt 1: User's exact title-chaining puzzle prompt
        p1 = "can you create a clever playlist where each song relates to the preceding or next song, or both via title? limit to new wave and punk, post punk and indie rock"
        res1 = extract_musical_taxonomy_from_prompt(p1)
        self.assertTrue(res1["is_explicit_genre_bounded"])
        self.assertTrue(any("punk" in g for g in res1["genres"] + res1["styles"]))
        self.assertTrue(any("indie" in g for g in res1["genres"] + res1["styles"]))
        self.assertNotIn("can", res1["clean_keywords"])
        self.assertNotIn("clever", res1["clean_keywords"])
        self.assertNotIn("relates", res1["clean_keywords"])

        # Prompt 2: Fast tempo euro-dance prompt
        p2 = "Fast 90s euro-dance for cardio"
        res2 = extract_musical_taxonomy_from_prompt(p2)
        self.assertIsNotNone(res2["energy_min"])
        self.assertGreaterEqual(res2["energy_min"], 0.65)
        self.assertEqual(res2["era_range"], (1990, 1999))
        self.assertTrue(any("euro-dance" in s or "dance" in s for s in res2["styles"] + res2["genres"]))

        # Prompt 3: Chill R&B mood prompt
        p3 = "Late night chill R&B with smooth sensual vibes"
        res3 = extract_musical_taxonomy_from_prompt(p3)
        self.assertIsNotNone(res3["energy_max"])
        self.assertLessEqual(res3["energy_max"], 0.50)
        self.assertTrue(any("r&b" in g for g in res3["genres"]))
        self.assertTrue(any("smooth" in m or "sensual" in m or "relaxed" in m for m in res3["moods"]))

    def test_query_candidate_pool_strict_genre_and_energy_filtering(self):
        with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as tf:
            db_path = tf.name
        try:
            init_db(db_path)
            conn = sqlite3.connect(db_path)
            # Mixed catalog: 2 Punk, 2 Indie, 2 Disco, 2 EDM, 1 Low-rated Punk
            mixed_tracks = [
                (1, "Punk Anthem", "The Clashers", "Album 1", 1982, 180000, '["Punk", "Rock"]', '["Punk"]', '["Aggressive"]', 8.0, 10, 0, 0, 0.85),
                (2, "Post-Punk Wave", "Joy Divisioners", "Album 2", 1980, 210000, '["New Wave", "Post-Punk"]', '["Post-Punk"]', '["Dark"]', 7.5, 8, 0, 0, 0.75),
                (3, "Indie Hit", "The Strokesters", "Album 3", 2001, 190000, '["Alternative/Indie Rock", "Indie Rock"]', '["Indie Rock"]', '["Lively"]', 9.0, 15, 0, 0, 0.70),
                (4, "Disco Fever", "The Discoteers", "Album 4", 1978, 240000, '["Disco", "Dance"]', '["Disco"]', '["Joyous"]', 8.5, 12, 0, 0, 0.70),
                (5, "Club EDM Banger", "DJ Electric", "Album 5", 2018, 200000, '["Electronic", "EDM"]', '["Club/Dance"]', '["Energetic"]', 8.0, 5, 0, 0, 0.90),
                (6, "Bad Punk Song", "The Clashers", "Album 1", 1982, 120000, '["Punk"]', '["Punk"]', '["Rowdy"]', 4.0, 2, 0, 0, 0.80), # Rating 4.0 (< 6.0 floor)
            ]
            conn.executemany("""
                INSERT INTO tracks (
                    rating_key, title, artist, album, year, duration_ms, genres, styles, moods,
                    user_rating, view_count, is_live, is_holiday, acoustic_energy_score
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """, mixed_tracks)
            conn.commit()
            conn.close()

            # Query candidate pool with genres=['Punk', 'New Wave', 'Indie Rock']
            pool = query_candidate_pool(
                genres=["Punk", "New Wave", "Indie Rock"],
                styles=["Post-Punk"],
                pool_limit=10,
                db_path=db_path,
            )

            # Assert: Only valid Punk/New Wave/Indie tracks returned (Keys 1, 2, 3)
            returned_keys = {t["rating_key"] for t in pool}
            self.assertEqual(returned_keys, {1, 2, 3})
            self.assertNotIn(4, returned_keys, "Disco track leaked into candidate pool!")
            self.assertNotIn(5, returned_keys, "EDM track leaked into candidate pool!")
            self.assertNotIn(6, returned_keys, "Track below 3 stars (< 6.0 rating) leaked into pool!")
        finally:
            if os.path.exists(db_path):
                os.remove(db_path)

if __name__ == "__main__":
    unittest.main()
