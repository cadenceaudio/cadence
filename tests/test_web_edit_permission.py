"""Per-device Edit permission for the web app."""
import json
import threading
import unittest
import urllib.error
import urllib.request
from unittest import mock

from web import actions, app_settings, auth, cli, devices, jobs, permissions, server, settings


class PermissionTableTests(unittest.TestCase):
    def test_edit_actions_exist_and_are_never_read_or_job(self):
        for name in permissions.EDIT_ACTIONS:
            self.assertIn(name, actions.ACTIONS, name)
            self.assertEqual(actions.ACTIONS[name][0], "write", name)

    def test_open_actions_stay_open(self):
        for name in ("generate", "push", "library_sync", "daily_pulse", "rate_track", "picks_prefs", "status"):
            self.assertIsNone(permissions.denied(name, False), name)

    def test_destructive_picks_and_mixes_require_edit(self):
        for name in ("picks_remove", "personal_mix_remove"):
            self.assertIn(name, permissions.EDIT_ACTIONS)
            self.assertIsNotNone(permissions.denied(name, False), name)

    def test_web_action_flag_fixes_and_has_flag_helpers(self):
        import sys
        from web import cli as web_cli
        from commands import cli_pulse_oura_hevy

        _, argv, _ = actions.build("delete_archived", {"id": "all"})
        self.assertEqual(argv, ["--clear-archived-playlists"])

        _, gen_argv, _ = actions.build("generate", {"prompt": "focus", "include_warmup": False})
        self.assertIn("--no-warmup", gen_argv)

        _, rm_argv, _ = actions.build("picks_remove", {"target": "plex", "genre": "Indie Rock"})
        self.assertIn("--picks-genre=Indie Rock", rm_argv)

        with mock.patch.object(sys, "argv", ["cli_actions.py", "--personal-mix-publish=daily_mix", "--personal-mix-target=plex"]):
            self.assertTrue(web_cli._has_flag("--personal-mix-target"))
            self.assertFalse(web_cli._has_flag("--picks-target"))
        with mock.patch.object(sys, "argv", ["cli_actions.py", "--daily-pulse", "--duration=60", "--mode=discovery"]):
            self.assertTrue(cli_pulse_oura_hevy._has_flag("--duration"))
            self.assertTrue(cli_pulse_oura_hevy._has_flag("--mode"))

    def test_denied_payload(self):
        out = permissions.denied("delete_playlist", False)
        self.assertEqual(out["code"], "edit_not_allowed")
        self.assertFalse(out["success"])
        self.assertIsNone(permissions.denied("delete_playlist", True))


class NewSettingKeysTests(unittest.TestCase):
    KEYS = ("CADENCE_LIFECYCLE_MODEL", "ARTIST_CAP_POLICY", "MIN_ARTIST_SEPARATION_TRACKS", "MAX_AI_PLAYLISTS",
            "BASELINE_WAKE_TIME", "BASELINE_BEDTIME", "BASELINE_WORKOUT_TIME", "BASELINE_ENERGY_VIBE")

    def test_keys_are_allowlisted_with_defaults_and_categories(self):
        for k in self.KEYS:
            self.assertIn(k, app_settings.SPEC)
            self.assertIn(k, app_settings.CATEGORIES)
            self.assertIsNotNone(app_settings.get_all()[k])

    def test_values_are_validated(self):
        bad = {"CADENCE_LIFECYCLE_MODEL": "forever", "ARTIST_CAP_POLICY": "none", "MIN_ARTIST_SEPARATION_TRACKS": 9,
               "MAX_AI_PLAYLISTS": 0, "BASELINE_WAKE_TIME": "7am", "BASELINE_BEDTIME": "25:00",
               "BASELINE_WORKOUT_TIME": "noon", "BASELINE_ENERGY_VIBE": "loud"}
        for k, v in bad.items():
            with self.assertRaises(app_settings.SettingError, msg=k):
                app_settings.apply({k: v})
        for k, v in {"CADENCE_LIFECYCLE_MODEL": "rolling", "ARTIST_CAP_POLICY": "strict", "MIN_ARTIST_SEPARATION_TRACKS": 8,
                     "MAX_AI_PLAYLISTS": 200, "BASELINE_WAKE_TIME": "06:30", "BASELINE_ENERGY_VIBE": "high_drive"}.items():
            app_settings._clean(k, v)


