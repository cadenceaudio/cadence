#!/usr/bin/env python3
"""
tests/test_responsiveness_phase2.py
Tests for Phase 2 responsiveness improvements:
1. --health CLI flag delivers live capabilities and health envelope.
2. 60-second health caching prevents redundant network pinging.
3. Generation progress atomic file updates and stale detection.
4. Parallel status execution with time budget.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import config
from dj.progress import write_generation_progress, read_generation_progress
from providers.music.base import BaseMusicProvider

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class DummyProvider(BaseMusicProvider):
    def __init__(self, pid: str):
        self._pid = pid
        self.health_call_count = 0

    @property
    def id(self) -> str:
        return self._pid

    @property
    def display_name(self) -> str:
        return f"Dummy {self._pid}"

    def is_configured(self) -> bool:
        return True

    def is_healthy(self) -> bool:
        self.health_call_count += 1
        return True

    def sync_library(self, force: bool = False):
        return {}

    def search_tracks(self, query: str, limit: int = 10):
        return []

    def get_playlists(self):
        return []

    def create_playlist(self, title: str, tracks, description: str = ""):
        return "pl_1"

    def delete_playlist(self, playlist_id: str, title: str = ""):
        return True


class TestResponsivenessPhase2(unittest.TestCase):
    def setUp(self):
        self._orig_env = dict(os.environ)
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.app_support = Path(self.tmp_dir.name)
        (self.app_support / "state").mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        self.tmp_dir.cleanup()
        os.environ.clear()
        os.environ.update(self._orig_env)

    def test_cli_health_flag_returns_valid_payload(self):
        cmd = [sys.executable, os.path.join(ROOT_DIR, "cli_actions.py"), "--health"]
        env = dict(os.environ)
        env["PYTHONPATH"] = os.path.join(ROOT_DIR, "src")
        env["CADENCE_ENV"] = "test"

        res = subprocess.run(
            cmd,
            cwd=ROOT_DIR,
            capture_output=True,
            text=True,
            env=env,
            timeout=15,
        )
        self.assertEqual(res.returncode, 0, f"Stderr: {res.stderr}")
        data = json.loads(res.stdout)
        self.assertTrue(data.get("success"))
        self.assertIn("healthy", data)
        self.assertIn("music", data)
        self.assertIn("biometrics", data)

    def test_provider_health_caching_60s(self):
        p = DummyProvider("test_prov")
        # First call calls is_healthy
        self.assertEqual(p.health_call_count, 0)
        c1 = p.get_capabilities()
        self.assertTrue(c1["healthy"])
        self.assertEqual(p.health_call_count, 1)

        # Second call immediately should use cache
        c2 = p.get_capabilities()
        self.assertTrue(c2["healthy"])
        self.assertEqual(p.health_call_count, 1)

        # Fresh health check bypasses cache
        c3 = p.get_capabilities(fresh_health=True)
        self.assertTrue(c3["healthy"])
        self.assertEqual(p.health_call_count, 2)

    def test_generation_progress_atomic_writer_and_reader(self):
        with patch.object(config, "APP_SUPPORT_STATE_DIR", str(self.app_support / "state")), \
             patch.object(config, "GENERATION_PROGRESS_FILE", str(self.app_support / "state" / "generation_progress.json")):
            write_generation_progress(
                active=True,
                stage_index=2,
                stage_title="AI DJ Curation Arc",
                progress_pct=65.0,
                message="Synthesizing...",
                duration_minutes=45,
                provider="gemini",
            )
            prog = read_generation_progress()
            self.assertIsNotNone(prog)
            self.assertTrue(prog["active"])
            self.assertEqual(prog["stage_index"], 2)
            self.assertEqual(prog["stage_title"], "AI DJ Curation Arc")
            self.assertEqual(prog["progress_pct"], 65.0)

            # Test completion update
            write_generation_progress(active=False, stage_index=4, progress_pct=100.0)
            prog2 = read_generation_progress()
            self.assertFalse(prog2["active"])
            self.assertEqual(prog2["stage_index"], 4)


if __name__ == "__main__":
    unittest.main()
