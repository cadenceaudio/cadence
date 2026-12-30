"""Bridge Method choices (Plex Sonic / AudioMuse / Both): routing, scoring and per-gap options. All mocked."""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from dj import bridge_source as bs

LIB = {
    1: {"rating_key": 1, "title": "Anchor", "artist": "A", "genres": '["House"]', "moods": '["Upbeat"]'},
    2: {"rating_key": 2, "title": "Next", "artist": "B", "genres": '["House"]', "moods": '["Upbeat"]'},
    10: {"rating_key": 10, "title": "PlexOnlyFar", "artist": "C", "genres": '["Country"]', "moods": '["Sad"]'},
    11: {"rating_key": 11, "title": "Both", "artist": "D", "genres": '["House"]', "moods": '["Upbeat"]'},
    12: {"rating_key": 12, "title": "MuseOnlyClose", "artist": "E", "genres": '["House"]', "moods": '["Upbeat"]'},
}


def _patched(plex, navi, method):
    return (
        patch.object(bs, "_plex_keys", return_value=plex),
        patch.object(bs, "_audiomuse_keys", return_value=navi),
        patch.object(bs.library_db, "get_track_by_rating_key", side_effect=lambda rk: LIB.get(int(rk))),
        patch.object(bs, "method_for_origin", return_value=method),
    )


class TestBridgeSource(unittest.TestCase):
    def run_with(self, plex, navi, method):
        ps = _patched(plex, navi, method)
        for p in ps:
            p.start()
            self.addCleanup(p.stop)
        return bs.similar_with_provider(LIB[1], LIB[2], "balanced", "manual_dj")

    def test_provider_mode_mapping(self):
        for method, mode in [("similar", "auto"), ("audiomuse_path", "auto"), ("plex_sonic", "plex"),
                             ("navidrome", "auto"), ("both", "both")]:
            with patch.object(bs, "method_for_origin", return_value=method):
                self.assertEqual(bs.provider_mode("x"), mode)

    def test_plex_only_ignores_audiomuse(self):
        keys, provider = self.run_with([10, 11], [12], "plex_sonic")
        self.assertEqual((keys, provider), ([10, 11], "plex"))

    def test_strict_mode_with_nothing_returns_none_not_other_backend(self):
        self.assertEqual(self.run_with([], [12], "plex_sonic"), ([], "none"))

    def test_both_ranks_agreement_and_smoothness_and_labels_each_pick(self):
        keys, provider = self.run_with([10, 11], [11, 12], "both")
        self.assertEqual(keys[-1], 10)                      # far, off-theme pick ranks last
        self.assertEqual(keys[0], 11)                       # both servers agree + on-theme
        self.assertEqual(provider, "plex+audiomuse")
        self.assertEqual(bs.provider_for(12, "x"), "audiomuse")
        self.assertEqual(bs.provider_for(10, "x"), "plex")
        self.assertEqual(bs.engine_label("plex+audiomuse"), "Plex + AudioMuse Agreement")

    def test_pop_options_flags_chosen_and_clears(self):
        self.run_with([10, 11], [11, 12], "both")
        opts = bs.pop_options(1, 12)
        self.assertEqual({o["rating_key"] for o in opts}, {10, 11, 12})
        self.assertEqual([o["rating_key"] for o in opts if o["chosen"]], [12])
        self.assertEqual(bs.pop_options(1, 12), [])

    def test_auto_delegates_to_existing_chain(self):
        ps = _patched([], [], "similar")
        for p in ps:
            p.start()
            self.addCleanup(p.stop)
        with patch("dj.sonic_bridge.get_similar_tracks_with_provider", return_value=([5], "audiomuse")) as chain:
            self.assertEqual(bs.similar_with_provider(LIB[1], LIB[2], "balanced", None), ([5], "audiomuse"))
        chain.assert_called_once()


if __name__ == "__main__":
    unittest.main()
