"""Hermetic tests for Tier-2 Mac Companion pairing, auth isolation, HTTPS gate, and RPC."""
import base64
import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urlparse

import config
from web import cli as web_cli
from web import companion_devices, companion_events, companion_routes, devices, settings
from web.auth import Throttle


class _DummyHandler:
    def __init__(self, method="GET", body=b"", headers=None, secure=False):
        self.command = method
        self.headers = dict(headers or {})
        if body and "Content-Length" not in self.headers:
            self.headers["Content-Length"] = str(len(body))
        self.rfile = io.BytesIO(body)
        self.wfile = io.BytesIO()
        self.connection = object() if not secure else None
        self.resp_status = None
        self.resp_payload = None
        self.resp_bytes = None
        self.logs = []

    def _json(self, status, payload):
        self.resp_status = status
        self.resp_payload = payload

    def _send(self, status, data, ctype="application/octet-stream", extra=None):
        self.resp_status = status
        self.resp_bytes = data if isinstance(data, bytes) else data.encode("utf-8")

    def _log(self, ip, route, result, status, ts_user=""):
        self.logs.append((ip, route, result, status, ts_user))


class CompanionRpcTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old_app = config.APP_SUPPORT_DIR
        config.APP_SUPPORT_DIR = self._tmp.name
        companion_events.reset_for_tests()
        self.throttle = Throttle()
        self.cfg = settings.save({
            **settings.DEFAULTS,
            "enabled": True,
            "host_mode": True,
            "companion_enabled": True,
            "host_name": "StudioMini",
            "key": "master-web-key-123",
        })

    def tearDown(self):
        config.APP_SUPPORT_DIR = self._old_app
        self._tmp.cleanup()

    def _call(self, route, method="GET", body=None, headers=None, peer="127.0.0.1", ip="127.0.0.1", ts_user=""):
        raw = json.dumps(body).encode("utf-8") if body is not None else b""
        h = _DummyHandler(method=method, body=raw, headers=headers)
        companion_routes.handle_companion(
            h, route, urlparse("/api/" + route), self.cfg, peer, ip, ts_user, self.throttle
        )
        return h

    def test_rejects_when_host_mode_disabled(self):
        self.cfg = settings.save({**self.cfg, "host_mode": False, "companion_enabled": False})
        h = self._call("companion/ping")
        self.assertEqual(h.resp_status, 403)
        self.assertEqual(h.resp_payload["code"], "companion_disabled")

    def test_requires_https_on_non_loopback(self):
        h = self._call("companion/ping", peer="192.168.1.50", ip="192.168.1.50")
        self.assertEqual(h.resp_status, 426)
        self.assertEqual(h.resp_payload["code"], "https_required")

    def test_tier1_web_tokens_cannot_access_companion(self):
        # Create a real Tier-1 Web device token and verify it is rejected on Tier-2 routes.
        web_code = devices.create_code()["code"]
        web_tok = devices.redeem(web_code, "iPad")["token"]
        for tok in (web_tok, self.cfg["key"]):
            h = self._call("companion/ping", headers={"Authorization": f"Bearer {tok}"})
            self.assertEqual(h.resp_status, 403)
            self.assertEqual(h.resp_payload["code"], "companion_token_required")

    def test_pair_ping_revoke_lifecycle(self):
        code = companion_devices.create_code()["code"]
        pair = self._call("companion/pair", method="POST", body={"code": code, "name": "Chris MacBook Pro"})
        self.assertEqual(pair.resp_status, 200)
        tok = pair.resp_payload["token"]
        dev_id = pair.resp_payload["device_id"]
        self.assertEqual(pair.resp_payload["host_name"], "StudioMini")

        # Single-use code cannot be redeemed twice
        again = self._call("companion/pair", method="POST", body={"code": code, "name": "Replay"})
        self.assertEqual(again.resp_status, 401)

        ping = self._call("companion/ping", headers={"Authorization": f"Bearer {tok}"})
        self.assertEqual(ping.resp_status, 200)
        self.assertEqual(ping.resp_payload["device_name"], "Chris MacBook Pro")

        self.assertTrue(companion_devices.revoke(dev_id))
        after = self._call("companion/ping", headers={"Authorization": f"Bearer {tok}"})
        self.assertEqual(after.resp_status, 403)

    def test_rpc_validation_blocks_recursive_server_and_non_flags(self):
        for bad in ([], ["not-a-flag"], ["--web-server"], ["--daemon"], ["cli_actions.py", "--daemon"]):
            argv, err = companion_routes.validate_rpc_argv(bad)
            self.assertIsNone(argv)
            self.assertIsNotNone(err)
        argv, err = companion_routes.validate_rpc_argv(["cli_actions.py", "--status"])
        self.assertIsNone(err)
        self.assertEqual(argv, ["--status"])

    def test_worker_and_rpc_and_theme_sync(self):
        code = companion_devices.create_code()["code"]
        tok = companion_devices.redeem(code, "MacBook")["token"]
        auth = {"Authorization": f"Bearer {tok}"}

        w = self._call("companion/worker", method="POST", body={"op": "ping", "params": {}}, headers=auth)
        self.assertEqual(w.resp_status, 200)
        self.assertTrue(w.resp_payload["data"]["success"])

        with patch.object(companion_routes, "_run_rpc", return_value={
            "success": True, "exit_code": 0, "stdout": '{"ok":true}', "stderr": "", "duration_ms": 12
        }) as mock_rpc:
            stdin_b64 = base64.b64encode(b"secret=123").decode("ascii")
            r = self._call("companion/rpc", method="POST",
                           body={"argv": ["cli_actions.py", "--status"], "stdin_b64": stdin_b64},
                           headers=auth)
            self.assertEqual(r.resp_status, 200)
            self.assertEqual(r.resp_payload["exit_code"], 0)
            called_argv, called_stdin, _, _ = mock_rpc.call_args[0]
            self.assertEqual(called_argv, ["--status"])
            self.assertEqual(called_stdin, b"secret=123")

        t = self._call("companion/theme", method="POST",
                       body={"theme_id": "custom_host", "name": "Midnight", "accent": "#FFAA00"},
                       headers=auth)
        self.assertEqual(t.resp_status, 200)
        pref = web_cli._theme_pref()
        self.assertEqual(pref["theme_id"], "custom_host")
        self.assertEqual(pref["accent"], "#FFAA00")

    def test_server_handler_has_finite_socket_timeout(self):
        from web import server as web_server
        self.assertIsNotNone(web_server.Handler.timeout)
        self.assertGreater(web_server.Handler.timeout, 0)
        self.assertLessEqual(web_server.Handler.timeout, 60)

    def test_sse_stream_sets_socket_timeout_and_releases_slot_on_disconnect(self):
        import socket
        from urllib.parse import urlparse

        class _FakeConn:
            def __init__(self):
                self.opts = []
                self.timeout_val = None

            def setsockopt(self, level, optname, value):
                self.opts.append((level, optname, value))

            def settimeout(self, val):
                self.timeout_val = val

        class _BrokenWriter:
            def __init__(self):
                self.writes = 0

            def write(self, data):
                self.writes += 1
                if self.writes >= 2:
                    raise BrokenPipeError("sleeping client half-open socket")

            def flush(self):
                pass

        class _FakeSSEHandler:
            headers = {}

            def __init__(self):
                self.connection = _FakeConn()
                self.wfile = _BrokenWriter()

            def send_response(self, code):
                pass

            def send_header(self, k, v):
                pass

            def end_headers(self):
                pass

            def _log(self, *args, **kwargs):
                pass

            def _json(self, *args, **kwargs):
                pass

        handler = _FakeSSEHandler()
        before = companion_routes._active_streams
        with patch.object(companion_routes.companion_events, "wait_for_events", return_value=([], 0)):
            companion_routes._stream_events(handler, urlparse("/api/companion/events?since=0"), "127.0.0.1", "")
        self.assertEqual(companion_routes._active_streams, before)
        self.assertEqual(handler.connection.timeout_val, 10.0)
        self.assertIn((socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1), handler.connection.opts)

    def test_personal_mix_remove_allowed_and_clears_read_cache(self):
        argv, err = companion_routes.validate_rpc_argv([
            "cli_actions.py", "--personal-mix-remove=daily_mix", "--personal-mix-target=navidrome",
        ])
        self.assertIsNone(err)
        self.assertEqual(argv, ["--personal-mix-remove=daily_mix", "--personal-mix-target=navidrome"])
        self.assertNotIn("--personal-mix-remove", companion_routes._READ_ONLY_RPC_FLAGS)


if __name__ == "__main__":
    unittest.main()
