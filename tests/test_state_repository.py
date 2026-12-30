import json
import os
import shutil
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from state.models import (
    SCHEMA_VERSION,
    StagedTrack,
    ModelCandidatePayload,
    JudgeEvaluation,
    StagedPlaylistEnvelope,
)
from state.repository import StateRepository

class TestStateRepository(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.repo = StateRepository(state_dir=self.test_dir)

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_legacy_v1_hydration_and_upgrade(self):
        v1_data = {
            "title": "[AI] 90s Grunge Peak",
            "routine_title": "Chest & Triceps",
            "prompt": "90s grunge workout",
            "curation_mode": "balanced",
            "target_duration_minutes": 45,
            "duration_minutes": 46.2,
            "track_count": 2,
            "model": "gemini-3.5-flash-lite",
            "rationale": "High-octane grunge energy arc.",
            "tracks": [
                {
                    "rating_key": 101,
                    "title": "Smells Like Teen Spirit",
                    "artist": "Nirvana",
                    "album": "Nevermind",
                    "duration_ms": 301000,
                    "phase": "peak",
                    "reason": "Iconic riff",
                },
                {
                    "rating_key": 102,
                    "title": "Man in the Box",
                    "artist": "Alice in Chains",
                    "album": "Facelift",
                    "duration_ms": 284000,
                    "phase": "peak",
                    "reason": "Grinding momentum",
                },
            ],
            "alternative": {
                "title": "[Pulse AI] Gritty Alternative Drive",
                "model": "gpt-4o-mini",
                "provider": "openai",
                "rationale": "Alternative perspective with deeper cuts.",
                "track_count": 1,
                "duration_minutes": 5.0,
                "tracks": [
                    {
                        "rating_key": 201,
                        "title": "Black Hole Sun",
                        "artist": "Soundgarden",
                        "album": "Superunknown",
                        "duration_ms": 318000,
                        "phase": "flow",
                    }
                ],
            },
            "comparison_summary": "• **Option A (Gemini)**: Fast and aggressive.\n• **Option B (ChatGPT)**: Slower, textured grunge.",
        }

        envelope = StagedPlaylistEnvelope.from_dict(v1_data)
        self.assertEqual(envelope.schema_version, SCHEMA_VERSION)
        self.assertEqual(envelope.active_slot, "A")
        self.assertEqual(envelope.candidate_a.model_id, "gemini-3.5-flash-lite")
        self.assertEqual(envelope.candidate_a.playlist_title, "[AI] 90s Grunge Peak")
        self.assertEqual(len(envelope.candidate_a.tracks), 2)

        self.assertIsNotNone(envelope.candidate_b)
        self.assertEqual(envelope.candidate_b.model_id, "gpt-4o-mini")
        self.assertEqual(len(envelope.candidate_b.tracks), 1)

        self.assertIsNotNone(envelope.judge_evaluation)
        self.assertIn("Option A (Gemini)", envelope.judge_evaluation.judge_rationale)

        # Verify wire output maintains legacy top-level keys
        wire = envelope.to_wire_dict()
        self.assertEqual(wire["title"], "[AI] 90s Grunge Peak")
        self.assertEqual(wire["model"], "gemini-3.5-flash-lite")
        self.assertEqual(wire["rationale"], "High-octane grunge energy arc.")
        self.assertEqual(wire["comparison_summary"], envelope.judge_evaluation.judge_rationale)
        self.assertIn("alternative", wire)
        self.assertEqual(wire["alternative"]["model"], "gpt-4o-mini")

    def test_ab_slot_swapping_preserves_both_rationales(self):
        cand_a = ModelCandidatePayload(
            model_id="gemini-3.5-flash-lite",
            provider="gemini",
            playlist_title="Gemini Set",
            rationale="Gemini distinct rationale A",
            tracks=[StagedTrack(rating_key=1, title="Song A", artist="Artist A", duration_ms=180000)],
        )
        cand_b = ModelCandidatePayload(
            model_id="gpt-4o-mini",
            provider="openai",
            playlist_title="ChatGPT Set",
            rationale="ChatGPT distinct rationale B",
            tracks=[StagedTrack(rating_key=2, title="Song B", artist="Artist B", duration_ms=210000)],
        )
        judge = JudgeEvaluation(
            judge_model="gemini",
            judge_rationale="Option A is punchy, Option B is cerebral.",
        )

        envelope = StagedPlaylistEnvelope(
            candidate_a=cand_a,
            candidate_b=cand_b,
            judge_evaluation=judge,
            active_slot="A",
        )

        # Save to repository
        self.repo.save_staged_playlist(envelope)

        # Slot A is active:
        loaded = self.repo.load_staged_playlist()
        self.assertEqual(loaded.active_slot, "A")
        wire_a = loaded.to_wire_dict()
        self.assertEqual(wire_a["title"], "Gemini Set")
        self.assertEqual(wire_a["rationale"], "Gemini distinct rationale A")
        self.assertEqual(wire_a["alternative"]["title"], "ChatGPT Set")
        self.assertEqual(wire_a["alternative"]["rationale"], "ChatGPT distinct rationale B")
        self.assertEqual(wire_a["comparison_summary"], "Option A is punchy, Option B is cerebral.")

        # Swap to Slot B:
        swapped = self.repo.swap_active_slot()
        self.assertEqual(swapped.active_slot, "B")
        wire_b = swapped.to_wire_dict()
        self.assertEqual(wire_b["title"], "ChatGPT Set")
        self.assertEqual(wire_b["rationale"], "ChatGPT distinct rationale B")
        self.assertEqual(wire_b["alternative"]["title"], "Gemini Set")
        self.assertEqual(wire_b["alternative"]["rationale"], "Gemini distinct rationale A")
        self.assertEqual(wire_b["comparison_summary"], "Option A is punchy, Option B is cerebral.")

        # Swap back to Slot A:
        swapped_back = self.repo.swap_active_slot()
        self.assertEqual(swapped_back.active_slot, "A")
        wire_back = swapped_back.to_wire_dict()
        self.assertEqual(wire_back["title"], "Gemini Set")
        self.assertEqual(wire_back["rationale"], "Gemini distinct rationale A")

        # Explicit set_active_slot to B:
        set_b = self.repo.set_active_slot("B")
        self.assertEqual(set_b.active_slot, "B")
        self.assertEqual(set_b.active_candidate.model_id, "gpt-4o-mini")

        # Idempotent set_active_slot to B again:
        set_b2 = self.repo.set_active_slot("B")
        self.assertEqual(set_b2.active_slot, "B")

        # Explicit set_active_slot back to A:
        set_a = self.repo.set_active_slot("A")
        self.assertEqual(set_a.active_slot, "A")
        self.assertEqual(set_a.active_candidate.model_id, "gemini-3.5-flash-lite")

    def test_atomic_file_concurrency_under_load(self):
        cand = ModelCandidatePayload(
            model_id="gemini",
            provider="gemini",
            playlist_title="Concurrent Test",
            rationale="Testing atomic writes",
            tracks=[StagedTrack(rating_key=i, title=f"Track {i}", artist="Artist", duration_ms=100000) for i in range(10)],
        )
        env = StagedPlaylistEnvelope(candidate_a=cand)

        def worker_write(val):
            self.repo.save_staged_playlist(env)
            loaded = self.repo.load_staged_playlist()
            self.assertIsNotNone(loaded)
            self.assertEqual(loaded.candidate_a.playlist_title, "Concurrent Test")
            return True

        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(worker_write, range(30)))
        self.assertTrue(all(results))

        # Clear staging
        cleared = self.repo.clear_staged_playlist()
        self.assertTrue(cleared)
        self.assertIsNone(self.repo.load_staged_playlist())

if __name__ == "__main__":
    unittest.main()
