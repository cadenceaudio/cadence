"""Regression tests for non-secret settings persistence across credentials.env and vault.enc."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import config
from core import credential_vault, env_batch


class _FakeUnlockedVault:
    def __init__(self, initial: dict):
        self._credentials = dict(initial)

    def status(self):
        return {
            "state": credential_vault.STATE_UNLOCKED,
            "configured_key_names": sorted(self._credentials.keys()),
        }

    def save_credentials(self, updates: dict):
        for k, v in updates.items():
            if v == "":
                self._credentials.pop(k, None)
            else:
                self._credentials[k] = v
        return True, "ok"


class TestConfigPersistence(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp_dir = Path(self._tmp.name)
        self.env_file = self.tmp_dir / "credentials.env"
        self.env_file.write_text('NAVIDROME_URL="http://old.local:4533"\n', encoding="utf-8")
        self.vault = _FakeUnlockedVault({
            "NAVIDROME_URL": "http://old.local:4533",
            "NAVIDROME_PASSWORD": "secret123",
        })
        self._saved_file_env = dict(config._FILE_ENV)
        self._saved_environ = {
            k: os.environ.get(k) for k in ("NAVIDROME_URL", "NAVIDROME_USER", "NAVIDROME_PASSWORD")
        }

    def tearDown(self):
        config._FILE_ENV.clear()
        config._FILE_ENV.update(self._saved_file_env)
        for k, v in self._saved_environ.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_set_env_variable_writes_non_secret_to_credentials_env_and_mirrors_vault(self):
        with (
            mock.patch.object(config, "ENV_CANDIDATES", [str(self.env_file)]),
            mock.patch.object(config, "get_active_env_file", return_value=str(self.env_file)),
            mock.patch.object(credential_vault, "vault", self.vault),
        ):
            config.set_env_variable("NAVIDROME_URL", "http://navidrome.example.local:4533")

        env_text = self.env_file.read_text(encoding="utf-8")
        self.assertIn("NAVIDROME_URL=http://navidrome.example.local:4533", env_text.replace('"', ""))
        self.assertEqual(self.vault._credentials.get("NAVIDROME_URL"), "http://navidrome.example.local:4533")
        self.assertEqual(os.environ.get("NAVIDROME_URL"), "http://navidrome.example.local:4533")

    def test_set_env_variable_keeps_secret_out_of_credentials_env(self):
        with (
            mock.patch.object(config, "ENV_CANDIDATES", [str(self.env_file)]),
            mock.patch.object(config, "get_active_env_file", return_value=str(self.env_file)),
            mock.patch.object(credential_vault, "vault", self.vault),
        ):
            config.set_env_variable("NAVIDROME_PASSWORD", "new-secret-456")

        env_text = self.env_file.read_text(encoding="utf-8")
        self.assertNotIn("NAVIDROME_PASSWORD", env_text)
        self.assertNotIn("new-secret-456", env_text)
        self.assertEqual(self.vault._credentials.get("NAVIDROME_PASSWORD"), "new-secret-456")

    def test_apply_batch_persists_non_secret_and_merges_public_vault_values(self):
        with (
            mock.patch.object(config, "ENV_CANDIDATES", [str(self.env_file)]),
            mock.patch.object(config, "get_active_env_file", return_value=str(self.env_file)),
            mock.patch.object(credential_vault, "vault", self.vault),
            mock.patch.object(env_batch, "vault", self.vault),
        ):
            res = env_batch.apply_batch({"NAVIDROME_URL": "http://navidrome.example.local:4533", "NAVIDROME_USER": "admin"})
            pub = env_batch.public_vault_values()

        self.assertTrue(res["success"])
        self.assertEqual(pub.get("NAVIDROME_URL"), "http://navidrome.example.local:4533")
        self.assertEqual(pub.get("NAVIDROME_USER"), "admin")
        self.assertNotIn("NAVIDROME_PASSWORD", pub)


if __name__ == "__main__":
    unittest.main()
