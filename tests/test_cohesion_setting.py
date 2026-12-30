"""CURATION_COHESION: web schema entry, default and fallback."""
import unittest
from unittest.mock import patch

from dj import cohesion
from web import app_settings


class TestCohesionSetting(unittest.TestCase):
    def test_web_schema_offers_the_three_levels_with_balanced_default(self):
        spec = None
        for name in dir(app_settings):
            obj = getattr(app_settings, name)
            if isinstance(obj, dict) and "CURATION_COHESION" in obj:
                spec = obj["CURATION_COHESION"]
                if isinstance(spec, tuple):
                    break
        self.assertIsNotNone(spec)
        self.assertEqual(spec[0], "enum")
        self.assertEqual(spec[1], "balanced")
        self.assertEqual(tuple(spec[2]), ("loose", "balanced", "tight"))

    def test_default_and_garbage_fall_back_to_balanced(self):
        with patch.object(cohesion, "get_config", side_effect=lambda k, d=None: d):
            self.assertEqual(cohesion.level_name(), "balanced")
        with patch.object(cohesion, "get_config", return_value="  TIGHT "):
            self.assertEqual(cohesion.level_name(), "tight")
        with patch.object(cohesion, "get_config", return_value="whatever"):
            self.assertEqual(cohesion.level_name(), "balanced")

    def test_swift_picker_values_match_python_levels(self):
        from pathlib import Path
        src = (Path(__file__).resolve().parent.parent / "mac_companion/Sources/Cadence/Components/CohesionPicker.swift").read_text()
        for level in cohesion.LEVELS:
            self.assertIn(f'.tag("{level}")', src)


if __name__ == "__main__":
    unittest.main()
