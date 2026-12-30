"""
tests/test_staged_bridge_toggle.py
Review-window toggle that includes/excludes sonic bridges in a staged playlist, and the
genre-aware theme guard for bridge picks. Library lookups and bridge placement are mocked.
"""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from dj import bridge_gap
from state import bridge_toggle
from state.models import ModelCandidatePayload, StagedPlaylistEnvelope, StagedTrack


def _t(rk, lufs=None, bridge=False, dur=180000):
    return StagedTrack(rating_key=rk, title=f"T{rk}", artist=f"A{rk}", duration_ms=dur,
                       is_sonic_bridge=bridge, loudness_lufs=lufs)


def _env(tracks):
    cand = ModelCandidatePayload(model_id="m", provider="gemini", playlist_title="P", rationale="r", tracks=tracks)
    return StagedPlaylistEnvelope(candidate_a=cand, target_duration_minutes=10, origin="manual_dj")


class TestBridgeToggle(unittest.TestCase):
    def test_off_removes_bridges_and_recomputes_totals_and_deltas(self):
        env = _env([_t(1, -10.0), _t(2, -14.0, bridge=True), _t(3, -8.0)])
        out = bridge_toggle.set_bridges(env, include=False)
        cand = out.candidate_a
        self.assertEqual([t.rating_key for t in cand.tracks], [1, 3])
        self.assertEqual(cand.track_count, 2)
        self.assertEqual(cand.duration_minutes, 6.0)
        self.assertEqual([t.loudness_delta_db for t in cand.tracks], [None, 2.0])

    def test_on_places_bridges_once_and_is_idempotent(self):
        env = _env([_t(1), _t(3)])
        placed = [{"rating_key": 1, "title": "T1", "artist": "A1", "duration_ms": 180000},
                  {"rating_key": 2, "title": "B", "artist": "AB", "duration_ms": 200000, "is_sonic_bridge": True, "sonic_provider": "audiomuse"},
                  {"rating_key": 3, "title": "T3", "artist": "A3", "duration_ms": 180000}]
        with patch.object(bridge_toggle.library_db, "get_track_by_rating_key", return_value=None), \
             patch.object(bridge_toggle, "apply_sonic_bridges", return_value=(placed, 560000)) as ap:
            out = bridge_toggle.set_bridges(env, include=True)
            self.assertEqual([t.rating_key for t in out.candidate_a.tracks], [1, 2, 3])
            self.assertTrue(out.candidate_a.tracks[1].is_sonic_bridge)
            bridge_toggle.set_bridges(out, include=True)  # already has bridges: no second pass
            self.assertEqual(ap.call_count, 1)

    def test_on_never_uses_off_mode(self):
        with patch.object(bridge_toggle, "get_config", return_value="off"):
            self.assertEqual(bridge_toggle._bridge_mode("manual_dj"), "balanced")
            self.assertEqual(bridge_toggle._bridge_mode("cadence_fit"), "subtle")

    def test_missing_candidate_slot_is_a_noop(self):
        env = _env([_t(1)])
        self.assertIs(bridge_toggle.set_bridges(env, include=False, slot="B"), env)


class TestGenreGuard(unittest.TestCase):
    def test_shares_genre(self):
        self.assertTrue(bridge_gap.shares_genre({"genres": '["Electronic","Ambient"]'}, {"genres": "ambient, drone"}))
        self.assertFalse(bridge_gap.shares_genre({"genres": '["Rock"]'}, {"genres": '["Country"]'}))
        self.assertFalse(bridge_gap.shares_genre({}, {"genres": '["Rock"]'}))


class TestSlotSwapKeepsBridges(unittest.TestCase):
    def test_a_b_a_through_repository_keeps_both_candidates_bridges(self):
        import shutil
        import tempfile
        from state.repository import StateRepository
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        repo = StateRepository(state_dir=tmp)
        a = ModelCandidatePayload(model_id="a", provider="gemini", playlist_title="A", rationale="r",
                                  tracks=[_t(1), _t(2, bridge=True), _t(3)])
        b = ModelCandidatePayload(model_id="b", provider="anthropic", playlist_title="B", rationale="r",
                                  tracks=[_t(4), _t(5, bridge=True), _t(6, bridge=True), _t(7)])
        repo.save_staged_playlist(StagedPlaylistEnvelope(candidate_a=a, candidate_b=b, origin="manual_dj"))
        for slot in ("B", "A", "B", "A"):
            env = repo.set_active_slot(slot)
            self.assertEqual(env.active_slot, slot)
            self.assertEqual(sum(t.is_sonic_bridge for t in env.candidate_a.tracks), 1)
            self.assertEqual(sum(t.is_sonic_bridge for t in env.candidate_b.tracks), 2)


if __name__ == "__main__":
    unittest.main()
