"""
tests/test_dj_engine_pure.py
Unit tests verifying the in-memory purity and architectural invariants of src/dj/engine.py
and the backward-compatible src/ai_dj.py facade.
"""
import os
import sys
import shutil
import tempfile
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

import ai_dj
import dj
from dj.engine import generate_dj_candidates
from state.models import (
    JudgeEvaluation,
    ModelCandidatePayload,
    StagedPlaylistEnvelope,
    StagedTrack,
)
from state.repository import StateRepository

class TestDJEnginePure(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.pending_path = os.path.join(self.test_dir, "pending_playlist.json")
        self.history_path = os.path.join(self.test_dir, "ai_dj_history.json")
        self.ledger_path = os.path.join(self.test_dir, "ai_usage_ledger.json")

        self.orig_pending = ai_dj.PENDING_PLAYLIST_JSON if hasattr(ai_dj, "PENDING_PLAYLIST_JSON") else None
        self.orig_history = ai_dj.HISTORY_FILE
        self.orig_ledger = ai_dj.AI_USAGE_LEDGER_JSON

        ai_dj.HISTORY_FILE = self.history_path
        ai_dj.AI_USAGE_LEDGER_JSON = self.ledger_path

    def tearDown(self):
        ai_dj.HISTORY_FILE = self.orig_history
        ai_dj.AI_USAGE_LEDGER_JSON = self.orig_ledger
        shutil.rmtree(self.test_dir, ignore_errors=True)

    @patch("dj.engine.library_db.query_candidate_pool")
    @patch("dj.engine.call_gemini_generate")
    def test_pure_in_memory_generation_no_disk_writes(self, mock_gemini, mock_query):
        """Assert generate_dj_candidates returns StagedPlaylistEnvelope without touching disk."""
        mock_query.return_value = [
            {"rating_key": 101, "title": "Track One", "artist": "Artist A", "duration_ms": 200000, "genres": '["Rock"]', "moods": '["Energetic"]', "year": 2021},
            {"rating_key": 102, "title": "Track Two", "artist": "Artist B", "duration_ms": 220000, "genres": '["Rock"]', "moods": '["Driving"]', "year": 2022},
            {"rating_key": 103, "title": "Track Three", "artist": "Artist C", "duration_ms": 190000, "genres": '["Rock"]', "moods": '["Upbeat"]', "year": 2023},
        ]
        mock_gemini.return_value = ({
            "playlist_title": "[AI] Pure Engine Test",
            "dj_rationale": "High tempo pure test session.",
            "target_phases": [
                {"phase_name": "peak", "rating_key": 101, "reason": "Driving opener"},
                {"phase_name": "peak", "rating_key": 102, "reason": "Sustained momentum"},
                {"phase_name": "peak", "rating_key": 103, "reason": "Peak energy"},
            ]
        }, "gemini-3.5-flash")

        # Confirm pending file does not exist initially
        self.assertFalse(os.path.exists(self.pending_path))

        envelope = generate_dj_candidates(
            prompt="High energy rock workout",
            duration_minutes=10,
            api_key="fake-test-key",
            model="gemini-3.5-flash",
            provider="gemini",
            origin="unit_test",
        )

        # Assert returned object is a typed StagedPlaylistEnvelope
        self.assertIsInstance(envelope, StagedPlaylistEnvelope)
        self.assertEqual(envelope.origin, "unit_test")
        self.assertEqual(envelope.active_slot, "A")
        self.assertEqual(envelope.candidate_a.playlist_title, "[Continuum AI] - Pure Engine Test")
        self.assertEqual(len(envelope.candidate_a.tracks), 3)
        self.assertEqual(envelope.candidate_a.tracks[0].rating_key, 101)

        # INVARIANT: Engine must NEVER write to disk!
        self.assertFalse(os.path.exists(self.pending_path))

    @patch("dj.engine.library_db.query_candidate_pool")
    @patch("dj.engine.call_gemini_generate")
    @patch("dj.engine.call_openai_chat")
    @patch("dj.engine._generate_ab_comparison_summary")
    def test_dual_shootout_in_memory_population(self, mock_judge, mock_openai, mock_gemini, mock_query):
        """Assert dual mode populates candidate_a, candidate_b, and judge_evaluation in-memory."""
        mock_query.return_value = [
            {"rating_key": 201, "title": "Track Alpha", "artist": "Artist 1", "duration_ms": 180000, "genres": '["Electronic"]', "moods": '["Hypnotic"]'},
            {"rating_key": 202, "title": "Track Beta", "artist": "Artist 2", "duration_ms": 200000, "genres": '["Electronic"]', "moods": '["Focus"]'},
            {"rating_key": 203, "title": "Track Gamma", "artist": "Artist 3", "duration_ms": 210000, "genres": '["Electronic"]', "moods": '["Drive"]'},
        ]
        mock_gemini.return_value = ({
            "playlist_title": "[AI] Gemini Flow",
            "dj_rationale": "Deep melodic electronic flow.",
            "target_phases": [
                {"phase_name": "flow", "rating_key": 201, "reason": "Warm synth intro"},
                {"phase_name": "flow", "rating_key": 202, "reason": "Hypnotic groove"},
            ]
        }, "gemini-3.5-flash")

        mock_openai.return_value = ({
            "playlist_title": "[AI] ChatGPT Drive",
            "dj_rationale": "Rhythmic minimal drive.",
            "target_phases": [
                {"phase_name": "flow", "rating_key": 202, "reason": "Pumping bassline"},
                {"phase_name": "flow", "rating_key": 203, "reason": "Driving percussion"},
            ]
        }, "gpt-4o-mini")

        mock_judge.return_value = (
            "• **Option A (Gemini)**: Warmer melodic progression.\n\n"
            "• **Option B (ChatGPT)**: Minimal percussion focus.\n\n"
            "• **The Trade-off**: Melody vs. rhythmic drive."
        )

        with patch("dj.engine.get_config") as mock_cfg:
            def fake_config(key, default=None):
                if key == "OPENAI_API_KEY":
                    return "fake-openai-key"
                if key == "GEMINI_API_KEY":
                    return "fake-gemini-key"
                return default
            mock_cfg.side_effect = fake_config

            envelope = generate_dj_candidates(
                prompt="Deep electronic study flow",
                duration_minutes=15,
                api_key="fake-gemini-key",
                compare_dual=True,
            )

        self.assertIsInstance(envelope, StagedPlaylistEnvelope)
        self.assertIsNotNone(envelope.candidate_a)
        self.assertIsNotNone(envelope.candidate_b)
        self.assertIsNotNone(envelope.judge_evaluation)

        self.assertEqual(envelope.candidate_a.model_id, "gemini-3.5-flash")
        self.assertEqual(envelope.candidate_b.model_id, "gpt-4o-mini")
        self.assertIn("The Trade-off", envelope.judge_evaluation.judge_rationale)

        # Wire dict compatibility verification
        wire = envelope.to_wire_dict()
        self.assertEqual(wire["active_slot"], "A")
        self.assertIn("alternative", wire)
        self.assertEqual(wire["alternative"]["model"], "gpt-4o-mini")
        self.assertEqual(wire["comparison_summary"], envelope.judge_evaluation.judge_rationale)

    @patch("dj.engine.library_db.query_candidate_pool")
    @patch("dj.engine.call_gemini_generate")
    def test_facade_persistence_and_repo_integration(self, mock_gemini, mock_query):
        """Assert ai_dj.generate_ai_playlist persists via StateRepository atomically."""
        mock_query.return_value = [
            {"rating_key": 301, "title": "Song 1", "artist": "Band 1", "duration_ms": 180000, "genres": '["Indie"]', "moods": '["Chill"]'},
            {"rating_key": 302, "title": "Song 2", "artist": "Band 2", "duration_ms": 200000, "genres": '["Indie"]', "moods": '["Vibe"]'},
            {"rating_key": 303, "title": "Song 3", "artist": "Band 3", "duration_ms": 190000, "genres": '["Indie"]', "moods": '["Breeze"]'},
        ]
        mock_gemini.return_value = ({
            "playlist_title": "[AI] Indie Afternoon",
            "dj_rationale": "Breezy indie afternoon.",
            "target_phases": [
                {"phase_name": "flow", "rating_key": 301, "reason": "Acoustic strum"},
                {"phase_name": "flow", "rating_key": 302, "reason": "Warm vocal"},
            ]
        }, "gemini-3.5-flash")

        with patch("ai_dj.StateRepository") as mock_repo_cls:
            mock_repo_inst = MagicMock()
            mock_repo_cls.return_value = mock_repo_inst

            result = ai_dj.generate_ai_playlist(
                prompt="Sunny indie afternoon",
                duration_minutes=15,
                api_key="fake-gemini-key",
                provider="gemini",
            )

            self.assertTrue(result.get("success"))
            self.assertEqual(result.get("model"), "gemini-3.5-flash")
            self.assertEqual(len(result.get("tracks", [])), 2)
            # Verify StateRepository.save_staged_playlist was called with the envelope
            mock_repo_inst.save_staged_playlist.assert_called_once()
            saved_env = mock_repo_inst.save_staged_playlist.call_args[0][0]
            self.assertIsInstance(saved_env, StagedPlaylistEnvelope)

if __name__ == "__main__":
    unittest.main()
