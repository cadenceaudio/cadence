"""
tests/test_scrobble_health.py
Stale scrobble-service detection (Plex as the reference clock), throttling, daily re-alerts, recovery.
"""
import io
import json
import os
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

import config
import lastfm_client
import lastfm_errors
import scrobble_health as sh
from providers import summary as provider_summary

NOW = 1_800_000_000
H = 3600


class TestEvaluate(unittest.TestCase):
    def test_rules(self):
        self.assertIsNone(sh.evaluate(None, None, NOW, 24))                      # no Plex plays: no verdict
        self.assertIsNone(sh.evaluate(NOW - 5 * 86400, NOW - 9 * 86400, NOW, 24))  # Plex idle for days: no verdict
        self.assertIsNone(sh.evaluate(NOW - H, NOW - 20 * H, NOW, 24))           # import lag within 24 h
        self.assertIn("no listens", sh.evaluate(NOW - H, None, NOW, 24))
        self.assertIn("47 h older", sh.evaluate(NOW - H, NOW - 48 * H, NOW, 24))


class TestCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [
            patch.object(config, "APP_SUPPORT_STATE_DIR", self.tmp.name),
            patch.object(sh, "enabled_providers", return_value=["listenbrainz", "lastfm"]),
            patch.object(sh.alerts, "add", return_value=True),
        ]
        for p in self.patches:
            p.start()
        self.add = sh.alerts.add

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def _run(self, now, listens, plex=NOW - H, force=False):
        return sh.check(now=now, force=force, plex_fn=lambda _now: plex, listen_fn=lambda p: listens[p])

    def test_alerts_only_the_stale_service(self):
        res = self._run(NOW, {"listenbrainz": NOW - 50 * H, "lastfm": NOW - 2 * H})
        self.assertTrue(res["providers"]["listenbrainz"]["stale"])
        self.assertFalse(res["providers"]["lastfm"]["stale"])
        self.add.assert_called_once()
        kind, text, ip = self.add.call_args[0]
        self.assertEqual((kind, ip), ("scrobble_stale", "listenbrainz"))
        self.assertIn("ListenBrainz stopped updating", text)

    @patch.object(sh, "enabled_providers", return_value=["listenbrainz"])
    def test_throttled_then_realerts_daily_and_clears_on_recovery(self, _ep):
        stale = {"listenbrainz": NOW - 50 * H}
        self._run(NOW, stale)
        self.assertTrue(self._run(NOW + H, stale)["skipped"])                           # within 6 h: skipped
        self._run(NOW + 7 * H, stale, plex=NOW + 6 * H)                                 # checked, still stale, < 24 h
        self.assertEqual(self.add.call_count, 1)
        self._run(NOW + 25 * H, stale, plex=NOW + 24 * H)                               # a day later: re-alert
        self.assertEqual(self.add.call_count, 2)
        healthy = self._run(NOW + 32 * H, {"listenbrainz": NOW + 30 * H}, plex=NOW + 31 * H)
        self.assertFalse(healthy["providers"]["listenbrainz"]["stale"])
        self.assertEqual(healthy["providers"]["listenbrainz"]["alerted"], 0)
        self._run(NOW + 39 * H, stale, plex=NOW + 38 * H)                               # broken again: alerts at once
        self.assertEqual(self.add.call_count, 3)

    def test_errors_and_plex_offline(self):
        def boom(_):
            raise OSError("offline")
        res = sh.check(now=NOW, force=True, plex_fn=boom, listen_fn=lambda p: None)
        self.assertFalse(any(v["stale"] for v in res["providers"].values()))       # no Plex reference: no verdict

        # First transient lookup error defers alert and keeps stale=False
        res1 = sh.check(now=NOW, force=True, plex_fn=lambda _n: NOW - H, listen_fn=boom)
        self.assertFalse(any(v["stale"] for v in res1["providers"].values()))
        self.assertTrue(all(v["consecutive_errors"] == 1 for v in res1["providers"].values()))
        self.add.assert_not_called()

        # Second consecutive lookup error marks stale=True and alerts
        res2 = sh.check(now=NOW + 7 * H, force=False, plex_fn=lambda _n: NOW + 6 * H, listen_fn=boom)
        self.assertTrue(all(v["stale"] for v in res2["providers"].values()))
        self.assertTrue(all(v["consecutive_errors"] == 2 for v in res2["providers"].values()))
        self.assertEqual(self.add.call_count, 2)

    def test_current_status_and_single_provider_recovery(self):
        # Seed both providers as stale (lastfm from lookup errors, listenbrainz from lag)
        self._run(NOW, {"listenbrainz": NOW - 50 * H, "lastfm": None})
        self._run(NOW + 7 * H, {"listenbrainz": NOW - 50 * H, "lastfm": None}, plex=NOW + 6 * H)

        cur = sh.current_status()
        self.assertEqual(cur["last_check"], NOW + 7 * H)
        self.assertTrue(cur["providers"]["lastfm"]["stale"])
        self.assertTrue(cur["providers"]["listenbrainz"]["stale"])

        # Recover only lastfm via check_provider; listenbrainz and last_check stay untouched
        rec = sh.check_provider(
            "lastfm",
            now=NOW + 8 * H,
            plex_fn=lambda _n: NOW + 7 * H,
            listen_fn=lambda _p: NOW + 6 * H,
        )
        self.assertFalse(rec["stale"])
        self.assertEqual(rec["consecutive_errors"], 0)

        after = sh.current_status()
        self.assertEqual(after["last_check"], NOW + 7 * H)
        self.assertFalse(after["providers"]["lastfm"]["stale"])
        self.assertTrue(after["providers"]["listenbrainz"]["stale"])

        # Even if Plex is temporarily offline, a live fetch clears a prior lookup-error stale state
        self._run(NOW + 15 * H, {"listenbrainz": NOW - 50 * H, "lastfm": None}, plex=NOW + 14 * H)
        self._run(NOW + 22 * H, {"listenbrainz": NOW - 50 * H, "lastfm": None}, plex=NOW + 21 * H)
        self.assertTrue(sh.current_status()["providers"]["lastfm"]["stale"])
        rec_offline_plex = sh.check_provider(
            "lastfm",
            now=NOW + 23 * H,
            plex_fn=lambda _n: None,
            listen_fn=lambda _p: NOW + 22 * H,
        )
        self.assertFalse(rec_offline_plex["stale"])
        self.assertEqual(rec_offline_plex["newest"], NOW + 22 * H)

    def test_nothing_enabled_is_quiet(self):
        with patch.object(sh, "enabled_providers", return_value=[]):
            self.assertEqual(self._run(NOW, {}, force=True)["providers"], {})
        self.add.assert_not_called()


