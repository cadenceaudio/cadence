"""Pins what `discover_servers` returns (the Mac UI reads these keys) and that an empty saved PLEX_URL falls back."""
import io
import json
import unittest
from unittest.mock import patch

import plex_client

RESOURCES = [{
    "name": "Mac Studio", "clientIdentifier": "abc", "provides": "server", "accessToken": "srv-token",
    "connections": [{"local": True, "address": "10.0.0.5", "port": 32400, "uri": "https://x.plex.direct:32400"}],
}, {"name": "Some Player", "provides": "player", "connections": []}]


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class TestDiscoveryShape(unittest.TestCase):
    def test_server_entries_use_uri_and_access_token_keys(self):
        with patch("plex_client.urllib.request.urlopen", return_value=_Resp(json.dumps(RESOURCES).encode())), \
             patch("plex_client.update_connections_from_resources"):
            res = plex_client.discover_servers("user-token")
        self.assertTrue(res["success"])
        self.assertEqual(len(res["servers"]), 1)
        server = res["servers"][0]
        self.assertEqual(server["name"], "Mac Studio")
        self.assertEqual(server["uri"], "http://10.0.0.5:32400")
        self.assertEqual(server["access_token"], "srv-token")
        self.assertTrue(server["connections"])

    def test_empty_saved_plex_url_does_not_become_bare_identity_path(self):
        seen = []

        def fake_urlopen(req, *a, **k):
            seen.append(req.full_url if hasattr(req, "full_url") else str(req))
            raise OSError("stop")

        with patch("plex_client.get_config", side_effect=lambda k, d=None: "" if k == "PLEX_URL" else d), \
             patch("plex_client.urllib.request.urlopen", side_effect=fake_urlopen):
            plex_client.test_connection(base_url="", token="t")
        self.assertTrue(seen)
        self.assertTrue(all(u.startswith("http") for u in seen), seen)


if __name__ == "__main__":
    unittest.main()
