#!/usr/bin/env python3
"""After-play scoring: exposure cutoff, insufficient exposure, skip vs play-through, decay. Plex history is mocked."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import library_db  # noqa: F401  (must import before pulse.outcomes' deps)
from pulse import outcomes as oc

PUSH = datetime(2026, 11, 8, 8, 0, tzinfo=timezone.utc)   # a Sunday morning
PUSH_TS = PUSH.timestamp()
KEYS = list(range(101, 111))                              # 10-track mix


def entry(**over):
    e = {
        "id": "pulse_1", "archetype": "Quiet Sanctuary", "timestamp": PUSH.isoformat(), "track_keys": KEYS,
        "pulse_context": {"daypart": "morning"},
        "baseline": {str(k): [0.0, 0, 0] for k in KEYS},
    }
    e.update(over)
    return e


def state(**per_key):
    base = {k: {"rating": 0.0, "skip_count": 0, "last_skipped_at": 0, "view_count": 1, "genres": ["folk"]} for k in KEYS}
    for k, patch_ in per_key.items():
        base[int(k[1:])].update(patch_)
    return base


def plays(*idx):
    return [{"rating_key": KEYS[i], "viewed_at": int(PUSH_TS) + 60 * (n + 1)} for n, i in enumerate(idx)]


class TestScoring(unittest.TestCase):
    def test_exposure_cutoff_ignores_tracks_after_furthest_reached(self):
        res = oc.score_push(entry(), plays(0, 1, 2, 3), state())
        self.assertEqual(res["status"], "scored")
        self.assertEqual(res["exposed"], 4)
        self.assertEqual(set(res["signals"]), {str(k) for k in KEYS[:4]})   # tracks 5-10 unexposed, not counted
        self.assertTrue(all(v == 1 for v in res["signals"].values()))

    def test_insufficient_exposure_contributes_nothing(self):
        res = oc.score_push(entry(), plays(0, 1), state())
        self.assertEqual(res["status"], "insufficient_exposure")
        with tempfile.TemporaryDirectory() as tmp, patch.object(oc, "OUTCOMES_FILE", Path(tmp) / "o.json"):
            oc.aggregate(entry(), res, state())
            self.assertEqual(oc.load_outcomes()["buckets"], {})
        self.assertEqual(oc.score_push(entry(), [], state())["status"], "insufficient_exposure")

    def test_plays_before_the_push_do_not_count(self):
        old = [{"rating_key": k, "viewed_at": int(PUSH_TS) - 5000} for k in KEYS[:5]]
        self.assertEqual(oc.score_push(entry(), old, state())["status"], "insufficient_exposure")

    def test_skip_play_through_and_rated_up(self):
        st = state(k103={"skip_count": 1}, k102={"rating": 10.0})
        res = oc.score_push(entry(), plays(0, 1, 3), st)   # track 103 skipped (no play), 104 played, 102 rated up
        s = res["signals"]
        self.assertEqual(s["101"], 1)      # played through
        self.assertEqual(s["102"], 2)      # rated up beats played
        self.assertEqual(s["103"], -1)     # started and skipped
        self.assertEqual(s["104"], 1)
        self.assertEqual(res["exposed"], 4)

    def test_skip_alone_counts_as_reached(self):
        st = state(k101={"skip_count": 1}, k102={"skip_count": 1}, k103={"skip_count": 1})
        res = oc.score_push(entry(), [], st)
        self.assertEqual(res["status"], "scored")
        self.assertEqual(sorted(res["signals"].values()), [-1, -1, -1])

    def test_gap_tracks_inside_exposed_range_score_zero(self):
        res = oc.score_push(entry(), plays(0, 4), state())    # reached track 5 -> 5 exposed, 3 unlogged
        self.assertEqual(res["exposed"], 5)
        self.assertEqual(sorted(res["signals"].values()), [0, 0, 0, 1, 1])


class TestPlexHistoryFixture(unittest.TestCase):
    """Fixture captured from a live Plex (/status/sessions/history/all), identifying fields only."""
    FIX = Path(__file__).parent / "fixtures" / "plex_history_sample.json"

    def test_parses_tracks_only_as_ints(self):
        payload = json.loads(self.FIX.read_text())
        rows = oc.parse_plex_history(payload)
        self.assertEqual(len(rows), len(payload["MediaContainer"]["Metadata"]) - 1)   # the movie is dropped
        self.assertTrue(all(isinstance(r["rating_key"], int) and isinstance(r["viewed_at"], int) for r in rows))
        self.assertNotIn(888, [r["rating_key"] for r in rows])

    def test_account_filter(self):
        payload = json.loads(self.FIX.read_text())
        self.assertEqual([r["rating_key"] for r in oc.parse_plex_history(payload, "2")], [999])
        self.assertNotIn(999, [r["rating_key"] for r in oc.parse_plex_history(payload, "1")])

    def test_fetch_uses_sorted_since_query_and_parses(self):
        captured = {}

        def fake(url, headers, **kw):
            captured["url"] = url
            return self.FIX.read_bytes(), "http://plex"
        with patch.object(oc.plex_client, "_send_resilient_request", fake), \
             patch.object(oc, "get_config", lambda k, d="": {"PLEX_URL": "http://plex:32400", "PLEX_TOKEN": "t"}.get(k, d)):
            rows = oc.fetch_plex_history(1793900000)
        self.assertIn("/status/sessions/history/all?sort=viewedAt:asc&viewedAt%3E=1793900000", captured["url"])
        self.assertEqual(len(rows), 6)


class TestAggregationAndUse(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(oc, "OUTCOMES_FILE", Path(self.tmp.name) / "pulse_outcomes.json")
        self.p.start()

    def tearDown(self):
        self.p.stop()
        self.tmp.cleanup()

    def _skippy_push(self, ts_offset=0.0):
        st = state(**{f"k{k}": {"skip_count": 1} for k in KEYS[:5]})
        res = oc.score_push(entry(), [], st)
        oc.aggregate(entry(), res, st, now=PUSH_TS + ts_offset)

    def test_written_atomically_and_buckets_keyed(self):
        self._skippy_push()
        raw = json.loads(oc.OUTCOMES_FILE.read_text())
        self.assertIn("arch|Quiet Sanctuary|morning|weekend", raw["buckets"])
        self.assertIn("genre|morning|weekend|folk", raw["buckets"])
        self.assertEqual([p.name for p in oc.OUTCOMES_FILE.parent.glob(".pulse_outcomes.*")], [])

    def test_learned_skip_note_and_downweight(self):
        for _ in range(3):
            self._skippy_push()
        fb = oc.load_feedback("morning", PUSH.replace(tzinfo=None), "Quiet Sanctuary", now=PUSH_TS)
        self.assertLess(fb["genres"]["folk"], -0.3)
        self.assertIn("folk", fb["downweight_genres"])
        self.assertTrue(any("skip folk" in n and "Weekend mornings" in n for n in fb["notes"]))
        self.assertEqual(oc.load_feedback("evening", PUSH.replace(tzinfo=None))["genres"], {})

    def test_decay_half_life_30_days(self):
        self._skippy_push()
        now0 = PUSH_TS
        s0 = oc._score(oc.load_outcomes()["buckets"]["genre|morning|weekend|folk"], now0)
        s30 = oc._score(oc.load_outcomes()["buckets"]["genre|morning|weekend|folk"], now0 + 30 * 86400)
        self.assertAlmostEqual(s30 / s0, 0.5, delta=0.02)   # mean is unchanged by decay; confidence halves
        self.assertAlmostEqual(oc._decay(30 * 86400), 0.5, places=6)
        # an old observation is outweighed by a fresh one
        self._skippy_push(ts_offset=0)
        st = state(**{f"k{k}": {} for k in KEYS})
        fresh = oc.score_push(entry(), plays(0, 1, 2, 3, 4), st)
        oc.aggregate(entry(), fresh, st, now=PUSH_TS + 120 * 86400)
        b = oc.load_outcomes()["buckets"]["genre|morning|weekend|folk"]
        self.assertGreater(b["sum"], 0)

    def test_nudge_is_capped_at_ten_percent(self):
        self.assertEqual(oc.nudge(2.0), 0.10)
        self.assertEqual(oc.nudge(-1.0), -0.10)
        self.assertAlmostEqual(oc.nudge(0.5), 0.05)

    def test_choose_archetype_defaults_to_classifier_and_allows_gentle_swap(self):
        from pulse.vibe_archetypes import VIBE_ARCHETYPES
        base = next(a for a in VIBE_ARCHETYPES if a.key == "quiet_sanctuary")
        alts = [a for a in VIBE_ARCHETYPES if a.category == base.category and a.key != base.key]
        when = PUSH.replace(tzinfo=None)
        self.assertIs(oc.choose_archetype(base, alts, "morning", when, now=PUSH_TS), base)   # no data: classifier wins
        b = {}
        oc._add(b, f"arch|{base.name}|morning|weekend", -3.0 * 50, 50.0, PUSH_TS)            # strongly disliked
        oc._add(b, f"arch|{alts[0].name}|morning|weekend", 2.0 * 50, 50.0, PUSH_TS)          # strongly liked
        oc.save_outcomes({"version": 1, "buckets": b})
        self.assertIs(oc.choose_archetype(base, alts, "morning", when, now=PUSH_TS), alts[0])
        # a mild dislike alone cannot beat the classifier's 5% prior edge by more than the 10% cap would allow
        oc.save_outcomes({"version": 1, "buckets": {f"arch|{base.name}|morning|weekend": {"sum": -0.2 * 50, "weight": 50.0, "t": PUSH_TS}}})
        self.assertIs(oc.choose_archetype(base, alts, "morning", when, now=PUSH_TS), base)

        # Untested base archetype (missing bucket) is never overridden by positive alternates
        oc.save_outcomes({"version": 1, "buckets": {f"arch|{alts[0].name}|morning|weekend": {"sum": 2.0 * 50, "weight": 50.0, "t": PUSH_TS}}})
        self.assertIs(oc.choose_archetype(base, alts, "morning", when, now=PUSH_TS), base)

    def test_anti_repeat_alternate_steps_away_from_recent_shift(self):
        from pulse import context as pulse_ctx
        from pulse.vibe_archetypes import get_vibe_archetype
        gh = get_vibe_archetype("golden_hour")
        ltr = get_vibe_archetype("low_tide_recovery")
        now_dt = datetime(2026, 12, 13, 13, 30)
        recent = [{"archetype": "Golden Hour", "timestamp": "2026-12-13T07:01:00"}]
        with patch.object(pulse_ctx, "get_daily_pulse_history", return_value=recent):
            stepped = pulse_ctx._anti_repeat_alternate(gh, "afternoon", now_dt)
            self.assertIsNotNone(stepped)
            self.assertNotEqual(stepped.key, "golden_hour")
            self.assertIsNone(pulse_ctx._anti_repeat_alternate(ltr, "afternoon", now_dt))

    def test_run_due_outcomes_scores_once_after_24h(self):
        from pulse import history
        hist_path = Path(self.tmp.name) / "hist.json"
        e = entry()
        hist_path.write_text(json.dumps([e]))
        calls = []
        with patch.object(history, "DAILY_PULSE_HISTORY_FILE", hist_path):
            hf = lambda since: calls.append(since) or plays(0, 1, 2, 3)
            self.assertEqual(oc.run_due_outcomes(now=PUSH_TS + 3600, history_fn=hf, state_fn=lambda k: state()), 0)   # too early
            self.assertEqual(oc.run_due_outcomes(now=PUSH_TS + 25 * 3600, history_fn=hf, state_fn=lambda k: state()), 1)
            self.assertEqual(oc.run_due_outcomes(now=PUSH_TS + 26 * 3600, history_fn=hf, state_fn=lambda k: state()), 0)  # once only
            saved = json.loads(hist_path.read_text())[0]
        self.assertEqual(saved["outcome"]["status"], "scored")
        self.assertEqual(len(calls), 1)
        self.assertIn("arch|Quiet Sanctuary|morning|weekend", oc.load_outcomes()["buckets"])


if __name__ == "__main__":
    unittest.main()
