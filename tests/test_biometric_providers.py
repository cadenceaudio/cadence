#!/usr/bin/env python3
"""
Unit tests for Cadence biometric provider architecture.
Tests BaseBiometricProvider, StandardBiometrics, EquilibriumBiometricProvider, and WhoopBiometricProvider.
Zero external dependencies: uses unittest and unittest.mock standard library only.
"""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

BASE_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = BASE_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from providers.biometrics.base import BaseBiometricProvider, StandardBiometrics
from providers.biometrics.apple_health_provider import AppleHealthBiometricProvider
from providers.biometrics.oura_provider import OuraBiometricProvider
try:
    from providers.biometrics.equilibrium_provider import EquilibriumBiometricProvider
except ImportError:
    EquilibriumBiometricProvider = None
from providers.biometrics.whoop_provider import WhoopBiometricProvider
from providers.biometrics.registry import get_biometric_registry


class TestBiometricProviders(unittest.TestCase):
    """Test suite for biometric provider contracts."""

    def test_standard_biometrics_entity(self):
        """Verifies StandardBiometrics serialization and deserialization."""
        bio = StandardBiometrics(
            recovery_score=85.5,
            sleep_hours=7.8,
            resting_hr=52.0,
            hrv_rmssd=64.0,
            day_strain=14.2,
            circadian_phase="momentum",
            target_tempo_bpm=135,
            provider="whoop",
            timestamp="2026-10-31T08:00:00Z",
        )
        d = bio.to_dict()
        self.assertEqual(d["recovery_score"], 85.5)
        self.assertEqual(d["sleep_hours"], 7.8)
        self.assertEqual(d["resting_hr"], 52.0)
        self.assertEqual(d["day_strain"], 14.2)
        self.assertEqual(d["circadian_phase"], "momentum")

        reconstructed = StandardBiometrics.from_dict(d)
        self.assertEqual(reconstructed.recovery_score, 85.5)
        self.assertEqual(reconstructed.day_strain, 14.2)
        self.assertEqual(reconstructed.provider, "whoop")

    @unittest.skipIf(EquilibriumBiometricProvider is None, "Equilibrium excluded in public export")
    def test_equilibrium_provider_initialization(self):
        """Verifies EquilibriumBiometricProvider basic metadata."""
        p = EquilibriumBiometricProvider()
        self.assertEqual(p.id, "equilibrium")
        self.assertIn("Equilibrium", p.display_name)
        caps = p.get_capabilities()
        self.assertEqual(caps["id"], "equilibrium")
        self.assertIn("configured", caps)
        self.assertIn("healthy", caps)

    def test_whoop_provider_initialization(self):
        """Verifies WhoopBiometricProvider basic metadata."""
        p = WhoopBiometricProvider()
        self.assertEqual(p.id, "whoop")
        self.assertIn("WHOOP", p.display_name)
        caps = p.get_capabilities()
        self.assertEqual(caps["id"], "whoop")
        self.assertIn("configured", caps)
        self.assertIn("healthy", caps)

    @patch.object(WhoopBiometricProvider, "is_configured", return_value=True)
    @patch.object(WhoopBiometricProvider, "_request")
    def test_whoop_get_latest_biometrics(self, mock_req, mock_cfg):
        """Verifies WHOOP /recovery and /cycle response parsing into StandardBiometrics."""
        def mock_endpoints(endpoint, timeout=4.0):
            if endpoint == "/recovery?limit=1":
                return {
                    "records": [
                        {
                            "created_at": "2026-10-31T07:15:00Z",
                            "score": {
                                "recovery_score": 92.0,
                                "resting_heart_rate": 48.0,
                                "hrv_rmssd_milli": 75.0,
                            }
                        }
                    ]
                }
            elif endpoint == "/cycle?limit=1":
                return {
                    "records": [
                        {
                            "score": {
                                "strain": 16.5,
                            }
                        }
                    ]
                }
            return {}

        mock_req.side_effect = mock_endpoints
        p = WhoopBiometricProvider()
        bio = p.get_latest_biometrics()
        self.assertIsNotNone(bio)
        self.assertEqual(bio.recovery_score, 92.0)
        self.assertEqual(bio.resting_hr, 48.0)
        self.assertEqual(bio.hrv_rmssd, 75.0)
        self.assertEqual(bio.day_strain, 16.5)
        self.assertEqual(bio.circadian_phase, "momentum")
        self.assertEqual(bio.target_tempo_bpm, 135)

    def test_decoupled_apple_health_and_oura_providers(self):
        """Verifies AppleHealthBiometricProvider and OuraBiometricProvider are decoupled in the registry."""
        ah = AppleHealthBiometricProvider()
        self.assertEqual(ah.id, "apple_health")
        self.assertIn("Apple Health", ah.display_name)

        oura = OuraBiometricProvider()
        self.assertEqual(oura.id, "oura")
        self.assertIn("Oura", oura.display_name)

        reg = get_biometric_registry()
        caps = reg.get_capabilities()
        self.assertIn("apple_health", caps["providers"])
        self.assertIn("oura", caps["providers"])
        self.assertIn("whoop", caps["providers"])

    @patch("oura_client.OuraClient.sync_to_disk", return_value={})
    @patch("urllib.request.urlopen")
    @patch("config.set_env_variable")
    def test_oura_token_verification(self, mock_set_env, mock_urlopen, mock_sync):
        """Verifies OuraBiometricProvider.test_connection with valid PAT and empty tokens when OAuth2 is unconfigured."""
        oura = OuraBiometricProvider()
        with patch("oura_client.OuraClient.is_configured", return_value=False):
            empty_res = oura.test_connection("")
            self.assertFalse(empty_res["success"])

        class DummyResp:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass
            def read(self):
                return b'{"id": "oura-123", "email": "athlete@cadence.app"}'

        mock_urlopen.return_value = DummyResp()
        ok_res = oura.test_connection("pat_valid_token_123")
        self.assertTrue(ok_res["success"])
        self.assertEqual(ok_res["email"], "athlete@cadence.app")
        self.assertIn("Oura", ok_res["message"])
        mock_set_env.assert_any_call("OURA_PERSONAL_ACCESS_TOKEN", "pat_valid_token_123")
        mock_set_env.assert_any_call("OURA_API_TOKEN", "pat_valid_token_123")

    @unittest.skipIf(EquilibriumBiometricProvider is None, "Equilibrium excluded in public export")
    def test_csv_only_readiness_providers(self):
        """Readiness comes only from CSV files; Equilibrium and Apple Health providers map to their CSV sources."""
        import os
        import tempfile
        from datetime import date, datetime
        import daily_pulse
        import readiness
        from providers.biometrics.equilibrium_provider import EquilibriumBiometricProvider

        header = "date,readiness,sleep_hours,trained_today,last_trained_date,sleep_start,wake_time\n"
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "readiness.equilibrium.csv"), "w", encoding="utf-8") as f:
                f.write(header + f"{date.today().isoformat()},84,7.9,false,,,\n")
            with patch("readiness.readiness_folder", return_value=td), \
                 patch("daily_pulse.weather_context.get_current_weather", return_value={"temp_f": 65, "condition": "Clear", "season": "Autumn", "vibe_hint": ""}):
                ctx = readiness.get_living_readiness()
                self.assertIsNotNone(ctx)
                self.assertEqual(ctx["source_name"], "equilibrium")
                self.assertEqual(ctx["readiness"], "high")
                self.assertTrue(EquilibriumBiometricProvider().is_configured())
                self.assertTrue(EquilibriumBiometricProvider().is_healthy())
                bio = EquilibriumBiometricProvider().get_latest_biometrics()
                self.assertEqual(bio.recovery_score, 84.0)
                self.assertFalse(AppleHealthBiometricProvider().is_configured())
                pulse = daily_pulse.compose_daily_pulse_prompt(datetime(2026, 11, 1, 9, 0))
                self.assertEqual(pulse["readiness"]["readiness"], "high")

        # No readiness folder contents -> pure weather and circadian fallback
        with tempfile.TemporaryDirectory() as empty, patch("readiness.readiness_folder", return_value=empty), \
                 patch("daily_pulse.weather_context.get_current_weather", return_value={"temp_f": 65, "condition": "Clear", "season": "Autumn", "vibe_hint": ""}):
            self.assertIsNone(readiness.get_living_readiness())
            self.assertFalse(EquilibriumBiometricProvider().is_configured())
            self.assertFalse(AppleHealthBiometricProvider().is_configured())
            ctx4 = daily_pulse.compose_daily_pulse_prompt(datetime(2026, 11, 1, 9, 0))
            self.assertIsNone(ctx4["readiness"])
            self.assertEqual(ctx4["readiness_summary"], "")

if __name__ == "__main__":
    unittest.main()
