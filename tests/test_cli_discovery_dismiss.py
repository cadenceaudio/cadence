"""Tests for Crate Digger dismiss pruning and last_discoveries filtering."""
import json
import os
import tempfile
import types
import unittest
from unittest.mock import patch

import config
from commands import cli_discovery
from dj import wishlist


class CrateDiggerDismissTests(unittest.TestCase):
    def test_wishlist_dismiss_prunes_cached_discoveries(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cache_dir = os.path.join(tmpdir, "cache")
            os.makedirs(cache_dir, exist_ok=True)
            cache_path = os.path.join(cache_dir, "last_crate_digger_session.json")
            session_payload = {
                "success": True,
                "unowned_artists": [
                    {"artist_name": "James Blake", "styles": ["Post-Dubstep"]},
                    {"artist_name": "Lorde", "styles": ["Pop"]},
                ],
                "dormant_library_revisits": [],
            }
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump(session_payload, f)

            wishlist_file = os.path.join(tmpdir, "state", "artist_wishlist.json")
            emitted = []
            args = types.SimpleNamespace(wishlist_dismiss="James Blake")

            with patch.object(config, "APP_SUPPORT_CACHE_DIR", cache_dir), \
                 patch.object(wishlist, "WISHLIST_FILE", wishlist_file), \
                 patch.object(cli_discovery, "emit_json", side_effect=emitted.append):
                self.assertTrue(cli_discovery.run_wishlist_dismiss(args))

            self.assertEqual(emitted, [{"success": True, "dismissed": "James Blake"}])
            with open(cache_path, "r", encoding="utf-8") as f:
                updated = json.load(f)
            names = [a["artist_name"] for a in updated["unowned_artists"]]
            self.assertEqual(names, ["Lorde"])

    def test_last_discoveries_filters_already_dismissed_artists(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cache_dir = os.path.join(tmpdir, "cache")
            os.makedirs(cache_dir, exist_ok=True)
            cache_path = os.path.join(cache_dir, "last_crate_digger_session.json")
            session_payload = {
                "success": True,
                "unowned_artists": [
                    {"artist_name": "James Blake", "styles": ["Post-Dubstep"]},
                    {"artist_name": "Lorde", "styles": ["Pop"]},
                ],
                "dormant_library_revisits": [
                    {"artist_name": "James Blake", "styles": ["Post-Dubstep"]},
                ],
            }
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump(session_payload, f)

            wishlist_file = os.path.join(tmpdir, "state", "artist_wishlist.json")
            emitted = []
            args = types.SimpleNamespace()

            with patch.object(config, "APP_SUPPORT_CACHE_DIR", cache_dir), \
                 patch.object(wishlist, "WISHLIST_FILE", wishlist_file), \
                 patch.object(cli_discovery, "emit_json", side_effect=emitted.append):
                self.assertTrue(wishlist.dismiss_artist("James Blake"))
                self.assertTrue(cli_discovery.run_last_discoveries(args))

            self.assertEqual(len(emitted), 1)
            unowned_names = [a["artist_name"] for a in emitted[0]["unowned_artists"]]
            dormant_names = [a["artist_name"] for a in emitted[0]["dormant_library_revisits"]]
            self.assertEqual(unowned_names, ["Lorde"])
            self.assertEqual(dormant_names, [])
