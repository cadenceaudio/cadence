"""Hermetic unit tests for cross-platform headless vault passphrase resolution."""
import os
import tempfile
import unittest
from unittest.mock import patch

from core import vault_passphrase
from core.credential_vault import KeychainManager


class VaultPassphraseTests(unittest.TestCase):
    def test_file_takes_precedence_over_env(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "vault_pass")
            with open(p, "w", encoding="utf-8") as fh:
                fh.write("file-secret-123\nignored-second-line\n")
            os.chmod(p, 0o600)
            env = {
                "CADENCE_VAULT_PASSPHRASE_FILE": p,
                "CADENCE_VAULT_PASSPHRASE": "env-secret-456",
            }
            with patch.dict(os.environ, env, clear=False):
                self.assertEqual(vault_passphrase.get_headless_passphrase(), "file-secret-123")
                self.assertEqual(vault_passphrase.passphrase_source_label(False), "passphrase_file")

    def test_env_fallback_when_file_missing(self):
        env = {
            "CADENCE_VAULT_PASSPHRASE_FILE": "/nonexistent/path/secret",
            "CADENCE_VAULT_PASSPHRASE": "env-secret-789\n",
        }
        with patch.dict(os.environ, env, clear=False):
            self.assertEqual(vault_passphrase.get_headless_passphrase(), "env-secret-789")

    def test_keychain_manager_falls_back_to_headless_on_linux(self):
        with patch.object(KeychainManager, "is_available", return_value=False):
            with patch.dict(os.environ, {"CADENCE_VAULT_PASSPHRASE": "docker-vault-key"}, clear=False):
                self.assertEqual(KeychainManager.get_passphrase(), "docker-vault-key")


if __name__ == "__main__":
    unittest.main()
