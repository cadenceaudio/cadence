"""Hermetic unit tests for Tempo Flow, Camelot distance, DJ Beatmatch, and LLM-outage failover."""
from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import patch

import ai_dj
import config
from dj import beatmatch_local, engine, tempo_flow
import hevy_methods
import library_db
import library_db_streams


class TestTempoFlowAndFallback(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "cadence_test.sqlite")
        library_db.init_db(self.db_path)
        self.orig_hist = ai_dj.HISTORY_FILE
        self.orig_ledger = ai_dj.AI_USAGE_LEDGER_JSON
        ai_dj.HISTORY_FILE = os.path.join(self.tmp.name, "history.json")
        ai_dj.AI_USAGE_LEDGER_JSON = os.path.join(self.tmp.name, "ledger.json")
        self.p_act = patch("config.get_active_db_path", return_value=self.db_path)
        self.p_ldb = patch("library_db.get_active_db_path", return_value=self.db_path)
        self.p_act.start()
        self.p_ldb.start()

        # Seed a diverse beatmatchable catalog in SQLite
        seed_tracks = []
        cam_cycle = ["8A", "9A", "9B", "10A", "10B", "11A", "11B", "12A", "1A", "2A", "3A", "4A", "5A", "6A"]
        bpms = [110.0, 114.0, 118.0, 122.0, 124.0, 125.0, 125.0, 126.0, 127.0, 130.0, 134.0, 138.0, 142.0, 125.0]
        for idx in range(14):
            seed_tracks.append({
                "rating_key": 1000 + idx,
                "title": f"Pulse Track {idx + 1}",
                "artist": f"Synth Artist {idx + 1}",
                "album": "Night Drive",
                "duration_ms": 220000,
                "genres": '["Electronic", "Synthpop", "Dance"]',
                "moods": '["Energetic", "Driving"]',
                "styles": '["Synth-Pop", "House"]',
                "user_rating": 8.0 if idx % 3 == 0 else 0.0,
                "view_count": idx % 4,
                "loudness_lufs": -9.0 + (idx % 3) * 0.5,
                "bpm": bpms[idx],
                "bpm_source": "audiomuse",
            })
        library_db_streams.upsert_tracks_batch(seed_tracks, db_path=self.db_path)
        conn = library_db.get_connection(self.db_path)
        with conn:
            for idx, cam in enumerate(cam_cycle):
                conn.execute(
                    "UPDATE tracks SET camelot_key = ?, danceability = 0.78 WHERE rating_key = ?",
                    (cam, 1000 + idx),
                )
        conn.close()

    def tearDown(self):
        self.p_ldb.stop()
        self.p_act.stop()
        ai_dj.HISTORY_FILE = self.orig_hist
        ai_dj.AI_USAGE_LEDGER_JSON = self.orig_ledger
        self.tmp.cleanup()

    def test_octave_bpm_and_camelot_distances(self):
        self.assertAlmostEqual(tempo_flow.bpm_distance(70.0, 140.0), 0.0, places=4)
        self.assertAlmostEqual(tempo_flow.bpm_distance(125.0, 125.0), 0.0, places=4)
        self.assertGreater(tempo_flow.bpm_distance(120.0, 132.0), 0.4)
        self.assertEqual(tempo_flow.camelot_distance("8A", "8B"), 0.0)
        self.assertEqual(tempo_flow.camelot_distance("12A", "1A"), 0.0)
        self.assertEqual(tempo_flow.camelot_distance("8A", "10A"), 0.25)
        self.assertEqual(tempo_flow.camelot_distance("8A", "2B"), 1.0)

    def test_high_bpm_double_time_guard_and_coverage_gating(self):
        slow_trap = {"danceability": 0.38, "genres": "Indie Rock", "moods": "Melancholy, Dreamy"}
        hiphop_trap = {"danceability": 0.74, "genres": "Hip-Hop, Boom Bap", "moods": "Laid-Back"}
        true_dnb = {"danceability": 0.76, "genres": "Drum and Bass, Electronic", "moods": "Energetic, Driving"}
        self.assertFalse(tempo_flow.passes_high_bpm_guard(slow_trap, 155.0))
        self.assertFalse(tempo_flow.passes_high_bpm_guard(hiphop_trap, 155.0))
        self.assertTrue(tempo_flow.passes_high_bpm_guard(true_dnb, 155.0))

        self.assertEqual(tempo_flow.evaluate_pool_coverage([{"bpm": 124}, {"bpm": 125}, {"bpm": None}])["tier"], "full")
        self.assertEqual(tempo_flow.evaluate_pool_coverage([{"bpm": 124}, {"bpm": None}, {"bpm": None}])["tier"], "partial")
        fb = tempo_flow.evaluate_pool_coverage([{"bpm": None}, {"bpm": None}, {"bpm": None}, {"bpm": 120}])
        self.assertEqual(fb["tier"], "fallback")
        self.assertIn("< 30%", fb["notice"])

    def test_zero_llm_beatmatch_and_fit_curves(self):
        with patch("config.get_active_db_path", return_value=self.db_path), \
             patch("dj.tempo_flow.config.get_config", side_effect=lambda k, d="": {"TEMPO_ALIGN_MODE": "strict", "BPM_TARGET_PRESET": "club_120_128"}.get(k, d)):
            res = beatmatch_local.generate_deterministic_beatmatch(
                prompt="Electronic house club groove",
                duration_minutes=30,
                curation_method="beatmatch_local",
                persist_staged=False,
            )
        self.assertIsNotNone(res)
        self.assertTrue(res["success"])
        self.assertGreaterEqual(len(res["tracks"]), 6)
        artists = [t["artist"] for t in res["tracks"]]
        self.assertEqual(len(artists), len(set(artists)))
        self.assertTrue(all(t.get("bpm") is not None for t in res["tracks"]))

        # Fit pyramid_ramp should climb monotonically across BPMs when BPMs are present
        shuffled = [{"rating_key": i, "bpm": b, "acoustic_energy_score": 0.6, "phase": "peak"} for i, b in enumerate([134.0, 118.0, 142.0, 124.0, 114.0])]
        with patch("hevy_methods.tempo_flow.align_mode", return_value="auto"):
            paced = hevy_methods.apply_fit_pacing(shuffled, "pyramid_ramp")
        self.assertLessEqual(paced[0]["bpm"], paced[-1]["bpm"])

    def test_llm_outage_failover_no_keys_single_fail_and_dual_shootout(self):
        env_no_key_cfg = {"TEMPO_ALIGN_MODE": "auto", "BPM_TARGET_PRESET": "auto", "CURATION_METHOD": "adaptive"}

        # 1. No API keys configured under Auto mode on electronic prompt -> Beatmatch deterministic fallback
        with patch("dj.engine.GEMINI_API_KEY", ""), \
             patch("dj.engine.OPENAI_API_KEY", ""), \
             patch("dj.engine.get_config", side_effect=lambda k, d="": env_no_key_cfg.get(k, d)), \
             patch("dj.tempo_flow.config.get_config", side_effect=lambda k, d="": env_no_key_cfg.get(k, d)), \
             patch("dj.engine.load_dj_history", return_value={"recent_keys": set(), "recent_signatures": set(), "recent_artists": set()}), \
             patch("dj.engine.is_daily_usage_limit_reached", return_value=False), \
             patch("dj.engine.is_gemini_free_tier_available", return_value=(False, "no key")):
            env_no_key = engine.generate_dj_candidates(
                prompt="Upbeat electronic dance cardio",
                duration_minutes=25,
                curation_mode="balanced",
            )
        self.assertEqual(env_no_key.candidate_a.provider, "smart_local")
        self.assertGreaterEqual(len(env_no_key.candidate_a.tracks), 5)
        self.assertTrue(any(t.bpm is not None for t in env_no_key.candidate_a.tracks))

        # 2. Dual A/B shootout where BOTH LLM providers fail/return (None, None) -> deterministic failover
        env_dual_cfg = {
            **env_no_key_cfg,
            "ENABLE_GEMINI": "true", "ENABLE_OPENAI": "true",
            "GEMINI_API_KEY": "gk", "OPENAI_API_KEY": "ok",
        }
        with patch("dj.engine.GEMINI_API_KEY", "gk"), \
             patch("dj.engine.OPENAI_API_KEY", "ok"), \
             patch("dj.engine.get_config", side_effect=lambda k, d="": env_dual_cfg.get(k, d)), \
             patch("dj.tempo_flow.config.get_config", side_effect=lambda k, d="": env_dual_cfg.get(k, d)), \
             patch("dj.engine.load_dj_history", return_value={"recent_keys": set(), "recent_signatures": set(), "recent_artists": set()}), \
             patch("dj.engine.is_daily_usage_limit_reached", return_value=False), \
             patch("dj.engine.is_gemini_free_tier_available", return_value=(False, "exhausted")), \
             patch("dj.engine.call_gemini_generate", return_value=(None, None)), \
             patch("dj.engine.call_openai_chat", return_value=(None, None)):
            env_both_fail = engine.generate_dj_candidates(
                prompt="High energy synthpop dance mix",
                duration_minutes=25,
                curation_mode="balanced",
                compare_dual=True,
                provider="both",
            )
        self.assertEqual(env_both_fail.candidate_a.provider, "smart_local")
        self.assertGreaterEqual(len(env_both_fail.candidate_a.tracks), 5)
        self.assertIn("Fallback", env_both_fail.candidate_a.rationale)


if __name__ == "__main__":
    unittest.main()
