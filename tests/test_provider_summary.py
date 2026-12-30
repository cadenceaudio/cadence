#!/usr/bin/env python3
"""
Unit tests for Provider Data Summary & Usage Highlights.
Verifies telemetry extraction, format invariants, and graceful handling of empty/offline states.
Standard library only: zero external dependencies.
"""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

BASE_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = BASE_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import providers.summary as summary


class TestProviderSummary(unittest.TestCase):
    """Test suite for provider telemetry and usage summaries."""

    def test_all_provider_keys_present(self):
        """Verifies that all registered and supported providers are covered."""
        summaries = summary.get_all_provider_summaries()
        expected_keys = {
            "plex",
            "navidrome",
            "jellyfin",
            "readiness_csv",
            "oura",
            "whoop",
            "hevy",
            "lastfm",
            "listenbrainz",
            "audiomuse",
            "ai_curators",
        }
        for k in expected_keys:
            self.assertIn(k, summaries, f"Missing provider key: {k}")

    def test_provider_entry_structure(self):
        """Verifies schema contract for each provider summary."""
        summaries = summary.get_all_provider_summaries()
        required_fields = {
            "provider_id",
            "display_name",
            "category",
            "status",
            "headline",
            "active_usage",
            "sample_highlights",
            "freshness",
        }
        valid_categories = {"music", "biometrics", "fitness", "intelligence", "ai"}
        valid_statuses = {"connected", "configured", "disabled", "planned", "unconfigured"}

        for pid, entry in summaries.items():
            for field in required_fields:
                self.assertIn(field, entry, f"Provider {pid} missing field: {field}")
            self.assertIn(entry["category"], valid_categories, f"Invalid category in {pid}")
            self.assertIn(entry["status"], valid_statuses, f"Invalid status in {pid}")
            self.assertTrue(len(entry["headline"]) > 0, f"Empty headline in {pid}")
            self.assertTrue(len(entry["active_usage"]) > 0, f"Empty active_usage in {pid}")
            self.assertIsInstance(entry["sample_highlights"], list, f"sample_highlights must be list in {pid}")
            self.assertTrue(len(entry["sample_highlights"]) > 0, f"No sample highlights in {pid}")
            for chip in entry["sample_highlights"]:
                self.assertIn("label", chip)
                self.assertIn("value", chip)

    def test_mocked_offline_states(self):
        """Verifies graceful fallback when configs and caches are absent."""
        with patch("config.get_config", return_value="false"), \
             patch("library_db.get_library_stats", return_value={}), \
             patch("config.PLEX_TOKEN", None), \
             patch("config.PLEX_URL", None):
            res = summary.get_all_provider_summaries()
            self.assertEqual(res["plex"]["status"], "disabled")
            self.assertIn("0 tracks", res["plex"]["headline"])
            self.assertEqual(res["navidrome"]["status"], "disabled")
            self.assertEqual(res["jellyfin"]["status"], "disabled")

        # When enabled but unconfigured:
        with patch("config.get_config", side_effect=lambda k, d="": "true" if k == "ENABLE_PLEX" else "false"), \
             patch("library_db.get_library_stats", return_value={}), \
             patch("config.PLEX_TOKEN", None), \
             patch("config.PLEX_URL", None):
            res2 = summary.get_all_provider_summaries()
            self.assertEqual(res2["plex"]["status"], "unconfigured")

    def test_oura_summary_with_oauth2_telemetry(self):
        """Verifies Oura Ring v2 summary formats OAuth2 credentials and full telemetry chips."""
        mock_oura_cfg = {
            "client_id": "test-client-id",
            "client_secret": "test-secret",
            "refresh_token": "test-refresh-token",
            "access_token": "test-access-token",
            "personal_access_token": "",
        }
        mock_telemetry = {
            "day": "2026-11-05",
            "readiness_score": 85,
            "sleep_score": 73,
            "total_sleep_hours": 5.84,
            "hrv_rmssd_ms": 16,
            "lowest_heart_rate_bpm": 63,
            "temp_deviation_c": 0.13,
            "resilience_level": "exceptional",
            "spo2_pct": 96.8,
            "source_age_hours": 0.2,
        }
        with patch("config.get_config", return_value="true"), \
             patch("config.get_oura_config", return_value=mock_oura_cfg), \
             patch("oura_telemetry.load_oura_telemetry", return_value=mock_telemetry):
            oura = summary._get_oura_summary()
            self.assertEqual(oura["status"], "connected")
            self.assertIn("Readiness 85", oura["headline"])
            self.assertIn("Sleep 73", oura["headline"])
            self.assertIn("HRV 16ms", oura["headline"])
            self.assertIn("Day 2026-11-05", oura["freshness"])
            labels = {c["label"]: c["value"] for c in oura["sample_highlights"]}
            self.assertEqual(labels.get("Readiness Score"), "85 / 100")
            self.assertIn("73 / 100", labels.get("Sleep Score", ""))
            self.assertIn("16 ms rMSSD", labels.get("Nocturnal Vitals", ""))
            self.assertEqual(labels.get("Skin Temp"), "+0.13°C")
            self.assertIn("Exceptional", labels.get("Resilience & SpO2", ""))


    def test_sleep_window_label_uses_relative_days(self):
        from datetime import timedelta
        today = summary.date.today()
        ctx = {"sleep_start": "22:40", "wake_time": "05:43",
               "sleep_start_date": (today - timedelta(days=1)).isoformat(),
               "wake_date": today.isoformat()}
        self.assertEqual(summary._sleep_window_label(ctx), "Yesterday 22:40 → Today 05:43")
        self.assertIsNone(summary._sleep_window_label({"sleep_start": "22:40"}))
        self.assertIsNone(summary._sleep_window_label(None))


    def test_stress_label_and_normalize(self):
        self.assertEqual(summary._stress_label({"stress_summary": "stressful", "stress_high_min": 185, "recovery_high_min": 40}),
                         "Stressful • 3h 05m high / 40m recovery")
        from datetime import timedelta
        yday = (summary.date.today() - timedelta(days=1)).isoformat()
        self.assertEqual(summary._stress_label({"stress_summary": "normal", "stress_high_min": 20, "stress_day": yday}),
                         "Yesterday: Normal • 20m high")
        self.assertEqual(summary._stress_label({"stress_high_min": 30}), "30m high")
        self.assertIsNone(summary._stress_label({}))
        import oura_client
        c = oura_client.OuraClient(token="t")
        out = c.normalize_telemetry([], [], [], [], stress_resp=[
            {"day": "2026-11-05", "stress_high": 11100, "recovery_high": 2400, "day_summary": "stressful"},
            {"day": "2026-11-04", "stress_high": None, "recovery_high": None, "day_summary": None},
            {"day": "2026-11-03", "stress_high": 0, "recovery_high": 0, "day_summary": None}])
        days = {d["day"]: d for d in out["history"]}
        self.assertEqual(days["2026-11-05"]["stress_high_min"], 185)
        self.assertEqual(days["2026-11-05"]["stress_summary"], "stressful")
        self.assertNotIn("2026-11-04", days)  # all-null / 0-0 days stay unrecorded
        self.assertNotIn("2026-11-03", days)

    def test_listenbrainz_live_summary_official_and_koito_backup(self):
        import time
        import providers.listenbrainz_summary as lb_sum

        now_ts = int(time.time()) - 2 * 3600

        def fake_get(url, token="", timeout=3.0):
            if "api.listenbrainz.org/1/user/tester/listens" in url:
                return True, {
                    "payload": {
                        "latest_listen_ts": now_ts,
                        "listens": [{"listened_at": now_ts, "track_metadata": {"artist_name": "Imogen Heap", "track_name": "Hide and Seek"}}],
                    }
                }, "healthy", 142
            if "api.listenbrainz.org/1/user/tester/listen-count" in url:
                return True, {"payload": {"count": 15848}}, "healthy", 90
            if "koito.test:4110/apis/web/v1/listens" in url:
                return True, {
                    "items": [{"time": now_ts, "track": {"title": "I Love Techno", "artists": [{"name": "Soulwax"}]}}],
                    "total_record_count": 15268,
                }, "healthy", 18
            return False, None, "http_404", 0

        cfg = {
            "LISTENBRAINZ_USERNAME": "tester",
            "LISTENBRAINZ_USER_TOKEN": "tok-123",
            "LISTENBRAINZ_SERVER_URL": "",
            "LISTENBRAINZ_BACKUP_URL": "http://koito.test:4110",
            "LISTENBRAINZ_BACKUP_USERNAME": "tester",
            "LISTENBRAINZ_BACKUP_TOKEN": "",
        }
        with patch("config.listenbrainz_enabled", return_value=True), \
             patch("config.get_config", side_effect=lambda k, d="": cfg.get(k, d)), \
             patch("listenbrainz_client._get_configured_token", return_value="tok-123"), \
             patch("listenbrainz_fallback.get_provenance", return_value={"provider_source": "listenbrainz", "fallback_active": False}), \
             patch("koito_adapter.http_get_json", side_effect=fake_get), \
             patch("providers.listenbrainz_summary._get_local_ledger_count", return_value=1240):
            res = lb_sum.get_listenbrainz_summary(allow_live_probe=True)

        self.assertEqual(res["status"], "connected")
        self.assertIn("@tester", res["headline"])
        self.assertIn("15,848 scrobbles", res["headline"])
        self.assertIn("Last listen 2h ago", res["headline"])
        self.assertEqual(res["freshness"], "Live • 142ms")
        pills = {p["label"]: p["value"] for p in res["sample_highlights"]}
        self.assertEqual(pills.get("Latest Scrobble"), "Imogen Heap — Hide and Seek")
        self.assertEqual(pills.get("Backup Mirror"), "Koito • 15,268 scrobbles (18ms)")
        self.assertEqual(pills.get("Auth Tier"), "Token (MBID Feedback)")
        self.assertEqual(pills.get("Ledger Synced"), "1,240 plays")

    def test_listenbrainz_live_summary_primary_unreachable_backup_ready(self):
        import time
        import providers.listenbrainz_summary as lb_sum

        now_ts = int(time.time()) - 300

        def fake_get(url, token="", timeout=3.0):
            if "koito.test:4110/apis/web/v1/listens" in url:
                return True, {
                    "items": [{"time": now_ts, "track": {"title": "Nautilus", "artists": [{"name": "Anna Meredith"}]}}],
                    "total_record_count": 15268,
                }, "healthy", 22
            return False, "timeout", "network_error", 0

        cfg = {
            "LISTENBRAINZ_USERNAME": "tester",
            "LISTENBRAINZ_USER_TOKEN": "",
            "LISTENBRAINZ_SERVER_URL": "",
            "LISTENBRAINZ_BACKUP_URL": "http://koito.test:4110",
        }
        with patch("config.listenbrainz_enabled", return_value=True), \
             patch("config.get_config", side_effect=lambda k, d="": cfg.get(k, d)), \
             patch("listenbrainz_client._get_configured_token", return_value=""), \
             patch("listenbrainz_fallback.get_provenance", return_value={"provider_source": "listenbrainz", "fallback_active": False}), \
             patch("koito_adapter.http_get_json", side_effect=fake_get), \
             patch("providers.listenbrainz_summary._get_local_ledger_count", return_value=0):
            res = lb_sum.get_listenbrainz_summary(allow_live_probe=True)

        self.assertIn("Primary unreachable", res["headline"])
        self.assertIn("15,268 scrobbles", res["headline"])
        pills = {p["label"]: p["value"] for p in res["sample_highlights"]}
        self.assertEqual(pills.get("Primary"), "Offline")
        self.assertEqual(pills.get("Backup Mirror"), "Koito • 15,268 scrobbles (22ms)")

    def test_listenbrainz_live_summary_custom_koito_primary_without_username(self):
        import time
        import providers.listenbrainz_summary as lb_sum

        now_ts = int(time.time()) - 86400 * 2

        def fake_get(url, token="", timeout=3.0):
            if "koito.local:4110/apis/web/v1/listens" in url:
                return True, {
                    "items": [{"time": now_ts, "track": {"title": "Kiara", "artists": [{"name": "Bonobo"}]}}],
                    "total_record_count": 4321,
                }, "healthy", 14
            return False, None, "http_404", 0

        cfg = {
            "LISTENBRAINZ_USERNAME": "",
            "LISTENBRAINZ_SERVER_URL": "http://koito.local:4110",
            "LISTENBRAINZ_BACKUP_URL": "",
        }
        with patch("config.listenbrainz_enabled", return_value=True), \
             patch("config.get_config", side_effect=lambda k, d="": cfg.get(k, d)), \
             patch("listenbrainz_client._get_configured_token", return_value=""), \
             patch("listenbrainz_fallback.get_provenance", return_value={"provider_source": "koito_primary", "fallback_active": False}), \
             patch("koito_adapter.http_get_json", side_effect=fake_get), \
             patch("providers.listenbrainz_summary._get_local_ledger_count", return_value=0):
            res = lb_sum.get_listenbrainz_summary(allow_live_probe=True)

        self.assertIn("Koito Primary", res["headline"])
        self.assertIn("4,321 scrobbles", res["headline"])
        self.assertEqual(res["freshness"], "Live • 14ms")
        pills = {p["label"]: p["value"] for p in res["sample_highlights"]}
        self.assertEqual(pills.get("Latest Scrobble"), "Bonobo — Kiara")

    def test_listenbrainz_live_summary_handles_404_listen_count(self):
        import time
        import providers.listenbrainz_summary as lb_sum

        now_ts = int(time.time()) - 120

        def fake_get(url, token="", timeout=3.0):
            if "/listens" in url:
                return True, {
                    "payload": {
                        "listens": [{"listened_at": now_ts, "track_metadata": {"artist_name": "Four Tet", "track_name": "Lush"}}],
                    }
                }, "healthy", 65
            if "/listen-count" in url:
                return False, None, "http_404", 0
            return False, None, "http_404", 0

        cfg = {"LISTENBRAINZ_USERNAME": "tester", "LISTENBRAINZ_SERVER_URL": "", "LISTENBRAINZ_BACKUP_URL": ""}
        with patch("config.listenbrainz_enabled", return_value=True), \
             patch("config.get_config", side_effect=lambda k, d="": cfg.get(k, d)), \
             patch("listenbrainz_client._get_configured_token", return_value=""), \
             patch("listenbrainz_fallback.get_provenance", return_value={"provider_source": "listenbrainz", "fallback_active": False}), \
             patch("koito_adapter.http_get_json", side_effect=fake_get), \
             patch("providers.listenbrainz_summary._get_local_ledger_count", return_value=0):
            res = lb_sum.get_listenbrainz_summary(allow_live_probe=True)

        self.assertEqual(res["freshness"], "Live • 65ms")
        self.assertIn("@tester", res["headline"])
        self.assertNotIn("scrobbles", res["headline"])
        pills = {p["label"]: p["value"] for p in res["sample_highlights"]}
        self.assertEqual(pills.get("Latest Scrobble"), "Four Tet — Lush")

    def test_status_cache_invalidate_removes_only_target_key(self):
        import os
        import tempfile
        from commands import status_cache

        with tempfile.TemporaryDirectory() as tmp:
            cache_path = os.path.join(tmp, "status_cache.json")
            with patch.object(status_cache, "CACHE_FILE", cache_path):
                status_cache.store("provider_summaries", {"listenbrainz": {"ok": True}})
                status_cache.store("nav_live_stats", {"total_tracks": 10})
                status_cache.invalidate("provider_summaries")
                val_p, _ = status_cache.load("provider_summaries")
                val_n, _ = status_cache.load("nav_live_stats")
                self.assertIsNone(val_p)
                self.assertEqual(val_n, {"total_tracks": 10})

    def test_default_test_env_makes_zero_network_calls(self):
        with patch("koito_adapter.http_get_json", side_effect=AssertionError("Network probe must not run in test mode")):
            res = summary.get_all_provider_summaries()
            self.assertIn("listenbrainz", res)


if __name__ == "__main__":
    unittest.main()
