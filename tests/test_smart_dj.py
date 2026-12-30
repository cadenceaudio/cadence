import os
import sys
import unittest
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from smart_dj import format_playlist_summary

class TestSmartDJ(unittest.TestCase):
    def test_format_playlist_summary_with_routine_and_health(self):
        base = "Steady-state progressive arc designed for a strength routine."
        prompt = "[Gym] Upper Body & Core (45m)"
        bio = {
            "available": True,
            "readiness": "high",
            "hrv_ms": 65,
            "rhr_bpm": 52,
        }
        dt = datetime(2026, 10, 24, 15, 30)

        formatted = format_playlist_summary(
            base,
            prompt=prompt,
            duration_minutes=45.0,
            readiness_data=bio,
            created_at_dt=dt,
        )

        self.assertIn("Steady-state progressive arc", formatted)
        self.assertIn("Source: Hevy Routine • [Gym] Upper Body & Core (45m)", formatted)
        self.assertIn("• Health Reason: HIGH Readiness (HRV 65ms, RHR 52bpm)", formatted)
        self.assertIn("• Generated: Oct 24, 2026 at 3:30 PM • Cadence", formatted)

    def test_format_playlist_summary_with_curator_model(self):
        base = "Dynamic flow with peak energy."
        formatted = format_playlist_summary(
            base,
            prompt="High energy rock",
            duration_minutes=30.0,
            curator_model="gemini-2.5-flash",
        )
        self.assertIn("• Curator: Gemini (gemini-2.5-flash)", formatted)

        # ChatGPT model format
        formatted_gpt = format_playlist_summary(
            base,
            prompt="Deep focus beats",
            duration_minutes=60.0,
            curator_model="gpt-4o-mini",
        )
        self.assertIn("• Curator: ChatGPT (gpt-4o-mini)", formatted_gpt)

    def test_format_playlist_summary_idempotency(self):
        # Re-running format_playlist_summary on an already formatted summary should clean old footer
        first_pass = format_playlist_summary("Base DJ rationale here.", prompt="Prompt 1", duration_minutes=30.0)
        self.assertIn("Base DJ rationale here.", first_pass)
        self.assertIn("Source Prompt: \"Prompt 1\"", first_pass)

        # Run again with new prompt
        second_pass = format_playlist_summary(first_pass, prompt="Prompt 2", duration_minutes=35.0)
        # Should not have duplicate headers/footers
        self.assertEqual(second_pass.count("Source"), 1)
        self.assertEqual(second_pass.count("• Generated"), 1)
        self.assertIn("Prompt 2", second_pass)

if __name__ == "__main__":
    unittest.main()
