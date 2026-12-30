import json
import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from dj import progress as dj_progress  # noqa: E402
from web import companion_helpers, jobs  # noqa: E402


class LLMActivityProgressTests(unittest.TestCase):
    def setUp(self):
        path = dj_progress._llm_activity_path()
        if os.path.exists(path):
            os.remove(path)

    def test_write_and_read_llm_activity_preserves_started_at_and_expires_stale(self):
        dj_progress.write_llm_activity(
            True, kind="curation", label="AI Curation", provider="local",
            model="qwen/qwen3-next-80b", stage_index=1, stage_total=3,
            stage_title="Candidate Pool", progress_pct=20.0, message="Building pool",
            started_at=1000,
        )
        dj_progress.write_llm_activity(
            True, kind="curation", label="AI Curation", provider="local",
            model="qwen/qwen3-next-80b", stage_index=2, stage_total=3,
            stage_title="LLM Curation", progress_pct=65.0, message="Querying model",
        )
        act = dj_progress.read_llm_activity()
        self.assertIsNotNone(act)
        self.assertEqual(act["started_at"], 1000)
        self.assertEqual(act["stage_index"], 2)
        self.assertEqual(act["model"], "qwen/qwen3-next-80b")

        # Stale (> 300s) returns None
        path = dj_progress._llm_activity_path()
        with open(path, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
        raw["updated_at"] = int(time.time()) - 400
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(raw, fh)
        self.assertIsNone(dj_progress.read_llm_activity())

    def test_generation_and_benchmark_mirror_and_companion_and_web_jobs(self):
        dj_progress.write_benchmark_progress(
            True, stage_index=2, stage_title="LLM Curation",
            progress_pct=45.0, message="Sending 120 tracks", model="qwen3.8-27b",
        )
        comp = companion_helpers.read_progress("llm")
        self.assertTrue(comp["success"])
        self.assertEqual(comp["progress"]["kind"], "benchmark")
        self.assertEqual(comp["progress"]["model"], "qwen3.8-27b")

        with mock.patch.dict(jobs._jobs, {}, clear=True):
            rows = jobs.recent_jobs(limit=5)
        self.assertTrue(rows)
        self.assertEqual(rows[0]["id"], "host-llm-activity")
        self.assertEqual(rows[0]["status"], "running")
        self.assertIn("qwen3.8-27b", rows[0]["progress"]["phase"])

        dj_progress.write_generation_progress(
            False, stage_index=3, stage_title="Complete", progress_pct=100.0, message="Done", provider="gemini",
        )
        self.assertIsNone(dj_progress.read_llm_activity())
