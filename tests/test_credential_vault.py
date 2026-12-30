"""
Comprehensive Unit Test Suite for Cadence Credential Vault (v2.3.0)

Tests cryptographic primitives, tamper detection, wrong passphrase rejection,
state transitions (UNINITIALIZED -> UNLOCKED -> LOCKED), Keychain mocking,
iCloud path resolution, reset backups, and secure plaintext file purging.
"""

import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from typing import Optional
from unittest.mock import patch

from core.credential_vault import (
    STATE_LOCKED,
    STATE_UNINITIALIZED,
    STATE_UNLOCKED,
    CredentialVault,
    CryptoError,
    KeychainManager,
    decrypt_payload,
    encrypt_payload,
)


class MockKeychain:
    """In-memory mock for macOS Keychain operations."""

    def __init__(self) -> None:
        self.store: Optional[str] = None

    def get_passphrase(self) -> Optional[str]:
        return self.store

    def set_passphrase(self, passphrase: str) -> bool:
        self.store = passphrase
        return True

    def delete_passphrase(self) -> bool:
        self.store = None
        return True


class TestCredentialVaultCrypto(unittest.TestCase):
    """Direct tests for PBKDF2 + CTR + HMAC-SHA256 cryptographic primitives."""

    def test_encrypt_decrypt_roundtrip(self) -> None:
        payload = {
            "PLEX_URL": "http://192.168.1.50:32400",
            "PLEX_TOKEN": "plex_secret_token_abc",
            "LASTFM_API_KEY": "lastfm_key_xyz",
            "GEMINI_API_KEY": "AIzaSyTestKey123",
        }
        passphrase = "correct-horse-battery-staple"

        envelope = encrypt_payload(payload, passphrase)
        self.assertEqual(envelope["version"], 1)
        self.assertIn("salt", envelope)
        self.assertIn("nonce", envelope)
        self.assertIn("ciphertext", envelope)
        self.assertIn("tag", envelope)

        decrypted = decrypt_payload(envelope, passphrase)
        self.assertEqual(decrypted, payload)

    def test_unique_salt_and_nonce_per_encryption(self) -> None:
        payload = {"KEY": "VALUE"}
        passphrase = "same-passphrase"

        env1 = encrypt_payload(payload, passphrase)
        env2 = encrypt_payload(payload, passphrase)

        self.assertNotEqual(env1["salt"], env2["salt"])
        self.assertNotEqual(env1["nonce"], env2["nonce"])
        self.assertNotEqual(env1["ciphertext"], env2["ciphertext"])
        self.assertNotEqual(env1["tag"], env2["tag"])

    def test_wrong_passphrase_rejected(self) -> None:
        payload = {"SECRET": "top_secret_value"}
        envelope = encrypt_payload(payload, "right-passphrase")

        with self.assertRaises(CryptoError) as ctx:
            decrypt_payload(envelope, "wrong-passphrase")
        self.assertIn("Authentication failed", str(ctx.exception))

    def test_tampered_ciphertext_rejected(self) -> None:
        payload = {"SECRET": "top_secret_value"}
        envelope = encrypt_payload(payload, "passphrase")

        raw_ct = bytearray(base64.b64decode(envelope["ciphertext"]))
        raw_ct[0] ^= 0xFF
        envelope["ciphertext"] = base64.b64encode(bytes(raw_ct)).decode("ascii")

        with self.assertRaises(CryptoError):
            decrypt_payload(envelope, "passphrase")

    def test_tampered_nonce_or_salt_rejected(self) -> None:
        payload = {"SECRET": "top_secret_value"}
        envelope = encrypt_payload(payload, "passphrase")

        raw_nonce = bytearray(base64.b64decode(envelope["nonce"]))
        raw_nonce[-1] ^= 0x01
        envelope["nonce"] = base64.b64encode(bytes(raw_nonce)).decode("ascii")

        with self.assertRaises(CryptoError):
            decrypt_payload(envelope, "passphrase")

    def test_malformed_envelope_rejected(self) -> None:
        with self.assertRaises(CryptoError):
            decrypt_payload({"version": 1, "salt": "not_base64!"}, "passphrase")

        with self.assertRaises(CryptoError):
            decrypt_payload({"version": 999}, "passphrase")


