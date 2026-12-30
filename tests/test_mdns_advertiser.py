"""Hermetic unit tests for mDNS _cadence._tcp TXT generation and TLS SAN expansion."""
import tempfile
import unittest
from unittest.mock import patch

import config
from web import mdns_advertiser, settings, tls


class MDNSAdvertiserTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old_app = config.APP_SUPPORT_DIR
        config.APP_SUPPORT_DIR = self._tmp.name

    def tearDown(self):
        config.APP_SUPPORT_DIR = self._old_app
        self._tmp.cleanup()

    def test_txt_pairs_include_local_ip_fqdn_and_tailscale(self):
        cfg = {
            **settings.DEFAULTS,
            "tls": True,
            "port": 8765,
            "host_name": "Mac Studio",
            "public_fqdn": "cadence.home.internal",
        }
        with patch.object(settings, "lan_ip", return_value="192.0.2.10"), \
             patch.object(settings, "tailscale_info", return_value={"ip": "100.64.1.2", "dns": "studio.tailnet.ts.net"}), \
             patch.object(tls, "fingerprint", return_value="AA:BB:CC:DD:EE:FF:00:11:22:33"):
            pairs = mdns_advertiser.build_txt_pairs(cfg, port=8765)

        kv = dict(p.split("=", 1) for p in pairs)
        self.assertEqual(kv["scheme"], "https")
        self.assertEqual(kv["ip"], "192.0.2.10")
        self.assertTrue(kv["host"].endswith(".local"))
        self.assertEqual(kv["fqdn"], "cadence.home.internal")
        self.assertEqual(kv["ts"], "https://studio.tailnet.ts.net:8765")
        self.assertEqual(kv["companion"], "1")
        self.assertEqual(kv["fp"], "AA:BB:CC:DD:EE:FF:00:11")

    def test_advertise_command_prefers_dns_sd_then_avahi(self):
        cmd_mac = mdns_advertiser.build_advertise_command(
            "Studio", 8765, ["scheme=https"], dns_sd_bin="/usr/bin/dns-sd", avahi_bin=""
        )
        self.assertEqual(cmd_mac[:5], ["/usr/bin/dns-sd", "-R", "Studio", "_cadence._tcp", "local"])

        cmd_linux = mdns_advertiser.build_advertise_command(
            "Studio", 8765, ["scheme=https"], dns_sd_bin="", avahi_bin="/usr/bin/avahi-publish-service"
        )
        self.assertEqual(cmd_linux[:4], ["/usr/bin/avahi-publish-service", "Studio", "_cadence._tcp", "8765"])

        self.assertIsNone(mdns_advertiser.build_advertise_command("Studio", 8765, [], dns_sd_bin="", avahi_bin=""))

    def test_tls_san_includes_tailscale_and_public_fqdn(self):
        settings.save({**settings.DEFAULTS, "public_fqdn": "https://cadence.home.internal:8765/"})
        with patch.object(settings, "lan_ip", return_value="192.0.2.10"), \
             patch.object(settings, "tailscale_info", return_value={"ip": "100.64.1.2", "dns": "studio.tailnet.ts.net"}):
            dns, ips, _ = tls._san_entries()
        self.assertIn("studio.tailnet.ts.net", dns)
        self.assertIn("cadence.home.internal", dns)
        self.assertIn("100.64.1.2", ips)
        self.assertIn("192.0.2.10", ips)


if __name__ == "__main__":
    unittest.main()
