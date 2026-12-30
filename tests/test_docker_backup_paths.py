"""Tests for Docker backup path defaults and compose mount configuration."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import config
from core import backup_manager


class DockerBackupPathsTest(unittest.TestCase):
    def test_cadence_backup_dir_override_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom = os.path.join(tmp, "custom_backups")
            with mock.patch.dict(os.environ, {"CADENCE_BACKUP_DIR": custom}, clear=False):
                res = backup_manager.get_backup_dir()
                self.assertEqual(res, Path(custom))
                self.assertTrue(res.exists())

    def test_linux_or_daemon_defaults_to_app_support_backups(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"CADENCE_BACKUP_DIR": "", "CLOUD_SYNC_DIR": "", "CADENCE_DAEMON_MODE": "1"}
            with mock.patch.dict(os.environ, env, clear=False), \
                 mock.patch.object(backup_manager, "APP_SUPPORT_DIR", tmp), \
                 mock.patch.object(sys, "platform", "linux"):
                res = backup_manager.get_backup_dir()
                self.assertEqual(res, Path(tmp) / "backups")
                self.assertTrue(res.exists())

    def test_macos_non_daemon_preserves_cloud_backup_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            cloud_bkp = os.path.join(tmp, "iCloud", "Backups")
            env = {"CADENCE_BACKUP_DIR": "", "CLOUD_SYNC_DIR": "", "CADENCE_DAEMON_MODE": ""}
            with mock.patch.dict(os.environ, env, clear=False), \
                 mock.patch.object(backup_manager, "CLOUD_BACKUP_DIR", cloud_bkp), \
                 mock.patch.object(sys, "platform", "darwin"):
                res = backup_manager.get_backup_dir()
                self.assertEqual(res, Path(cloud_bkp))

    def test_compose_declares_backup_env_and_volume(self):
        compose_path = Path(config.PROJECT_DIR) / "docker" / "docker-compose.yml"
        text = compose_path.read_text(encoding="utf-8")
        self.assertIn("CADENCE_BACKUP_DIR=/backups", text)
        self.assertIn("./cadence-backups:/backups", text)
        self.assertIn("CADENCE_HEADLESS_ADMIN=1", text)


if __name__ == "__main__":
    unittest.main()