class DeviceEditTests(unittest.TestCase):
    def setUp(self):
        devices.revoke_all()

    def _pair(self):
        return devices.redeem(devices.create_code()["code"], "Phone")

    def test_new_device_is_read_only_and_toggle_flips(self):
        res = self._pair()
        self.assertFalse(devices.verify(res["token"])["can_edit"])
        self.assertTrue(devices.set_device_edit(res["id"], True))
        self.assertTrue(devices.verify(res["token"])["can_edit"])
        self.assertTrue(devices.set_device_edit(res["id"], False))
        self.assertFalse(devices.list_devices()[0]["can_edit"])
        self.assertFalse(devices.set_device_edit("nope", True))

    def test_legacy_record_without_flag_keeps_edit(self):
        res = self._pair()
        data = devices._load()
        for d in data["devices"]:
            d.pop("can_edit", None)
        devices._save(data)
        self.assertTrue(devices.verify(res["token"])["can_edit"])
        self.assertTrue(devices.list_devices()[0]["can_edit"])

    def test_cli_toggle_defaults_to_off(self):
        res = self._pair()
        out = []
        cli.run(["--web-set-device-edit", res["id"], "--can-edit", "true"], out.append)
        self.assertTrue(out[0]["success"] and out[0]["can_edit"])
        cli.run(["--web-set-device-edit", res["id"]], out.append)
        self.assertFalse(out[1]["can_edit"])
        cli.run(["--web-set-device-edit", "missing"], out.append)
        self.assertFalse(out[2]["success"])


class EditServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cfg = settings.load()
        cfg.update(key="testkey-123", allowed_subnets=["127.0.0.0/8"], icloud_mirror=False)
        settings.save(cfg)
        cls.httpd = server._Server(("127.0.0.1", 0), server.Handler)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def setUp(self):
        devices.revoke_all()
        server._throttle = auth.Throttle()
        jobs._active = None
        jobs._jobs.clear()
        res = devices.redeem(devices.create_code()["code"], "Phone")
        self.token, self.dev_id = res["token"], res["id"]

    def tearDown(self):
        jobs._active = None
        jobs._jobs.clear()

    def call(self, path, body=None, key=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method="POST" if body is not None else "GET",
                                     data=json.dumps(body).encode() if body is not None else None)
        req.add_header("Authorization", "Bearer " + (key or self.token))
        if body is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_read_only_device_is_blocked_then_allowed_without_repairing(self):
        with mock.patch.object(jobs, "run_cli", return_value={"success": True}) as run:
            status, body = self.call("/api/delete_playlist", {"id": "abc123"})
            self.assertEqual((status, body["code"]), (403, "edit_not_allowed"))
            status, _ = self.call("/api/app_settings_update", {"values": {"ARTIST_COOLDOWN_DAYS": 10}})
            self.assertEqual(status, 403)
            run.assert_not_called()
            self.assertEqual(self.call("/api/status")[0], 200)
            devices.set_device_edit(self.dev_id, True)
            self.assertEqual(self.call("/api/delete_playlist", {"id": "abc123"})[0], 200)

    def test_read_only_device_can_still_start_jobs(self):
        with mock.patch.object(jobs, "start_job", return_value=({"id": "j1"}, None)):
            self.assertEqual(self.call("/api/library_sync", {})[0], 202)

    def test_master_key_always_edits_and_ping_reports_permission(self):
        with mock.patch.object(jobs, "run_cli", return_value={"success": True}):
            self.assertEqual(self.call("/api/delete_playlist", {"id": "abc123"}, key="testkey-123")[0], 200)
        self.assertTrue(self.call("/api/ping", key="testkey-123")[1]["can_edit"])
        self.assertFalse(self.call("/api/ping")[1]["can_edit"])
        devices.set_device_edit(self.dev_id, True)
        self.assertTrue(self.call("/api/ping")[1]["can_edit"])


if __name__ == "__main__":
    unittest.main()
