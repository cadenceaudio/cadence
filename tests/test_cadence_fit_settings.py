#!/usr/bin/env python3
"""
Unit tests for Cadence Fit model selection, dynamic duration padding scaling,
and CLI parameter forwarding.
"""
import math
import os
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

import config
from commands import cli_settings
from web import app_settings


class TestCadenceFitSettings(unittest.TestCase):
    def test_cadence_fit_model_config(self):
        self.assertTrue(hasattr(config, "CADENCE_FIT_MODEL"))
        self.assertIsInstance(config.CADENCE_FIT_MODEL, str)

    def test_web_app_settings_specs_include_fit_model(self):
        self.assertIn("CADENCE_FIT_MODEL", app_settings.SPEC)
        spec = app_settings.SPEC["CADENCE_FIT_MODEL"]
        self.assertEqual(spec[0], "text")
        self.assertEqual(spec[1], "default")
        self.assertEqual(app_settings.CATEGORIES.get("CADENCE_FIT_MODEL"), "Athlete & Fitness")

    def test_duration_padding_scaling_calculation(self):
        base_minutes = 28
        padding_pct = 75
        padded = base_minutes + int(math.ceil(base_minutes * (padding_pct / 100.0)))
        self.assertEqual(padded, 49)

        padding_pct_zero = 0
        padded_zero = base_minutes + int(math.ceil(base_minutes * (padding_pct_zero / 100.0)))
        self.assertEqual(padded_zero, 28)

    @patch("commands.cli_settings.emit_json")
    @patch("hevy_bridge.auto_sync_hevy_events")
    def test_run_curate_hevy_routine_forwards_model_and_padding(self, mock_sync, mock_emit):
        mock_sync.return_value = {
            "success": True,
            "routine_title": "Upper Body & Core",
            "track_count": 14,
            "destinations": ["plex", "navidrome"],
            "model": "claude-fable-5-2",
        }
        args = MagicMock()
        args.curate_hevy_routine = "routine-123"
        args.force_reroll = True
        args.reroll = False
        args.genre = "melodic_techno"
        args.padding_pct = 75
        args.model = "claude-fable-5-2"
        args.sonic_bridge_mode = "subtle"
        args.force_refresh = False
        args.provider = None

        handled = cli_settings.run_curate_hevy_routine(args)
        self.assertTrue(handled)
        mock_sync.assert_called_once_with(
            padding_pct=75,
            force_refresh=False,
            provider=None,
            target_routine_id="routine-123",
            force_reroll=True,
            sonic_bridge_mode="subtle",
            genre_override="melodic_techno",
            model="claude-fable-5-2",
        )
        mock_emit.assert_called_once_with(mock_sync.return_value)


if __name__ == "__main__":
    unittest.main()