class TestEnabledProviders(unittest.TestCase):
    def test_needs_toggle_and_username(self):
        with patch.object(config, "listenbrainz_enabled", return_value=True), \
             patch.object(config, "lastfm_enabled", return_value=False), \
             patch.object(sh.listenbrainz_client, "_get_configured_username", return_value="me"):
            self.assertEqual(sh.enabled_providers(), ["listenbrainz"])
        with patch.object(config, "listenbrainz_enabled", return_value=True), \
             patch.object(config, "lastfm_enabled", return_value=False), \
             patch.object(sh.listenbrainz_client, "_get_configured_username", return_value=""):
            self.assertEqual(sh.enabled_providers(), [])


class TestLastfmProRequiredHealthAndSummary(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        lastfm_errors.clear_last_error()
        self.patches = [
            patch.object(config, "APP_SUPPORT_STATE_DIR", self.tmp.name),
            patch.object(sh, "enabled_providers", return_value=["lastfm"]),
            patch.object(sh.alerts, "add", return_value=True),
            patch.object(config, "lastfm_enabled", return_value=True),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        lastfm_errors.clear_last_error()
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    @patch("urllib.request.urlopen")
    def test_error_33_marks_stale_immediately_and_updates_summary(self, mock_urlopen):
        err_body = json.dumps({"message": "Pro Required", "error": 33}).encode("utf-8")
        mock_urlopen.side_effect = urllib.error.HTTPError(
            "https://ws.audioscrobbler.com/2.0/", 403, "Forbidden", {}, io.BytesIO(err_body)
        )
        # Recent tracks call fails with HTTP 403 error 33 and records the lastfm_errors state
        tracks = lastfm_client.get_user_recent_tracks(username="example_user", api_key="free_key", use_cache=False)
        self.assertEqual(tracks, [])
        self.assertEqual((lastfm_errors.get_last_error() or {}).get("code"), 33)

        # Single check() immediately marks stale=True (no 2-error deferral) with Pro-Required reason & hint
        res = sh.check(now=NOW, force=True, plex_fn=lambda _n: NOW - H, listen_fn=lambda _p: None)
        entry = res["providers"]["lastfm"]
        self.assertTrue(entry["stale"])
        self.assertEqual(entry["error_kind"], "pro_required")
        self.assertIn("Last.fm Pro", entry["reason"])
        self.assertIn("ListenBrainz", entry["hint"])
        sh.alerts.add.assert_called_once()

        # Provider summary reports error instead of claiming "active"
        with patch.object(config, "get_config", side_effect=lambda k, d="": "example_user" if k == "LASTFM_USERNAME" else d):
            lfm_sum = provider_summary._get_lastfm_summary()
        self.assertEqual(lfm_sum["status"], "error")
        self.assertIn("Error 33", lfm_sum["headline"])
        self.assertNotIn("active for @example_user", lfm_sum["headline"])

    def test_check_provider_persists_pro_required_even_when_plex_idle(self):
        lastfm_errors.record_last_error(33, "Pro Required", http_status=403)
        status = sh.check_provider("lastfm", now=NOW, plex_fn=lambda _n: None, listen_fn=lambda _p: None)
        self.assertTrue(status["stale"])
        self.assertEqual(status["error_kind"], "pro_required")
        self.assertIn("ListenBrainz", status["hint"])


if __name__ == "__main__":
    unittest.main()