class TestCredentialVaultLifecycle(unittest.TestCase):
    """End-to-end tests for CredentialVault states, storage, and operations."""

    def setUp(self) -> None:
        env_patch = patch.dict(os.environ)  # unlocking injects fixture credentials; restore the environment
        env_patch.start()
        self.addCleanup(env_patch.stop)
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.icloud_dir = self.root / "icloud" / "Cadence"
        self.data_dir = self.root / "data"
        self.app_support_dir = self.root / "app_support"

        self.icloud_dir.mkdir(parents=True, exist_ok=True)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.app_support_dir.mkdir(parents=True, exist_ok=True)

        self.mock_kc = MockKeychain()
        self.patcher_get = patch.object(
            KeychainManager, "get_passphrase", side_effect=self.mock_kc.get_passphrase
        )
        self.patcher_set = patch.object(
            KeychainManager, "set_passphrase", side_effect=self.mock_kc.set_passphrase
        )
        self.patcher_del = patch.object(
            KeychainManager,
            "delete_passphrase",
            side_effect=self.mock_kc.delete_passphrase,
        )

        self.patcher_get.start()
        self.patcher_set.start()
        self.patcher_del.start()

        # Backup relevant os.environ keys
        self.env_keys = ["TEST_VAULT_KEY_1", "TEST_VAULT_KEY_2"]
        self.saved_env = {k: os.environ.get(k) for k in self.env_keys}
        for k in self.env_keys:
            os.environ.pop(k, None)

    def tearDown(self) -> None:
        self.patcher_get.stop()
        self.patcher_set.stop()
        self.patcher_del.stop()
        self.temp_dir.cleanup()

        for k, v in self.saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def _make_vault(self) -> CredentialVault:
        return CredentialVault(
            icloud_dir=self.icloud_dir,
            data_dir=self.data_dir,
            app_support_dir=self.app_support_dir,
        )

    def test_uninitialized_state(self) -> None:
        v = self._make_vault()
        st = v.status()
        self.assertEqual(st["state"], STATE_UNINITIALIZED)
        self.assertEqual(st["configured_key_names"], [])
        self.assertFalse(st["has_backup"])
        self.assertTrue(st["path"].endswith("vault.enc"))

    def test_save_and_unlock_flow(self) -> None:
        v = self._make_vault()
        creds = {
            "TEST_VAULT_KEY_1": "alpha_123",
            "TEST_VAULT_KEY_2": "beta_456",
        }
        ok, msg = v.save_credentials(creds, passphrase="master_password_1")
        self.assertTrue(ok, msg)

        # Verify keychain was updated and environment populated
        self.assertEqual(self.mock_kc.store, "master_password_1")
        self.assertEqual(os.environ.get("TEST_VAULT_KEY_1"), "alpha_123")
        self.assertEqual(v.get_credential("TEST_VAULT_KEY_2"), "beta_456")

        st = v.status()
        self.assertEqual(st["state"], STATE_UNLOCKED)
        self.assertEqual(
            sorted(st["configured_key_names"]), ["TEST_VAULT_KEY_1", "TEST_VAULT_KEY_2"]
        )

        # Simulate a second Mac where vault.enc synced via iCloud, but Keychain is empty
        self.mock_kc.delete_passphrase()
        os.environ.pop("TEST_VAULT_KEY_1", None)

        v2 = self._make_vault()
        st2 = v2.status()
        self.assertEqual(st2["state"], STATE_LOCKED)
        self.assertEqual(st2["configured_key_names"], [])

        # Wrong passphrase attempt on Mac #2
        ok_wrong, _ = v2.unlock("wrong_password")
        self.assertFalse(ok_wrong)
        self.assertEqual(v2.status()["state"], STATE_LOCKED)

        # Correct passphrase attempt on Mac #2
        ok_right, _ = v2.unlock("master_password_1", save_to_keychain=True)
        self.assertTrue(ok_right)
        self.assertEqual(v2.status()["state"], STATE_UNLOCKED)
        self.assertEqual(self.mock_kc.store, "master_password_1")
        self.assertEqual(os.environ.get("TEST_VAULT_KEY_1"), "alpha_123")

    def test_credential_merging_and_key_deletion(self) -> None:
        v = self._make_vault()
        v.save_credentials(
            {"TEST_VAULT_KEY_1": "val1", "TEST_VAULT_KEY_2": "val2"},
            passphrase="pass",
        )

        # Update key 1 and delete key 2 by passing empty string
        ok, _ = v.save_credentials({"TEST_VAULT_KEY_1": "new_val1", "TEST_VAULT_KEY_2": ""})
        self.assertTrue(ok)
        self.assertEqual(v.get_credential("TEST_VAULT_KEY_1"), "new_val1")
        self.assertEqual(v.status()["configured_key_names"], ["TEST_VAULT_KEY_1"])

    def test_corrupt_vault_handling(self) -> None:
        v = self._make_vault()
        vp = v.vault_path
        vp.parent.mkdir(parents=True, exist_ok=True)
        vp.write_text("{not valid json", encoding="utf-8")

        self.assertEqual(v.status()["state"], STATE_LOCKED)
        ok, msg = v.unlock("any_passphrase")
        self.assertFalse(ok)
        self.assertIn("Corrupted vault file", msg)

    def test_reset_vault_creates_backup_and_clears_keychain(self) -> None:
        v = self._make_vault()
        v.save_credentials({"TEST_VAULT_KEY_1": "secret"}, passphrase="pass")
        self.assertTrue(v.vault_path.exists())
        self.assertEqual(self.mock_kc.store, "pass")

        ok, msg = v.reset_vault()
        self.assertTrue(ok, msg)
        self.assertFalse(v.vault_path.exists())
        self.assertTrue(v.backup_path.exists())
        self.assertIsNone(self.mock_kc.store)

        st = v.status()
        self.assertEqual(st["state"], STATE_UNINITIALIZED)
        self.assertTrue(st["has_backup"])

    def test_purge_plaintext_credentials(self) -> None:
        v = self._make_vault()
        app_env = self.app_support_dir / "credentials.env"
        data_creds_dir = self.data_dir / "creds"
        data_creds_dir.mkdir(parents=True, exist_ok=True)
        data_env = data_creds_dir / "credentials.env"

        app_env.write_text("SECRET=12345\n", encoding="utf-8")
        data_env.write_text("SECRET=67890\n", encoding="utf-8")

        results = v.purge_plaintext_credentials()
        self.assertTrue(results[str(app_env)])
        self.assertTrue(results[str(data_env)])

        self.assertFalse(app_env.exists())
        self.assertFalse(data_env.exists())

    def test_fallback_to_local_data_dir_when_icloud_unavailable(self) -> None:
        non_existent_icloud = self.root / "no_icloud_root" / "deep" / "Cadence"
        v = CredentialVault(
            icloud_dir=non_existent_icloud,
            data_dir=self.data_dir,
            app_support_dir=self.app_support_dir,
        )
        expected = self.app_support_dir / "state" / "vault.enc"
        self.assertEqual(v.vault_path, expected)

    def test_migrates_icloud_vault_to_local_and_removes_cloud_copy(self) -> None:
        cloud_state = self.icloud_dir / "state"
        cloud_state.mkdir(parents=True, exist_ok=True)
        cloud_vault = cloud_state / "vault.enc"
        cloud_vault.write_text('{"salt":"s","iv":"i","ciphertext":"c","tag":"t"}', encoding="utf-8")

        self.assertFalse((self.app_support_dir / "state" / "vault.enc").exists())
        v = self._make_vault()
        resolved = v.vault_path

        self.assertEqual(resolved, self.app_support_dir / "state" / "vault.enc")
        self.assertTrue(resolved.exists())
        self.assertFalse(cloud_vault.exists())
        self.assertFalse(cloud_state.exists())


if __name__ == "__main__":
    unittest.main()
