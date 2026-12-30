"""Tests for shared self-signed / private-CA TLS policy across self-hosted services."""

import json
import os
import ssl
import unittest
from unittest.mock import MagicMock, patch

from core import http_compat, tls_policy
import artwork_cache
import config
try:
    import equilibrium_bridge_lan
except ImportError:
    equilibrium_bridge_lan = None
import koito_adapter
import listenbrainz_client
import navidrome_client
import plex_client
from dj import audiomuse_client, sonic_graph
from providers.music.jellyfin_provider import JellyfinMusicProvider
from web import art as web_art


def _mock_urlopen_response(payload=b'{"status": "ok"}', content_type="application/json"):
    resp = MagicMock()
    resp.status = 200
    resp.headers = {"Content-Type": content_type}
    resp.read.return_value = payload
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


def _assert_unverified_ctx(testcase, mock_open):
    ctx = mock_open.call_args.kwargs.get("context")
    testcase.assertIsInstance(ctx, ssl.SSLContext)
    testcase.assertEqual(ctx.verify_mode, ssl.CERT_NONE)
    testcase.assertFalse(ctx.check_hostname)


class TlsPolicyUnitTests(unittest.TestCase):
    def test_private_internal_and_lan_host_detection(self):
        for host in (
            "localhost",
            "koito.home.internal",
            "scrobble.home.internal",
            "plex.home.internal",
            "optiplex1.internal",
            "nas.lan",
            "media.home",
            "router.home.arpa",
            "mac.local",
            "node.tailnet.ts.net",
            "optiplex1",
            "192.168.50.10",
            "10.0.0.5",
        ):
            self.assertTrue(tls_policy.is_local_or_lan_host(host), msg=f"Expected private/LAN: {host}")

        for host in ("example.com", "api.listenbrainz.org", "plex.tv", "8.8.8.8"):
            self.assertFalse(tls_policy.is_local_or_lan_host(host), msg=f"Expected public: {host}")

    def test_ssl_context_for_url_rules(self):
        self.assertIsNone(tls_policy.ssl_context_for_url("http://koito.home.internal", allow_self_signed=True))
        self.assertIsNone(tls_policy.ssl_context_for_url("https://example.com"))
        self.assertIsNone(tls_policy.ssl_context_for_url("https://api.listenbrainz.org/1/", allow_self_signed=True))
        self.assertIsNone(tls_policy.ssl_context_for_url("https://plex.tv/api/v2", allow_self_signed=True))

        for url in (
            "https://koito.home.internal/apis/web/v1/listens",
            "https://scrobble.home.internal/1/",
            "https://plex.home.internal:443",
            "https://192.168.50.20:8096",
        ):
            ctx = tls_policy.ssl_context_for_url(url)
            self.assertIsInstance(ctx, ssl.SSLContext, msg=url)
            self.assertEqual(ctx.verify_mode, ssl.CERT_NONE)
            self.assertFalse(ctx.check_hostname)

        custom_ctx = tls_policy.ssl_context_for_url("https://music.custom.org", allow_self_signed=True)
        self.assertIsInstance(custom_ctx, ssl.SSLContext)
        self.assertEqual(custom_ctx.verify_mode, ssl.CERT_NONE)

    @unittest.skipIf(equilibrium_bridge_lan is None, "Equilibrium excluded in public export")
    def test_equilibrium_bridge_supports_home_internal(self):
        self.assertTrue(equilibrium_bridge_lan.is_local_or_lan_host("bridge.home.internal"))
        ctx = equilibrium_bridge_lan._ssl_context_for_url("https://bridge.home.internal:8766")
        self.assertIsInstance(ctx, ssl.SSLContext)
        self.assertEqual(ctx.verify_mode, ssl.CERT_NONE)


