#!/usr/bin/env python3
import sys
import os
import unittest
from datetime import datetime

# Ensure src is on sys.path
SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import weather_context

class TestWeatherContext(unittest.TestCase):
    def test_get_astronomical_season(self):
        # Test spring
        self.assertEqual(weather_context.get_astronomical_season(datetime(2026, 4, 15)), "Spring")
        # Test summer
        self.assertEqual(weather_context.get_astronomical_season(datetime(2026, 7, 4)), "Summer")
        # Test autumn
        self.assertEqual(weather_context.get_astronomical_season(datetime(2026, 10, 25)), "Autumn")
        # Test winter
        self.assertEqual(weather_context.get_astronomical_season(datetime(2026, 1, 15)), "Winter")

    def test_decode_weather_code(self):
        self.assertEqual(weather_context.decode_weather_code(0), "Clear sky")
        self.assertEqual(weather_context.decode_weather_code(61), "Rainy")
        self.assertEqual(weather_context.decode_weather_code(71), "Snow")
        self.assertEqual(weather_context.decode_weather_code(95), "Thunderstorm")
        self.assertEqual(weather_context.decode_weather_code(999), "Cloudy")

    def test_get_current_weather_structure(self):
        from unittest.mock import patch
        self.enterContext(patch("weather_context.urllib.request.urlopen", side_effect=OSError("offline")))
        # Ignore any weather cache another test left in the shared test support dir.
        self.enterContext(patch("weather_context.WEATHER_CACHE_FILE", "/nonexistent/weather_cache.json"))
        w = weather_context.get_current_weather()
        self.assertIsInstance(w, dict)
        self.assertIn("temp_f", w)
        self.assertIn("temp_c", w)
        self.assertIn("condition", w)
        self.assertIn("season", w)
        self.assertIn("vibe_hint", w)
        # Offline: reported as missing, never as invented numbers.
        self.assertFalse(w["available"])
        self.assertIsNone(w["temp_f"])

if __name__ == "__main__":
    unittest.main()
