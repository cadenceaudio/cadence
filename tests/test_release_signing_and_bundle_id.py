#!/usr/bin/env python3
"""Tests for bundle ID migration, release entitlements, and signing/notarization script."""
import os
import plistlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for _p in (str(ROOT / "src"), str(ROOT / "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import _hermetic  # noqa: F401
from web import theme_pref


class ReleaseSigningTests(unittest.TestCase):
    def test_release_entitlements_is_valid_plist(self):
        ent_path = ROOT / "mac_companion" / "Cadence.release.entitlements"
        self.assertTrue(ent_path.exists())
        with open(ent_path, "rb") as fh:
            data = plistlib.load(fh)
        self.assertTrue(data.get("com.apple.security.network.client"))
        self.assertTrue(data.get("com.apple.security.cs.disable-library-validation"))

    def test_shell_scripts_syntax_and_dry_run(self):
        sign_sh = ROOT / "scripts" / "sign_and_notarize.sh"
        build_sh = ROOT / "mac_companion" / "build_app.sh"
        self.assertTrue(os.access(sign_sh, os.X_OK), "sign_and_notarize.sh should be executable")
        subprocess.run(["bash", "-n", str(sign_sh), str(build_sh)], check=True)

        help_res = subprocess.run([str(sign_sh), "--help"], capture_output=True, text=True, check=True)
        self.assertIn("--dry-run", help_res.stdout)

        with tempfile.TemporaryDirectory() as tmp:
            fake_app = Path(tmp) / "Cadence.app"
            (fake_app / "Contents" / "MacOS").mkdir(parents=True)
            dry_res = subprocess.run(
                [
                    str(sign_sh), "--app", str(fake_app), "--dmg", str(Path(tmp) / "Cadence.dmg"),
                    "--identity", "Developer ID Application: Test", "--notary-profile", "test-prof", "--dry-run",
                ],
                capture_output=True, text=True, check=True,
            )
            self.assertIn("[dry-run] codesign", dry_res.stdout)
            self.assertIn("notarytool submit", dry_res.stdout)


class BundleIdThemePrefTests(unittest.TestCase):
    def test_theme_pref_prefers_new_bundle_id_and_falls_back_to_legacy(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            prefs = home / "Library" / "Preferences"
            prefs.mkdir(parents=True)
            legacy_plist = prefs / "com.antigravity.cadence.plist"
            with open(legacy_plist, "wb") as fh:
                plistlib.dump({"CadenceActiveThemeId": "midnightObsidian", "CadenceUse24HourTime": True}, fh)

            with mock.patch.dict(os.environ, {"HOME": str(home)}, clear=False):
                # Fallback to legacy when new plist doesn't exist
                res = theme_pref._theme_pref()
                self.assertEqual(res["theme_id"], "midnightObsidian")
                self.assertTrue(res["use_24h"])

                # New bundle ID plist takes precedence when present
                new_plist = prefs / "com.evilkittens.cadence.plist"
                with open(new_plist, "wb") as fh:
                    plistlib.dump({"CadenceActiveThemeId": "warmTerracotta", "CadenceUse24HourTime": False}, fh)
                res2 = theme_pref._theme_pref()
                self.assertEqual(res2["theme_id"], "warmTerracotta")
                self.assertFalse(res2["use_24h"])


if __name__ == "__main__":
    unittest.main()
