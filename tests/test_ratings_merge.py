import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

import ratings_merge as rm


class DecideTests(unittest.TestCase):
    def test_in_sync_exact_and_half_star_approx(self):
        self.assertEqual(rm.decide(8, 4, base=8)[0], rm.NONE)
        self.assertEqual(rm.decide(7, 4, base=7), (rm.NONE, 7.0, "in_sync"))  # Plex 3.5 held as 4 on Navidrome

    def test_first_run_fills_only_missing_side(self):
        self.assertEqual(rm.decide(8, 0)[:2], (rm.TO_NAV, 8.0))
        self.assertEqual(rm.decide(0, 3)[:2], (rm.TO_PLEX, 6.0))

    def test_first_run_real_difference_is_a_conflict_and_writes_nothing(self):
        self.assertEqual(rm.decide(8, 3)[0], rm.CONFLICT)  # Roosevelt - Night Moves style

    def test_lowering_in_plex_propagates(self):
        self.assertEqual(rm.decide(4, 5, base=10)[:2], (rm.TO_NAV, 4.0))

    def test_clearing_in_plex_propagates(self):
        self.assertEqual(rm.decide(0, 4, base=8)[:2], (rm.TO_NAV, 0.0))

    def test_lowering_and_clearing_in_navidrome_propagate(self):
        self.assertEqual(rm.decide(10, 3, base=10)[:2], (rm.TO_PLEX, 6.0))
        self.assertEqual(rm.decide(8, 0, base=8)[:2], (rm.TO_PLEX, 0.0))

    def test_half_star_base_does_not_flag_navidrome_as_changed(self):
        # base 7 (3.5 stars) is held as 4 on Navidrome; Plex raised to 10 -> only Plex changed
        self.assertEqual(rm.decide(10, 4, base=7)[:2], (rm.TO_NAV, 10.0))
        # Plex raised to 4.5 stars: 4 is still the nearest whole star, so nothing to write
        self.assertEqual(rm.decide(9, 4, base=7)[0], rm.NONE)

    def test_both_changed_newest_wins_else_plex(self):
        self.assertEqual(rm.decide(4, 5, base=8)[2], "both_changed_plex_wins")
        self.assertEqual(rm.decide(4, 5, base=8, plex_ts=100, nav_ts=200)[:2], (rm.TO_PLEX, 10.0))
        self.assertEqual(rm.decide(4, 5, base=8, plex_ts=300, nav_ts=200)[:2], (rm.TO_NAV, 4.0))

    def test_idempotent_after_applying_decision(self):
        action, value, _ = rm.decide(4, 5, base=10)
        self.assertEqual(action, rm.TO_NAV)
        # Navidrome now holds whole_stars(4)=2 and the snapshot is the agreed value
        self.assertEqual(rm.decide(value, 2, base=value)[0], rm.NONE)


class MatchGuardTests(unittest.TestCase):
    def nav(self, **k):
        return {"title": "Levitating", "artist": "Dua Lipa", "album": "Future Nostalgia", "duration": 203, **k}

    def plex(self, **k):
        return {"title": "Levitating", "grandparentTitle": "Dua Lipa", "parentTitle": "Future Nostalgia", "duration": 203000, **k}

    def test_exact_match_accepted_with_punctuation_and_case_noise(self):
        self.assertTrue(rm.accept_match(self.nav(), self.plex(title="LEVITATING!")))

    def test_real_world_wrong_versions_rejected(self):
        self.assertFalse(rm.accept_match(self.nav(), self.plex(title="Levitating (The Blessed Madonna Remix)")))
        self.assertFalse(rm.accept_match(self.nav(title="Lost in Music", artist="Sister Sledge"),
                                         self.plex(title="Lost in Music", grandparentTitle="Chic")))
        self.assertFalse(rm.accept_match(self.nav(title="Lady", artist="Chromatics"), self.plex(title="Lady (On Film)", grandparentTitle="Chromatics")))
        self.assertFalse(rm.accept_match(self.nav(title="Hung Up", artist="Madonna", duration=216),
                                         self.plex(title="Hung Up", grandparentTitle="Madonna", duration=400000)))

    def test_different_album_rejected_missing_album_tolerated(self):
        self.assertFalse(rm.accept_match(self.nav(album="Doctor Says"), self.plex()))
        self.assertTrue(rm.accept_match(self.nav(album=""), self.plex()))


class PairStoreTests(unittest.TestCase):
    def test_round_trip_and_corrupt_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "sub", "pairs.json")
            self.assertEqual(rm.load_pairs(p), {})
            rm.save_pairs(p, {"1": {"nav_id": "a", "r10": 8.0}})
            self.assertEqual(rm.load_pairs(p)["1"]["r10"], 8.0)
            with open(p, "w") as f:
                f.write("{not json")
            self.assertEqual(rm.load_pairs(p), {})


if __name__ == "__main__":
    unittest.main()
