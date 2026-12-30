"""Hermetic unit tests for ±30s relative playback seek (Sonos UPnP + Plex Companion)."""
import json
import unittest
from unittest.mock import patch

import playback_control
import playback_plex_direct
import playback_seek


class TestPlaybackSeek(unittest.TestCase):
    def test_parse_and_format_hms(self):
        self.assertEqual(playback_seek._parse_hms("0:01:35"), 95)
        self.assertEqual(playback_seek._parse_hms("1:02:03"), 3723)
        self.assertEqual(playback_seek._parse_hms("02:10"), 130)
        self.assertIsNone(playback_seek._parse_hms("NOT_IMPLEMENTED"))
        self.assertIsNone(playback_seek._parse_hms("bad"))
        self.assertEqual(playback_seek._format_hms(0), "0:00:00")
        self.assertEqual(playback_seek._format_hms(95), "0:01:35")
        self.assertEqual(playback_seek._format_hms(3723), "1:02:03")

    def test_sonos_seek_forward_and_clamp(self):
        calls = []

        def fake_soap(ip, path, service, action, inner_xml="<InstanceID>0</InstanceID>", timeout=2.0):
            calls.append((action, inner_xml))
            if action == "GetPositionInfo":
                return (
                    "<s:Envelope xmlns:s='http://schemas.xmlsoap.org/soap/envelope/'>"
                    "<s:Body><u:GetPositionInfoResponse xmlns:u='urn:schemas-upnp-org:service:AVTransport:1'>"
                    "<RelTime>0:03:50</RelTime><TrackDuration>0:04:00</TrackDuration>"
                    "</u:GetPositionInfoResponse></s:Body></s:Envelope>"
                )
            return "<s:Envelope/>"

        with patch("playback_control._sonos_soap", side_effect=fake_soap):
            res = playback_control.control_playback("seek_forward", "sonos", "192.168.1.50")

        self.assertTrue(res["success"])
        self.assertEqual(res["backend"], "sonos")
        self.assertEqual(res["command"], "seek_forward")
        self.assertEqual(res["offset_ms"], 239000)
        self.assertEqual(calls[1][0], "Seek")
        self.assertIn("<Target>0:03:59</Target>", calls[1][1])

    def test_sonos_seek_backward_clamps_to_zero(self):
        calls = []

        def fake_soap(ip, path, service, action, inner_xml="<InstanceID>0</InstanceID>", timeout=2.0):
            calls.append((action, inner_xml))
            if action == "GetPositionInfo":
                return (
                    "<s:Envelope xmlns:s='http://schemas.xmlsoap.org/soap/envelope/'>"
                    "<s:Body><u:GetPositionInfoResponse xmlns:u='urn:schemas-upnp-org:service:AVTransport:1'>"
                    "<RelTime>0:00:12</RelTime><TrackDuration>0:03:30</TrackDuration>"
                    "</u:GetPositionInfoResponse></s:Body></s:Envelope>"
                )
            return "<s:Envelope/>"

        with patch("playback_control._sonos_soap", side_effect=fake_soap):
            res = playback_control.control_playback("seek_backward", "sonos", "192.168.1.50")

        self.assertTrue(res["success"])
        self.assertEqual(res["offset_ms"], 0)
        self.assertIn("<Target>0:00:00</Target>", calls[1][1])

    def test_plex_seek_forward_and_backward_clamp(self):
        urls = []

        def fake_req(url, headers=None, method="GET", timeout=2.0, max_retries=1, base_url=""):
            urls.append(url)
            if "/status/sessions" in url:
                payload = {
                    "MediaContainer": {
                        "Metadata": [
                            {
                                "type": "track",
                                "viewOffset": 45000,
                                "duration": 180000,
                                "Player": {"machineIdentifier": "plexamp-iphone"},
                            }
                        ]
                    }
                }
                return json.dumps(payload).encode("utf-8"), {}
            return b"<Response/>", {}

        with patch("config.get_config", side_effect=lambda k, d="": {"PLEX_URL": "http://127.0.0.1:32400", "PLEX_TOKEN": "tok"}.get(k, d)), \
             patch("plex_client._send_resilient_request", side_effect=fake_req):
            fwd = playback_control.control_playback("seek_forward", "plex", "plexamp-iphone")
            bwd = playback_control.control_playback("seek_backward", "plex", "plexamp-iphone")

        self.assertTrue(fwd["success"])
        self.assertEqual(fwd["offset_ms"], 75000)
        self.assertTrue(any("seekTo?offset=75000" in u for u in urls))
        self.assertTrue(bwd["success"])
        self.assertEqual(bwd["offset_ms"], 15000)
        self.assertTrue(any("seekTo?offset=15000" in u for u in urls))

    def test_sonos_seek_to_absolute(self):
        calls = []

        def fake_soap(ip, path, service, action, inner_xml="<InstanceID>0</InstanceID>", timeout=2.0):
            calls.append((action, inner_xml))
            return "<s:Envelope/>"

        with patch("playback_control._sonos_soap", side_effect=fake_soap):
            res = playback_control.control_playback("seek_to", "sonos", "192.168.1.50", offset_ms=125000)

        self.assertTrue(res["success"])
        self.assertEqual(res["command"], "seek_to")
        self.assertEqual(res["offset_ms"], 125000)
        self.assertIn("<Target>0:02:05</Target>", calls[0][1])

    def test_plex_seek_to_direct_target_and_ssrf_guard(self):
        self.assertEqual(
            playback_plex_direct.parse_plex_target("abc@192.168.1.124:32500"),
            ("abc", "192.168.1.124", 32500),
        )
        # Reject public IP host in @target
        self.assertEqual(
            playback_plex_direct.parse_plex_target("abc@8.8.8.8:32500"),
            ("abc", None, 32500),
        )
        sent = []

        def fake_direct(host, port, mid, path, token, timeout=2.0):
            sent.append((host, port, mid, path))
            return True

        with patch("config.get_config", side_effect=lambda k, d="": {"PLEX_URL": "http://127.0.0.1:32400", "PLEX_TOKEN": "tok"}.get(k, d)), \
             patch("playback_plex_direct.send_plex_direct_path", side_effect=fake_direct):
            res = playback_control.control_playback("seek_to", "plex", "abc@192.168.1.124:32500", offset_ms=91000)

        self.assertTrue(res["success"])
        self.assertEqual(res["offset_ms"], 91000)
        self.assertEqual(sent[0][0], "192.168.1.124")
        self.assertIn("seekTo?offset=91000", sent[0][3])

    def test_plex_timeout_maps_to_friendly_player_timeout_code(self):
        import socket
        with patch("config.get_config", side_effect=lambda k, d="": {"PLEX_URL": "http://127.0.0.1:32400", "PLEX_TOKEN": "tok"}.get(k, d)), \
             patch("playback_plex_direct.send_plex_direct_path", side_effect=socket.timeout("timed out")), \
             patch("plex_client._send_resilient_request", side_effect=socket.timeout("timed out")), \
             patch("playback_control.fetch_plex_controllable_clients", return_value={}):
            res = playback_plex_direct.dispatch_plex_command_path(
                "abc@192.168.1.124:32500",
                "/player/playback/pause?commandID=1&type=music",
                {"success": True},
            )
        self.assertFalse(res["success"])
        self.assertEqual(res["code"], "player_timeout")
        self.assertIn("asleep or locked", res["error"])


if __name__ == "__main__":
    unittest.main()
