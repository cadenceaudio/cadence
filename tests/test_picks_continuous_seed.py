#!/usr/bin/env python3
"""Tests for Cadence Picks 'Use in next Continuous run' queuing, injection, ranking, and consumption."""
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

try:
    import _hermetic
except ImportError:
    from tests import _hermetic

import genre_picks
import library_db
from dj import pool_plan, pool_rank
from pulse import orchestrator
from state.models import ModelCandidatePayload, StagedPlaylistEnvelope, StagedTrack
from web import actions as web_actions
from web import cli as web_cli


def setUpModule():
    _hermetic.offline_weather()


class TestPicksContinuousSeed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = os.path.join(cls.tmp.name, "lib.sqlite")
        cls.state = os.path.join(cls.tmp.name, "picks_state.json")
        library_db.init_db(cls.db)
        rows = []
        for i in range(60):
            rows.append({
                "rating_key": 2000 + i,
                "title": f"Gaze Song {i}",
                "artist": f"Dream Band {i % 12}",
                "album": f"Loveless {i // 6}",
                "year": 1991 + (i % 10),
                "duration_ms": 220_000,
                "genres": '["Rock"]',
                "styles": '["Shoegaze"]',
                "moods": '["Dreamy", "Atmospheric"]',
                "user_rating": 8.0 if i < 20 else 0.0,
                "view_count": 5,
            })
        rows.append({
            "rating_key": 2999,
            "title": "Low Rated Song",
            "artist": "Dream Band 0",
            "album": "Skip Album",
            "year": 1993,
            "duration_ms": 210_000,
            "genres": '["Rock"]',
            "styles": '["Shoegaze"]',
            "user_rating": 4.0,
        })
        rows.append({
            "rating_key": 2998,
            "title": "Holiday Track",
            "artist": "Dream Band 1",
            "album": "Winter",
            "year": 1995,
            "duration_ms": 200_000,
            "genres": '["Holiday", "Rock"]',
            "styles": '["Christmas", "Shoegaze"]',
            "user_rating": 8.0,
        })
        library_db.upsert_tracks_batch(rows, cls.db)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        if os.path.exists(self.state):
            os.remove(self.state)

    def test_state_set_peek_clear_consume(self):
        entry = genre_picks.set_next_continuous_seed(
            "Shoegaze", rating_keys=[2001, 2002], state_path=self.state, db_path=self.db
        )
        self.assertEqual(entry["genre"], "Shoegaze")
        self.assertEqual(entry["rating_keys"], ["2001", "2002"])
        self.assertEqual(genre_picks.peek_next_continuous_seed(self.state)["genre"], "Shoegaze")
        # Consume returns once and clears
        popped = genre_picks.consume_next_continuous_seed(self.state)
        self.assertEqual(popped["genre"], "Shoegaze")
        self.assertIsNone(genre_picks.peek_next_continuous_seed(self.state))
        self.assertIsNone(genre_picks.consume_next_continuous_seed(self.state))

        # Clear via empty string
        genre_picks.set_next_continuous_seed("Shoegaze", rating_keys=[2003], state_path=self.state, db_path=self.db)
        self.assertIsNone(genre_picks.set_next_continuous_seed("", state_path=self.state, db_path=self.db))
        self.assertIsNone(genre_picks.peek_next_continuous_seed(self.state))

    def test_resolves_keys_from_db_when_omitted(self):
        entry = genre_picks.set_next_continuous_seed("shoegaze", state_path=self.state, db_path=self.db)
        self.assertEqual(entry["genre"], "Shoegaze")
        self.assertGreater(len(entry["rating_keys"]), 10)

    def test_web_actions_and_cli(self):
        kind, argv, _ = web_actions.build("picks_prefs", {
            "next_continuous_genre": "Shoegaze",
            "next_continuous_keys": ["2001", "2002"],
        })
        self.assertEqual(kind, "write")
        self.assertTrue(argv[0].startswith("--picks-prefs-set="))
        _, clear_argv, _ = web_actions.build("picks_prefs", {"next_continuous_genre": ""})
        self.assertIn('"next_continuous_genre": null', clear_argv[0])

        with patch.object(genre_picks, "STATE_FILE", self.state), \
             patch.object(genre_picks, "DB_PATH", self.db):
            args = web_cli._parser().parse_args([
                '--picks-prefs-set={"next_continuous_genre": "Shoegaze", "next_continuous_keys": ["2001"]}'
            ])
            res = web_cli._picks(args)
            self.assertTrue(res["success"])
            self.assertEqual(res["next_continuous_genre"], "Shoegaze")
            g_args = web_cli._parser().parse_args(["--genre-picks", "--picks-count=5"])
            picks_res = web_cli._picks(g_args)
            self.assertTrue(picks_res["success"])
            self.assertEqual(picks_res["next_continuous_genre"], "Shoegaze")

    def test_inject_and_score_respects_exclusions(self):
        existing = [{"rating_key": 2001, "title": "Gaze Song 1", "artist": "Dream Band 1", "genres": '["Rock"]'}]
        merged, notes = pool_plan.inject_pick_seed_tracks(
            existing,
            [2001, 2002, 2003, 2999, 2998, 2004],
            "Shoegaze",
            exclude_keys={2003},
            exclude_signatures={library_db.canonical_track_signature("Dream Band 4", "Gaze Song 4").lower()},
            excluded_genres=["Christmas"],
            db_path=self.db,
        )
        by_key = {int(t["rating_key"]): t for t in merged}
        self.assertTrue(by_key[2001].get("is_pick_seed"))
        self.assertTrue(by_key[2002].get("is_pick_seed"))
        self.assertNotIn(2003, by_key)  # exclude_keys
        self.assertNotIn(2004, by_key)  # exclude_signatures
        self.assertNotIn(2999, by_key)  # sub-3-star rating (4.0)
        self.assertNotIn(2998, by_key)  # excluded genre Christmas
        self.assertEqual(len(notes), 1)

        prof = {"moods": set(), "soft_moods": set(), "boost_specific": set(), "boost_generic": set(), "energy": (None, None)}
        base_score = pool_rank.score_track({"title": "X", "artist": "A"}, prof)
        seed_score = pool_rank.score_track({"title": "X", "artist": "A", "is_pick_seed": True}, prof)
        self.assertAlmostEqual(seed_score - base_score, 4.0)

    def test_orchestrator_peeks_and_consumes_only_on_success(self):
        genre_picks.set_next_continuous_seed("Shoegaze", rating_keys=["2001", "2002"], state_path=self.state, db_path=self.db)
        with patch.object(genre_picks, "STATE_FILE", self.state):
            # Failed generation leaves seed intact
            with patch.object(orchestrator, "generate_dj_candidates", side_effect=RuntimeError("offline")):
                res = orchestrator.generate_daily_pulse(duration_minutes=60, dual_compare=False, push_immediately=False)
            self.assertFalse(res.get("success", True))
            self.assertIsNotNone(genre_picks.peek_next_continuous_seed(self.state))

            # Successful generation receives seed kwargs and consumes the queued seed
            cand = ModelCandidatePayload(
                model_id="gemini-3.5-flash", provider="gemini", playlist_title="T", rationale="r",
                tracks=[StagedTrack(rating_key=2001, title="Gaze Song 1", artist="Dream Band 1")],
                track_count=1, duration_minutes=3.0,
            )
            env = StagedPlaylistEnvelope(candidate_a=cand, origin="daily_pulse", prompt_used="p")
            with patch.object(orchestrator, "StateRepository", return_value=MagicMock()), \
                 patch.object(orchestrator, "generate_dj_candidates", return_value=env) as mock_gen:
                ok_res = orchestrator.generate_daily_pulse(duration_minutes=60, dual_compare=False, push_immediately=False)
            self.assertTrue(ok_res.get("success"))
            self.assertEqual(mock_gen.call_args.kwargs.get("seed_pool_genre"), "Shoegaze")
            self.assertEqual(mock_gen.call_args.kwargs.get("seed_pool_keys"), ["2001", "2002"])
            self.assertIsNone(genre_picks.peek_next_continuous_seed(self.state))


if __name__ == "__main__":
    unittest.main()
