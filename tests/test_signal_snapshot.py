"""tests/test_signal_snapshot.py
Unit tests for Phase C: Unified Signal Snapshot and Fallback Chains.
"""
from datetime import datetime, date
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import genre_picks
import smart_dj
from pulse.signals import build_signal_snapshot, format_signals_summary, _sig
from pulse.context import compose_daily_pulse_prompt
from pulse.classifier import classify_vibe_archetype_with_reason
from dj.engine import STATIC_SYSTEM_INSTRUCTION, generate_dj_candidates
from state.models import StagedPlaylistEnvelope, ModelCandidatePayload, StagedTrack


def setUpModule():
    try:
        import _hermetic
    except ImportError:
        from tests import _hermetic
    _hermetic.no_ip_geolocation()


class TestSignalSnapshotChains(unittest.TestCase):

    def test_format_signals_summary_various_states(self):
        # All live
        s1 = [
            _sig("readiness", {"readiness": "HIGH"}, "equilibrium_csv", 300.0, "live"),
            _sig("workout", {"title": "Leg Day"}, "hevy", 1800.0, "live"),
            _sig("weather", {"temp_f": 62}, "live", 100.0, "live"),
            _sig("listening", ["Radiohead"], "play_ledger", 0.0, "live"),
        ]
        self.assertEqual(
            format_signals_summary(s1),
            "Signals: readiness live, weather live, workout (Hevy), listening live",
        )

        # Fallbacks & stale
        s2 = [
            _sig("readiness", {"readiness": "BALANCED"}, "oura", 7200.0, "fallback"),
            _sig("workout", {"title": "Trained today"}, "readiness_csv", 0.0, "fallback"),
            _sig("weather", {"temp_f": 55}, "cached", 5400.0, "stale"),
            _sig("listening", ["Boards of Canada"], "lastfm_chart", 0.0, "fallback"),
        ]
        self.assertEqual(
            format_signals_summary(s2),
            "Signals: readiness (Oura, fallback), weather cached, workout (Readiness), listening (chart fallback)",
        )

        # Oura & WHOOP live workouts
        s_wearables = [
            _sig("workout", {"title": "Running"}, "oura", 600.0, "live"),
        ]
        self.assertIn("workout (Oura)", format_signals_summary(s_wearables))
        s_whoop = [
            _sig("workout", {"title": "Trained today"}, "whoop", 1200.0, "live"),
        ]
        self.assertIn("workout (WHOOP)", format_signals_summary(s_whoop))

        # All missing (no faked signals)
        s3 = [
            _sig("readiness", None, "none", 0.0, "missing"),
            _sig("workout", None, "none", 0.0, "missing"),
            _sig("weather", None, "none", 0.0, "missing"),
            _sig("listening", [], "none", 0.0, "missing"),
        ]
        self.assertEqual(
            format_signals_summary(s3),
            "Signals: readiness none, weather none, workout none, listening none",
        )

    @patch("readiness.resolve")
    @patch("oura_telemetry.load_oura_telemetry")
    def test_readiness_fallback_chain_equilibrium_primary(self, mock_oura, mock_resolve):
        # 1. Equilibrium CSV is present -> status 'live'
        mock_resolve.side_effect = lambda order=None: (
            {"readiness": "high", "readiness_score": 88, "source": "equilibrium", "source_file": "", "source_age_days": 0}
            if order == ["equilibrium"] else None
        )
        mock_oura.return_value = {"stress_summary": "Low stress", "temp_deviation_c": 0.1}

        dt = datetime(2026, 11, 10, 10, 0)
        snapshot = build_signal_snapshot(now_dt=dt)
        readiness_sig = next(s for s in snapshot if s["name"] == "readiness")
        self.assertEqual(readiness_sig["status"], "live")
        self.assertEqual(readiness_sig["source"], "equilibrium_csv")
        self.assertEqual(readiness_sig["value"]["stress_summary"], "Low stress")
        self.assertEqual(readiness_sig["value"]["temp_deviation_c"], 0.1)

    @patch("readiness.resolve")
    @patch("oura_telemetry.load_oura_telemetry")
    def test_readiness_fallback_chain_oura_secondary(self, mock_oura, mock_resolve):
        # 2. Equilibrium missing, Oura available -> status 'fallback'
        mock_resolve.return_value = None
        mock_oura.return_value = {
            "readiness_score": 82,
            "sleep_score": 79,
            "total_sleep_hours": 7.4,
            "temp_deviation_c": 0.2,
            "hrv_rmssd_ms": 48.0,
            "rhr_bpm": 52.0,
            "stress_summary": "Normal",
            "source_age_hours": 2.0,
            "is_stale": False,
        }

        dt = datetime(2026, 11, 10, 10, 0)
        snapshot = build_signal_snapshot(now_dt=dt)
        readiness_sig = next(s for s in snapshot if s["name"] == "readiness")
        self.assertEqual(readiness_sig["status"], "fallback")
        self.assertEqual(readiness_sig["source"], "oura")
        self.assertEqual(readiness_sig["value"]["readiness"], "BALANCED")
        self.assertEqual(readiness_sig["value"]["readiness_score"], 82)

    @patch("readiness.resolve")
    @patch("oura_telemetry.load_oura_telemetry")
    def test_readiness_fallback_chain_apple_health_tertiary(self, mock_oura, mock_resolve):
        # 3. Equilibrium and Oura missing, Apple Health CSV available -> status 'fallback'
        mock_oura.return_value = None
        mock_resolve.side_effect = lambda order=None: (
            {"readiness": "normal", "readiness_score": 75, "source": "apple_health", "source_file": "", "source_age_days": 0}
            if order == ["shortcut", "apple_health"] else None
        )

        dt = datetime(2026, 11, 10, 10, 0)
        snapshot = build_signal_snapshot(now_dt=dt)
        readiness_sig = next(s for s in snapshot if s["name"] == "readiness")
        self.assertEqual(readiness_sig["status"], "fallback")
        self.assertEqual(readiness_sig["source"], "apple_health_csv")

    @patch("readiness.resolve", return_value=None)
    @patch("oura_telemetry.load_oura_telemetry", return_value=None)
    @unittest.skipIf(os.environ.get("CADENCE_PUBLIC_EDITION", "").strip().lower() in ("1", "true", "yes"), "Biometric LLM prompt text disabled in public edition")
    def test_readiness_missing_omits_energy_claim(self, mock_oura, mock_resolve):
        # 4. All readiness missing -> prompt must omit Energy target claim
        dt = datetime(2026, 11, 11, 10, 0)
        ctx = compose_daily_pulse_prompt(dt)
        self.assertIsNone(ctx["readiness"])
        self.assertNotIn("Energy target:", ctx["prompt"])
        self.assertIn("Signals: readiness none", ctx["prompt"])

    @patch("weather_context.get_current_weather")
    def test_weather_missing_omits_atmosphere_and_skips_weather_archetypes(self, mock_w):
        # Missing weather returns missing payload (never fake 68°F)
        mock_w.return_value = {"available": False, "status": "missing", "temp_f": None, "condition": None, "vibe_hint": ""}
        dt = datetime(2026, 11, 11, 10, 0)  # Wednesday mid-morning

        ctx = compose_daily_pulse_prompt(dt)
        self.assertIsNone(ctx["weather"])
        self.assertNotIn("Atmosphere:", ctx["prompt"])
        self.assertIn("weather none", ctx["prompt"])

        # Classifier skips weather rules when weather is missing
        arch, why = classify_vibe_archetype_with_reason(weather=ctx["weather"], dt=dt)
        self.assertNotIn("weather", why.lower())
        self.assertNotIn("cold snap", why.lower())

    @patch("hevy_alignment.get_today_workout_alignment")
    def test_workout_chain_hevy_to_csv_to_missing(self, mock_hevy):
        dt = datetime(2026, 11, 10, 10, 0)

        # Live Hevy
        mock_hevy.return_value = {"is_trained_today": True, "routine_title": "Heavy Upper", "source": "hevy", "minutes_since_workout": 45}
        s_hevy = build_signal_snapshot(now_dt=dt)
        wk_sig = next(s for s in s_hevy if s["name"] == "workout")
        self.assertEqual(wk_sig["status"], "live")
        self.assertEqual(wk_sig["source"], "hevy")

        # Live Oura workout
        mock_hevy.return_value = {"is_trained_today": True, "routine_title": "Running", "source": "oura", "minutes_since_workout": 30}
        s_oura = build_signal_snapshot(now_dt=dt)
        wk_oura = next(s for s in s_oura if s["name"] == "workout")
        self.assertEqual(wk_oura["status"], "live")
        self.assertEqual(wk_oura["source"], "oura")

        # Live WHOOP workout
        mock_hevy.return_value = {"is_trained_today": True, "source": "whoop", "minutes_since_workout": 60}
        s_whoop = build_signal_snapshot(now_dt=dt)
        wk_whoop = next(s for s in s_whoop if s["name"] == "workout")
        self.assertEqual(wk_whoop["status"], "live")
        self.assertEqual(wk_whoop["source"], "whoop")

        # Fallback to readiness CSV training fields
        mock_hevy.return_value = {"is_trained_today": False}
        with patch("readiness.resolve", return_value={"readiness_score": 80, "trained_today": True, "source_file": "", "source_age_days": 0}):
            s_csv = build_signal_snapshot(now_dt=dt)
            wk_csv = next(s for s in s_csv if s["name"] == "workout")
            self.assertEqual(wk_csv["status"], "fallback")
            self.assertEqual(wk_csv["source"], "readiness_csv")

        # Missing
        with patch("readiness.resolve", return_value=None), patch("oura_telemetry.load_oura_telemetry", return_value=None):
            s_none = build_signal_snapshot(now_dt=dt)
            wk_none = next(s for s in s_none if s["name"] == "workout")
            self.assertEqual(wk_none["status"], "missing")
            self.assertIsNone(wk_none["value"])

    def test_classifier_elevated_temperature_check_with_real_dev(self):
        # Elevated temperature >= 0.4 triggers low_tide_recovery
        dt = datetime(2026, 11, 10, 10, 0)
        bio_elevated = {"readiness": "normal", "temp_deviation_c": 0.45, "sleep_hours": 7.5}
        arch, why = classify_vibe_archetype_with_reason(readiness=bio_elevated, dt=dt)
        self.assertEqual(arch.key, "low_tide_recovery")
        self.assertIn("elevated temperature", why)

    @patch("dj.engine.call_gemini_generate")
    @patch("library_db.query_candidate_pool")
    def test_static_system_instruction_prefix_caching(self, mock_candidates, mock_generate):
        mock_candidates.return_value = [
            {"rating_key": 101, "title": "Track A", "artist": "Artist A", "genres": ["Indie Rock"], "duration_ms": 210000, "bpm": 120, "energy": 0.8},
            {"rating_key": 102, "title": "Track B", "artist": "Artist B", "genres": ["Indie Rock"], "duration_ms": 195000, "bpm": 125, "energy": 0.85},
            {"rating_key": 103, "title": "Track C", "artist": "Artist C", "genres": ["Indie Rock"], "duration_ms": 240000, "bpm": 130, "energy": 0.9},
        ]
        mock_generate.return_value = (
            {"playlist_title": "Indie Mix", "target_phases": [{"phase_name": "Main", "rating_key": 101}]},
            "gemini-3.5-flash",
        )

        # Call with two completely different user prompts and durations
        generate_dj_candidates("High energy morning workout", duration_minutes=30, curation_mode="favorites", api_key="test-key")
        payload_1 = mock_generate.call_args_list[0][0][1]

        generate_dj_candidates("Late night ambient focus", duration_minutes=60, curation_mode="discovery", is_reroll=True, api_key="test-key")
        payload_2 = mock_generate.call_args_list[1][0][1]

        sys_1 = payload_1["systemInstruction"]["parts"][0]["text"]
        sys_2 = payload_2["systemInstruction"]["parts"][0]["text"]

        # System instruction is 100% static across requests, enabling LLM prefix caching!
        self.assertEqual(sys_1, sys_2)
        self.assertEqual(sys_1, STATIC_SYSTEM_INSTRUCTION)

        # Dynamic values are in user_query
        q1 = payload_1["contents"][0]["parts"][0]["text"]
        q2 = payload_2["contents"][0]["parts"][0]["text"]
        self.assertIn("High energy morning workout", q1)
        self.assertIn("30 minutes", q1)
        self.assertIn("favorites", q1)

        self.assertIn("Late night ambient focus", q2)
        self.assertIn("60 minutes", q2)
        self.assertIn("discovery", q2)
        self.assertIn("RE-ROLL REQUESTED", q2)

    @patch("readiness.resolve")
    @patch("oura_telemetry.load_oura_telemetry")
    def test_configured_oura_takes_precedence_over_equilibrium_csv(self, mock_oura, mock_resolve):
        dt = datetime(2026, 11, 16, 7, 5)
        mock_oura.return_value = {
            "day": "2026-11-16",
            "readiness_score": 89,
            "sleep_score": 85,
            "total_sleep_hours": 7.08,
            "lowest_heart_rate_bpm": 62,
            "hrv_rmssd_ms": 36.0,
            "wake_time": "06:59",
            "sleep_start": "22:37",
            "source_age_hours": 0.1,
            "is_stale": False,
        }
        oura_client_mock = MagicMock()
        oura_client_mock.is_configured.return_value = True

        # Even when Equilibrium CSV has a fresh or stale row, configured live Oura wins
        for eq_age_days in (1, 0):
            mock_resolve.side_effect = lambda order=None, d=eq_age_days: (
                {"readiness": "normal", "readiness_score": 76, "sleep_hours": 5.7, "source": "readiness_csv", "source_file": "", "source_age_days": d}
                if order == ["equilibrium"] else None
            )
            with patch("oura_client.OuraClient", return_value=oura_client_mock), \
                 patch("config.get_config", side_effect=lambda k, d="": "true" if k == "ENABLE_OURA" else d):
                snap = build_signal_snapshot(now_dt=dt)
            r_sig = next(s for s in snap if s["name"] == "readiness")
            self.assertEqual(r_sig["source"], "oura")
            self.assertEqual(r_sig["status"], "live")
            self.assertEqual(r_sig["value"]["readiness"], "HIGH")
            self.assertEqual(r_sig["value"]["rhr_bpm"], 62)
            self.assertFalse(r_sig["value"]["low_sleep"])

    @patch("readiness.resolve")
    @patch("oura_telemetry.load_oura_telemetry", return_value=None)
    @patch("whoop_telemetry.load_whoop_telemetry")
    def test_configured_whoop_takes_precedence_over_equilibrium_csv(self, mock_whoop, mock_oura, mock_resolve):
        dt = datetime(2026, 11, 16, 7, 5)
        mock_whoop.return_value = {
            "day": "2026-11-15",
            "recovery_score": 79.0,
            "hrv_rmssd_ms": 64.0,
            "resting_heart_rate": 50,
            "day_strain": 10.2,
            "total_sleep_hours": 7.6,
            "source_age_hours": 0.2,
            "is_stale": False,
        }
        mock_resolve.side_effect = lambda order=None: (
            {"readiness": "normal", "readiness_score": 72, "source": "readiness_csv", "source_file": "", "source_age_days": 0}
            if order == ["equilibrium"] else None
        )
        whoop_client_mock = MagicMock()
        whoop_client_mock.is_configured.return_value = True

        with patch("whoop_client.WhoopClient", return_value=whoop_client_mock):
            snap = build_signal_snapshot(now_dt=dt)
        r_sig = next(s for s in snap if s["name"] == "readiness")
        self.assertEqual(r_sig["source"], "whoop")
        self.assertEqual(r_sig["status"], "live")
        self.assertEqual(r_sig["value"]["readiness"], "HIGH")

    @patch("readiness.resolve")
    @patch("oura_telemetry.load_oura_telemetry")
    def test_stale_equilibrium_csv_yields_to_fresh_oura_and_caps_low_sleep(self, mock_oura, mock_resolve):
        dt = datetime(2026, 11, 16, 7, 5)
        mock_resolve.side_effect = lambda order=None: (
            {"readiness": "normal", "readiness_score": 74, "sleep_hours": 5.5, "source": "readiness_csv", "source_file": "", "source_age_days": 1}
            if order == ["equilibrium"] else None
        )
        # Unconfigured fresh Oura fallback beats stale Equilibrium CSV; <6h sleep caps HIGH -> BALANCED
        mock_oura.return_value = {
            "day": "2026-11-16",
            "readiness_score": 88,
            "total_sleep_hours": 5.4,
            "source_age_hours": 0.2,
            "is_stale": False,
        }
        snap = build_signal_snapshot(now_dt=dt)
        r_sig = next(s for s in snap if s["name"] == "readiness")
        self.assertEqual(r_sig["source"], "oura")
        self.assertEqual(r_sig["status"], "fallback")
        self.assertEqual(r_sig["value"]["readiness"], "BALANCED")
        self.assertTrue(r_sig["value"]["low_sleep"])

        # Configured Oura from yesterday yields when Equilibrium CSV actually has fresh today data
        oura_client_mock = MagicMock()
        oura_client_mock.is_configured.return_value = True
        mock_oura.return_value = {
            "day": "2026-11-15",
            "readiness_score": 75,
            "total_sleep_hours": 6.5,
            "source_age_hours": 1.0,
            "is_stale": False,
        }
        mock_resolve.side_effect = lambda order=None: (
            {"readiness": "high", "readiness_score": 89, "source": "readiness_csv", "source_file": "", "source_age_days": 0}
            if order == ["equilibrium"] else None
        )
        with patch("oura_client.OuraClient", return_value=oura_client_mock):
            snap2 = build_signal_snapshot(now_dt=dt)
        r_sig2 = next(s for s in snap2 if s["name"] == "readiness")
        self.assertEqual(r_sig2["source"], "equilibrium_csv")
        self.assertEqual(r_sig2["status"], "live")

    @patch("readiness.resolve")
    @patch("oura_telemetry.load_oura_telemetry")
    def test_genre_picks_and_smart_dj_use_live_oura_over_csv(self, mock_oura, mock_resolve):
        dt = datetime(2026, 11, 16, 8, 0)
        oura_client_mock = MagicMock()
        oura_client_mock.is_configured.return_value = True
        mock_oura.return_value = {
            "day": "2026-11-16",
            "readiness_score": 89,
            "total_sleep_hours": 7.1,
            "lowest_heart_rate_bpm": 62,
            "hrv_rmssd_ms": 36.0,
            "source_age_hours": 0.1,
            "is_stale": False,
        }
        mock_resolve.side_effect = lambda order=None: (
            {"readiness": "normal", "readiness_score": 72, "source": "readiness_csv", "source_file": "", "source_age_days": 1}
            if order == ["equilibrium"] else None
        )
        with patch("oura_client.OuraClient", return_value=oura_client_mock):
            ctx = genre_picks.build_context(weather={"temp_f": 40, "condition": "Clear", "season": "Autumn"}, now=dt)
            desc = smart_dj.format_playlist_summary("Base summary", prompt="Morning gym lift workout", routine_title="Upper Body")
        self.assertEqual(ctx["readiness"], "high")
        self.assertIn("HIGH Readiness", desc)
        self.assertIn("HRV 36ms", desc)
        self.assertIn("RHR 62bpm", desc)


if __name__ == "__main__":
    unittest.main()
