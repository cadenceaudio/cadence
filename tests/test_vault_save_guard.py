"""An empty secret in --vault-save never deletes the stored key; Swift keeps no unguarded vault write."""
import argparse
import io
import json
import os
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from commands import cli_settings
from core.credential_vault import CredentialVault, KeychainManager

ROOT = Path(__file__).resolve().parent.parent
PASS = "pw-guard"


class TestVaultSaveGuard(unittest.TestCase):
    def setUp(self):
        saved_env = dict(os.environ)  # vault saves inject keys into os.environ; keep the suite hermetic
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(saved_env)))
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.vault = CredentialVault(icloud_dir=root / "ic", data_dir=root / "d", app_support_dir=root)
        for p in (patch.object(KeychainManager, "get_passphrase", return_value=PASS),
                  patch.object(KeychainManager, "set_passphrase", return_value=True),
                  patch("core.credential_vault.vault", self.vault)):
            p.start()
            self.addCleanup(p.stop)
        self.assertTrue(self.vault.save_credentials(
            {"LASTFM_API_KEY": "lfm", "LISTENBRAINZ_USER_TOKEN": "lb", "LASTFM_USERNAME": "me"}, passphrase=PASS)[0])
        self.addCleanup(self.tmp.cleanup)

    def run_save(self, payload):
        out = io.StringIO()
        with redirect_stdout(out):
            cli_settings.run_vault_save(argparse.Namespace(vault_save=json.dumps(payload), vault_passphrase=None))
        return json.loads(out.getvalue().strip().splitlines()[-1])

    def stored(self):
        fresh = CredentialVault(icloud_dir=self.vault.icloud_dir, data_dir=self.vault.data_dir, app_support_dir=self.vault.app_support_dir)
        self.assertTrue(fresh.unlock(PASS, save_to_keychain=False)[0])
        return fresh._credentials

    def test_empty_secrets_keep_stored_values_but_plain_keys_still_update(self):
        res = self.run_save({"LASTFM_API_KEY": "", "LISTENBRAINZ_USER_TOKEN": "  ", "LASTFM_USERNAME": "new"})
        self.assertTrue(res["success"], res)
        s = self.stored()
        self.assertEqual((s["LASTFM_API_KEY"], s["LISTENBRAINZ_USER_TOKEN"], s["LASTFM_USERNAME"]), ("lfm", "lb", "new"))

    def test_non_empty_secret_replaces_and_explicit_clear_removes(self):
        self.run_save({"LASTFM_API_KEY": "lfm2"})
        self.assertEqual(self.stored()["LASTFM_API_KEY"], "lfm2")
        self.run_save({"__clear__": ["LASTFM_API_KEY"]})
        s = self.stored()
        self.assertNotIn("LASTFM_API_KEY", s)
        self.assertEqual(s["LISTENBRAINZ_USER_TOKEN"], "lb")


class TestNoUnguardedSwiftVaultWrite(unittest.TestCase):
    def test_save_settings_does_not_send_a_secret_dictionary_to_the_vault(self):
        src = (ROOT / "mac_companion/Sources/Cadence/AdvancedToolsHubView+Persistence.swift").read_text()
        self.assertNotIn("vaultUpdates", src)
        self.assertIsNone(re.search(r"saveVaultCredentials\(keys:[^)]*(API_KEY|TOKEN|SECRET|PASSWORD)", src))


if __name__ == "__main__":
    unittest.main()