class ServiceClientsSelfSignedTests(unittest.TestCase):
    def test_koito_adapter_ignores_self_signed_cert(self):
        with patch("urllib.request.urlopen", return_value=_mock_urlopen_response(b'{"items": []}')) as m:
            ok, data, status, _ = koito_adapter.http_get_json("https://koito.home.internal/apis/web/v1/listens")
        self.assertTrue(ok)
        self.assertEqual(status, "healthy")
        self.assertEqual(data, {"items": []})
        _assert_unverified_ctx(self, m)

    def test_listenbrainz_custom_mirror_ignores_cert_while_official_stays_verified(self):
        with patch("urllib.request.urlopen", return_value=_mock_urlopen_response(b'{"payload": {"listens": []}}')) as m:
            listenbrainz_client.get_user_listens(
                username="tester",
                count=1,
                use_cache=False,
                server_url="https://scrobble.home.internal/1/",
            )
            _assert_unverified_ctx(self, m)

            m.reset_mock()
            listenbrainz_client.get_user_listens(
                username="tester",
                count=1,
                use_cache=False,
                server_url="https://api.listenbrainz.org/1/",
            )
            self.assertNotIn("context", m.call_args.kwargs)

    def test_http_compat_and_navidrome_ignore_self_signed_cert(self):
        sub_ok = json.dumps({"subsonic-response": {"status": "ok"}}).encode("utf-8")
        with patch("urllib.request.urlopen", return_value=_mock_urlopen_response(sub_ok)) as m:
            r = http_compat.get("https://navidrome.home.internal/rest/ping.view", timeout=3)
            self.assertTrue(r.ok)
            _assert_unverified_ctx(self, m)

            m.reset_mock()
            ok, _, err = navidrome_client._send_subsonic_request(
                "ping", base_url="https://navidrome.home.internal", username="u", password="p"
            )
            self.assertTrue(ok, err)
            _assert_unverified_ctx(self, m)

    def test_jellyfin_provider_ignores_self_signed_cert(self):
        with patch.dict(os.environ, {"JELLYFIN_URL": "https://jellyfin.home.internal", "JELLYFIN_API_KEY": "k"}), \
             patch("urllib.request.urlopen", return_value=_mock_urlopen_response(b'{"Version": "10.9"}')) as m:
            self.assertTrue(JellyfinMusicProvider().is_healthy())
            _assert_unverified_ctx(self, m)

    def test_audiomuse_ignores_self_signed_cert(self):
        with patch("urllib.request.urlopen", return_value=_mock_urlopen_response(b'{"status": "ok"}')) as m:
            res = audiomuse_client.check_audiomuse_health(base_url="https://audiomuse.home.internal", token="")
            self.assertEqual(res["status"], "ok")
            _assert_unverified_ctx(self, m)

    def test_plex_sonic_and_sonic_graph_ignore_self_signed_cert(self):
        payload = json.dumps({"MediaContainer": {"Metadata": [{"ratingKey": "42", "distance": 0.1}]}}).encode("utf-8")
        with patch("urllib.request.urlopen", return_value=_mock_urlopen_response(payload)) as m:
            keys = plex_client.get_sonically_similar_tracks(
                10, base_url="https://plex.home.internal", token="tok"
            )
            self.assertEqual(keys, [42])
            _assert_unverified_ctx(self, m)

            m.reset_mock()
            with patch.object(config, "get_config", side_effect=lambda k, d="": "https://plex.home.internal" if k == "PLEX_URL" else "tok"):
                neighbors = sonic_graph._fetch_plex(10, 5)
            self.assertEqual(len(neighbors), 1)
            _assert_unverified_ctx(self, m)

    def test_artwork_fetchers_ignore_self_signed_cert(self):
        img_bytes = b"\xff\xd8\xff\xe0" + b"x" * 300
        with patch("urllib.request.urlopen", return_value=_mock_urlopen_response(img_bytes, "image/jpeg")) as m:
            with patch.object(config, "PLEX_URL", "https://plex.home.internal"), \
                 patch.object(config, "PLEX_TOKEN", "tok"):
                got = artwork_cache._fetch_from_plex(123)
            self.assertIsNotNone(got)
            _assert_unverified_ctx(self, m)

            m.reset_mock()
            with patch.dict(os.environ, {"NAVIDROME_URL": "https://navidrome.home.internal", "NAVIDROME_USER": "u", "NAVIDROME_PASSWORD": "p"}):
                body, _ = web_art._fetch_navidrome_art("al-1", 300)
            self.assertEqual(body, img_bytes)
            _assert_unverified_ctx(self, m)


if __name__ == "__main__":
    unittest.main()
