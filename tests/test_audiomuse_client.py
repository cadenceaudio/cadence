"""
tests/test_audiomuse_client.py
Comprehensive unit tests for AudioMuse-AI client, fallback logic, diagnostics,
and zero-failure tolerance when AudioMuse is unconfigured, offline, or scanning.
"""
import io
import json
import unittest
import urllib.error
from unittest.mock import MagicMock, patch

from dj import audiomuse_client
from dj.sonic_bridge import get_similar_tracks_unified
import logger


def _create_mock_response(data: bytes, status: int = 200):
    """Helper creating a context-manager compliant mock for urllib.request.urlopen."""
    resp = MagicMock()
    resp.status = status
    resp.read.return_value = data
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


class TestAudioMuseClient(unittest.TestCase):

    def test_unconfigured_behavior(self):
        """When URL is empty, health returns unconfigured and similar tracks returns []."""
        with patch.object(audiomuse_client, "_get_settings", return_value=("", "", False)):
            health = audiomuse_client.check_audiomuse_health()
            self.assertEqual(health["status"], "unconfigured")
            self.assertIn("not configured", health["message"])

            similar = audiomuse_client.get_sonically_similar_tracks(12345)
            self.assertEqual(similar, [])

    @patch("urllib.request.urlopen")
    def test_offline_connection_refused(self, mock_urlopen):
        """When AudioMuse server is offline (connection refused), return structured error, never crash."""
        mock_urlopen.side_effect = urllib.error.URLError("Connection refused")

        health = audiomuse_client.check_audiomuse_health(base_url="http://audiomuse.test:8000")
        self.assertEqual(health["status"], "error")
        self.assertIn("Connection refused", health["hint"])

        similar = audiomuse_client.get_sonically_similar_tracks(12345, base_url="http://audiomuse.test:8000")
        self.assertEqual(similar, [])

    @patch("urllib.request.urlopen")
    def test_timeout_handling(self, mock_urlopen):
        """When request times out, return structured error and empty list without raising."""
        mock_urlopen.side_effect = TimeoutError("Request timed out")

        health = audiomuse_client.check_audiomuse_health(base_url="http://audiomuse.test:8000", timeout=1.0)
        self.assertEqual(health["status"], "error")
        self.assertIn("timed out", health["message"].lower())

        similar = audiomuse_client.get_sonically_similar_tracks(12345, base_url="http://audiomuse.test:8000")
        self.assertEqual(similar, [])

    @patch("urllib.request.urlopen")
    def test_unauthorized_token(self, mock_urlopen):
        """When token is rejected (401), report authentication error with clear hint."""
        health_resp = _create_mock_response(b'{"status": "ok"}')

        def side_effect(req, *args, **kwargs):
            if "health" in req.full_url:
                return health_resp
            raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, None)

        mock_urlopen.side_effect = side_effect

        health = audiomuse_client.check_audiomuse_health(
            base_url="http://audiomuse.test:8000",
            token="invalid_token",
        )
        self.assertEqual(health["status"], "error")
        self.assertIn("API token failed", health["message"])

    @patch("urllib.request.urlopen")
    def test_healthy_and_similar_tracks_success(self, mock_urlopen):
        """When online and healthy, return status: ok and parsed rating keys."""
        resp_health = _create_mock_response(b'{"status": "ok"}')
        resp_similar = _create_mock_response(json.dumps([
            {"item_id": 1001, "score": 0.95},
            {"item_id": 1002, "score": 0.88},
            {"item_id": 1003, "score": 0.81},
        ]).encode("utf-8"))

        def side_effect(req, *args, **kwargs):
            if "health" in req.full_url:
                return resp_health
            return resp_similar

        mock_urlopen.side_effect = side_effect

        health = audiomuse_client.check_audiomuse_health(
            base_url="http://audiomuse.test:8000",
            token="valid_token",
        )
        self.assertEqual(health["status"], "ok")
        self.assertIn("Authenticated", health["message"])

        rks = audiomuse_client.get_sonically_similar_tracks(
            500,
            limit=5,
            base_url="http://audiomuse.test:8000",
            token="valid_token",
        )
        self.assertEqual(rks, [1001, 1002, 1003])

    def test_extract_rating_keys_payload_variants(self):
        """Verifies _extract_rating_keys safely parses various API schema formats."""
        # 1. Plain int list
        self.assertEqual(audiomuse_client._extract_rating_keys([10, 20, 30]), [10, 20, 30])
        # 2. String digit list
        self.assertEqual(audiomuse_client._extract_rating_keys(["101", "102"]), [101, 102])
        # 3. List of dicts with item_id
        self.assertEqual(
            audiomuse_client._extract_rating_keys([{"item_id": "50"}, {"item_id": 60}]),
            [50, 60],
        )
        # 4. List of dicts with ratingKey
        self.assertEqual(
            audiomuse_client._extract_rating_keys([{"ratingKey": 77}, {"id": 88}]),
            [77, 88],
        )
        # 5. Wrapped dictionary
        self.assertEqual(
            audiomuse_client._extract_rating_keys({"tracks": [{"item_id": 99}, {"item_id": 100}]}),
            [99, 100],
        )
        # 6. Malformed entries ignored
        self.assertEqual(
            audiomuse_client._extract_rating_keys([{"item_id": "invalid"}, None, "bad", 42]),
            [42],
        )

    @patch("plex_client.get_sonically_similar_tracks")
    @patch("dj.audiomuse_client.get_sonically_similar_tracks")
    def test_unified_sonic_resolver_fallback(self, mock_am_similar, mock_plex_similar):
        """Unified resolver tries AudioMuse first; if empty or fails, falls back to Plex."""
        mock_plex_similar.return_value = [999, 888]

        # Scenario A: AudioMuse returns empty -> Plex fallback
        mock_am_similar.return_value = []
        with patch("config.AUDIOMUSE_ENABLED", True), patch("config.PREFER_AUDIOMUSE", True):
            res = get_similar_tracks_unified(100, limit=2)
            self.assertEqual(res, [999, 888])
            mock_am_similar.assert_called_with(100, limit=2)
            mock_plex_similar.assert_called_with(100, limit=2)

        # Scenario B: AudioMuse returns results -> Plex is bypassed
        mock_am_similar.reset_mock()
        mock_plex_similar.reset_mock()
        mock_am_similar.return_value = [111, 222]
        with patch("config.AUDIOMUSE_ENABLED", True), patch("config.PREFER_AUDIOMUSE", True):
            res = get_similar_tracks_unified(100, limit=2)
            self.assertEqual(res, [111, 222])
            mock_am_similar.assert_called_with(100, limit=2)
            mock_plex_similar.assert_not_called()

        # Scenario C: AudioMuse disabled -> Direct Plex call
        mock_am_similar.reset_mock()
        mock_plex_similar.reset_mock()
        with patch("config.AUDIOMUSE_ENABLED", False):
            res = get_similar_tracks_unified(100, limit=2)
            self.assertEqual(res, [999, 888])
            mock_am_similar.assert_not_called()
            mock_plex_similar.assert_called_with(100, limit=2)

    def test_system_diagnostics_service_report(self):
        """run_system_diagnostics must report audiomuse status under services."""
        mock_config = MagicMock()
        mock_config.PLEX_URL = ""
        mock_config.HEVY_API_KEY = ""
        mock_config.GEMINI_API_KEY = ""
        mock_config.AUDIOMUSE_ENABLED = False
        mock_config.DB_PATH = None

        res = logger.run_system_diagnostics(mock_config)
        self.assertIn("audiomuse", res["services"])
        self.assertEqual(res["services"]["audiomuse"]["status"], "unconfigured")

    @patch("urllib.request.urlopen")
    def test_get_audiomuse_status_scanning_and_idle(self, mock_urlopen):
        """get_audiomuse_status detects active background scanning progress or idle state."""
        resp_health = _create_mock_response(b'{"status": "ok"}')
        resp_tasks_scanning = _create_mock_response(json.dumps([
            {"status": "running", "progress": 42.5, "current": 850, "total": 2000, "task_name": "Library Analysis"}
        ]).encode("utf-8"))

        def side_effect(req, *args, **kwargs):
            if "health" in req.full_url:
                return resp_health
            if "active_tasks" in req.full_url:
                return resp_tasks_scanning
            return _create_mock_response(b'{}')

        mock_urlopen.side_effect = side_effect

        st = audiomuse_client.get_audiomuse_status(
            base_url="http://audiomuse.test:8000",
            token="valid_token",
        )
        self.assertEqual(st["status"], "ok")
        self.assertTrue(st["is_scanning"])
        self.assertEqual(st["progress_pct"], 42.5)
        self.assertIn("42.5%", st["summary"])
        self.assertIn("850 tracks analyzed", st["summary"])

    @patch("plex_client.get_sonically_similar_tracks")
    @patch("dj.audiomuse_client.get_sonically_similar_tracks")
    def test_get_similar_tracks_with_provider(self, mock_am_similar, mock_plex_similar):
        """get_similar_tracks_with_provider accurately attributes source engine."""
        from dj.sonic_bridge import get_similar_tracks_with_provider

        # 1. AudioMuse succeeds
        mock_am_similar.return_value = [101, 102]
        mock_plex_similar.return_value = [201, 202]
        with patch("config.AUDIOMUSE_ENABLED", True), patch("config.PREFER_AUDIOMUSE", True):
            rks, provider = get_similar_tracks_with_provider(500)
            self.assertEqual(rks, [101, 102])
            self.assertEqual(provider, "audiomuse")

        # 2. AudioMuse returns empty -> Falls back to Plex
        mock_am_similar.return_value = []
        with patch("config.AUDIOMUSE_ENABLED", True), patch("config.PREFER_AUDIOMUSE", True):
            rks, provider = get_similar_tracks_with_provider(500)
            self.assertEqual(rks, [201, 202])
            self.assertEqual(provider, "plex")

        # 3. AudioMuse disabled -> Direct Plex
        mock_am_similar.reset_mock()
        with patch("config.AUDIOMUSE_ENABLED", False):
            rks, provider = get_similar_tracks_with_provider(500)
            self.assertEqual(rks, [201, 202])
            self.assertEqual(provider, "plex")
            mock_am_similar.assert_not_called()

        # 4. Both empty/fail -> Returns empty and 'none' without raising
        mock_plex_similar.return_value = []
        with patch("config.AUDIOMUSE_ENABLED", False):
            rks, provider = get_similar_tracks_with_provider(500)
            self.assertEqual(rks, [])
            self.assertEqual(provider, "none")

    def test_library_db_quarantined_tracks_count(self):
        """library_db.get_quarantined_tracks_count returns an integer without error."""
        import library_db
        cnt = library_db.get_quarantined_tracks_count()
        self.assertIsInstance(cnt, int)
        self.assertGreaterEqual(cnt, 0)


if __name__ == "__main__":
    unittest.main()
