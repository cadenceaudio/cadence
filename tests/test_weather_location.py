"""Tests for remote/local device location travel override and weather resolution."""
import json
import os
import tempfile
import time
import unittest
from datetime import datetime
from unittest import mock

import weather_context


class _FakeResp:
    def __init__(self, payload):
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class WeatherLocationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dev_file = os.path.join(self.tmp.name, "device_location.json")
        self.cache_file = os.path.join(self.tmp.name, "weather_cache.json")
        self.p1 = mock.patch.object(weather_context, "DEVICE_LOCATION_FILE", self.dev_file)
        self.p2 = mock.patch.object(weather_context, "WEATHER_CACHE_FILE", self.cache_file)
        self.p1.start()
        self.p2.start()

    def tearDown(self):
        self.p1.stop()
        self.p2.stop()
        self.tmp.cleanup()

    def test_validate_coords_bounds_and_rounding(self):
        self.assertEqual(weather_context._validate_coords(30.2672, -97.7431), (30.27, -97.74))
        for bad_lat, bad_lon in [(91, 0), (-91, 0), (0, 181), (0, -181), ("abc", 0), (float("nan"), 0), (float("inf"), 0)]:
            with self.assertRaises(ValueError):
                weather_context._validate_coords(bad_lat, bad_lon)

    def test_southern_hemisphere_season_flip(self):
        july = datetime(2026, 7, 15)
        self.assertEqual(weather_context.get_astronomical_season(dt=july, lat=40.0), "Summer")
        self.assertEqual(weather_context.get_astronomical_season(dt=july, lat=-33.8), "Winter")

    def test_reverse_geocode_fallback_on_error(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("offline")):
            geo = weather_context.reverse_geocode(30.27, -97.74)
        self.assertEqual(geo["city"], "Current Location")

    def test_set_and_clear_device_location(self):
        def fake_urlopen(req, timeout=5):
            url = req.full_url if hasattr(req, "full_url") else str(req)
            if "bigdatacloud" in url:
                return _FakeResp({"city": "Austin", "principalSubdivision": "Texas", "countryName": "United States"})
            if "open-meteo.com/v1/forecast" in url:
                return _FakeResp({"current": {"temperature_2m": 78.4, "weather_code": 0}})
            if "geocoding-api.open-meteo.com" in url:
                return _FakeResp({"results": [{"name": "Chicago", "admin1": "Illinois", "country": "US", "latitude": 41.88, "longitude": -87.63}]})
            raise AssertionError(f"Unexpected URL: {url}")

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen), \
             mock.patch.object(weather_context, "get_config", return_value="Chicago, IL"):
            res = weather_context.set_device_location(30.2672, -97.7431, timezone="America/Chicago", source="web")
            self.assertTrue(res["available"])
            self.assertEqual(res["city"], "Austin")
            self.assertEqual(res["location_source"], "device")
            self.assertTrue(res["device_location_active"])
            self.assertEqual(res["temp_f"], 78)

            cleared = weather_context.clear_device_location()
            self.assertTrue(cleared["available"])
            self.assertEqual(cleared["city"], "Chicago")
            self.assertEqual(cleared["location_source"], "home")
            self.assertFalse(cleared["device_location_active"])

    def test_ttl_expiration_falls_back_to_home(self):
        expired = {
            "lat": 30.27,
            "lon": -97.74,
            "city": "Austin",
            "updated_at": int(time.time()) - 90000,
            "expires_at": int(time.time()) - 10,
        }
        with open(self.dev_file, "w", encoding="utf-8") as f:
            json.dump(expired, f)
        self.assertIsNone(weather_context.get_device_location())


if __name__ == "__main__":
    unittest.main()
