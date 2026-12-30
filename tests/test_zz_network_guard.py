#!/usr/bin/env python3
"""Canaries for the hermetic guard. Named test_zz_ so the report test runs after the rest of the suite."""
import os
import socket
import unittest
import urllib.request

import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _hermetic  # noqa: E402


class NetworkGuardTests(unittest.TestCase):
    def test_external_and_lan_hosts_are_blocked(self):
        before = len(_hermetic.BLOCKED)
        for url in ("http://192.0.2.1/", "http://navidrome.test:4533/", "https://example.com/"):
            with self.assertRaises(OSError):
                urllib.request.urlopen(url, timeout=1)
        self.assertEqual(len(_hermetic.BLOCKED) - before, 3)
        del _hermetic.BLOCKED[before:]  # these attempts were deliberate

    def test_loopback_is_allowed(self):
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        client = socket.create_connection(srv.getsockname(), timeout=1)
        client.close()
        srv.close()

    def test_service_secrets_are_not_inherited(self):
        leaked = [k for k in os.environ if k.startswith(_hermetic.SECRET_PREFIXES)]
        self.assertEqual(leaked, [], "leaked env keys")

    def test_zz_no_test_reached_the_network(self):
        self.assertEqual(_hermetic.BLOCKED, [], "\n" + "\n".join(f"{h}:{p} from {c}" for h, p, c in _hermetic.BLOCKED) + "\n" + "unmocked network use in tests: mock the client call")


if __name__ == "__main__":
    unittest.main()
