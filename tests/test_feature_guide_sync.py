"""Ensures docs/FEATURE_GUIDE.md stays in sync with built-in Swift Help views and all doc images exist."""
import re
import subprocess
import sys
import unittest
from pathlib import Path

import config

REPO_ROOT = Path(config.PROJECT_DIR)


class FeatureGuideSyncTests(unittest.TestCase):
    def test_feature_guide_matches_swift_help_views(self):
        script = REPO_ROOT / "scripts" / "generate_feature_guide.py"
        if not script.exists():
            self.skipTest("generate_feature_guide.py not present")
        proc = subprocess.run(
            [sys.executable, str(script), "--check"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_doc_image_links_exist(self):
        for md_path in (REPO_ROOT / "README.md", REPO_ROOT / "docs" / "FEATURE_GUIDE.md"):
            text = md_path.read_text(encoding="utf-8")
            for rel in re.findall(r"!\[[^\]]*\]\(([^)]+)\)", text):
                if rel.startswith(("http://", "https://")):
                    continue
                target = (md_path.parent / rel).resolve()
                self.assertTrue(target.exists(), f"Missing image {rel} referenced in {md_path.name}")


if __name__ == "__main__":
    unittest.main()
