#!/usr/bin/env python3
"""Batched credential saves: secrets only in the vault, empties never delete, no lost keys."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import config
from core import env_batch
from core.credential_vault import CredentialVault, KeychainManager, is_secret_key

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PASS = "test-passphrase"


class BatchBase(unittest.TestCase):
    def setUp(self):
        self._orig_env = dict(os.environ)
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.env_file = root / "credentials.env"
        self.env_file.write_text("EXISTING=1\n")
        self.vault = CredentialVault(icloud_dir=root / "icloud", data_dir=root / "data", app_support_dir=root)
        self.patches = [
            patch.object(KeychainManager, "get_passphrase", return_value=PASS),
            patch.object(KeychainManager, "set_passphrase", return_value=True),
            patch("core.env_batch.vault", self.vault),
            patch("config.ENV_CANDIDATES", [str(self.env_file)]),
            patch("config.get_active_env_file", return_value=str(self.env_file)),
        ]
        for p in self.patches:
            p.start()
        ok, msg = self.vault.save_credentials({"SEED_KEY": "seed"}, passphrase=PASS)
        self.assertTrue(ok, msg)

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()
        os.environ.clear()
        os.environ.update(self._orig_env)

    def disk_creds(self):
        fresh = CredentialVault(icloud_dir=self.vault.icloud_dir, data_dir=self.vault.data_dir,
                                app_support_dir=self.vault.app_support_dir)
        ok, msg = fresh.unlock(PASS, save_to_keychain=False)
        self.assertTrue(ok, msg)
        return dict(fresh._credentials)


class TestBatchSave(BatchBase):
    def test_classifier(self):
        for k in ("LASTFM_API_KEY", "LISTENBRAINZ_USER_TOKEN", "X_PASSWORD", "FOO_SECRET"):
            self.assertTrue(is_secret_key(k))
        for k in ("LASTFM_USERNAME", "PLEX_URL", "ENABLE_LASTFM"):
            self.assertFalse(is_secret_key(k))

    def test_secrets_only_in_vault_nothing_secret_in_plaintext(self):
        res = env_batch.apply_batch({
            "LASTFM_API_KEY": "lfm-secret", "LISTENBRAINZ_USER_TOKEN": "lb-secret",
            "LASTFM_USERNAME": "chris", "ENABLE_LASTFM": "true",
        })
        self.assertTrue(res["success"], res)
        self.assertEqual(set(res["saved"]), {"LASTFM_API_KEY", "LISTENBRAINZ_USER_TOKEN", "LASTFM_USERNAME", "ENABLE_LASTFM"})
        disk = self.disk_creds()
        self.assertEqual(disk["LASTFM_API_KEY"], "lfm-secret")
        self.assertEqual(disk["LISTENBRAINZ_USER_TOKEN"], "lb-secret")
        plain = self.env_file.read_text()
        self.assertNotIn("lfm-secret", plain)
        self.assertNotIn("lb-secret", plain)
        self.assertIn("LASTFM_USERNAME=chris", plain)

    def test_empty_secret_ignored_unless_explicit_clear(self):
        env_batch.apply_batch({"PLEX_TOKEN": "tok", "GEMINI_API_KEY": "gem"})
        res = env_batch.apply_batch({"PLEX_TOKEN": "", "GEMINI_API_KEY": "   "})
        self.assertTrue(res["success"])
        self.assertEqual(res["saved"], [])
        disk = self.disk_creds()
        self.assertEqual((disk["PLEX_TOKEN"], disk["GEMINI_API_KEY"]), ("tok", "gem"))
        env_batch.apply_batch({"__clear__": ["PLEX_TOKEN"]})
        disk = self.disk_creds()
        self.assertNotIn("PLEX_TOKEN", disk)
        self.assertEqual(disk["GEMINI_API_KEY"], "gem")

    def test_non_secret_already_in_vault_is_mirrored(self):
        env_batch.apply_batch({"LASTFM_USERNAME": "old"})
        self.vault.save_credentials({"LASTFM_USERNAME": "old"})
        env_batch.apply_batch({"LASTFM_USERNAME": "new"})
        self.assertEqual(self.disk_creds()["LASTFM_USERNAME"], "new")
        self.assertIn("LASTFM_USERNAME=new", self.env_file.read_text())
        self.assertEqual(env_batch.public_vault_values().get("LASTFM_USERNAME"), "new")
        self.assertNotIn("SEED_KEY", env_batch.public_vault_values())

    def test_concurrent_batches_lose_no_keys(self):
        def worker(i):
            vaults = CredentialVault(icloud_dir=self.vault.icloud_dir, data_dir=self.vault.data_dir,
                                     app_support_dir=self.vault.app_support_dir)
            # separate in-memory vault objects emulate separate processes sharing one vault.enc
            vaults.unlock(PASS, save_to_keychain=False)
            ok, msg = vaults.save_credentials({f"WORKER{i}_TOKEN": f"v{i}"})
            self.assertTrue(ok, msg)
            res = env_batch.apply_batch({f"PLAIN_{i}": str(i)})
            self.assertTrue(res["success"], res)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(10)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        disk = self.disk_creds()
        plain = self.env_file.read_text()
        for i in range(10):
            self.assertEqual(disk[f"WORKER{i}_TOKEN"], f"v{i}")
            self.assertIn(f"PLAIN_{i}={i}", plain)
        self.assertEqual(disk["SEED_KEY"], "seed")


class TestBatchCli(unittest.TestCase):
    def test_value_read_from_stdin_not_argv(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, CADENCE_ENV="test", CADENCE_APP_SUPPORT_DIR=tmp, PYTHONPATH=os.path.join(ROOT_DIR, "src"))
            r = subprocess.run([sys.executable, os.path.join(ROOT_DIR, "cli_actions.py"), "--set-env-batch"],
                               input=json.dumps({"LASTFM_USERNAME": "zz-user-77"}), capture_output=True, text=True, env=env, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr[-400:])
            self.assertTrue(json.loads(r.stdout.strip().splitlines()[-1])["success"])
            self.assertNotIn("zz-user-77", " ".join(r.args))
            self.assertIn("LASTFM_USERNAME=zz-user-77", (Path(tmp) / "credentials.env").read_text())
            bad = subprocess.run([sys.executable, os.path.join(ROOT_DIR, "cli_actions.py"), "--set-env-batch"],
                                 input="not json", capture_output=True, text=True, env=env, timeout=60)
            self.assertFalse(json.loads(bad.stdout.strip().splitlines()[-1])["success"])


if __name__ == "__main__":
    unittest.main()
