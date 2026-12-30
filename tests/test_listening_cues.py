import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pulse import listening_cues as lc

NOW = datetime(2026, 11, 10, 7, 0).timestamp()
DAY = 86400.0


def plays(artist, n, age_days, source="external"):
    return [(artist, f"{artist}-{i}", NOW - age_days * DAY, source) for i in range(n)]


class ListeningCueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.object(lc, "CUES_FILE", Path(self.tmp.name) / "listening_cues.json")
        p.start()
        self.addCleanup(p.stop)

    def test_flat_14_day_window_keeps_all_within_14_days_drops_older(self):
        # 14-day flat window: plays within 14 days count fully; older plays (e.g. 15 days) dropped
        data = plays("Roosevelt", 10, 15.0) + plays("Chromatics", 6, 5.0, "local")
        ranked = [a for a, _, _ in lc.score_plays(data, NOW)]
        self.assertEqual(ranked, ["Chromatics"])

    def test_organic_plays_from_plex_and_external_count_alike(self):
        # Under Phase B ledger model, organic plays from local and external sources count alike
        data = plays("A", 4, 1.0, "local") + plays("B", 4, 1.0, "external")
        scores = {a: s for a, s, _ in lc.score_plays(data, NOW)}
        self.assertEqual(scores["A"], scores["B"])

    def test_single_track_replays_do_not_qualify(self):
        data = [("Solo", "same", NOW - 3600 * i, "local") for i in range(10)]
        self.assertEqual(lc.score_plays(data, NOW), [])

    def test_rotation_demotes_recent_cues(self):
        data = plays("Roosevelt", 8, 1.0, "local") + plays("Washed Out", 6, 1.0, "local")
        first = lc.momentum_artists(lambda *a: "false", object(), datetime.fromtimestamp(NOW), n=1, plays=data)
        self.assertEqual(first, ["Roosevelt"])
        second = lc.momentum_artists(lambda *a: "false", object(), datetime.fromtimestamp(NOW), n=1, plays=data)
        self.assertEqual(second, ["Washed Out"])

    def test_local_plays_drop_cadence_queued_tracks(self):
        hist = [{"rating_key": 1, "viewed_at": int(NOW - 3600)}, {"rating_key": 2, "viewed_at": int(NOW - 3600)}]
        rows = {1: {"artist": "Queued Artist"}, 2: {"artist": "Own Choice"}}
        out = lc.local_plays(NOW, history_fn=lambda since: hist, track_fn=rows.get, skip_keys={1})
        self.assertEqual([p[0] for p in out], ["Own Choice"])

    def test_falls_back_to_chart_when_no_plays(self):
        with mock.patch.object(lc, "chart_artists", return_value=["Chart Artist"]):
            self.assertEqual(lc.momentum_artists(lambda *a: "false", object(), datetime.fromtimestamp(NOW), plays=[]), ["Chart Artist"])


if __name__ == "__main__":
    unittest.main()
