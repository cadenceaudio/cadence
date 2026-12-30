"""Tests for unified soft restyle token resolution and persistence."""
import json
import os
import tempfile
import unittest

from web.cli import _theme_pref


class ThemeTokenResolutionTests(unittest.TestCase):
    def test_legacy_custom_theme_format(self):
        """Old custom_themes.json without overrides must decode successfully."""
        legacy_json = """
        [
            {
                "id": "custom_12345678",
                "displayName": "Old Custom Theme",
                "subtitle": "User custom theme palette",
                "iconName": "paintpalette.fill",
                "primaryAccentHex": "#FF5500",
                "secondaryAccentHex": "#0055FF",
                "isMonochrome": false,
                "isCustom": true,
                "waveformHex": "#FF5500",
                "cardBorderHex": "#AA3300",
                "wellWashHex": "#110000",
                "badgeFillHex": "#220000",
                "primarySurfaceHex": "#1a1a1a"
            }
        ]
        """
        data = json.loads(legacy_json)
        self.assertEqual(len(data), 1)
        theme = data[0]
        self.assertEqual(theme["primaryAccentHex"], "#FF5500")
        self.assertNotIn("lightOverrides", theme)
        self.assertNotIn("darkOverrides", theme)

    def test_round_trip_with_overrides(self):
        """Modern theme with mode overrides and shape attributes serializes cleanly."""
        theme_dict = {
            "id": "custom_abc12345",
            "displayName": "Modern Duo",
            "subtitle": "Bespoke dual-mode theme",
            "iconName": "paintpalette.fill",
            "primaryAccentHex": "#8C5E3C",
            "secondaryAccentHex": "#6B5B52",
            "isMonochrome": False,
            "isCustom": True,
            "waveformHex": "#8C5E3C",
            "cardBorderHex": "#332211",
            "wellWashHex": None,
            "badgeFillHex": None,
            "primarySurfaceHex": "#1d1d1a",
            "shapeStyle": "sharp",
            "cardRadius": 4,
            "controlRadius": 4,
            "shadowStrength": 0.8,
            "labelStyle": "caps",
            "schemaVersion": 1,
            "lightOverrides": {
                "canvasHex": "#e5e4e0",
                "sidebarHex": "#dedcd7",
                "cardHex": "#f5f4f0",
                "borderHex": "#d4d2cc",
                "badgeFillHex": "#dedcd7",
                "wellHex": "#dedcd7",
                "accentHex": "#8C5E3C",
            },
            "darkOverrides": {
                "canvasHex": "#141412",
                "sidebarHex": "#191916",
                "cardHex": "#1d1d1a",
                "borderHex": "#2c2c27",
                "badgeFillHex": "#252521",
                "wellHex": "#252521",
                "accentHex": "#D4A373",
            },
        }
        serialized = json.dumps([theme_dict])
        deserialized = json.loads(serialized)[0]
        self.assertEqual(deserialized["shapeStyle"], "sharp")
        self.assertEqual(deserialized["lightOverrides"]["canvasHex"], "#e5e4e0")
        self.assertEqual(deserialized["darkOverrides"]["canvasHex"], "#141412")

    def test_resolution_order_mock(self):
        """Verify the 3-tier resolution: mode-specific -> shared legacy -> default."""
        soft_defaults = {
            "light": {
                "canvas": "#f5f5f5",
                "sidebar": "#fafafa",
                "card": "#ffffff",
                "border": "#e5e5e5",
                "well": "rgba(0,0,0,0.045)",
            },
            "dark": {
                "canvas": "#0a0a0b",
                "sidebar": "#111113",
                "card": "#171719",
                "border": "rgba(255,255,255,0.10)",
                "well": "rgba(0,0,0,0.30)",
            },
        }

        def resolve_surface(theme, mode, key):
            overrides = theme.get(f"{mode}Overrides") or {}
            if overrides.get(f"{key}Hex"):
                return overrides[f"{key}Hex"]
            legacy_map = {"card": "primarySurfaceHex", "border": "cardBorderHex", "well": "wellWashHex"}
            legacy_key = legacy_map.get(key)
            if legacy_key and theme.get(legacy_key):
                return theme[legacy_key]
            return soft_defaults[mode][key]

        # Case 1: Mode override set -> returns mode override
        t1 = {"lightOverrides": {"cardHex": "#fffffa"}, "primarySurfaceHex": "#333333"}
        self.assertEqual(resolve_surface(t1, "light", "card"), "#fffffa")

        # Case 2: Mode override absent, shared hex present -> returns shared hex
        t2 = {"lightOverrides": None, "primarySurfaceHex": "#333333"}
        self.assertEqual(resolve_surface(t2, "light", "card"), "#333333")

        # Case 3: Both absent -> returns Soft light default
        t3 = {"lightOverrides": None, "primarySurfaceHex": None}
        self.assertEqual(resolve_surface(t3, "light", "card"), "#ffffff")
        self.assertEqual(resolve_surface(t3, "dark", "card"), "#171719")

    def test_theme_pref_smoke(self):
        """_theme_pref returns valid dictionary with success=True and dual-mode blocks."""
        pref = _theme_pref()
        self.assertTrue(pref.get("success"))
        self.assertIn("theme_id", pref)
        self.assertIn("accent", pref)
        self.assertIn("shape", pref)
        self.assertIn("card_radius", pref)
        self.assertIn("control_radius", pref)
        self.assertIn("shadow", pref)
        self.assertIn("label_style", pref)
        self.assertIn("light", pref)
        self.assertIn("dark", pref)
        for mode in ("light", "dark"):
            block = pref[mode]
            for key in ("canvas", "sidebar", "card", "border", "badge_fill", "well", "accent", "text"):
                self.assertIn(key, block)

    def test_dynamic_wallpaper_active_theme_pref(self):
        """_theme_pref resolves dynamic_wallpaper palette tokens from active_theme.json."""
        import config
        with tempfile.TemporaryDirectory() as tmpdir:
            old_dir = getattr(config, "APP_SUPPORT_DIR", "")
            config.APP_SUPPORT_DIR = tmpdir
            try:
                payload = {
                    "id": "dynamic_wallpaper",
                    "palette": {
                        "id": "dynamic_wallpaper",
                        "displayName": "Dynamic Wallpaper",
                        "subtitle": "Coordinated Tonal • Auto-synced from desktop",
                        "primaryAccentHex": "#3B82F6",
                        "secondaryAccentHex": "#6366F1",
                        "waveformHex": "#3B82F6",
                        "isMonochrome": False,
                        "darkOverrides": {"canvasHex": "#101218", "cardHex": "#191B22"},
                        "lightOverrides": {"canvasHex": "#EDF1F8", "cardHex": "#F5F8FC"},
                    },
                }
                with open(os.path.join(tmpdir, "active_theme.json"), "w", encoding="utf-8") as f:
                    json.dump(payload, f)
                pref = _theme_pref()
                self.assertTrue(pref.get("success"))
                self.assertEqual(pref.get("theme_id"), "dynamic_wallpaper")
                self.assertEqual(pref.get("accent"), "#3B82F6")
                self.assertEqual(pref.get("accent2"), "#6366F1")
                self.assertEqual(pref["dark"]["canvas"], "#101218")
                self.assertEqual(pref["light"]["card"], "#F5F8FC")
            finally:
                config.APP_SUPPORT_DIR = old_dir

    def test_builtin_colored_presets_have_distinct_dark_and_light_overrides(self):
        """All 6 colored built-in presets must define both lightOverrides and distinct darkOverrides."""
        import re
        import config

        swift_root = os.path.join(config.PROJECT_DIR, "mac_companion", "Sources", "Cadence")
        with open(os.path.join(swift_root, "Core", "ThemePalette.swift"), "r", encoding="utf-8") as f:
            palette_src = f.read()
        with open(os.path.join(swift_root, "Core", "ThemePalette+DarkPresets.swift"), "r", encoding="utf-8") as f:
            dark_src = f.read()
        with open(os.path.join(swift_root, "AdvancedToolsWindowController.swift"), "r", encoding="utf-8") as f:
            win_src = f.read()

        presets = (
            "cadenceSignature",
            "electricPulse",
            "vinylLounge",
            "synthwaveDusk",
            "nordicMinimalist",
            "jadeAcoustics",
        )
        canvas_hexes, card_hexes, border_hexes = set(), set(), set()
        for name in presets:
            self.assertIn(f"lightOverrides: .{name}Light", palette_src)
            self.assertIn(f"darkOverrides: .{name}Dark", palette_src)
            m = re.search(rf"static let {name}Dark = ThemeModeOverrides\((.*?)\)", dark_src, re.DOTALL)
            self.assertIsNotNone(m, f"Missing {name}Dark in ThemePalette+DarkPresets.swift")
            body = m.group(1)
            canvas_m = re.search(r'canvasHex:\s*"(#[0-9A-Fa-f]{6})"', body)
            card_m = re.search(r'cardHex:\s*"(#[0-9A-Fa-f]{6})"', body)
            border_m = re.search(r'borderHex:\s*"(#[0-9A-Fa-f]{6})"', body)
            self.assertIsNotNone(canvas_m)
            self.assertIsNotNone(card_m)
            self.assertIsNotNone(border_m)
            canvas_hexes.add(canvas_m.group(1).upper())
            card_hexes.add(card_m.group(1).upper())
            border_hexes.add(border_m.group(1).upper())

        self.assertEqual(len(canvas_hexes), 6)
        self.assertEqual(len(card_hexes), 6)
        self.assertEqual(len(border_hexes), 6)
        self.assertIn(".tint(state.currentTheme.actionTint)", win_src)

    def test_host_active_theme_precedes_synced_theme(self):
        """Host's local active_theme.json must take precedence over Client's synced_theme.json."""
        import config
        with tempfile.TemporaryDirectory() as tmpdir:
            old_dir = getattr(config, "APP_SUPPORT_DIR", "")
            config.APP_SUPPORT_DIR = tmpdir
            try:
                os.makedirs(os.path.join(tmpdir, "state"), exist_ok=True)
                with open(os.path.join(tmpdir, "state", "synced_theme.json"), "w", encoding="utf-8") as f:
                    json.dump({"theme_id": "custom_client", "accent": "#00FF00"}, f)
                with open(os.path.join(tmpdir, "active_theme.json"), "w", encoding="utf-8") as f:
                    json.dump({
                        "id": "dynamic_wallpaper",
                        "palette": {
                            "id": "dynamic_wallpaper",
                            "displayName": "Dynamic Wallpaper",
                            "primaryAccentHex": "#E87A30",
                            "secondaryAccentHex": "#D49B4B",
                        },
                    }, f)
                pref = _theme_pref()
                self.assertEqual(pref.get("theme_id"), "dynamic_wallpaper")
                self.assertEqual(pref.get("accent"), "#E87A30")
            finally:
                config.APP_SUPPORT_DIR = old_dir

    def test_builtin_colored_presets_have_distinct_dark_and_light_overrides(self):
        """All 6 colored built-in presets must define both lightOverrides and distinct darkOverrides."""
        import re
        import config

        swift_root = os.path.join(config.PROJECT_DIR, "mac_companion", "Sources", "Cadence")
        with open(os.path.join(swift_root, "Core", "ThemePalette.swift"), "r", encoding="utf-8") as f:
            palette_src = f.read()
        with open(os.path.join(swift_root, "Core", "ThemePalette+DarkPresets.swift"), "r", encoding="utf-8") as f:
            dark_src = f.read()
        with open(os.path.join(swift_root, "AdvancedToolsWindowController.swift"), "r", encoding="utf-8") as f:
            win_src = f.read()

        presets = (
            "cadenceSignature",
            "electricPulse",
            "vinylLounge",
            "synthwaveDusk",
            "nordicMinimalist",
            "jadeAcoustics",
        )
        canvas_hexes, card_hexes, border_hexes = set(), set(), set()
        for name in presets:
            self.assertIn(f"lightOverrides: .{name}Light", palette_src)
            self.assertIn(f"darkOverrides: .{name}Dark", palette_src)
            m = re.search(rf"static let {name}Dark = ThemeModeOverrides\((.*?)\)", dark_src, re.DOTALL)
            self.assertIsNotNone(m, f"Missing {name}Dark in ThemePalette+DarkPresets.swift")
            body = m.group(1)
            canvas_m = re.search(r'canvasHex:\s*"(#[0-9A-Fa-f]{6})"', body)
            card_m = re.search(r'cardHex:\s*"(#[0-9A-Fa-f]{6})"', body)
            border_m = re.search(r'borderHex:\s*"(#[0-9A-Fa-f]{6})"', body)
            self.assertIsNotNone(canvas_m)
            self.assertIsNotNone(card_m)
            self.assertIsNotNone(border_m)
            canvas_hexes.add(canvas_m.group(1).upper())
            card_hexes.add(card_m.group(1).upper())
            border_hexes.add(border_m.group(1).upper())

        self.assertEqual(len(canvas_hexes), 6)
        self.assertEqual(len(card_hexes), 6)
        self.assertEqual(len(border_hexes), 6)
        self.assertIn(".tint(state.currentTheme.actionTint)", win_src)

    def test_save_synced_theme_rejects_dynamic_wallpaper(self):
        """Remote Client dynamic_wallpaper must never overwrite Host synced_theme.json."""
        import config
        from web.companion_routes import _save_synced_theme
        with tempfile.TemporaryDirectory() as tmpdir:
            old_dir = getattr(config, "APP_SUPPORT_DIR", "")
            config.APP_SUPPORT_DIR = tmpdir
            try:
                _save_synced_theme({"theme_id": "dynamic_wallpaper", "accent": "#112233"})
                synced_path = os.path.join(tmpdir, "state", "synced_theme.json")
                self.assertFalse(os.path.exists(synced_path))

                # Legacy dynamic_wallpaper in synced_theme.json is also ignored by _theme_pref
                os.makedirs(os.path.dirname(synced_path), exist_ok=True)
                with open(synced_path, "w", encoding="utf-8") as f:
                    json.dump({"theme_id": "dynamic_wallpaper", "accent": "#112233"}, f)
                pref = _theme_pref()
                self.assertNotEqual(pref.get("accent"), "#112233")

                # Static custom theme persists cleanly for headless Docker hosts
                _save_synced_theme({"theme_id": "oceanic", "accent": "#0088AA"})
                self.assertTrue(os.path.exists(synced_path))
                pref2 = _theme_pref()
                self.assertEqual(pref2.get("accent"), "#0088AA")
            finally:
                config.APP_SUPPORT_DIR = old_dir

    def test_builtin_colored_presets_have_distinct_dark_and_light_overrides(self):
        """All 6 colored built-in presets must define both lightOverrides and distinct darkOverrides."""
        import re
        import config

        swift_root = os.path.join(config.PROJECT_DIR, "mac_companion", "Sources", "Cadence")
        with open(os.path.join(swift_root, "Core", "ThemePalette.swift"), "r", encoding="utf-8") as f:
            palette_src = f.read()
        with open(os.path.join(swift_root, "Core", "ThemePalette+DarkPresets.swift"), "r", encoding="utf-8") as f:
            dark_src = f.read()
        with open(os.path.join(swift_root, "AdvancedToolsWindowController.swift"), "r", encoding="utf-8") as f:
            win_src = f.read()

        presets = (
            "cadenceSignature",
            "electricPulse",
            "vinylLounge",
            "synthwaveDusk",
            "nordicMinimalist",
            "jadeAcoustics",
        )
        canvas_hexes, card_hexes, border_hexes = set(), set(), set()
        for name in presets:
            self.assertIn(f"lightOverrides: .{name}Light", palette_src)
            self.assertIn(f"darkOverrides: .{name}Dark", palette_src)
            m = re.search(rf"static let {name}Dark = ThemeModeOverrides\((.*?)\)", dark_src, re.DOTALL)
            self.assertIsNotNone(m, f"Missing {name}Dark in ThemePalette+DarkPresets.swift")
            body = m.group(1)
            canvas_m = re.search(r'canvasHex:\s*"(#[0-9A-Fa-f]{6})"', body)
            card_m = re.search(r'cardHex:\s*"(#[0-9A-Fa-f]{6})"', body)
            border_m = re.search(r'borderHex:\s*"(#[0-9A-Fa-f]{6})"', body)
            self.assertIsNotNone(canvas_m)
            self.assertIsNotNone(card_m)
            self.assertIsNotNone(border_m)
            canvas_hexes.add(canvas_m.group(1).upper())
            card_hexes.add(card_m.group(1).upper())
            border_hexes.add(border_m.group(1).upper())

        self.assertEqual(len(canvas_hexes), 6)
        self.assertEqual(len(card_hexes), 6)
        self.assertEqual(len(border_hexes), 6)
        self.assertIn(".tint(state.currentTheme.actionTint)", win_src)


if __name__ == "__main__":
    unittest.main()
