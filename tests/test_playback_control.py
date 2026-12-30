"""Tests for Sonos UPnP & Plex Companion playback control and Now Playing enrichment."""
import json
import os
import unittest
from unittest import mock

import now_playing
import playback_control
from web import actions, permissions


class PlaybackControlUnitTests(unittest.TestCase):
    def test_private_ipv4_guard(self):
        self.assertTrue(playback_control._is_private_ipv4("192.168.1.153"))
        self.assertTrue(playback_control._is_private_ipv4("10.0.0.5"))
        self.assertFalse(playback_control._is_private_ipv4("8.8.8.8"))
        self.assertFalse(playback_control._is_private_ipv4("0.0.0.0"))
        self.assertFalse(playback_control._is_private_ipv4("239.255.255.250"))
        self.assertFalse(playback_control._is_private_ipv4("not-an-ip"))
        self.assertEqual(
            playback_control.send_sonos_command("8.8.8.8", "pause"),
            {"success": False, "error": "Invalid Sonos player IP"},
        )

    def test_parse_zone_group_state_extracts_coordinators(self):
        inner = (
            "<ZoneGroupState><ZoneGroups>"
            '<ZoneGroup Coordinator="RINCON_A" ID="G1">'
            '<ZoneGroupMember UUID="RINCON_B" Location="http://192.168.1.110:1400/xml/device_description.xml" ZoneName="Living Room"/>'
            '<ZoneGroupMember UUID="RINCON_A" Location="http://192.168.1.103:1400/xml/device_description.xml" ZoneName="Living Room"/>'
            "</ZoneGroup>"
            '<ZoneGroup Coordinator="RINCON_C" ID="G2">'
            '<ZoneGroupMember UUID="RINCON_C" Location="http://192.168.1.153:1400/xml/device_description.xml" ZoneName="Game Room"/>'
            "</ZoneGroup>"
            "</ZoneGroups></ZoneGroupState>"
        )
        escaped = inner.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
        soap = (
            '<?xml version="1.0"?>'
            '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body>'
            '<u:GetZoneGroupStateResponse xmlns:u="urn:schemas-upnp-org:service:ZoneGroupTopology:1">'
            f"<ZoneGroupState>{escaped}</ZoneGroupState>"
            "</u:GetZoneGroupStateResponse></s:Body></s:Envelope>"
        )
        coords = playback_control._parse_zone_group_state(soap)
        self.assertEqual(
            coords,
            [
                {"ip": "192.168.1.103", "room": "Living Room"},
                {"ip": "192.168.1.153", "room": "Game Room"},
            ],
        )

    def test_match_sonos_player_matches_title_then_single_active(self):
        coords = [
            {"ip": "192.168.1.103", "room": "Living Room"},
            {"ip": "192.168.1.153", "room": "Game Room"},
        ]

        def fake_probe(c):
            if c["ip"] == "192.168.1.153":
                return {"ip": "192.168.1.153", "room": "Game Room", "transport_state": "PLAYING", "title": "Some People"}, True
            return None, True

        with mock.patch.object(playback_control, "_discover_sonos_coordinators", return_value=(coords, True)), \
                mock.patch.object(playback_control, "_probe_sonos_coordinator", side_effect=fake_probe):
            hit = playback_control.match_sonos_player("Some People", state="playing")
            self.assertIsNotNone(hit)
            self.assertEqual(hit["ip"], "192.168.1.153")
            self.assertEqual(hit["room"], "Game Room")

            # Fallback to single active coordinator even if title differs slightly
            hit2 = playback_control.match_sonos_player("Different Title", state="playing")
            self.assertIsNotNone(hit2)
            self.assertEqual(hit2["ip"], "192.168.1.153")

    def test_send_sonos_command_toggle_and_skip(self):
        calls = []

        def fake_soap(ip, path, service, action, inner_xml="<InstanceID>0</InstanceID>", timeout=2.0):
            calls.append((ip, action, inner_xml))
            if action == "GetTransportInfo":
                return "<root><CurrentTransportState>PLAYING</CurrentTransportState></root>"
            return "<root/>"

        with mock.patch.object(playback_control, "_sonos_soap", side_effect=fake_soap):
            res = playback_control.send_sonos_command("192.168.1.153", "toggle")
            self.assertEqual(res, {"success": True, "backend": "sonos", "command": "toggle", "state": "paused"})
            self.assertEqual([c[1] for c in calls], ["GetTransportInfo", "Pause"])

            calls.clear()
            res_next = playback_control.send_sonos_command("192.168.1.153", "next")
            self.assertTrue(res_next["success"])
            self.assertEqual([c[1] for c in calls], ["Next"])

    def test_plex_companion_clients_and_command(self):
        clients_json = json.dumps({
            "MediaContainer": {
                "Server": [
                    {"machineIdentifier": "plexamp-1", "host": "192.168.1.50", "port": 32500, "name": "Plexamp", "protocolCapabilities": "timeline,playback,navigation"},
                    {"machineIdentifier": "readonly-1", "host": "192.168.1.51", "port": 32500, "name": "Other", "protocolCapabilities": "timeline"},
                ]
            }
        }).encode("utf-8")
        sessions_json = json.dumps({
            "MediaContainer": {"Metadata": [{"Player": {"machineIdentifier": "plexamp-1", "state": "paused"}}]}
        }).encode("utf-8")

        seen_urls = []

        def fake_req(url, headers=None, method="GET", **kwargs):
            seen_urls.append((url, dict(headers or {})))
            if url.endswith("/clients"):
                return clients_json, 200
            if url.endswith("/status/sessions"):
                return sessions_json, 200
            return b"<Response/>", 200

        with mock.patch.object(playback_control.plex_client, "_send_resilient_request", side_effect=fake_req), \
                mock.patch.object(playback_control.config, "get_config", side_effect=lambda k, d="": {"PLEX_URL": "http://127.0.0.1:32400", "PLEX_TOKEN": "tok"}.get(k, d)):
            clients = playback_control.fetch_plex_controllable_clients("http://127.0.0.1:32400", "tok")
            self.assertIn("plexamp-1", clients)
            self.assertNotIn("readonly-1", clients)

            res = playback_control.send_plex_command("plexamp-1", "toggle")
            self.assertEqual(res, {"success": True, "backend": "plex", "command": "toggle", "state": "playing"})
            self.assertTrue(any("/player/playback/play?commandID=1&type=music" in u for u, _ in seen_urls))

    def test_now_playing_enriches_sonos_plex_and_navidrome(self):
        sessions = {
            "MediaContainer": {
                "Metadata": [
                    {
                        "type": "track",
                        "ratingKey": "101",
                        "title": "Dog Days Are Over",
                        "grandparentTitle": "Florence + the Machine",
                        "parentTitle": "Lungs",
                        "userRating": 4.0,
                        "Player": {"product": "Plex for Sonos", "platform": "Sonos", "title": "Sonos", "machineIdentifier": "sonos-1", "state": "playing"},
                    },
                    {
                        "type": "track",
                        "ratingKey": "102",
                        "title": "Atlas",
                        "grandparentTitle": "Battles",
                        "parentTitle": "Mirrored",
                        "Player": {"product": "Plexamp", "platform": "macOS", "title": "MacBook", "machineIdentifier": "plexamp-mac", "state": "playing"},
                    },
                ]
            }
        }

        def fake_cfg(k, d=""):
            return {
                "ENABLE_PLEX": "true",
                "PLEX_URL": "http://127.0.0.1:32400",
                "PLEX_TOKEN": "tok",
                "ENABLE_NAVIDROME": "true",
                "NAVIDROME_URL": "http://127.0.0.1:4533",
                "NAVIDROME_USER": "chris",
            }.get(k, d)

        with mock.patch.object(now_playing.config, "get_config", side_effect=fake_cfg), \
                mock.patch.object(now_playing.plex_client, "_send_resilient_request", return_value=(json.dumps(sessions).encode("utf-8"), 200)), \
                mock.patch.object(now_playing, "_lookup_db_by_keys", return_value={}), \
                mock.patch.object(now_playing.playback_control, "match_sonos_player", return_value={"ip": "192.168.1.153", "room": "Game Room", "transport_state": "PLAYING", "title": "Dog Days Are Over", "volume": 42}), \
                mock.patch.object(now_playing.playback_control, "fetch_plex_controllable_clients", return_value={"plexamp-mac": {"host": "127.0.0.1", "port": 32500, "name": "Plexamp"}}), \
                mock.patch.object(now_playing.navidrome_client, "_send_subsonic_request", return_value=(True, {"nowPlaying": {"entry": [{"title": "Track N", "artist": "Artist N", "duration": 200}]}}, "")), \
                mock.patch.object(now_playing, "_lookup_db_track", return_value={"rating_key": 201, "user_rating": 8.0}):
            res = now_playing.get_now_playing(include_recent=False, allow_live=True)

        self.assertTrue(res["success"])
        by_rk = {t["rating_key"]: t for t in res["active"]}
        self.assertTrue(by_rk[101]["controllable"])
        self.assertEqual(by_rk[101]["control_backend"], "sonos")
        self.assertEqual(by_rk[101]["control_target"], "192.168.1.153")
        self.assertIn("Game Room", by_rk[101]["player_label"])
        self.assertEqual(by_rk[101]["volume"], 42)

        self.assertTrue(by_rk[102]["controllable"])
        self.assertEqual(by_rk[102]["control_backend"], "plex")
        self.assertEqual(by_rk[102]["control_target"], "plexamp-mac")
        self.assertIsNone(by_rk[102]["volume"])

        self.assertFalse(by_rk[201]["controllable"])
        self.assertEqual(by_rk[201]["control_backend"], "")
        self.assertIsNone(by_rk[201]["volume"])

    def test_web_action_and_read_only_permission(self):
        kind, argv, _ = actions.build("playback_control", {"command": "toggle", "backend": "sonos", "target": "192.168.1.153"})
        self.assertEqual(kind, "write")
        self.assertEqual(argv, ["--playback-control=toggle", "--control-backend=sonos", "--control-target=192.168.1.153"])
        kind_v, argv_v, _ = actions.build("playback_control", {"command": "volume", "backend": "sonos", "target": "192.168.1.153", "volume": 35})
        self.assertEqual(kind_v, "write")
        self.assertEqual(argv_v, ["--playback-control=volume", "--control-backend=sonos", "--control-target=192.168.1.153", "--control-volume=35"])
        self.assertIsNone(permissions.denied("playback_control", False))
        with self.assertRaises(actions.ActionError):
            actions.build("playback_control", {"command": "volume", "backend": "sonos", "target": "192.168.1.153", "volume": 105})
        with self.assertRaises(actions.ActionError):
            actions.build("playback_control", {"command": "stop", "backend": "sonos", "target": "192.168.1.153"})
        with self.assertRaises(actions.ActionError):
            actions.build("playback_control", {"command": "toggle", "backend": "sonos", "target": "--vault-reset"})

    def test_sonos_volume_read_set_and_fallback(self):
        self.assertIsNone(playback_control.get_sonos_volume("8.8.8.8"))
        self.assertFalse(playback_control.set_sonos_volume("8.8.8.8", 20)["success"])

        calls = []

        def fake_soap(ip, path, service, action, inner_xml="<InstanceID>0</InstanceID>", timeout=2.0):
            calls.append((service, action, inner_xml))
            if action == "GetGroupVolume":
                raise RuntimeError("No group")
            if action == "GetVolume":
                return '<u:GetVolumeResponse xmlns:u="urn:schemas-upnp-org:service:RenderingControl:1"><CurrentVolume>28</CurrentVolume></u:GetVolumeResponse>'
            if action == "SetGroupVolume":
                raise RuntimeError("No group")
            return "<ok/>"

        with mock.patch.object(playback_control, "_sonos_soap", side_effect=fake_soap):
            self.assertEqual(playback_control.get_sonos_volume("192.168.1.153"), 28)
            res = playback_control.control_playback("volume", "sonos", "192.168.1.153", volume=140)
            self.assertEqual(res, {"success": True, "backend": "sonos", "command": "volume", "volume": 100})
            self.assertEqual(calls[-1], ("RenderingControl", "SetVolume", "<InstanceID>0</InstanceID><Channel>Master</Channel><DesiredVolume>100</DesiredVolume>"))

    def test_plex_volume_dispatch_and_direct_fallback(self):
        seen_urls = []

        class _Resp:
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False

        def fake_proxy(url, headers=None, method="GET", timeout=2.0, max_retries=1, base_url=""):
            seen_urls.append(url)
            if "127.0.0.1:32400" in url:
                raise RuntimeError("Proxy refused")
            return b"", 200

        def fake_urlopen(req, timeout=2.0):
            seen_urls.append(req.full_url)
            return _Resp()

        with mock.patch.object(playback_control.plex_client, "_make_headers", return_value={"X-Plex-Token": "tok"}), \
                mock.patch.object(playback_control.plex_client, "_send_resilient_request", side_effect=fake_proxy), \
                mock.patch.object(playback_control, "fetch_plex_controllable_clients", return_value={"px1": {"host": "192.168.1.99", "port": 32500, "name": "Plexamp"}}), \
                mock.patch.object(playback_control.urllib.request, "urlopen", side_effect=fake_urlopen), \
                mock.patch.object(playback_control.config, "get_config", side_effect=lambda k, d="": {"PLEX_URL": "http://127.0.0.1:32400", "PLEX_TOKEN": "tok"}.get(k, d)):
            res = playback_control.control_playback("volume", "plex", "px1", volume=45)
            self.assertEqual(res, {"success": True, "backend": "plex", "command": "volume", "volume": 45})
            self.assertTrue(any("http://192.168.1.99:32500/player/playback/setParameters?volume=45" in u for u in seen_urls))
            bad = playback_control.control_playback("volume", "plex", "px1", volume=None)
            self.assertFalse(bad["success"])


if __name__ == "__main__":
    unittest.main()
