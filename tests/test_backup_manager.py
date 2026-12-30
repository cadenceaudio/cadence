"""Tests for src/core/backup_manager.py.

Verifies creation of zip bundles, manifest schema, file inclusions/exclusions,
pruning policies, and status reporting. Hermetic and stdlib-only.
"""
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import tempfile
import unittest
import zipfile

from core import backup_manager


class TestBackupManager(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)

        self.app_support = self.root / "AppSupport"
        self.app_support.mkdir(parents=True, exist_ok=True)
        self.backup_dir = self.root / "Backups"
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        self.log_dir = self.root / "Logs"
        self.log_dir.mkdir(parents=True, exist_ok=True)

        self.saved_env = {
            "CADENCE_APP_SUPPORT_DIR": os.environ.get("CADENCE_APP_SUPPORT_DIR"),
            "CADENCE_BACKUP_DIR": os.environ.get("CADENCE_BACKUP_DIR"),
            "ENABLE_AUTO_BACKUP": os.environ.get("ENABLE_AUTO_BACKUP"),
            "BACKUP_RETENTION_DAYS": os.environ.get("BACKUP_RETENTION_DAYS"),
        }

        os.environ["CADENCE_APP_SUPPORT_DIR"] = str(self.app_support)
        os.environ["CADENCE_BACKUP_DIR"] = str(self.backup_dir)
        os.environ["ENABLE_AUTO_BACKUP"] = "true"
        os.environ["BACKUP_RETENTION_DAYS"] = "7"

        # Seed sample files
        (self.app_support / "credentials.env").write_text("TEST_KEY=123\n", encoding="utf-8")
        state_dir = self.app_support / "state"
        state_dir.mkdir(parents=True, exist_ok=True)
        (state_dir / "vault.enc").write_text('{"salt":"a","iv":"b","ciphertext":"c","tag":"d"}', encoding="utf-8")
        (state_dir / "daily_pulse_state.json").write_text('{"status":"idle"}', encoding="utf-8")

        archive_dir = state_dir / "playlist_archive"
        archive_dir.mkdir(parents=True, exist_ok=True)
        (archive_dir / "pl_1.json").write_text('{"title":"Mix 1"}', encoding="utf-8")

        data_dir = self.app_support / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        (data_dir / "oura_telemetry.json").write_text('{"score":80}', encoding="utf-8")
        # SQLite should be excluded
        (data_dir / "library_cache.sqlite").write_text("FAKE SQLITE", encoding="utf-8")
        (data_dir / "library_cache.sqlite-wal").write_text("FAKE WAL", encoding="utf-8")

        # Mock logger LOG_DIR
        backup_manager.logger.LOG_DIR = self.log_dir
        (self.log_dir / "cadence.log").write_text("[INFO] Test log\n", encoding="utf-8")

    def tearDown(self) -> None:
        self.temp_dir.cleanup()
        for k, v in self.saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_collect_backup_files(self) -> None:
        backup_manager.APP_SUPPORT_DIR = str(self.app_support)
        backup_manager.APP_SUPPORT_STATE_DIR = str(self.app_support / "state")

        entries = backup_manager.collect_backup_files()
        arcnames = [e[1] for e in entries]

        self.assertIn("settings/credentials.env", arcnames)
        self.assertIn("vault/vault.enc", arcnames)
        self.assertIn("state/daily_pulse_state.json", arcnames)
        self.assertIn("state/playlist_archive/pl_1.json", arcnames)
        self.assertIn("data/oura_telemetry.json", arcnames)
        self.assertIn("logs/cadence.log", arcnames)

        # Ensure sqlite files are NOT collected
        for name in arcnames:
            self.assertFalse(name.endswith(".sqlite"))
            self.assertFalse(name.endswith(".sqlite-wal"))

    def test_create_manual_backup(self) -> None:
        res = backup_manager.create_backup(kind="manual", backup_dir=self.backup_dir)
        self.assertTrue(res["success"], res)
        self.assertEqual(res["kind"], "manual")
        zip_path = Path(res["path"])
        self.assertTrue(zip_path.exists())

        # Inspect zip contents
        with zipfile.ZipFile(zip_path, "r") as zf:
            names = zf.namelist()
            self.assertIn("manifest.json", names)
            self.assertIn("vault/vault.enc", names)
            self.assertIn("settings/credentials.env", names)

            manifest_data = json.loads(zf.read("manifest.json").decode("utf-8"))
            self.assertEqual(manifest_data["kind"], "manual")
            self.assertTrue(len(manifest_data["files"]) > 0)

    def test_ensure_daily_backup(self) -> None:
        res1 = backup_manager.ensure_daily_backup(backup_dir=self.backup_dir)
        self.assertTrue(res1["success"])
        self.assertEqual(res1["action"], "created")

        # Second call today should report already_exists
        res2 = backup_manager.ensure_daily_backup(backup_dir=self.backup_dir)
        self.assertTrue(res2["success"])
        self.assertEqual(res2["action"], "already_exists")

    def test_prune_backups_retention(self) -> None:
        # Create an old daily backup (10 days old)
        old_date_str = (datetime.now() - timedelta(days=10)).strftime("%Y-%m-%d")
        old_file = self.backup_dir / f"cadence_backup_{old_date_str}.zip"
        old_file.write_text("old", encoding="utf-8")

        # Create recent daily backup
        recent_date_str = (datetime.now() - timedelta(days=2)).strftime("%Y-%m-%d")
        recent_file = self.backup_dir / f"cadence_backup_{recent_date_str}.zip"
        recent_file.write_text("recent", encoding="utf-8")

        # Create legacy codebase zip
        legacy_zip = self.backup_dir / "cadence_codebase_backup.zip"
        legacy_zip.write_text("codebase", encoding="utf-8")

        prune_res = backup_manager.prune_backups(backup_dir=self.backup_dir, retention_days=7)
        self.assertTrue(prune_res["success"])
        self.assertFalse(old_file.exists())
        self.assertFalse(legacy_zip.exists())
        self.assertTrue(recent_file.exists())

    def test_get_backup_status(self) -> None:
        backup_manager.create_backup(kind="daily", backup_dir=self.backup_dir)
        status = backup_manager.get_backup_status(backup_dir=self.backup_dir)

        self.assertTrue(status["success"])
        self.assertTrue(status["enabled"])
        self.assertEqual(status["backup_count"], 1)
        self.assertTrue(status["last_backup_file"].startswith("cadence_backup_"))
        self.assertTrue(status["last_backup_size_kb"] > 0)
        self.assertEqual(len(status["recent_backups"]), 1)

    def test_restore_backup_success(self) -> None:
        create_res = backup_manager.create_backup(kind="manual", backup_dir=self.backup_dir)
        self.assertTrue(create_res["success"])

        # Mutate the restored targets on disk
        vault_file = self.app_support / "state" / "vault.enc"
        vault_file.write_text("CORRUPTED_VAULT", encoding="utf-8")

        restore_res = backup_manager.restore_backup(
            create_res["filename"],
            backup_dir=self.backup_dir,
            app_support_dir=self.app_support,
        )
        self.assertTrue(restore_res["success"], restore_res)
        self.assertGreater(restore_res["restored_count"], 0)
        self.assertIn("vault/vault.enc", restore_res["restored_files"])
        self.assertEqual(
            vault_file.read_text(encoding="utf-8"),
            '{"salt":"a","iv":"b","ciphertext":"c","tag":"d"}',
        )

    def test_restore_backup_latest(self) -> None:
        create_res = backup_manager.create_backup(kind="manual", backup_dir=self.backup_dir)
        self.assertTrue(create_res["success"])

        restore_res = backup_manager.restore_backup(
            "latest",
            backup_dir=self.backup_dir,
            app_support_dir=self.app_support,
        )
        self.assertTrue(restore_res["success"], restore_res)
        self.assertEqual(restore_res["filename"], create_res["filename"])

    def test_restore_backup_traversal_attack(self) -> None:
        evil_zip = self.backup_dir / "evil_traversal.zip"
        with zipfile.ZipFile(evil_zip, "w") as zf:
            zf.writestr("../../../evil.txt", "attack")

        res = backup_manager.restore_backup(
            evil_zip,
            backup_dir=self.backup_dir,
            app_support_dir=self.app_support,
        )
        self.assertFalse(res["success"])
        self.assertIn("Malicious path", res["error"])

    def test_restore_backup_not_found(self) -> None:
        res = backup_manager.restore_backup(
            "nonexistent_archive.zip",
            backup_dir=self.backup_dir,
            app_support_dir=self.app_support,
        )
        self.assertFalse(res["success"])
        self.assertIn("not found", res["error"].lower())

    def test_restore_backup_invalid_zip(self) -> None:
        corrupt_zip = self.backup_dir / "corrupted.zip"
        corrupt_zip.write_text("NOT A ZIP CONTENT", encoding="utf-8")

        res = backup_manager.restore_backup(
            corrupt_zip,
            backup_dir=self.backup_dir,
            app_support_dir=self.app_support,
        )
        self.assertFalse(res["success"])
        self.assertIn("valid zip archive", res["error"])


if __name__ == "__main__":
    unittest.main()
