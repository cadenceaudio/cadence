"""Tests for passphrase-gated headless vault admin API (/api/admin/vault/*)."""
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import config
from core import env_batch
from core.credential_vault import CredentialVault
from web import admin_vault


class _DummyThrottle:
    def __init__(self):
        self.failures = 0
        self.successes = 0

    def fail(self, _ip):
        self.failures += 1
        return False

    def ok(self, _ip):
        self.successes += 1


class _FakeHandler:
    def __init__(self, command="GET", body=None, headers=None, can_edit=True):
        self.command = command
        self._can_edit = can_edit
        self.close_connection = False
        raw = b"" if body is None else json.dumps(body).encode("utf-8")
        self.rfile = io.BytesIO(raw)
        hdrs = dict(headers or {})
        if body is not None:
            hdrs.setdefault("Content-Type", "application/json")
            hdrs.setdefault("Content-Length", str(len(raw)))
        self.headers = hdrs
        self.status_code = None
        self.response_json = None
        self.logs = []

    def _json(self, status, payload):
        self.status_code = status
        self.response_json = payload

    def _log(self, ip, route, result, status, ts_user):
        self.logs.append((ip, route, result, status, ts_user))


class WebAdminVaultTests(unittest.TestCase):
    def setUp(self):
        admin_vault.clear_tokens()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.vault_path = self.root / "vault.enc"
        self.env_file = self.root / "credentials.env"
        self.backup_dir = self.root / "backups"
        self.test_vault = CredentialVault()
        self.test_vault._resolve_vault_path = lambda: self.vault_path
        self.file_env = {}
        self.throttle = _DummyThrottle()

    def tearDown(self):
        admin_vault.clear_tokens()
        self.tmp.cleanup()

    def _call(self, route, method="GET", body=None, headers=None, can_edit=True, env_override=None):
        h = _FakeHandler(command=method, body=body, headers=headers, can_edit=can_edit)
        env = {
            "CADENCE_HEADLESS_ADMIN": "1",
            "CADENCE_BACKUP_DIR": str(self.backup_dir),
        }
        if env_override:
            env.update(env_override)
        with mock.patch.dict(os.environ, env, clear=False), \
             mock.patch.object(admin_vault, "vault", self.test_vault), \
             mock.patch.object(env_batch, "vault", self.test_vault), \
             mock.patch.object(config, "ENV_CANDIDATES", [str(self.env_file)]), \
             mock.patch.object(config, "get_active_env_file", return_value=str(self.env_file)), \
             mock.patch.object(config, "_FILE_ENV", self.file_env), \
             mock.patch.object(admin_vault.alerts, "add", return_value=True), \
             mock.patch.object(admin_vault.warm_pool, "shutdown_pool"), \
             mock.patch("core.credential_vault.KeychainManager.get_passphrase", return_value=None), \
             mock.patch("core.credential_vault.KeychainManager.set_passphrase", return_value=True):
            admin_vault.handle_admin(h, route, "127.0.0.1", "", self.throttle)
        return h

    def test_disabled_returns_404(self):
        h = self._call("admin/vault/status", env_override={"CADENCE_HEADLESS_ADMIN": "0"})
        self.assertEqual(h.status_code, 404)

    def test_read_only_device_forbidden(self):
        h = self._call("admin/vault/status", can_edit=False)
        self.assertEqual(h.status_code, 403)
        self.assertEqual(h.response_json["code"], "edit_not_allowed")

    def test_unlock_save_clear_and_lock_lifecycle(self):
        # 1. Status before unlock
        st0 = self._call("admin/vault/status")
        self.assertEqual(st0.status_code, 200)
        self.assertFalse(st0.response_json["unlocked"])
        self.assertFalse(st0.response_json["vault_exists"])

        # 2. Save while locked -> 401
        locked_save = self._call("admin/vault/save", method="POST", body={"updates": {"PLEX_URL": "http://x"}})
        self.assertEqual(locked_save.status_code, 401)

        # 3. Initialize & unlock with passphrase
        un = self._call("admin/vault/unlock", method="POST", body={"passphrase": "correct-horse-battery"})
        self.assertEqual(un.status_code, 200)
        tok = un.response_json["admin_token"]
        self.assertTrue(tok)
        self.assertTrue(self.vault_path.exists())

        # 4. Wrong passphrase fails & increments throttle
        bad = self._call("admin/vault/unlock", method="POST", body={"passphrase": "wrong-passphrase"})
        self.assertEqual(bad.status_code, 401)
        self.assertEqual(self.throttle.failures, 1)

        # 5. Reject unsupported keys
        hdr = {"X-Cadence-Admin-Token": tok}
        bad_key = self._call("admin/vault/save", method="POST", headers=hdr, body={"updates": {"ARBITRARY_KEY": "1"}})
        self.assertEqual(bad_key.status_code, 400)

        # 6. Save secret + non-secret
        sv = self._call(
            "admin/vault/save",
            method="POST",
            headers=hdr,
            body={"updates": {"PLEX_TOKEN": "super-secret-plex-tok", "PLEX_URL": "http://plex:32400"}},
        )
        self.assertEqual(sv.status_code, 200)
        self.assertTrue(sv.response_json["success"])
        self.assertIn("PLEX_TOKEN", sv.response_json["saved"])
        self.assertIn("PLEX_URL", sv.response_json["saved"])

        # Secret must NOT appear in plaintext credentials.env
        env_text = self.env_file.read_text(encoding="utf-8") if self.env_file.exists() else ""
        self.assertIn("PLEX_URL=http://plex:32400", env_text)
        self.assertNotIn("super-secret-plex-tok", env_text)

        # Status must report configured boolean without leaking secret value
        st1 = self._call("admin/vault/status", headers=hdr)
        self.assertEqual(st1.status_code, 200)
        self.assertTrue(st1.response_json["unlocked"])
        self.assertTrue(st1.response_json["configured_secrets"]["PLEX_TOKEN"])
        self.assertEqual(st1.response_json["values"]["PLEX_URL"], "http://plex:32400")
        self.assertNotIn("super-secret-plex-tok", json.dumps(st1.response_json))

        # 7. Clear secret
        clr = self._call("admin/vault/save", method="POST", headers=hdr, body={"updates": {}, "clear": ["PLEX_TOKEN"]})
        self.assertEqual(clr.status_code, 200)
        st2 = self._call("admin/vault/status", headers=hdr)
        self.assertFalse(st2.response_json["configured_secrets"]["PLEX_TOKEN"])

        # 8. Lock revokes token
        lk = self._call("admin/vault/lock", method="POST", headers=hdr, body={})
        self.assertEqual(lk.status_code, 200)
        after_lk = self._call("admin/vault/save", method="POST", headers=hdr, body={"updates": {"PLEX_URL": "http://a"}})
        self.assertEqual(after_lk.status_code, 401)

    def test_backup_now_writes_to_cadence_backup_dir(self):
        un = self._call("admin/vault/unlock", method="POST", body={"passphrase": "backup-pass"})
        tok = un.response_json["admin_token"]
        with mock.patch("core.backup_manager.collect_backup_files", return_value=[]):
            res = self._call("admin/vault/backup-now", method="POST", headers={"X-Cadence-Admin-Token": tok}, body={})
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.response_json["success"])
        zips = list(self.backup_dir.glob("*.zip"))
        self.assertEqual(len(zips), 1)


if __name__ == "__main__":
    unittest.main()
