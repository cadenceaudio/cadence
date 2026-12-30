"""tests/test_play_ledger.py
Unit tests for Phase B: play ledger, echo-resistant popularity, Last.fm deduplication,
and tier consumption.
"""
import math
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

import library_db
import play_ledger
import popularity
from dj import pool_rank
from pulse import listening_cues


class TestPlayLedgerAndPopularity(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.tmp_dir.name) / "test_cadence.sqlite")
        library_db.init_db(self.db_path)
        play_ledger.init_ledger_tables(library_db.get_connection(self.db_path))

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_play_weights_and_maturity_ramp(self):
        """Play weight must reflect origin (1.0 vs 0.25) and maturity ramp (0.2 -> 1.0)."""
        now = 1000000.0

        # 1. Under 14 days (age 5 days) -> maturity 0.2
        t_5d = now - (5 * 86400)
        self.assertAlmostEqual(popularity.play_weight("organic", t_5d, now=now), 0.2, places=4)
        self.assertAlmostEqual(popularity.play_weight("cadence", t_5d, now=now), 0.05, places=4)

        # 2. At 14 days -> maturity 0.2
        t_14d = now - (14 * 86400)
        self.assertAlmostEqual(popularity.play_weight("organic", t_14d, now=now), 0.2, places=4)

        # 3. Halfway between 14 and 90 days (52 days) -> maturity 0.6
        t_52d = now - (52 * 86400)
        self.assertAlmostEqual(popularity.play_weight("organic", t_52d, now=now), 0.6, places=4)
        self.assertAlmostEqual(popularity.play_weight("cadence", t_52d, now=now), 0.15, places=4)

        # 4. At 90 days or older -> maturity 1.0 (flat after)
        t_90d = now - (90 * 86400)
        t_200d = now - (200 * 86400)
        self.assertAlmostEqual(popularity.play_weight("organic", t_90d, now=now), 1.0, places=4)
        self.assertAlmostEqual(popularity.play_weight("organic", t_200d, now=now), 1.0, places=4)
        self.assertAlmostEqual(popularity.play_weight("cadence", t_90d, now=now), 0.25, places=4)

    def test_breadth_factor_dampens_single_track_loops(self):
        """Breadth factor must be 0.5 for 1 track, 0.75 for 2 tracks, and 1.0 for 3+ tracks."""
        self.assertEqual(popularity.breadth_factor(0), 0.0)
        self.assertEqual(popularity.breadth_factor(1), 0.5)
        self.assertEqual(popularity.breadth_factor(2), 0.75)
        self.assertEqual(popularity.breadth_factor(3), 1.0)
        self.assertEqual(popularity.breadth_factor(10), 1.0)

        # 10 plays on 1 looped track vs 10 plays across 3 tracks
        looped_artist_pop = popularity.artist_popularity([1.0] * 10, distinct_tracks=1)
        varied_artist_pop = popularity.artist_popularity([1.0] * 10, distinct_tracks=3)
        self.assertAlmostEqual(looped_artist_pop, math.log1p(10.0) * 0.5, places=4)
        self.assertAlmostEqual(varied_artist_pop, math.log1p(10.0) * 1.0, places=4)
        self.assertGreater(varied_artist_pop, looped_artist_pop)

    def test_cadence_push_lifecycle_and_origin_attribution(self):
        """Cadence push active window must attribute plays as cadence during window and organic outside."""
        pushed_at = 1000000
        active_until = 1086400

        conn = library_db.get_connection(self.db_path)
        play_ledger.record_cadence_push(
            tracks=[101, 102],
            origin="daily_pulse",
            playlist_title="Daily Pulse — Morning",
            pushed_at=pushed_at,
            active_until=active_until,
            db_path=self.db_path,
        )

        # Inside window -> Cadence origin
        self.assertTrue(play_ledger.is_cadence_origin(101, 1005000, conn))
        self.assertTrue(play_ledger.is_cadence_origin(102, 1080000, conn))

        # Outside window (after active_until or before pushed_at) -> Organic origin
        self.assertFalse(play_ledger.is_cadence_origin(101, 999999, conn))
        self.assertFalse(play_ledger.is_cadence_origin(101, 1086401, conn))

        # Unpushed track -> Organic origin
        self.assertFalse(play_ledger.is_cadence_origin(999, 1005000, conn))
        # Non-library track -> Organic origin
        self.assertFalse(play_ledger.is_cadence_origin(None, 1005000, conn))
        conn.close()

    def test_plex_history_ingestion_and_origin_tagging(self):
        """Plex history items in active push must be tagged cadence, others organic."""
        conn = library_db.get_connection(self.db_path)
        with conn:
            conn.execute(
                "INSERT INTO tracks (rating_key, title, artist, album, duration_ms) VALUES (201, 'Song A', 'Artist X', 'Album 1', 180000);"
            )
            conn.execute(
                "INSERT INTO tracks (rating_key, title, artist, album, duration_ms) VALUES (202, 'Song B', 'Artist Y', 'Album 2', 200000);"
            )
        conn.close()

        # Push track 201
        play_ledger.record_cadence_push([201], "daily_pulse", "Pulse", pushed_at=1000, active_until=2000, db_path=self.db_path)

        fake_history = [
            {"rating_key": 201, "viewed_at": 1500},  # Inside active window -> cadence
            {"rating_key": 201, "viewed_at": 3000},  # After active window -> organic
            {"rating_key": 202, "viewed_at": 1500},  # Not pushed -> organic
        ]

        inserted = play_ledger.sync_plex_history(since_epoch=500, db_path=self.db_path, fetch_fn=lambda _: fake_history)
        self.assertEqual(inserted, 3)

        conn = library_db.get_connection(self.db_path)
        events = conn.execute("SELECT track_id, played_at, origin FROM play_events ORDER BY played_at, track_id;").fetchall()
        conn.close()

        self.assertEqual(len(events), 3)
        self.assertEqual(events[0]["track_id"], 201)
        self.assertEqual(events[0]["origin"], "cadence")
        self.assertEqual(events[1]["track_id"], 202)
        self.assertEqual(events[1]["origin"], "organic")
        self.assertEqual(events[2]["track_id"], 201)
        self.assertEqual(events[2]["origin"], "organic")

    def test_lastfm_deduping_vs_plex_within_300s(self):
        """Last.fm scrobble within +-300s of Plex play must be deduped; independent scrobbles kept as organic."""
        conn = library_db.get_connection(self.db_path)
        with conn:
            conn.execute(
                "INSERT INTO tracks (rating_key, title, artist, album, duration_ms) VALUES (301, 'Echo Song', 'Echo Artist', 'Echo Album', 180000);"
            )
            # Existing Plex play at timestamp 10000
            conn.execute(
                "INSERT INTO play_events (track_id, artist, played_at, source, origin) VALUES (301, 'Echo Artist', 10000, 'plex', 'organic');"
            )
        conn.close()

        # Mock Last.fm client response
        fake_scrobbles = {
            "success": True,
            "data": {
                "recenttracks": {
                    "@attr": {"page": "1", "totalPages": "1"},
                    "track": [
                        # 1. Echo: exactly matches within 300s (played_at = 10120) -> should be dropped
                        {"name": "Echo Song", "artist": {"#text": "Echo Artist"}, "date": {"uts": "10120"}},
                        # 2. Non-echo: same track but hours later (played_at = 20000) -> should be inserted
                        {"name": "Echo Song", "artist": {"#text": "Echo Artist"}, "date": {"uts": "20000"}},
                        # 3. Non-library track (Apple Music listen) -> should be inserted with track_id = None
                        {"name": "External Track", "artist": {"#text": "External Artist"}, "date": {"uts": "20500"}},
                    ],
                }
            },
        }

        mock_lfm = MagicMock()
        mock_lfm._get_username.return_value = "tester"
        mock_lfm._get_api_key.return_value = "fake_key"
        mock_lfm._send_lastfm_request.return_value = fake_scrobbles

        inserted = play_ledger.sync_lastfm_history(db_path=self.db_path, client_mod=mock_lfm)
        self.assertEqual(inserted, 2)

        conn = library_db.get_connection(self.db_path)
        rows = conn.execute("SELECT track_id, artist, played_at, source, origin FROM play_events WHERE source = 'lastfm' ORDER BY played_at;").fetchall()
        conn.close()

        self.assertEqual(len(rows), 2)
        # First non-echo scrobble matched library track
        self.assertEqual(rows[0]["track_id"], 301)
        self.assertEqual(rows[0]["played_at"], 20000)
        self.assertEqual(rows[0]["origin"], "organic")

        # Second scrobble was external Apple Music track
        self.assertIsNone(rows[1]["track_id"])
        self.assertEqual(rows[1]["artist"], "External Artist")
        self.assertEqual(rows[1]["played_at"], 20500)
        self.assertEqual(rows[1]["origin"], "organic")

    def test_materialize_popularity_stops_echo_chamber_in_favorites(self):
        """Plays of Cadence playlists must NOT count as organic plays or promote track to Favorites."""
        conn = library_db.get_connection(self.db_path)
        with conn:
            # Track 401 has 10 total Plex views, but ALL 10 were Cadence picks!
            conn.execute(
                "INSERT INTO tracks (rating_key, title, artist, album, view_count, user_rating, skip_count) VALUES (401, 'Cadence Echo Song', 'Echo Artist', 'Album', 10, 0.0, 0);"
            )
            # Track 402 has 5 organic Plex views
            conn.execute(
                "INSERT INTO tracks (rating_key, title, artist, album, view_count, user_rating, skip_count) VALUES (402, 'Real Favorite Song', 'Organic Artist', 'Album', 5, 0.0, 0);"
            )
            # Track 403 has 0 Plex views, but 3 external Apple Music scrobbles
            conn.execute(
                "INSERT INTO tracks (rating_key, title, artist, album, view_count, user_rating, skip_count) VALUES (403, 'Apple Music Song', 'Apple Artist', 'Album', 0, 0.0, 0);"
            )

            # Record 10 Cadence plays for track 401 in play_events
            for i in range(10):
                conn.execute(
                    "INSERT INTO play_events (track_id, artist, played_at, source, origin) VALUES (401, 'Echo Artist', ?, 'plex', 'cadence');",
                    (1000 + i * 3600,),
                )
            # Record 3 external Last.fm organic scrobbles for track 403
            for i in range(3):
                conn.execute(
                    "INSERT INTO play_events (track_id, artist, played_at, source, origin) VALUES (403, 'Apple Artist', ?, 'lastfm', 'organic');",
                    (2000 + i * 3600,),
                )
        conn.close()

        # Materialize popularity
        popularity.materialize_popularity(db_path=self.db_path)

        conn = library_db.get_connection(self.db_path)
        t401 = conn.execute("SELECT view_count, organic_plays, artist_popularity FROM tracks WHERE rating_key = 401;").fetchone()
        t402 = conn.execute("SELECT view_count, organic_plays, artist_popularity FROM tracks WHERE rating_key = 402;").fetchone()
        t403 = conn.execute("SELECT view_count, organic_plays, artist_popularity FROM tracks WHERE rating_key = 403;").fetchone()
        conn.close()

        # Track 401: view_count is 10, but organic_plays is 0! (10 - 10 cadence plays)
        self.assertEqual(t401["view_count"], 10)
        self.assertEqual(t401["organic_plays"], 0)

        # Track 402: view_count is 5, organic_plays is 5 (organic prior)
        self.assertEqual(t402["view_count"], 5)
        self.assertEqual(t402["organic_plays"], 5)

        # Track 403: view_count is 0, but organic_plays is 3 from Apple Music scrobbles!
        self.assertEqual(t403["view_count"], 0)
        self.assertEqual(t403["organic_plays"], 3)

    def test_pool_rank_affinity_term_respects_curation_mode(self):
        """pool_rank.score_track must boost affinity in favorites mode and demote it in discovery mode."""
        high_aff_track = {"rating_key": 501, "artist": "Band", "affinity_score": 3.0}
        low_aff_track = {"rating_key": 502, "artist": "Band", "affinity_score": -2.0}

        prof_fav = {"familiarity_mode": "favorites"}
        prof_disc = {"familiarity_mode": "discovery"}

        # In favorites mode: high affinity gets positive boost (+1.0), low affinity negative
        score_fav_high = pool_rank.score_track(high_aff_track, prof_fav)
        score_fav_low = pool_rank.score_track(low_aff_track, prof_fav)
        self.assertGreater(score_fav_high, score_fav_low)

        # In discovery mode: high affinity is penalized (-1.0), low/unplayed rewarded
        score_disc_high = pool_rank.score_track(high_aff_track, prof_disc)
        score_disc_low = pool_rank.score_track(low_aff_track, prof_disc)
        self.assertLess(score_disc_high, score_disc_low)

    def test_listening_cues_14_day_flat_window_and_cadence_exclusion(self):
        """Listening cues must use a flat 14-day window and exclude Cadence-originated plays."""
        now = 1000000.0

        plays = [
            # Organic play 10 days ago (within 14 days) -> full weight 1.0
            ("Artist A", "rk:1", now - (10 * 86400), "local"),
            ("Artist A", "rk:2", now - (12 * 86400), "local"),
            # Organic play 16 days ago (outside 14-day flat window) -> dropped
            ("Artist B", "rk:3", now - (16 * 86400), "local"),
            ("Artist B", "rk:4", now - (17 * 86400), "local"),
        ]

        scored = listening_cues.score_plays(plays, now=now)
        artists = [a for a, _, _ in scored]
        self.assertIn("Artist A", artists)
        self.assertNotIn("Artist B", artists)

        # Cadence plays excluded from get_recent_organic_plays
        conn = library_db.get_connection(self.db_path)
        with conn:
            conn.execute(
                "INSERT INTO play_events (track_id, artist, played_at, source, origin) VALUES (601, 'Organic Artist', ?, 'plex', 'organic');",
                (int(now - 3600),),
            )
            conn.execute(
                "INSERT INTO play_events (track_id, artist, played_at, source, origin) VALUES (602, 'Cadence Artist', ?, 'plex', 'cadence');",
                (int(now - 3600),),
            )
        conn.close()

        recent = play_ledger.get_recent_organic_plays(now - 86400, db_path=self.db_path)
        recent_artists = [r["artist"] for r in recent]
        self.assertIn("Organic Artist", recent_artists)
        self.assertNotIn("Cadence Artist", recent_artists)

    def test_query_candidate_pool_uses_organic_plays_for_tiers(self):
        """query_candidate_pool must filter tiers on organic_plays rather than view_count."""
        import library_candidates
        conn = library_db.get_connection(self.db_path)
        with conn:
            # Track 701: view_count 10, but organic_plays 0 -> must NOT land in Tier 1 (Favorites)
            conn.execute(
                "INSERT INTO tracks (rating_key, title, artist, album, duration_ms, view_count, organic_plays, user_rating, skip_count) "
                "VALUES (701, 'Echo Pick', 'Artist 1', 'Album 1', 180000, 10, 0, 0.0, 0);"
            )
            # Track 702: view_count 5, organic_plays 5 -> lands in Tier 1
            conn.execute(
                "INSERT INTO tracks (rating_key, title, artist, album, duration_ms, view_count, organic_plays, user_rating, skip_count) "
                "VALUES (702, 'True Fav', 'Artist 2', 'Album 2', 180000, 5, 5, 8.0, 0);"
            )
        conn.close()

        # Query pool with only Tier 1 (Favorites) weighted 100%, limit 1
        pool = library_candidates.query_candidate_pool(
            pool_limit=1,
            tier_weights=(1.0, 0.0, 0.0, 0.0),
            db_path=self.db_path,
        )
        pool_rks = [t["rating_key"] for t in pool]
        self.assertIn(702, pool_rks)
        self.assertNotIn(701, pool_rks)


if __name__ == "__main__":
    unittest.main()
