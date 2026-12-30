#!/usr/bin/env python3
import os
import sys
import unittest
from unittest.mock import patch

SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from core import servers


def cfg(**values):
    return lambda key, default="": values.get(key, default)


class TestServerResolver(unittest.TestCase):
    def test_defaults_to_plex_only(self):
        c = cfg()
        self.assertEqual(servers.enabled_servers(c), ["plex"])
        self.assertEqual(servers.main_server(c), "plex")

    def test_main_is_listed_first(self):
        c = cfg(ENABLE_PLEX="true", ENABLE_JELLYFIN="true", LIBRARY_SOURCE="jellyfin")
        self.assertEqual(servers.enabled_servers(c), ["jellyfin", "plex"])

    def test_clamps_to_two_keeping_main(self):
        c = cfg(ENABLE_PLEX="true", ENABLE_NAVIDROME="true", ENABLE_JELLYFIN="true", LIBRARY_SOURCE="jellyfin")
        self.assertEqual(servers.enabled_servers(c), ["jellyfin", "plex"])
        c = cfg(ENABLE_PLEX="true", ENABLE_NAVIDROME="true", ENABLE_JELLYFIN="true", LIBRARY_SOURCE="plex")
        self.assertEqual(servers.enabled_servers(c), ["plex", "navidrome"])
        self.assertLessEqual(len(servers.enabled_servers(c)), servers.MAX_ACTIVE)

    def test_disabled_main_falls_back_to_first_enabled(self):
        c = cfg(ENABLE_PLEX="false", ENABLE_JELLYFIN="true", LIBRARY_SOURCE="plex")
        self.assertEqual(servers.main_server(c), "jellyfin")
        c = cfg(ENABLE_PLEX="false", ENABLE_NAVIDROME="true", ENABLE_JELLYFIN="true", LIBRARY_SOURCE="navidrome")
        self.assertEqual(servers.main_server(c), "navidrome")

    def test_unknown_source_is_plex(self):
        self.assertEqual(servers.main_server(cfg(LIBRARY_SOURCE="bogus")), "plex")

    def test_nothing_enabled(self):
        c = cfg(ENABLE_PLEX="false")
        self.assertEqual(servers.enabled_servers(c), [])
        self.assertEqual(servers.push_plan(c), ("plex", []))

    def test_push_plan_respects_push_flags(self):
        c = cfg(ENABLE_PLEX="true", ENABLE_JELLYFIN="true", PUSH_TO_JELLYFIN="false")
        self.assertEqual(servers.push_plan(c), ("plex", ["plex"]))
        c = cfg(ENABLE_PLEX="true", ENABLE_JELLYFIN="true", PUSH_TO_JELLYFIN="true")
        self.assertEqual(servers.push_plan(c), ("plex", ["plex", "jellyfin"]))

    def test_push_plan_never_empty_when_a_server_is_enabled(self):
        c = cfg(ENABLE_PLEX="true", PUSH_TO_PLEX="false")
        self.assertEqual(servers.push_plan(c), ("plex", ["plex"]))

    def test_jellyfin_main_pushes_by_default(self):
        c = cfg(ENABLE_PLEX="false", ENABLE_JELLYFIN="true", LIBRARY_SOURCE="jellyfin")
        self.assertEqual(servers.push_plan(c), ("jellyfin", ["jellyfin"]))

    def test_navidrome_solo_main_pushes_by_default(self):
        c = cfg(ENABLE_PLEX="false", ENABLE_NAVIDROME="true", LIBRARY_SOURCE="navidrome")
        self.assertEqual(servers.push_plan(c), ("navidrome", ["navidrome"]))

    def test_reads_config_get_config_by_default(self):
        with patch("config.get_config", side_effect=cfg(ENABLE_PLEX="false", ENABLE_JELLYFIN="true")):
            self.assertEqual(servers.enabled_servers(), ["jellyfin"])


if __name__ == "__main__":
    unittest.main()
