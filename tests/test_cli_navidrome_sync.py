#!/usr/bin/env python3
"""--sync-navidrome syncs Navidrome into its own cache whatever the main server is."""
import argparse
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from commands import cli_args_extra, cli_navidrome


def parsed(argv):
    p = argparse.ArgumentParser()
    p.add_argument("--force-full-sync", action="store_true")
    cli_args_extra.add_extra_args(p)
    return p.parse_args(argv)


class TestSyncNavidrome(unittest.TestCase):
    def run_cmd(self, argv):
        out = io.StringIO()
        with patch("navidrome_client.sync_navidrome_library", return_value={"success": True, "tracks_updated": 3}) as sync, \
             patch("ratings_sync_auto.maybe_auto_sync") as auto, redirect_stdout(out):
            handled = cli_args_extra.dispatch(parsed(argv))
        return handled, sync, auto, json.loads(out.getvalue())

    def test_incremental(self):
        handled, sync, auto, res = self.run_cmd(["--sync-navidrome"])
        self.assertTrue(handled)
        sync.assert_called_once_with(force_full=False)
        auto.assert_called_once()
        self.assertEqual(res["tracks_updated"], 3)

    def test_full_resync_flag_is_passed(self):
        _, sync, _, _ = self.run_cmd(["--sync-navidrome", "--force-full-sync"])
        sync.assert_called_once_with(force_full=True)

    def test_flag_registered_in_the_real_parser(self):
        p = argparse.ArgumentParser()
        cli_args_extra.add_extra_args(p)
        self.assertTrue(p.parse_args(["--sync-navidrome"]).sync_navidrome)


if __name__ == "__main__":
    unittest.main()
