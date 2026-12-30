"""
tests/test_sonic_path_bridge.py
Opt-in AudioMuse song-path bridges: setting gate, interior-track selection, genre/duration guards,
and fall-through to the standard similarity chain. AudioMuse and the library DB are mocked.
"""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from dj import sonic_bridge, sonic_path_bridge as spb

LIB = {
    10: {"rating_key": 10, "title": "Start", "artist": "A", "genres": '["Electronic"]', "duration_ms": 200000},
    20: {"rating_key": 20, "title": "End", "artist": "B", "genres": '["House"]', "duration_ms": 200000},
    11: {"rating_key": 11, "title": "Mid1", "artist": "C", "genres": '["Electronic","Ambient"]', "duration_ms": 200000},
    12: {"rating_key": 12, "title": "OffTheme", "artist": "D", "genres": '["Country"]', "duration_ms": 200000},
    13: {"rating_key": 13, "title": "Mid2", "artist": "E", "genres": '["House"]', "duration_ms": 210000},
    14: {"rating_key": 14, "title": "Skit", "artist": "F", "genres": '["House"]', "duration_ms": 30000},
}
PATH = [{"item_id": "10"}, {"item_id": "12"}, {"item_id": "14"}, {"item_id": "11"}, {"item_id": "13"}, {"item_id": "20"}]


def _run(path=PATH, budget=2, allowed=None, seen=None):
    with patch.object(spb.audiomuse_client, "find_sonic_path", return_value=path) as fp, \
         patch.object(spb.library_db, "get_track_by_rating_key", side_effect=lambda rk: LIB.get(int(rk))), \
         patch.object(spb.library_db, "canonical_track_signature", side_effect=lambda a, t: f"{a}|{t}"):
        out = spb.try_path_bridges(LIB[10], LIB[20], seen if seen is not None else set(), set(), allowed, budget)
    return out, fp


class TestPathBridges(unittest.TestCase):
    def test_keeps_on_theme_interior_tracks_in_order_and_drops_ends_skits_and_off_theme(self):
        out, fp = _run()
        self.assertEqual([b["rating_key"] for b in out], [11, 13])
        self.assertTrue(all(b["is_sonic_bridge"] and b["sonic_provider"] == "audiomuse" for b in out))
        self.assertEqual(fp.call_args.kwargs["max_steps"], 4)  # start + 2 interior + end

    def test_budget_limits_count_and_zero_budget_skips_the_call(self):
        out, _ = _run(budget=1)
        self.assertEqual([b["rating_key"] for b in out], [11])
        out, fp = _run(budget=0)
        self.assertEqual(out, [])
        fp.assert_not_called()

    def test_seen_tracks_are_skipped_and_marked_seen(self):
        seen = {11}
        out, _ = _run(seen=seen)
        self.assertEqual([b["rating_key"] for b in out], [13])
        self.assertIn(13, seen)

    def test_empty_path_or_error_returns_nothing(self):
        self.assertEqual(_run(path=[])[0], [])
        with patch.object(spb.audiomuse_client, "find_sonic_path", side_effect=RuntimeError("down")):
            self.assertEqual(spb.try_path_bridges(LIB[10], LIB[20], set(), set(), None, 2), [])


class TestMethodPerOrigin(unittest.TestCase):
    def _cfg(self, values):
        return lambda key, default="": values.get(key, default)

    def test_per_context_key_wins_and_unset_falls_back_to_global(self):
        values = {"SONIC_BRIDGE_METHOD": "similar", "DAILY_PULSE_BRIDGE_METHOD": "audiomuse_path"}
        with patch.object(spb.config, "get_config", side_effect=self._cfg(values)), \
             patch.object(spb.config, "AUDIOMUSE_ENABLED", True, create=True):
            self.assertTrue(spb.path_bridges_enabled("daily_pulse"))
            self.assertFalse(spb.path_bridges_enabled("manual_dj"))
            self.assertFalse(spb.path_bridges_enabled("cadence_fit"))  # unset -> global (similar)
        values = {"SONIC_BRIDGE_METHOD": "audiomuse_path", "CADENCE_FIT_BRIDGE_METHOD": "similar"}
        with patch.object(spb.config, "get_config", side_effect=self._cfg(values)), \
             patch.object(spb.config, "AUDIOMUSE_ENABLED", True, create=True):
            self.assertTrue(spb.path_bridges_enabled("manual_dj"))
            self.assertTrue(spb.path_bridges_enabled("daily_pulse"))  # unset -> global (path)
            self.assertFalse(spb.path_bridges_enabled("hevy"))  # per-context similar overrides global path

    def test_audiomuse_disabled_blocks_every_context(self):
        values = {"DAILY_PULSE_BRIDGE_METHOD": "audiomuse_path"}
        with patch.object(spb.config, "get_config", side_effect=self._cfg(values)), \
             patch.object(spb.config, "AUDIOMUSE_ENABLED", False, create=True):
            self.assertFalse(spb.path_bridges_enabled("daily_pulse"))


class TestMethodGate(unittest.TestCase):
    def test_needs_both_setting_and_audiomuse(self):
        with patch.object(spb.config, "get_config", return_value="audiomuse_path"), \
             patch.object(spb.config, "AUDIOMUSE_ENABLED", True, create=True):
            self.assertTrue(spb.path_bridges_enabled())
        with patch.object(spb.config, "get_config", return_value="audiomuse_path"), \
             patch.object(spb.config, "AUDIOMUSE_ENABLED", False, create=True):
            self.assertFalse(spb.path_bridges_enabled())
        with patch.object(spb.config, "get_config", return_value="similar"), \
             patch.object(spb.config, "AUDIOMUSE_ENABLED", True, create=True):
            self.assertFalse(spb.path_bridges_enabled())


class TestApplyUsesPath(unittest.TestCase):
    def _tracks(self):
        return [dict(LIB[10], phase="flow"), dict(LIB[20], phase="flow")]

    def test_path_bridges_inserted_between_the_two_tracks(self):
        fake = [{"rating_key": 11, "title": "Mid1", "artist": "C", "duration_ms": 200000, "is_sonic_bridge": True, "sonic_provider": "audiomuse"}]
        with patch.object(sonic_bridge, "PREFER_SONIC_ANALYSIS", True), \
             patch.object(sonic_bridge, "path_bridges_enabled", return_value=True), \
             patch.object(sonic_bridge, "transition_gap", return_value=5.0), \
             patch.object(sonic_bridge, "try_path_bridges", return_value=fake) as tp, \
             patch.object(sonic_bridge, "get_similar_tracks_with_provider") as sim:
            out, dur = sonic_bridge.apply_sonic_bridges(self._tracks(), 400000, 3_600_000, set(), set())
        self.assertEqual([t["rating_key"] for t in out], [10, 11, 20])
        self.assertEqual(dur, 600000)
        tp.assert_called_once()
        sim.assert_not_called()

    def test_falls_back_to_similarity_when_path_finds_nothing(self):
        with patch.object(sonic_bridge, "PREFER_SONIC_ANALYSIS", True), \
             patch.object(sonic_bridge, "path_bridges_enabled", return_value=True), \
             patch.object(sonic_bridge, "transition_gap", return_value=5.0), \
             patch.object(sonic_bridge, "try_path_bridges", return_value=[]), \
             patch.object(sonic_bridge, "get_similar_tracks_with_provider", return_value=([], "none")) as sim:
            sonic_bridge.apply_sonic_bridges(self._tracks(), 400000, 3_600_000, set(), set())
        sim.assert_called()


if __name__ == "__main__":
    unittest.main()
