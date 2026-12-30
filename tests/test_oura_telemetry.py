import json
import os
import tempfile
import unittest
from datetime import date, datetime
from unittest.mock import patch

import config
import daily_pulse
import oura_telemetry


class TestOuraTelemetry(unittest.TestCase):
    def test_missing_file_returns_none(self):
        with tempfile.TemporaryDirectory() as td:
            with patch.object(oura_telemetry, "OURA_CANDIDATES", [os.path.join(td, "nope.json")]):
                self.assertIsNone(oura_telemetry.load_oura_telemetry())

    def test_loads_latest_and_flags_fresh(self):
        payload = {
            "latest": {
                "day": date.today().isoformat(),
                "readiness_score": 76,
                "sleep_score": 81,
                "hrv_rmssd_ms": 48.0,
                "lowest_heart_rate_bpm": 55.0,
                "sleep_architecture": {"total_sleep_hours": 7.2},
            },
            "history": [],
            "averages_7d": {"hrv_rmssd_ms": 50.0},
        }
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "oura_telemetry.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(payload, f)
            with patch.object(oura_telemetry, "OURA_CANDIDATES", [path]):
                data = oura_telemetry.load_oura_telemetry()
        self.assertTrue(data["available"])
        self.assertEqual(data["readiness_score"], 76)
        self.assertEqual(data["total_sleep_hours"], 7.2)
        self.assertEqual(data["baseline_hrv_ms"], 50.0)
        self.assertFalse(data["is_stale"])

    def test_stress_aware_daily_pulse_uses_oura_module(self):
        """Regression: stress-aware prompt composition must reach oura_telemetry, not the readiness module."""
        header = "date,readiness,sleep_hours,trained_today,last_trained_date,sleep_start,wake_time\n"
        real_get_config = config.get_config

        def fake_get_config(key, default=""):
            if key in ("ENABLE_DAILY_PULSE_BIOMETRICS", "ENABLE_STRESS_AWARE_CURATION"):
                return "true"
            return real_get_config(key, default)

        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "readiness.equilibrium.csv"), "w", encoding="utf-8") as f:
                f.write(header + f"{date.today().isoformat()},84,7.9,false,,,\n")
            with patch("readiness.readiness_folder", return_value=td), \
                 patch("daily_pulse.get_config", side_effect=fake_get_config), \
                 patch("oura_telemetry.load_oura_telemetry", return_value=None) as oura, \
                 patch("daily_pulse.weather_context.get_current_weather", return_value={"temp_f": 65, "condition": "Clear", "season": "Autumn", "vibe_hint": ""}):
                ctx = daily_pulse.compose_daily_pulse_prompt(datetime(2026, 11, 1, 9, 0))
        self.assertTrue(oura.called)
        self.assertIsNotNone(ctx["readiness"])


if __name__ == "__main__":
    unittest.main()
