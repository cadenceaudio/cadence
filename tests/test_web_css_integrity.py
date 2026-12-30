"""Integrity checks for web static CSS files (brace balance and portrait track grid)."""
import glob
import os
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC_CSS_GLOB = os.path.join(REPO_ROOT, "src", "web", "static", "**", "*.css")


class WebCssIntegrityTests(unittest.TestCase):
    def test_all_css_files_have_balanced_braces(self):
        files = sorted(glob.glob(STATIC_CSS_GLOB, recursive=True))
        self.assertTrue(files, "Expected at least one CSS file under src/web/static")
        for path in files:
            with open(path, "r", encoding="utf-8") as fh:
                content = fh.read()
            opens = content.count("{")
            closes = content.count("}")
            self.assertEqual(opens, closes, f"Unbalanced braces in {os.path.relpath(path, REPO_ROOT)}: {{={opens} }}={closes}")

    def test_track_grid_uses_minmax_zero_one_fr(self):
        app_css = os.path.join(REPO_ROOT, "src", "web", "static", "app.css")
        with open(app_css, "r", encoding="utf-8") as fh:
            content = fh.read()
        self.assertIn("grid-template-columns: 24px 58px minmax(0, 1fr) auto", content)
        self.assertIn("overflow-wrap: anywhere", content)


if __name__ == "__main__":
    unittest.main()
