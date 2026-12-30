"""
tests/test_sonic_bridge_gap.py
Bridge placement uses genre/mood/phase distance when loudness and energy data are missing,
and provider_scorecard shows the user's selected model.
"""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from dj import sonic_bridge
from dj.bridge_gap import transition_gap
from dj.providers import provider_scorecard


def _t(rk, genres, moods="[]", phase="flow"):
    return {"rating_key": rk, "title": f"T{rk}", "artist": f"A{rk}", "duration_ms": 200000,
            "genres": genres, "moods": moods, "phase": phase, "loudness_lufs": None, "is_sonic_bridge": False}


class TestTransitionGap(unittest.TestCase):
    def test_same_genre_is_small_and_different_genre_is_large(self):
        same = transition_gap(_t(1, '["Rock"]'), _t(2, '["Rock"]'))
        diff = transition_gap(_t(1, '["Rock"]'), _t(2, '["Ambient"]'), )
        self.assertLess(same, 1.0)
        self.assertGreaterEqual(diff, 3.0)

    def test_missing_tags_do_not_invent_a_gap(self):
        self.assertEqual(transition_gap(_t(1, ""), _t(2, "")), 0.0)

    def test_comma_and_json_formats_and_phase_change(self):
        self.assertEqual(transition_gap(_t(1, "Rock, Pop"), _t(2, '["rock","pop"]')), 0.0)
        self.assertEqual(transition_gap(_t(1, "Rock", phase="intro"), _t(2, "Rock", phase="flow")), 0.5)


class TestBridgesAtTargetDuration(unittest.TestCase):
    def _run(self, mode):
        staged = [_t(1, '["Rock"]'), _t(2, '["Ambient"]'), _t(3, '["Rock"]')]
        dur = sum(t["duration_ms"] for t in staged)  # already at target
        pool = {t["rating_key"]: {"rating_key": t["rating_key"], "title": "B", "artist": "BA", "duration_ms": 200000}
                for t in [{"rating_key": 90}, {"rating_key": 91}]}
        with patch.object(sonic_bridge, "get_similar_tracks_with_provider", return_value=([90, 91], "audiomuse")), \
                patch.object(sonic_bridge.library_db, "get_track_by_rating_key", side_effect=lambda rk: pool.get(rk)), \
                patch.object(sonic_bridge.library_db, "canonical_track_signature", side_effect=lambda a, t: f"{a}|{t}|{id(object())}"):
            out, _ = sonic_bridge.apply_sonic_bridges(
                staged, dur, dur, {1, 2, 3}, set(), allowed_candidate_keys={90, 91}, sonic_bridge_mode=mode
            )
        return sum(1 for t in out if t.get("is_sonic_bridge"))

    def test_wide_genre_gap_gets_a_bridge_even_without_loudness_data(self):
        self.assertGreaterEqual(self._run("balanced"), 1)

    def test_off_mode_inserts_nothing(self):
        self.assertEqual(self._run("off"), 0)


class TestScorecardSelectedModel(unittest.TestCase):
    def test_selected_model_overrides_static_default(self):
        rows = {r["provider"]: r for r in provider_scorecard({"models": []}, {}, {"anthropic": "claude-haiku-5-5"})}
        self.assertEqual(rows["anthropic"]["default_model"], "claude-haiku-5-5")
        self.assertEqual(rows["gemini"]["default_model"], "gemini-3.5-flash")


if __name__ == "__main__":
    unittest.main()
