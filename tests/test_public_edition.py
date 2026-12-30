"""Tests for CADENCE_PUBLIC_EDITION=1 gating, biometric LLM prompt scrubbing, and public export."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import config
from core import edition
from dj import prompts
from pulse import context as pulse_context
from pulse import signals


class PublicEditionTests(unittest.TestCase):
    def test_edition_flags(self):
        with mock.patch.dict(os.environ, {"CADENCE_PUBLIC_EDITION": "0", "CADENCE_NO_BIOMETRIC_LLM_PROMPTS": "0"}, clear=False):
            self.assertFalse(edition.is_public_edition())
            self.assertTrue(edition.allow_biometrics_in_llm_prompt())

        with mock.patch.dict(os.environ, {"CADENCE_PUBLIC_EDITION": "1"}, clear=False):
            self.assertTrue(edition.is_public_edition())
            self.assertFalse(edition.is_equilibrium_enabled())
            self.assertFalse(edition.allow_biometrics_in_llm_prompt())
            self.assertFalse(config.is_equilibrium_available())
            self.assertEqual(prompts.read_equilibrium_context(), "")

    def test_signals_summary_strips_biometrics_when_disabled(self):
        snapshot = [
            {"name": "readiness", "status": "fallback", "source": "oura", "value": {"readiness": "HIGH"}},
            {"name": "weather", "status": "live", "source": "open_meteo", "value": {"temp_f": 68}},
            {"name": "workout", "status": "live", "source": "oura", "value": {"minutes": 40}},
            {"name": "listening", "status": "live", "source": "plex"},
        ]
        summary = signals.format_signals_summary(snapshot, include_biometrics=False)
        self.assertNotIn("Oura", summary)
        self.assertNotIn("readiness", summary)
        self.assertIn("weather live", summary)
        self.assertIn("workout (recent training)", summary)

    def test_daily_pulse_prompt_excludes_biometrics_in_public_edition(self):
        mock_bio = {
            "available": True,
            "readiness": "RECOVERY",
            "low_sleep": True,
            "hrv_ms": 28,
            "hrv_ms_7d_avg": 55,
            "oura": {"readiness_score": 52},
        }
        mock_snapshot = [
            {"name": "readiness", "status": "live", "source": "oura", "value": mock_bio},
            {"name": "weather", "status": "live", "source": "open_meteo", "value": {"temp_f": 62, "condition": "Clear", "season": "Autumn"}},
            {"name": "workout", "status": "missing", "source": "none", "value": None},
            {"name": "listening", "status": "live", "source": "plex"},
        ]
        with mock.patch.dict(os.environ, {"CADENCE_PUBLIC_EDITION": "1"}, clear=False), \
             mock.patch.object(signals, "build_signal_snapshot", return_value=mock_snapshot), \
             mock.patch.object(pulse_context, "get_daily_pulse_history", return_value=[]), \
             mock.patch.object(pulse_context, "resolve_hook", side_effect=lambda _n, default: default):
            ctx = pulse_context.compose_daily_pulse_prompt(phase="Morning")
        # Local deterministic readiness_tier is still computed for pool filtering / archetype choice:
        self.assertEqual(ctx["readiness_tier"], "RECOVERY")
        # But the LLM prompt must contain zero biometric/wearable text:
        prompt_low = ctx["prompt"].lower()
        for forbidden in ("oura", "hrv", "rhr", "sleep", "readiness", "autonomic", "energy target"):
            self.assertNotIn(forbidden, prompt_low, f"Prompt leaked '{forbidden}': {ctx['prompt']}")

    def test_export_public_excludes_equilibrium_and_passes_hygiene(self):
        script = Path(config.PROJECT_DIR) / "scripts" / "export_public.sh"
        if not script.exists():
            self.skipTest("export_public.sh is maintainer-only")
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "pub"
            proc = subprocess.run(
                ["bash", str(script), "--out", str(out_dir)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            for excluded in (
                "src/equilibrium_bridge.py",
                "src/equilibrium_bridge_lan.py",
                "mac_companion/Sources/Cadence/Settings/EquilibriumBridgeCard.swift",
                ".publicignore",
                "scripts/export_public.sh",
                "docs/REMOTE_WEB_BLUEPRINT.md",
                "docs/onesheet",
                ".agents",
                ".claude",
                "docs/" + "agent_" + "reference",
            ):
                self.assertFalse((out_dir / excluded).exists(), f"Excluded path leaked: {excluded}")
            self.assertTrue((out_dir / "src" / "core" / "edition.py").exists())
            self.assertTrue((out_dir / "LICENSE").exists())
            self.assertIn("GNU GENERAL PUBLIC LICENSE", (out_dir / "LICENSE").read_text(encoding="utf-8"))
            self.assertTrue((out_dir / "SECURITY.md").exists())
            readme = (out_dir / "README.md").read_text(encoding="utf-8")
            self.assertIn("Open-Meteo", readme)
            self.assertIn("Non-Affiliation", readme)
            self.assertNotIn("NEXT_STEPS_AND_ROADMAP.md", readme)
            gi = (out_dir / ".gitignore").read_text(encoding="utf-8")
            for leaked in ("agent_" + "reference", "argon_" + "prompt", "EQUILIBRIUM", "AGENTS" + ".md"):
                self.assertNotIn(leaked, gi)


if __name__ == "__main__":
    unittest.main()
