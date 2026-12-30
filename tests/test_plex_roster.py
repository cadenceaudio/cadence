import unittest

from plex_roster import roster_victims


def pl(title, upd):
    return {"title": title, "updated_at": upd, "rating_key": title}


class TestRosterCap(unittest.TestCase):
    def test_continuous_never_recycled_or_counted(self):
        pls = [pl("[Cadence] - Continuous", 1)] + [pl(f"[Cadence Fit] - {i}", 10 + i) for i in range(8)]
        victims = [v["title"] for v in roster_victims(pls, 8)]
        self.assertEqual(victims, ["[Cadence Fit] - 0"])

    def test_under_limit_deletes_nothing(self):
        pls = [pl("[Cadence] - Continuous", 1)] + [pl(f"[Pulse AI] - {i}", i) for i in range(7)]
        self.assertEqual(roster_victims(pls, 8), [])


if __name__ == "__main__":
    unittest.main()
