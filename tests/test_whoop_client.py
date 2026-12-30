#!/usr/bin/env python3
"""
Unit tests for zero-dependency WHOOP 4.0 OAuth2 client, provider, and CLI commands.
Hermetic & offline: strictly mocks network calls.
"""
import io
import json
import unittest
from unittest.mock import MagicMock, patch
import urllib.error

import config
from providers.biometrics.whoop_provider import WhoopBiometricProvider
import whoop_client
from commands import cli_whoop


class TestWhoopOAuthClient(unittest.TestCase):
    def setUp(self):
        self._orig_env = dict(config.os.environ)

    def tearDown(self):
        config.os.environ.clear()
        config.os.environ.update(self._orig_env)

    def test_build_authorization_url_missing_client_id(self):
        """Verifies WhoopAuthError is raised when no client_id is provided or configured."""
        config.os.environ["WHOOP_CLIENT_ID"] = ""
        with self.assertRaises(whoop_client.WhoopAuthError):
            whoop_client.build_authorization_url(client_id="")

    def test_build_authorization_url_success(self):
        """Verifies properly formed OAuth 2.0 authorization URL."""
        url, state = whoop_client.build_authorization_url(
            client_id="test_client_id",
            redirect_uri="https://localhost:8977/callback",
            state="test_state",
        )
        self.assertIn("https://api.prod.whoop.com/oauth/oauth2/auth", url)
        self.assertIn("client_id=test_client_id", url)
        self.assertIn("redirect_uri=https%3A%2F%2Flocalhost%3A8977%2Fcallback", url)
        self.assertIn("response_type=code", url)
        self.assertIn("scope=offline", url)
        self.assertEqual(state, "test_state")

    @patch("whoop_client.urllib.request.urlopen")
    def test_post_oauth_token_success(self, mock_urlopen):
        """Verifies token endpoint POST parses json payload."""
        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps({
            "access_token": "mock_access_tok_123",
            "refresh_token": "mock_refresh_tok_456",
            "expires_in": 3600,
        }).encode("utf-8")
        mock_urlopen.return_value.__enter__.return_value = mock_resp

        res = whoop_client._post_oauth_token({"grant_type": "authorization_code"})
        self.assertEqual(res["access_token"], "mock_access_tok_123")
        self.assertEqual(res["refresh_token"], "mock_refresh_tok_456")

    @patch("whoop_client.urllib.request.urlopen")
    def test_post_oauth_token_http_error(self, mock_urlopen):
        """Verifies HTTPError is wrapped in WhoopAuthError with error body."""
        fp = io.BytesIO(b'{"error": "invalid_grant"}')
        mock_urlopen.side_effect = urllib.error.HTTPError(
            url="https://api.prod.whoop.com/oauth/oauth2/token",
            code=400,
            msg="Bad Request",
            hdrs={},
            fp=fp,
        )
        with self.assertRaises(whoop_client.WhoopAuthError) as ctx:
            whoop_client._post_oauth_token({"grant_type": "authorization_code"})
        self.assertIn("HTTP 400", str(ctx.exception))
        self.assertIn("invalid_grant", str(ctx.exception))

    @patch("whoop_client._post_oauth_token")
    @patch("config.set_env_variable")
    def test_exchange_code_for_tokens(self, mock_set_env, mock_post):
        """Verifies code exchange calls endpoint and persists tokens."""
        mock_post.return_value = {
            "access_token": "tok_new_123",
            "refresh_token": "ref_new_456",
        }
        res = whoop_client.exchange_code_for_tokens(
            code="auth_code_xyz",
            client_id="cid_abc",
            client_secret="sec_xyz",
            redirect_uri="https://localhost:8977/callback",
        )
        self.assertEqual(res["access_token"], "tok_new_123")
        mock_set_env.assert_any_call("WHOOP_CLIENT_ID", "cid_abc")
        mock_set_env.assert_any_call("WHOOP_CLIENT_SECRET", "sec_xyz")
        mock_set_env.assert_any_call("WHOOP_OAUTH_ACCESS_TOKEN", "tok_new_123")
        mock_set_env.assert_any_call("WHOOP_OAUTH_REFRESH_TOKEN", "ref_new_456")

    @patch("whoop_client._post_oauth_token")
    @patch("config.set_env_variable")
    def test_refresh_oauth_tokens(self, mock_set_env, mock_post):
        """Verifies token refresh call and persistence."""
        mock_post.return_value = {
            "access_token": "tok_refreshed_789",
            "refresh_token": "ref_rotated_999",
        }
        res = whoop_client.refresh_oauth_tokens(
            refresh_token="ref_old",
            client_id="cid_abc",
            client_secret="sec_xyz",
        )
        self.assertEqual(res["access_token"], "tok_refreshed_789")
        mock_set_env.assert_any_call("WHOOP_OAUTH_ACCESS_TOKEN", "tok_refreshed_789")
        mock_set_env.assert_any_call("WHOOP_OAUTH_REFRESH_TOKEN", "ref_rotated_999")

    @patch("whoop_client.refresh_oauth_tokens")
    @patch("whoop_client.urllib.request.urlopen")
    def test_whoop_client_automatic_401_refresh(self, mock_urlopen, mock_refresh):
        """Verifies WhoopClient intercepts 401 and transparently retries with fresh token."""
        mock_refresh.return_value = {
            "access_token": "refreshed_tok_abc",
            "refresh_token": "new_ref_tok",
        }

        # 1st call returns 401; 2nd call returns 200 with profile
        err_fp = io.BytesIO(b'{"error": "token_expired"}')
        http_401 = urllib.error.HTTPError(
            url="https://api.prod.whoop.com/developer/v1/user/profile/basic",
            code=401,
            msg="Unauthorized",
            hdrs={},
            fp=err_fp,
        )

        success_resp = MagicMock()
        success_resp.status = 200
        success_resp.read.return_value = json.dumps({"user_id": 12345, "email": "test@whoop.com"}).encode("utf-8")

        mock_enter = MagicMock()
        mock_enter.status = 200
        mock_enter.read.return_value = json.dumps({"user_id": 12345, "email": "test@whoop.com"}).encode("utf-8")
        ctx_mock = MagicMock()
        ctx_mock.__enter__.return_value = mock_enter

        mock_urlopen.side_effect = [http_401, ctx_mock]

        client = whoop_client.WhoopClient(
            token="expired_tok",
            refresh_token="valid_ref_tok",
            client_id="cid_1",
            client_secret="csec_1",
        )
        data = client.request("/user/profile/basic")
        self.assertIsNotNone(data)
        self.assertEqual(data.get("user_id"), 12345)
        mock_refresh.assert_called_once()
        self.assertEqual(client.token, "refreshed_tok_abc")

    @patch.object(whoop_client.WhoopClient, "verify_credentials")
    def test_provider_test_connection(self, mock_verify):
        """Verifies WhoopBiometricProvider test_connection behavior."""
        mock_verify.return_value = {
            "valid": True,
            "user_id": "user_42",
            "email": "athlete@example.com",
            "first_name": "Chris",
            "last_name": "Byrd",
        }
        client = whoop_client.WhoopClient(token="valid_token")
        p = WhoopBiometricProvider(client=client)
        res = p.test_connection()
        self.assertTrue(res["success"])
        self.assertTrue(res["valid"])
        self.assertIn("Chris (athlete@example.com)", res["message"])

    @patch("commands.cli_whoop.emit_json")
    @patch.object(WhoopBiometricProvider, "test_connection")
    def test_cli_test_whoop(self, mock_test_conn, mock_emit):
        """Verifies cli_whoop.run_test_whoop dispatches and emits json."""
        mock_test_conn.return_value = {"success": True, "valid": True, "message": "Connected!"}
        args = MagicMock()
        args.whoop_client_id = "test_cid"
        args.whoop_client_secret = "test_csecret"
        args.whoop_token = "test_token"
        ret = cli_whoop.run_test_whoop(args)
        self.assertTrue(ret)
        mock_emit.assert_called_once_with({"success": True, "valid": True, "message": "Connected!"})

    @patch.object(whoop_client.WhoopClient, "sync_to_disk")
    @patch("commands.cli_whoop.emit_json")
    def test_cli_sync_whoop(self, mock_emit, mock_sync):
        """Verifies cli_whoop.run_sync_whoop calls sync_to_disk and emits normalized summary."""
        mock_sync.return_value = {
            "profile": {"email": "athlete@example.com", "user_id": "123"},
            "latest": {
                "day": "2026-11-06",
                "recovery_score": 98.0,
                "day_strain": 4.0,
                "resting_heart_rate": 67.0,
                "hrv_rmssd_ms": 35.0,
                "sleep_performance_pct": 80.0,
                "total_sleep_hours": 8.3,
                "spo2_pct": 95.1,
                "skin_temp_c": 33.9,
            },
        }
        args = MagicMock()
        args.whoop_client_id = "cid"
        args.whoop_client_secret = "sec"
        args.whoop_token = "tok"
        ret = cli_whoop.run_sync_whoop(args)
        self.assertTrue(ret)
        mock_emit.assert_called_once()
        res = mock_emit.call_args[0][0]
        self.assertTrue(res["success"])
        self.assertEqual(res["recovery_score"], 98.0)
        self.assertEqual(res["day_strain"], 4.0)
        self.assertEqual(res["hrv_rmssd_ms"], 35.0)

    def test_format_relative_sync_age(self):
        """Verifies relative freshness formatting across age tiers."""
        from providers.biometrics_summary import format_relative_sync_age
        self.assertEqual(format_relative_sync_age(None), "Not yet synced")
        self.assertEqual(format_relative_sync_age(0.005), "Updated just now")
        self.assertEqual(format_relative_sync_age(0.25), "Updated 15m ago")
        self.assertEqual(format_relative_sync_age(2.5, "2026-11-06"), "Day 2026-11-06 • Updated 2.5h ago")
        self.assertEqual(format_relative_sync_age(48.0), "Cached (2d old)")

    @patch("whoop_telemetry.load_whoop_telemetry")
    def test_get_whoop_summary_live(self, mock_load):
        """Verifies get_whoop_summary formats rich headline, pills, and relative freshness."""
        from providers.biometrics_summary import get_whoop_summary
        mock_load.return_value = {
            "recovery_score": 98.0,
            "day_strain": 4.0,
            "resting_heart_rate": 67.0,
            "hrv_rmssd_ms": 35.0,
            "spo2_pct": 95.1,
            "skin_temp_c": 33.9,
            "sleep_performance_pct": 80.0,
            "total_sleep_hours": 8.3,
            "source_age_hours": 0.25,
            "day": "2026-11-06",
        }
        with patch.object(whoop_client.WhoopClient, "is_configured", return_value=True):
            summary = get_whoop_summary()
            self.assertEqual(summary["status"], "connected")
            self.assertIn("Recovery 98%", summary["headline"])
            self.assertIn("Strain 4.0", summary["headline"])
            self.assertIn("HRV 35ms", summary["headline"])
            self.assertIn("Day 2026-11-06 • Updated 15m ago", summary["freshness"])
            labels = [p["label"] for p in summary["sample_highlights"]]
            self.assertIn("Recovery Score", labels)
            self.assertIn("Day Strain", labels)
            self.assertIn("Nocturnal Vitals", labels)
            self.assertIn("Sleep Performance", labels)


if __name__ == "__main__":
    unittest.main()
