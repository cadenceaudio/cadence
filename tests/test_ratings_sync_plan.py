import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

import ratings_sync_plan as rp


class FakeMatcher:
    """Maps plex ratingKey -> nav song (file-path match in production)."""
    def __init__(self, table):
        self.table = table

    def match_plex_track(self, t):
        hit = self.table.get(str(t.get("ratingKey")))
        return (hit, "canonical_relative_path") if hit else (None, "none")


def plex(rk, title="Song", artist="Artist", rating=8.0):
    return {"ratingKey": rk, "title": title, "grandparentTitle": artist, "userRating": rating}


def nav(sid, stars, title="Song", artist="Artist", starred=False):
    return {"id": sid, "title": title, "artist": artist, "userRating": stars, "starred": starred}


def run(plex_rated, table, pairs=None, nav_rated=(), nav_starred=(), search=lambda t, a: None, nav_songs=None):
    songs = nav_songs if nav_songs is not None else list(table.values())
    return rp.build_plan(plex_rated, FakeMatcher(table), songs, nav_rated, nav_starred, pairs or {}, search)


class PlanTests(unittest.TestCase):
    def test_fill_and_in_sync_counts(self):
        table = {"1": nav("a", 0), "2": nav("b", 4), "3": nav("c", 4)}
        p = run([plex("1", rating=8), plex("2", rating=8), plex("3", rating=7)], table)
        self.assertEqual([x[0] for x in p["to_nav"]], ["a"])
        self.assertEqual((p["in_sync"], p["in_sync_approx"]), (2, 1))  # 3.5 stars held as 4 is approx

    def test_lowering_propagates_with_snapshot_and_second_run_is_idempotent(self):
        table = {"1": nav("a", 5)}
        p = run([plex("1", rating=4)], table, pairs={"1": {"nav_id": "a", "r10": 10.0}})
        self.assertEqual(p["to_nav"][0][:2], ("a", 4.0))
        table = {"1": nav("a", 2)}  # Navidrome now holds whole_stars(4)
        p2 = run([plex("1", rating=4)], table, pairs={"1": {"nav_id": "a", "r10": 4.0}})
        self.assertEqual((p2["to_nav"], p2["to_plex"]), ([], []))

    def test_clear_in_plex_clears_navidrome(self):
        table = {"9": nav("z", 3, title="Other")}
        pairs = {"1": {"nav_id": "a", "r10": 8.0}}
        songs = [nav("a", 4), nav("z", 3, title="Other")]
        p = run([plex("9", title="Other", rating=6)], table, pairs=pairs, nav_songs=songs)
        self.assertEqual([x[:2] for x in p["to_nav"]], [("a", 0.0)])

    def test_empty_plex_answer_never_clears_anything(self):
        pairs = {"1": {"nav_id": "a", "r10": 8.0}}
        p = run([], {}, pairs=pairs, nav_songs=[nav("a", 4)])
        self.assertEqual(p["to_nav"], [])

    def test_mass_clear_is_blocked(self):
        pairs = {str(i): {"nav_id": f"n{i}", "r10": 8.0} for i in range(100)}
        songs = [nav(f"n{i}", 4) for i in range(100)]
        p = run([plex("keep", rating=6)], {"keep": nav("k", 3)}, pairs=pairs, nav_songs=songs + [nav("k", 3)])
        self.assertEqual(p["to_nav"], [])
        self.assertEqual(p["clears_blocked"], 100)

    def test_first_run_conflict_writes_nothing(self):
        p = run([plex("1", title="Night Moves", rating=8)], {"1": nav("a", 3, title="Night Moves")})
        self.assertEqual((p["to_nav"], p["to_plex"], len(p["conflicts"])), ([], [], 1))

    def test_navidrome_only_rating_fills_plex_when_match_is_exact(self):
        s = nav("n1", 4, title="Wednesday Baby", artist="Midnight Sister")
        match = {"ratingKey": "77", "title": "Wednesday Baby", "grandparentTitle": "Midnight Sister", "userRating": 0}
        p = run([], {}, nav_rated=[s], search=lambda t, a: match, nav_songs=[s])
        self.assertEqual(p["to_plex"][0][:2], ("77", 8.0))

    def test_navidrome_only_wrong_version_is_ambiguous_not_written(self):
        s = nav("n1", 5, title="Levitating", artist="Dua Lipa")
        wrong = {"ratingKey": "5", "title": "Levitating (The Blessed Madonna Remix)", "grandparentTitle": "Dua Lipa", "userRating": 0}
        p = run([], {}, nav_rated=[s], search=lambda t, a: wrong, nav_songs=[s])
        self.assertEqual((p["to_plex"], p["ambiguous"]), ([], 1))

    def test_navidrome_clear_propagates_to_plex(self):
        p = run([plex("1", rating=8)], {"1": nav("a", 0)}, pairs={"1": {"nav_id": "a", "r10": 8.0}})
        self.assertEqual(p["to_plex"][0][:2], ("1", 0.0))


if __name__ == "__main__":
    unittest.main()
