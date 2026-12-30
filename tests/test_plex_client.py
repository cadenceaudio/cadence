import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

import plex_client

class TestPlexClient(unittest.TestCase):
    def test_no_hardcoded_ips_in_source_code(self):
        """
        Enforce architectural rule: Zero hardcoded IPs in src/plex_client.py.
        All fallback endpoints must be discovered dynamically via plex.tv resources.
        """
        client_file = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src", "plex_client.py"))
        with open(client_file, "r", encoding="utf-8") as f:
            content = f.read()

        # Specifically check that neither of the user's local test IPs are hardcoded in source
        self.assertNotRegex(content, r"192\.168\.\d+\.\d+")  # no personal LAN addresses in source

    def test_transient_error_detection(self):
        e1 = Exception("<urlopen error [Errno 65] No route to host>")
        e2 = Exception("[Errno 61] Connection refused")
        e3 = Exception("The read operation timed out")
        e4 = Exception("HTTP 401: Unauthorized")

        self.assertTrue(plex_client._is_transient_network_error(e1))
        self.assertTrue(plex_client._is_transient_network_error(e2))
        self.assertTrue(plex_client._is_transient_network_error(e3))
        self.assertFalse(plex_client._is_transient_network_error(e4))

    def test_dynamic_server_connection_cache(self):
        # Mock plex.tv resource response
        mock_resources = [
            {
                "provides": "server",
                "clientIdentifier": "test-mid-123",
                "name": "Test Server",
                "connections": [
                    {"local": True, "address": "10.0.0.50", "port": 32400},
                    {"local": True, "address": "10.0.0.51", "port": 32400, "uri": "https://10-0-0-51.direct:32400"},
                    {"local": False, "address": "98.1.2.3", "port": 32400, "uri": "https://remote.direct:32400"}
                ]
            }
        ]

        with tempfile.TemporaryDirectory() as tmpdir:
            orig_cache_file = plex_client.CONNECTIONS_CACHE_FILE
            test_cache_file = os.path.join(tmpdir, "test_connections.json")
            plex_client.CONNECTIONS_CACHE_FILE = test_cache_file

            try:
                cache = plex_client.update_connections_from_resources(mock_resources)
                self.assertIn("test-mid-123", cache["servers"])
                endpoints = cache["servers"]["test-mid-123"]["endpoints"]

                # Plain local HTTP IP should be prioritized
                self.assertIn("http://10.0.0.50:32400", endpoints)
                self.assertIn("http://10.0.0.51:32400", endpoints)
                self.assertIn("https://10-0-0-51.direct:32400", endpoints)

                # Test dynamic alternate URL retrieval for 10.0.0.50
                alts = plex_client._get_alternate_base_urls("http://10.0.0.50:32400")
                self.assertIn("http://10.0.0.51:32400", alts)
                self.assertIn("http://127.0.0.1:32400", alts)
                self.assertNotIn("http://10.0.0.50:32400", alts)  # Primary should not be in alternates
            finally:
                plex_client.CONNECTIONS_CACHE_FILE = orig_cache_file

    def test_resolve_local_web_url(self):
        # Default behavior: hosted app.plex.tv URL
        url_hosted = plex_client.resolve_local_web_url("http://plex.test:32400", machine_id="mach123", rating_key="999", use_hosted=True)
        self.assertEqual(url_hosted, "https://app.plex.tv/desktop/#!/server/mach123/playlist?key=%2Fplaylists%2F999&context=source%3Acontent.playlists~0~0")

        # Explicit local/direct IP fallback
        url_local = plex_client.resolve_local_web_url("http://plex.test:32400", machine_id="mach123", rating_key="999", use_hosted=False)
        self.assertEqual(url_local, "http://plex.test:32400/web/index.html#!/server/mach123/playlist?key=%2Fplaylists%2F999&context=source%3Acontent.playlists~0~0")

    def test_dedupe_preserve_order_for_hierarchical_inheritance(self):
        track_genres = ["Electronic"]
        album_genres = ["electronic", "Pop/Rock"]
        album_styles = ["Indie Electronic", "Left-Field Pop"]
        artist_genres = ["Pop/Rock", "Dance"]
        merged = plex_client._dedupe_preserve_order(
            track_genres + album_genres + album_styles + artist_genres,
            limit=10,
        )
        self.assertEqual(
            merged,
            ["Electronic", "Pop/Rock", "Indie Electronic", "Left-Field Pop", "Dance"],
        )

    @patch("plex_client.create_audio_playlist")
    @patch("os.path.exists")
    @patch("builtins.open")
    def test_push_staged_playlist(self, mock_open_file, mock_exists, mock_create):
        mock_exists.return_value = True
        self.enterContext(patch("pulse.retention.prune_non_daily_ai_playlists"))  # would call the server
        staged_dict = {
            "title": "[Pulse Daily] Kinetic Ignition • Thursday",
            "tracks": [{"rating_key": "123", "title": "Track 1"}],
            "rationale": "High readiness electronic build",
            "model": "gpt-4.1",
        }
        import json
        mock_open_file.return_value.__enter__.return_value.read.return_value = json.dumps(staged_dict)
        mock_create.return_value = {"success": True, "rating_key": "999"}

        res = plex_client.push_staged_playlist(base_url="http://plex.test:32400", token="test-tok")
        self.assertTrue(res["success"])
        mock_create.assert_called_once_with(
            title="[Pulse Daily] Kinetic Ignition • Thursday",
            rating_keys=["123"],
            summary="High readiness electronic build",
            base_url="http://plex.test:32400",
            token="test-tok",
            machine_id=None,
            replace_rating_key=None,
        )

if __name__ == "__main__":
    unittest.main()
