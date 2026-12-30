"""Unit tests for shared mastering, rating, compilation, and skip-friction quality scoring."""
import os
import tempfile
import unittest

import library_db
import library_db_streams
from dj import pool_rank, track_quality


def setUpModule():
    try:
        import _hermetic
    except ImportError:
        from tests import _hermetic
    _hermetic.no_ip_geolocation()


class TestTrackQuality(unittest.TestCase):
    def test_minimal_dict_returns_zero(self):
        self.assertEqual(track_quality.quality_score({}), 0.0)
        self.assertEqual(track_quality.quality_score({"title": "Song", "artist": "Artist"}), 0.0)

    def test_lra_lufs_rating_and_compilation_ranking(self):
        prof = pool_rank.target_profile(
            {"archetype_key": "late_night_chill"},
            {"moods": ["nocturnal", "warm"], "boost_terms": []},
            artist_last_used={},
            cooldown_days=21,
            now=1_765_000_000,
        )
        audiophile = {
            "rating_key": 1,
            "artist": "Artist A",
            "album": "Studio Album",
            "moods": '["Nocturnal", "Warm"]',
            "lra_lu": 10.5,
            "loudness_lufs": -12.0,
            "user_rating": 9.0,
        }
        brickwalled_comp = {
            "rating_key": 2,
            "artist": "Artist B",
            "album": "Greatest Hits",
            "release_format": "Compilation",
            "moods": '["Nocturnal", "Warm"]',
            "lra_lu": 2.0,
            "loudness_lufs": -5.0,
            "user_rating": 0.0,
        }
        self.assertGreater(
            pool_rank.score_track(audiophile, prof),
            pool_rank.score_track(brickwalled_comp, prof) + 2.0,
        )

    def test_discovery_mode_halves_rating_bonus(self):
        trk = {"user_rating": 10.0}
        self.assertEqual(track_quality.quality_score(trk, curation_mode="balanced"), 0.70)
        self.assertEqual(track_quality.quality_score(trk, curation_mode="discovery"), 0.35)
        self.assertEqual(track_quality.quality_score(trk, curation_mode="deep_cuts"), 0.35)

    def test_high_energy_exempts_loud_lufs_penalty(self):
        hot = {"loudness_lufs": -5.2}
        self.assertEqual(track_quality.quality_score(hot, high_energy=False), -0.30)
        self.assertEqual(track_quality.quality_score(hot, high_energy=True), 0.0)

    def test_soft_skip_friction(self):
        self.assertEqual(track_quality.quality_score({"skip_count": 2, "view_count": 1}), -0.25)
        self.assertEqual(track_quality.quality_score({"skip_count": 2, "view_count": 4}), 0.0)

    def test_opposed_mood_still_beats_max_quality_bonus(self):
        prof = pool_rank.target_profile(
            {"archetype_key": "quiet_sanctuary"},
            {"moods": ["calm/peaceful"], "boost_terms": []},
            artist_last_used={},
            cooldown_days=21,
            now=1_765_000_000,
        )
        max_quality_opposed = {
            "rating_key": 10,
            "artist": "Metal Band",
            "album": "Studio",
            "moods": '["Aggressive"]',
            "lra_lu": 11.0,
            "loudness_lufs": -12.0,
            "user_rating": 10.0,
        }
        plain_matching = {
            "rating_key": 11,
            "artist": "Ambient Band",
            "album": "Studio",
            "moods": '["Calm/Peaceful"]',
        }
        self.assertGreater(
            pool_rank.score_track(plain_matching, prof),
            pool_rank.score_track(max_quality_opposed, prof),
        )

    def test_query_candidate_pool_tier1_surfaces_top_rated_high_lra(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "cand.db")
            library_db.init_db(db_path)
            rows = []
            # 120 Tier-1 tracks with decent plays, 0 rating, low LRA
            for i in range(120):
                rows.append({
                    "rating_key": 1000 + i,
                    "title": f"Unrated Track {i}",
                    "artist": f"Artist {i}",
                    "album": f"Album {i}",
                    "duration_ms": 200_000,
                    "genres": '["Indie"]',
                    "user_rating": 0.0,
                    "view_count": 6,
                    "organic_plays": 6,
                    "lra_lu": 3.0,
                })
            # 3 top-rated high-LRA gems in Tier 1
            for j in range(3):
                rows.append({
                    "rating_key": 9000 + j,
                    "title": f"Audiophile Gem {j}",
                    "artist": f"Gem Artist {j}",
                    "album": f"Gem Album {j}",
                    "duration_ms": 210_000,
                    "genres": '["Indie"]',
                    "user_rating": 10.0,
                    "view_count": 6,
                    "organic_plays": 6,
                    "lra_lu": 11.0,
                })
            library_db_streams.upsert_tracks_batch(rows, db_path=db_path)

            cands = library_db.query_candidate_pool(
                genres=["Indie"],
                pool_limit=40,
                db_path=db_path,
            )
            picked = {c["rating_key"] for c in cands}
            self.assertTrue({9000, 9001, 9002}.issubset(picked))


if __name__ == "__main__":
    unittest.main()
