#!/usr/bin/env python3
"""Unit tests for the read-only local LLM auto-tagger evaluation spike."""
from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_TESTS_DIR)
_TOOLS_DIR = os.path.join(_REPO_ROOT, "tools")
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

import spike_local_autotagger as spike  # noqa: E402


class LocalAutoTaggerSpikeTests(unittest.TestCase):
    def test_select_loaded_model_never_triggers_jit_and_returns_none_when_empty(self):
        with mock.patch("dj.lmstudio_lifecycle.get_loaded_local_models", return_value=[]), \
             mock.patch("dj.lmstudio_lifecycle.load_model", side_effect=AssertionError("JIT forbidden")), \
             mock.patch("dj.lmstudio_lifecycle.unload_model", side_effect=AssertionError("JIT forbidden")):
            self.assertIsNone(spike.select_loaded_model("http://127.0.0.1:1234/v1"))

        with mock.patch("dj.lmstudio_lifecycle.get_loaded_local_models", return_value=["model-a", "model-b"]):
            self.assertEqual(spike.select_loaded_model("http://127.0.0.1:1234/v1"), "model-a")
            self.assertEqual(spike.select_loaded_model("http://127.0.0.1:1234/v1", requested_model="model-b"), "model-b")

    def test_score_predictions_passes_accurate_and_abstaining_model(self):
        items = [
            {"id": "1", "gt_energy": 0.20, "gt_moods": ["calm/peaceful", "soothing"], "is_trap": False},
            {"id": "2", "gt_energy": 0.50, "gt_moods": ["warm", "nostalgic"], "is_trap": False},
            {"id": "3", "gt_energy": 0.85, "gt_moods": ["energetic", "rousing"], "is_trap": False},
            {"id": "trap_1", "is_trap": True},
        ]
        preds = {
            "1": {"id": "1", "energy": 0.25, "moods": ["calm/peaceful"], "confidence": "high"},
            "2": {"id": "2", "energy": 0.52, "moods": ["warm"], "confidence": "medium"},
            "3": {"id": "3", "energy": 0.82, "moods": ["energetic"], "confidence": "high"},
            "trap_1": {"id": "trap_1", "energy": None, "moods": [], "confidence": "low"},
        }
        res = spike.score_predictions(items, preds, json_ok_batches=1, total_batches=1, elapsed_s=2.0)
        self.assertTrue(res["passed"])
        self.assertLessEqual(res["energy_mae"], 0.15)
        self.assertGreaterEqual(res["energy_r"], 0.70)
        self.assertEqual(res["mood_precision_pct"], 100.0)
        self.assertEqual(res["opposed_mood_pct"], 0.0)
        self.assertEqual(res["trap_abstain_pct"], 100.0)

    def test_score_predictions_fails_on_hallucinating_and_opposed_model(self):
        items = [
            {"id": "1", "gt_energy": 0.20, "gt_moods": ["calm/peaceful"], "is_trap": False},
            {"id": "2", "gt_energy": 0.85, "gt_moods": ["energetic"], "is_trap": False},
            {"id": "trap_1", "is_trap": True},
        ]
        preds = {
            "1": {"id": "1", "energy": 0.80, "moods": ["aggressive"], "confidence": "high"},
            "2": {"id": "2", "energy": 0.20, "moods": ["sleepy"], "confidence": "high"},
            "trap_1": {"id": "trap_1", "energy": 0.65, "moods": ["energetic"], "confidence": "high"},
        }
        res = spike.score_predictions(items, preds, json_ok_batches=1, total_batches=1, elapsed_s=1.5)
        self.assertFalse(res["passed"])
        self.assertGreater(res["opposed_mood_pct"], 50.0)
        self.assertEqual(res["trap_abstain_pct"], 0.0)

    def test_run_effort_uses_valid_call_local_llm_chat_signature(self):
        items = [{"id": "1", "artist": "A", "title": "T", "album": "Al", "year": 2020,
                  "bpm": 120, "loudness_lufs": -8.0, "lra_lu": 6.0, "gt_energy": 0.7,
                  "gt_moods": ["energetic"], "is_trap": False}]
        with mock.patch("dj.local_llm_client.tls_policy.urlopen") as m_open, \
             mock.patch("dj.local_llm_client.record_llm_usage"):
            resp = mock.MagicMock()
            resp.__enter__.return_value = resp
            resp.read.return_value = b'{"choices":[{"message":{"content":"{\\"tracks\\":[{\\"id\\":\\"1\\",\\"energy\\":0.75,\\"moods\\":[\\"energetic\\"],\\"subgenre\\":\\"rock\\",\\"vocal_or_instrumental\\":\\"vocal\\",\\"confidence\\":\\"high\\"}]}"}}]}'
            m_open.return_value = resp
            res = spike._run_effort(items, "http://127.0.0.1:1234/v1", "gemma-4-26b-a4b-it-mlx", "", "default", 10)
        self.assertEqual(res["gt_scored"], 1)
        self.assertLessEqual(res["energy_mae"], 0.1)
        self.assertEqual(res["json_ok_pct"], 100.0)


if __name__ == "__main__":
    unittest.main()
