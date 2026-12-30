#!/usr/bin/env python3
"""Secrets travel on stdin; argv only carries a '-' placeholder."""
import json
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

import argparse
import io
from unittest.mock import patch

from commands import cli_secrets


def parse(argv, stdin):
    p = argparse.ArgumentParser()
    p.add_argument("--token")
    p.add_argument("--lastfm-api-key", default=None)
    p.add_argument("--vault-unlock")
    p.add_argument("--other")
    cli_secrets.register_args(p)
    a = p.parse_args(argv)
    with patch("sys.stdin", io.StringIO(stdin)):
        cli_secrets.apply(a)
    return a


class TestSecretsStdin(unittest.TestCase):
    def test_placeholder_replaced_from_stdin(self):
        a = parse(["--secrets-stdin", "--token", "-", "--lastfm-api-key", "-"], json.dumps({"token": "T0K", "lastfm_api_key": "LFM"}))
        self.assertEqual((a.token, a.lastfm_api_key), ("T0K", "LFM"))

    def test_flag_that_dispatches_keeps_its_placeholder_until_applied(self):
        a = parse(["--secrets-stdin", "--vault-unlock", "-"], json.dumps({"vault_unlock": "pass phrase"}))
        self.assertEqual(a.vault_unlock, "pass phrase")

    def test_only_allowlisted_dests_and_only_with_flag(self):
        a = parse(["--secrets-stdin", "--other", "-"], json.dumps({"other": "x"}))
        self.assertEqual(a.other, "-")
        b = parse(["--token", "plain"], json.dumps({"token": "ignored"}))
        self.assertEqual(b.token, "plain")
        c = parse(["--secrets-stdin", "--token", "typed"], json.dumps({"token": "stdin"}))
        self.assertEqual(c.token, "typed")          # an explicit non-placeholder value is never overridden

    def test_bad_json_is_ignored(self):
        self.assertEqual(parse(["--secrets-stdin", "--token", "-"], "not json").token, "-")

    def test_flag_is_registered_in_the_real_cli(self):
        env = dict(os.environ, CADENCE_ENV="test", PYTHONPATH=os.path.join(ROOT, "src"))
        r = subprocess.run([sys.executable, os.path.join(ROOT, "cli_actions.py"), "--help"], capture_output=True, text=True, env=env, timeout=60)
        self.assertIn("--secrets-stdin", r.stdout)


if __name__ == "__main__":
    unittest.main()
