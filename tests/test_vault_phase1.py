#!/usr/bin/env python3
"""
tests/test_vault_phase1.py
Tests for Phase 1 fixes:
1. config.set_env_variable respects vault without writing plaintext.
2. Startup cleanup marker idempotency and conflict protection.
3. Top-level CLI crash envelope in cli_actions.py.
4. cli_status resilience against corrupt progress files with warnings.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import config
from core import startup
from core.credential_vault import STATE_UNLOCKED

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestVaultPhase1(unittest.TestCase):
    def setUp(self):
        self._orig_env = dict(os.environ)
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.app_support = Path(self.tmp_dir.name)
        (self.app_support / "state").mkdir(parents=True, exist_ok=True)
        self.creds_file = self.app_support / "credentials.env"
        self.creds_file.write_text("EXISTING_KEY=123\n")

    def tearDown(self):
        self.tmp_dir.cleanup()
        os.environ.clear()
        os.environ.update(self._orig_env)

    def test_set_env_variable_writes_to_vault_not_plaintext_when_unlocked(self):
        mock_vault = MagicMock()
        mock_vault.status.return_value = {"state": STATE_UNLOCKED}
        mock_vault.save_credentials.return_value = (True, "Saved")

        with patch("core.credential_vault.vault", mock_vault), \
             patch("config.ENV_CANDIDATES", [self.creds_file]), \
             patch("config.get_active_env_file", return_value=self.creds_file):
            config.set_env_variable("NAVIDROME_PASSWORD", "supersecret")

        mock_vault.save_credentials.assert_called_once_with({"NAVIDROME_PASSWORD": "supersecret"})
        content = self.creds_file.read_text()
        self.assertNotIn("supersecret", content)
        self.assertNotIn("NAVIDROME_PASSWORD", content)

    def test_set_env_variable_raises_on_vault_error_without_fallback_to_plaintext(self):
        mock_vault = MagicMock()
        mock_vault.status.return_value = {"state": STATE_UNLOCKED}
        mock_vault.save_credentials.return_value = (False, "Write permission denied")

        with patch("core.credential_vault.vault", mock_vault), \
             patch("config.ENV_CANDIDATES", [self.creds_file]), \
             patch("config.get_active_env_file", return_value=self.creds_file):
            with self.assertRaises(RuntimeError) as ctx:
                config.set_env_variable("PLEX_TOKEN", "bad_token")
            self.assertIn("Vault error", str(ctx.exception))

        content = self.creds_file.read_text()
        self.assertNotIn("bad_token", content)
        self.assertNotIn("PLEX_TOKEN", content)

    def test_startup_cleanup_is_idempotent_with_marker(self):
        marker = self.app_support / "state" / ".legacy_cleanup_done"
        self.assertFalse(marker.exists())

        with patch.dict(os.environ, {"CADENCE_APP_SUPPORT_DIR": str(self.app_support)}):
            startup.cleanup_legacy_cluster_files()
            self.assertTrue(marker.exists())

            # Second run should be a no-op due to marker check
            with patch("core.startup._safe_unlink") as mock_unlink:
                startup.cleanup_legacy_cluster_files()
                mock_unlink.assert_not_called()

    def test_startup_cleanup_compares_hashes_before_unlinking_icloud(self):
        local_state = self.app_support / "state"
        local_vault = local_state / "vault.enc"
        icloud_dir = self.app_support / "icloud"
        icloud_state = icloud_dir / "state"
        icloud_state.mkdir(parents=True, exist_ok=True)
        icloud_vault = icloud_state / "vault.enc"

        # 1. Differing content -> preserved as conflict backup
        local_vault.write_bytes(b"local_vault_bytes_123")
        icloud_vault.write_bytes(b"icloud_vault_bytes_different")

        with patch.dict(os.environ, {
            "CADENCE_APP_SUPPORT_DIR": str(self.app_support),
            "CADENCE_ICLOUD_DIR": str(icloud_dir),
        }):
            startup.cleanup_legacy_cluster_files()

            self.assertFalse(icloud_vault.exists())
            conflict_bak = icloud_state / "vault.enc.conflict_bak"
            self.assertTrue(conflict_bak.exists())
            self.assertEqual(conflict_bak.read_bytes(), b"icloud_vault_bytes_different")

        # Reset marker to allow second cleanup run
        (local_state / ".legacy_cleanup_done").unlink(missing_ok=True)
        conflict_bak.unlink(missing_ok=True)

        # 2. Identical content -> unlinked safely
        icloud_vault.write_bytes(b"local_vault_bytes_123")
        with patch.dict(os.environ, {
            "CADENCE_APP_SUPPORT_DIR": str(self.app_support),
            "CADENCE_ICLOUD_DIR": str(icloud_dir),
        }):
            startup.cleanup_legacy_cluster_files()
            self.assertFalse(icloud_vault.exists())

    def test_cli_actions_crash_envelope(self):
        env = dict(os.environ)
        env["PYTHONPATH"] = os.path.join(ROOT_DIR, "src")
        env["CADENCE_ENV"] = "test"

        test_script = (
            "import cli_actions\n"
            "from commands import cli_status\n"
            "def broken(args):\n"
            "    raise ValueError('Simulated CLI Failure')\n"
            "cli_status.run_status = broken\n"
            "cli_actions.main()\n"
        )
        res = subprocess.run(
            [sys.executable, "-c", test_script, "--status"],
            cwd=ROOT_DIR,
            capture_output=True,
            text=True,
            env=env,
            timeout=10,
        )
        self.assertEqual(res.returncode, 1)
        payload = json.loads(res.stdout)
        self.assertFalse(payload.get("success"))
        self.assertIn("Internal CLI Fault", payload.get("error"))
        self.assertIn("Simulated CLI Failure", payload.get("error"))
        self.assertIn("traceback", payload)

    def test_cli_status_handles_corrupt_progress_with_warnings(self):
        cmd = [sys.executable, os.path.join(ROOT_DIR, "cli_actions.py"), "--status"]
        env = dict(os.environ)
        env["PYTHONPATH"] = os.path.join(ROOT_DIR, "src")
        env["CADENCE_ENV"] = "test"
        env["CADENCE_APP_SUPPORT_DIR"] = str(self.app_support)

        corrupt_progress = self.app_support / "state" / "sync_progress.json"
        corrupt_progress.write_text("{not valid json")

        res = subprocess.run(
            cmd,
            cwd=ROOT_DIR,
            capture_output=True,
            text=True,
            env=env,
            timeout=25,
        )
        self.assertEqual(res.returncode, 0)
        payload = json.loads(res.stdout)
        self.assertTrue(payload.get("success"))
        self.assertIn("warnings", payload)
        self.assertTrue(any("sync_progress read error" in str(w) for w in payload["warnings"]))


class TestVaultSaveMergesDisk(unittest.TestCase):
    """save_credentials must merge onto the vault as it is on disk, not a stale cached copy."""

    def test_stale_instance_does_not_clobber_other_writers_keys(self):
        from core.credential_vault import CredentialVault, KeychainManager
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mk = lambda: CredentialVault(icloud_dir=root / "ic", data_dir=root / "d", app_support_dir=root)
            with patch.object(KeychainManager, "get_passphrase", return_value="pw"), \
                 patch.object(KeychainManager, "set_passphrase", return_value=True):
                a, b = mk(), mk()
                self.assertTrue(a.save_credentials({"A_TOKEN": "1"}, passphrase="pw")[0])
                self.assertTrue(b.unlock("pw", save_to_keychain=False)[0])
                self.assertTrue(a.save_credentials({"C_TOKEN": "3"})[0])   # b is now stale
                self.assertTrue(b.save_credentials({"B_TOKEN": "2"})[0])
                c = mk()
                self.assertTrue(c.unlock("pw", save_to_keychain=False)[0])
                self.assertEqual(c._credentials, {"A_TOKEN": "1", "B_TOKEN": "2", "C_TOKEN": "3"})
                self.assertTrue((root / "state" / "vault.enc.lock").exists())
                self.assertEqual([p.name for p in (root / "state").glob(".vault.*")], [])


if __name__ == "__main__":
    unittest.main()
