"""Hermetic unit tests for v2.1.0 parity: public_vault_values, --vault-inspect, http_compat scheme fallback, and host/client backup separation."""
import io
import json
import os
import ssl
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import config
import daemon_scheduler
from commands import cli_remote_helpers, cli_settings
from core import backup_manager, env_batch, http_compat, tls_policy
from core.credential_vault import STATE_UNLOCKED, encrypt_payload, vault
from web import cli as web_cli, companion_cli, companion_events, companion_helpers, settings as web_settings


class _FakeResp:
    def __init__(self, status=200, body=b'{"ok":true}'):
        self.status = status
        self._body = body
        self.headers = {"Content-Type": "application/json"}

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class VaultInspectAndParityTests(unittest.TestCase):
    def test_public_vault_values_merges_file_env_without_secrets(self):
        with patch.object(config, "_FILE_ENV", {
            "LISTENBRAINZ_USERNAME": "listener1",
            "LISTENBRAINZ_BACKUP_URL": "http://koito.home.internal:4110",
            "PLEX_TOKEN": "secret-should-not-leak",
        }), patch.object(vault, "status", return_value={"state": STATE_UNLOCKED, "configured_key_names": []}), \
             patch.object(vault, "_credentials", {"NAVIDROME_USER": "admin", "NAVIDROME_PASSWORD": "pw"}):
            pub = env_batch.public_vault_values()

        self.assertEqual(pub["LISTENBRAINZ_USERNAME"], "listener1")
        self.assertEqual(pub["LISTENBRAINZ_BACKUP_URL"], "http://koito.home.internal:4110")
        self.assertEqual(pub["NAVIDROME_USER"], "admin")
        self.assertNotIn("PLEX_TOKEN", pub)
        self.assertNotIn("NAVIDROME_PASSWORD", pub)

    def test_vault_inspect_requires_correct_passphrase_on_stdin(self):
        with tempfile.TemporaryDirectory() as td:
            vp = Path(td) / "vault.enc"
            vp.write_text(json.dumps(encrypt_payload({"PLEX_TOKEN": "tok-123", "GEMINI_API_KEY": "gem-456"}, "correct-pw")), encoding="utf-8")

            with patch.object(type(vault), "vault_path", new_callable=lambda: property(lambda self: vp)):
                # Empty passphrase
                out_empty = []
                with patch("sys.stdin", io.StringIO("")), patch.object(cli_settings, "emit_json", side_effect=out_empty.append):
                    cli_settings.run_vault_inspect(SimpleNamespace())
                self.assertFalse(out_empty[0]["success"])

                # Wrong passphrase
                out_bad = []
                with patch("sys.stdin", io.StringIO("wrong-pw\n")), patch.object(cli_settings, "emit_json", side_effect=out_bad.append):
                    cli_settings.run_vault_inspect(SimpleNamespace())
                self.assertFalse(out_bad[0]["success"])

                # Valid passphrase
                out_ok = []
                with patch("sys.stdin", io.StringIO("correct-pw\n")), patch.object(cli_settings, "emit_json", side_effect=out_ok.append):
                    cli_settings.run_vault_inspect(SimpleNamespace())
                self.assertTrue(out_ok[0]["success"])
                self.assertEqual(out_ok[0]["secrets"], {"GEMINI_API_KEY": "gem-456", "PLEX_TOKEN": "tok-123"})

    def test_http_compat_flips_scheme_only_for_lan_hosts(self):
        seen_urls = []

        def fake_urlopen(req, timeout=None, allow_self_signed=True):
            seen_urls.append(req.full_url)
            if req.full_url.startswith("https://koito.home.internal"):
                raise ssl.SSLError("WRONG_VERSION_NUMBER")
            return _FakeResp(200, b'{"ok":true}')

        with patch.object(tls_policy, "urlopen", side_effect=fake_urlopen):
            res = http_compat.get("https://koito.home.internal:4110/apis/web/v1/listens")
        self.assertTrue(res.ok)
        self.assertEqual(seen_urls, [
            "https://koito.home.internal:4110/apis/web/v1/listens",
            "http://koito.home.internal:4110/apis/web/v1/listens",
        ])

        # Public SaaS URLs must NEVER downgrade from https to http
        with patch.object(tls_policy, "urlopen", side_effect=ssl.SSLError("handshake failed")):
            with self.assertRaises(ssl.SSLError):
                http_compat.get("https://api.listenbrainz.org/1/user/test/listens")

    def test_host_backup_naming_and_client_profile_exclusion(self):
        with tempfile.TemporaryDirectory() as td:
            app_dir = Path(td) / "app"
            app_dir.mkdir()
            backup_dir = Path(td) / "backups"
            backup_dir.mkdir()
            (app_dir / "web_remote.json").write_text(json.dumps({"host_mode": True}), encoding="utf-8")
            # Drop a client profile file that must never appear in Host restore list
            (backup_dir / "cadence_client_macbook_2026-12-11.json").write_text("{}", encoding="utf-8")

            with patch.dict(os.environ, {"CADENCE_APP_SUPPORT_DIR": str(app_dir)}, clear=False):
                res = backup_manager.ensure_daily_backup(backup_dir=backup_dir)
                self.assertTrue(res["success"])
                self.assertTrue(res["filename"].startswith("cadence_host_backup_"))
                status = backup_manager.get_backup_status(backup_dir=backup_dir)
                self.assertEqual(status["backup_count"], 1)
                self.assertEqual(status["last_backup_file"], res["filename"])

    def test_custom_public_url_preserves_scheme_port_and_updates_pointer(self):
        with tempfile.TemporaryDirectory() as td:
            old_app = config.APP_SUPPORT_DIR
            config.APP_SUPPORT_DIR = td
            try:
                web_settings.save({
                    **web_settings.DEFAULTS,
                    "tls": True,
                    "port": 8765,
                    "key": "k-secret",
                    "public_fqdn": "https://cadence.home.internal",
                })
                self.assertEqual(web_settings.custom_public_url(), "https://cadence.home.internal/")
                self.assertEqual(web_settings.connection_url(), "https://cadence.home.internal/#key=k-secret")
                payload = web_settings.pointer_payload()
                self.assertEqual(payload["url"], "https://cadence.home.internal/")
                self.assertEqual(payload["pair_url"], "https://cadence.home.internal/#key=k-secret")
                self.assertEqual(payload["addresses"]["custom"]["url"], "https://cadence.home.internal/")

                web_settings.save({**web_settings.load(), "public_fqdn": "cadence.home.internal:9443"})
                self.assertEqual(web_settings.custom_public_url(), "https://cadence.home.internal:9443/")

                web_settings.save({**web_settings.load(), "public_fqdn": "cadence.home.internal"})
                self.assertEqual(web_settings.custom_public_url(), "https://cadence.home.internal:8765/")
            finally:
                config.APP_SUPPORT_DIR = old_app

    def test_daemon_scheduler_publishes_sse_for_scheduler_actions(self):
        published = []
        for action, expected_pushed in (
            ("generated_and_pushed", True),
            ("pushed_pending", True),
            ("staged_awaiting_review", False),
            ("queued_offline_push", False),
        ):
            def fake_runner(argv, timeout, _act=action, _pushed=expected_pushed):
                if argv == ["--daily-pulse-check"]:
                    return {"success": True, "action": _act, "title": "[Cadence] - Continuous", "track_count": 14, "destinations": ["Plex"], "pushed": _pushed}
                return {"success": True}

            sched = daemon_scheduler.HostScheduler(runner=fake_runner, hevy_interval_s=99999)
            with patch.object(companion_events, "publish", side_effect=lambda k, p: published.append((k, p))):
                sched.tick_once(now=1000.0)
        self.assertEqual(len(published), 4)
        self.assertEqual([p[1]["pushed"] for p in published], [True, True, False, False])

    def test_companion_host_urls_include_custom_fqdn(self):
        with tempfile.TemporaryDirectory() as td:
            old_app = config.APP_SUPPORT_DIR
            config.APP_SUPPORT_DIR = td
            try:
                web_settings.save({
                    **web_settings.DEFAULTS,
                    "tls": True,
                    "port": 8765,
                    "public_fqdn": "https://cadence.home.internal",
                })
                cli_urls = companion_cli._host_urls(web_settings.load())
                pair_urls = companion_helpers.pair_host_urls(web_settings.load())
                self.assertEqual(cli_urls["primary_url"], "https://cadence.home.internal")
                self.assertEqual(pair_urls[0], "https://cadence.home.internal")
            finally:
                config.APP_SUPPORT_DIR = old_app

    def test_theme_pref_normalizes_synced_theme_blocks(self):
        with tempfile.TemporaryDirectory() as td:
            old_app = config.APP_SUPPORT_DIR
            config.APP_SUPPORT_DIR = td
            try:
                state_dir = Path(td) / "state"
                state_dir.mkdir(parents=True)
                (state_dir / "synced_theme.json").write_text(
                    json.dumps({"theme_id": "custom", "name": "Amber", "accent": "#D69438", "use_24h": True}),
                    encoding="utf-8",
                )
                pref = web_cli._theme_pref()
                self.assertTrue(pref["success"])
                self.assertTrue(pref["use_24h"])
                self.assertIsInstance(pref["light"], dict)
                self.assertIsInstance(pref["dark"], dict)
                self.assertIn("canvas", pref["dark"])
            finally:
                config.APP_SUPPORT_DIR = old_app

    def test_host_logs_readiness_scan_and_in_memory_export(self):
        with tempfile.TemporaryDirectory() as td:
            from datetime import date
            rdir = Path(td) / "readiness"
            rdir.mkdir()
            (rdir / "readiness.equilibrium.csv").write_text(
                f"date,readiness\n{date.today().isoformat()},88\n", encoding="utf-8"
            )
            with patch("readiness.readiness_folder", return_value=str(rdir)):
                scan = cli_remote_helpers.scan_readiness_payload()
            self.assertTrue(scan["success"])
            self.assertEqual(scan["sources"][0]["freshness"], "today")

            tracks = [{"title": "Track One", "artist": "Artist A", "album": "Album X", "duration_ms": 180000}]
            m3u_res = cli_remote_helpers.export_playlist_payload("Mix", tracks, out_path="", fmt="m3u8")
            plif_res = cli_remote_helpers.export_playlist_payload("Mix", tracks, out_path="", fmt="plif")
            self.assertIn("#EXTM3U", m3u_res["m3u8"])
            self.assertIn("com.obdura.playlistimport", plif_res["plif"])


if __name__ == "__main__":
    unittest.main()
