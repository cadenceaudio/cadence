"""
tests/test_duration_backfill_fix.py
Tests verifying target duration fidelity across backfill_duration_gap,
finalize_staged_tracks, pick_guards alignment, and engine prompt calibration.
"""
from __future__ import annotations

import os
import unittest
from unittest.mock import patch

os.environ["CADENCE_ENV"] = "test"

from dj import backfill, candidates as cand_mod, engine, pick_guards, pool_rank


def _trk(
    rk: int,
    artist: str = "",
    title: str = "",
    duration_ms: int = 240_000,
    genres: str = '["Indie Rock"]',
    moods: str = '["Warm"]',
    phase: str = "flow",
) -> dict:
    return {
        "rating_key": rk,
        "artist": artist or f"Artist {rk}",
        "title": title or f"Track {rk}",
        "duration_ms": duration_ms,
        "genres": genres,
        "moods": moods,
        "phase": phase,
        "is_sonic_bridge": False,
        "user_rating": 8.0,
    }


class TestTargetDurationFidelity(unittest.TestCase):
    def test_backfill_triggers_in_88_to_96_percent_band_and_fills_to_target(self):
        # Simulate a 180m (3h) mix that came out at 168m (93.3%, previously ignored by 0.88 gate!)
        staged = [_trk(i, duration_ms=240_000) for i in range(1, 43)]  # 42 * 4m = 168m
        total_ms = sum(t["duration_ms"] for t in staged)
        target_ms = 180 * 60 * 1000
        pool = [_trk(100 + i, duration_ms=240_000) for i in range(20)]

        filled, final_ms = cand_mod.backfill_duration_gap(
            staged, total_ms, target_ms, 180, pool, set(), set(), {}, curation_mode="balanced"
        )
        # Must reach >= 179m (within 1 min of 180m target) instead of staying at 168m or stopping at 171m
        self.assertGreaterEqual(final_ms, 179 * 60 * 1000)
        self.assertGreaterEqual(len(filled), 45)

    def test_backfill_works_for_sub_60m_sessions(self):
        # 45m mix that landed at 36m (9 * 4m) must backfill up to >= 44m
        staged = [_trk(i, duration_ms=240_000) for i in range(1, 10)]
        total_ms = sum(t["duration_ms"] for t in staged)
        target_ms = 45 * 60 * 1000
        pool = [_trk(100 + i, duration_ms=240_000) for i in range(10)]

        filled, final_ms = cand_mod.backfill_duration_gap(
            staged, total_ms, target_ms, 45, pool, set(), set(), {}, curation_mode="balanced"
        )
        self.assertGreaterEqual(final_ms, int(target_ms * 0.98))
        self.assertEqual(len(filled), 12)

    def test_backfill_enforces_normalized_title_and_cooldown_and_duration_bounds(self):
        staged = [_trk(1, artist="Grace Jones", title="Private Life", duration_ms=240_000)]
        total_ms = 240_000
        target_ms = 30 * 60 * 1000
        pool = [
            _trk(10, artist="Grace Jones", title="Private Life (Long Version)", duration_ms=240_000),  # dup title
            _trk(11, artist="Cooled Artist", title="Cool 1", duration_ms=240_000),
            _trk(12, artist="Cooled Artist", title="Cool 2", duration_ms=240_000),  # exceeds cooldown cap 1
            _trk(13, artist="Shorty", title="Skit", duration_ms=45_000),  # < 90s
            *[_trk(20 + i, artist=f"Fresh {i}", title=f"Song {i}", duration_ms=240_000) for i in range(10)],
        ]

        filled, final_ms = cand_mod.backfill_duration_gap(
            staged, total_ms, target_ms, 30, pool, set(), set(), {},
            curation_mode="balanced", cooldown_artists={"cooled artist"},
        )
        rks = [t["rating_key"] for t in filled]
        self.assertNotIn(10, rks)
        self.assertNotIn(13, rks)
        self.assertEqual(sum(1 for t in filled if t["artist"] == "Cooled Artist"), 1)
        self.assertGreaterEqual(final_ms, 29 * 60 * 1000)

    def test_finalize_recovers_duration_when_post_bridge_drops_violating_bridge(self):
        # 40 tracks * 3.9m = 156m; bridge adds a duplicate-title track that post_bridge drops,
        # and backfill must still bring final mix to >= 179m using fallback ranked_pool if needed.
        staged = [_trk(i, duration_ms=234_000) for i in range(1, 41)]  # 40 * 3.9m = 156m
        total_ms = sum(t["duration_ms"] for t in staged)
        bad_bridge = _trk(999, artist="Artist 1", title="Track 1 (Remastered)", duration_ms=240_000)
        bad_bridge["is_sonic_bridge"] = True
        candidates = [_trk(200 + i, duration_ms=240_000) for i in range(3)]  # too short alone
        ranked_pool = candidates + [_trk(300 + i, duration_ms=240_000) for i in range(15)]

        with patch.object(backfill, "apply_sonic_bridges", return_value=(staged + [bad_bridge], total_ms + 240_000)):
            final_tracks, final_ms = backfill.finalize_staged_tracks(
                staged_tracks=staged,
                total_dur_ms=total_ms,
                candidates=candidates,
                ranked_pool=ranked_pool,
                target_prof={"moods": {"warm"}, "opposed": set()},
                coh=type("Coh", (), {"flow_plan": None})(),
                target_ms=180 * 60 * 1000,
                duration_minutes=180,
                hard_exclude_keys=set(),
                hard_exclude_sigs=set(),
                soft_cooldown_artists=set(),
                curation_mode="balanced",
                effective_bridge_mode="balanced",
                origin="daily_pulse",
            )
        self.assertNotIn(999, [t["rating_key"] for t in final_tracks])
        self.assertGreaterEqual(final_ms, 179 * 60 * 1000)

    def test_pick_guards_max_per_artist_aligns_with_guardrails(self):
        self.assertEqual(pick_guards.get_max_per_artist(45, "balanced"), 1)
        self.assertEqual(pick_guards.get_max_per_artist(120, "balanced"), 2)
        self.assertEqual(pick_guards.get_max_per_artist(180, "balanced"), 3)
        self.assertEqual(pick_guards.get_max_per_artist(180, "discovery"), 2)

    def test_style_family_repair_stays_inside_allowed_families_without_thrashing(self):
        # 5 tracks of Family A, 4 of Family B, 1 of Family C -> C violates 2-family budget.
        # Candidates have Family D (closer distance) and Family A (allowed). Must pick Family A!
        staged = (
            [_trk(i, genres='["Indie Rock"]') for i in range(1, 6)]
            + [_trk(10 + i, genres='["Electronic"]') for i in range(1, 5)]
            + [_trk(20, genres='["Jazz"]')]
        )
        cands = [
            _trk(30, genres='["Reggae"]', moods='["Warm"]'),      # wrong family
            _trk(31, genres='["Indie Rock"]', moods='["Warm"]'),  # allowed top-2 family
        ]
        repaired, _ = pick_guards.apply(staged, cands, {"moods": {"warm"}, "opposed": set()}, duration_minutes=60)
        self.assertEqual(repaired[-1]["rating_key"], 31)
        self.assertEqual(pick_guards.LAST_RUN["violations_by_guard"].get("style_family_budget"), 1)

    def test_engine_prompt_uses_pool_avg_duration_and_tighter_min_tracks(self):
        pool = [_trk(i, duration_ms=210_000) for i in range(1, 60)]  # 3.5m avg
        captured = {}

        def fake_gemini(models, payload, key, **kw):
            captured["query"] = payload["contents"][0]["parts"][0]["text"]
            return ({"playlist_title": "Test", "target_phases": [{"rating_key": i} for i in range(1, 50)]}, "gemini-3.5-flash")

        with patch("dj.engine.library_db.query_candidate_pool", return_value=pool), \
                patch("dj.engine.call_gemini_generate", side_effect=fake_gemini), \
                patch("dj.engine.get_config", side_effect=lambda k, d="": "fake-key" if k == "GEMINI_API_KEY" else d):
            env = engine.generate_dj_candidates("Evening chill flow", duration_minutes=180, api_key="fake-key", provider="gemini")

        # 180 / 3.5 = 51 expected tracks; min_tracks = round(51 * 0.94) = 48 (not 40!)
        self.assertIn("Between 48 and", captured["query"])
        self.assertGreaterEqual(env.candidate_a.duration_minutes, 178.0)


if __name__ == "__main__":
    unittest.main()
