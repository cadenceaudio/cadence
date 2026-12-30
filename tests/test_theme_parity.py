"""Tests that web static themes.json matches Swift ThemePalette.swift built-in presets."""
import json
import os
import re
import unittest

import config

THEMES_JSON = os.path.join(config.PROJECT_DIR, "src", "web", "static", "themes.json")
SWIFT_THEMES = os.path.join(config.PROJECT_DIR, "mac_companion", "Sources", "Cadence", "Core", "ThemePalette.swift")


class ThemeParityTests(unittest.TestCase):
    def test_themes_json_matches_swift_palette(self):
        self.assertTrue(os.path.exists(THEMES_JSON), "themes.json must exist")
        self.assertTrue(os.path.exists(SWIFT_THEMES), "ThemePalette.swift must exist")

        with open(THEMES_JSON, "r", encoding="utf-8") as f:
            web_themes = json.load(f)

        with open(SWIFT_THEMES, "r", encoding="utf-8") as f:
            swift_src = f.read()

        # Parse built-in presets from ThemePalette.swift
        preset_pattern = re.compile(
            r'public static let (\w+) = ThemePalette\(\s*id: "(\w+)",\s*displayName: "([^"]+)",'
            r'(?:[^\)]*?primaryAccentHex: "([^"]+)",\s*secondaryAccentHex: "([^"]+)")',
            re.DOTALL
        )
        swift_presets = {}
        for m in preset_pattern.finditer(swift_src):
            var_name, pid, display, pri, sec = m.groups()
            swift_presets[pid] = {
                "id": pid,
                "name": display,
                "accent": pri.upper(),
                "accent2": sec.upper(),
            }

        self.assertEqual(len(web_themes), 8)
        self.assertEqual(len(swift_presets), 8)

        web_by_id = {t["id"]: t for t in web_themes}
        self.assertEqual(set(web_by_id.keys()), set(swift_presets.keys()))

        for pid, sp in swift_presets.items():
            wp = web_by_id[pid]
            self.assertEqual(wp["name"], sp["name"], f"Name mismatch for {pid}")
            self.assertEqual(wp["accent"].upper(), sp["accent"].upper(), f"Primary accent mismatch for {pid}")
            self.assertEqual(wp["accent2"].upper(), sp["accent2"].upper(), f"Secondary accent mismatch for {pid}")
            self.assertIn("surface", wp)
            self.assertIn("cardBorder", wp)
            self.assertIn("badgeFill", wp)
            self.assertIn("light", wp, f"Missing light block for {pid}")
            light = wp["light"]
            for key in ("canvas", "sidebar", "card", "border", "badge_fill", "well"):
                self.assertIn(key, light, f"Missing light.{key} for {pid}")
            if not wp.get("mono"):
                self.assertNotEqual(light["canvas"].lower(), "#f5f5f5", f"Expected tinted light canvas for {pid}")
                self.assertNotEqual(light["card"].lower(), "#ffffff", f"Expected tinted light card for {pid}")
