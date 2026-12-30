import unittest

from core import servers
from web import app_settings


class FitPushTargetTests(unittest.TestCase):
    def _cfg(self, overrides):
        base = {
            "LIBRARY_SOURCE": "plex",
            "ENABLE_PLEX": "true",
            "ENABLE_NAVIDROME": "true",
            "ENABLE_JELLYFIN": "false",
            "PUSH_TO_PLEX": "true",
            "PUSH_TO_NAVIDROME": "false",
            "PUSH_TO_JELLYFIN": "false",
            "CADENCE_FIT_PUSH_TARGETS": "global",
        }
        base.update(overrides)
        return lambda k, d="": base.get(k, d)

    def test_global_mode_delegates_to_push_plan(self):
        cfg = self._cfg({"PUSH_TO_NAVIDROME": "true", "CADENCE_FIT_PUSH_TARGETS": "global"})
        self.assertEqual(servers.fit_push_plan(cfg), ("plex", ["plex", "navidrome"]))

    def test_single_server_override_targets_only_selected_enabled_server(self):
        cfg = self._cfg({"PUSH_TO_PLEX": "true", "PUSH_TO_NAVIDROME": "false", "CADENCE_FIT_PUSH_TARGETS": "navidrome"})
        self.assertEqual(servers.fit_push_plan(cfg), ("plex", ["navidrome"]))

    def test_disabled_server_override_falls_back_to_global_plan(self):
        cfg = self._cfg({"CADENCE_FIT_PUSH_TARGETS": "jellyfin"})
        self.assertEqual(servers.fit_push_plan(cfg), ("plex", ["plex"]))

    def test_all_mode_targets_every_enabled_server(self):
        cfg = self._cfg({"PUSH_TO_NAVIDROME": "false", "CADENCE_FIT_PUSH_TARGETS": "all"})
        self.assertEqual(servers.fit_push_plan(cfg), ("plex", ["plex", "navidrome"]))

    def test_app_settings_schema_validates_fit_push_targets(self):
        self.assertIn("CADENCE_FIT_PUSH_TARGETS", app_settings.SPEC)
        self.assertEqual(app_settings.CATEGORIES.get("CADENCE_FIT_PUSH_TARGETS"), "Athlete & Fitness")
        self.assertEqual(app_settings._clean("CADENCE_FIT_PUSH_TARGETS", "navidrome"), "navidrome")
        with self.assertRaises(app_settings.SettingError):
            app_settings._clean("CADENCE_FIT_PUSH_TARGETS", "spotify")


if __name__ == "__main__":
    unittest.main()
