#!/usr/bin/env python3
"""Regression guard: no personal hosts, paths, handles or tokens in code, tests or fixtures."""
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCANNED = ("src", "tests", "tests_live", "scripts", "tools", "cli_actions.py", "mac_companion/Sources",
           "README.md", ".env.example", "docs")
SUFFIXES = {".py", ".swift", ".sh", ".js", ".json", ".html", ".md", ".env", ".example"}
SKIP = {"tests/test_no_personal_data.py", "scripts/file_size.baseline"}
# Internal docs never reach the public repo (see .publicignore); only public-bound files are scanned.
INTERNAL_PREFIXES = ("docs/agent_reference/", "docs/plans/", "docs/internal/", "docs/decisions/")
INTERNAL_NAMES = {
    "docs/DISTRIBUTION_DECISION.md", "docs/POLICY_RESEARCH.md", "docs/PLEXPULSE_MODULARIZATION_PLAN.md",
    "docs/NEXT_STEPS_AND_ROADMAP.md", "docs/EQUILIBRIUM_READINESS_SHARE.md", "docs/equilibrium_port_draft.md",
}
PATTERNS = {
    "home or volume path": re.compile(r"/Users/(?!Share\b|x/)[A-Za-z0-9_.-]+|/Volumes/[A-Za-z]"),
    "tailscale hostname": re.compile(r"\b[\w-]+\.(?!tailnet\b|example\b)[\w-]+\.ts\.net\b"),
    "plex token in a URL": re.compile(r"X-Plex-Token=[A-Za-z0-9_-]{10,}"),
    "author handle": re.compile(r"byrdchris|chrisbyrd|ctbyrd", re.IGNORECASE),
    "personal LAN host": re.compile(r"192\.168\.1\.(?:40|128|148|184)\b"),
    "typo dev path": re.compile(r"anitgravity"),
    "api key shape": re.compile(r"AIza[0-9A-Za-z_-]{30,}|sk-ant-[A-Za-z0-9_-]{20,}|sk-[A-Za-z0-9]{40,}|gh[pousr]_[A-Za-z0-9]{30,}|xox[abp]-[0-9A-Za-z-]{20,}"),
    "private key block": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
}


def tracked_files():
    out = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "--", *SCANNED], cwd=ROOT,
                         capture_output=True, text=True, check=True).stdout.split("\n")
    return [ROOT / p for p in out
            if p and (Path(p).suffix in SUFFIXES or p == ".env.example") and p not in SKIP
            and p not in INTERNAL_NAMES and not p.startswith(INTERNAL_PREFIXES) and (ROOT / p).is_file()]


class NoPersonalDataTests(unittest.TestCase):
    def test_no_personal_identifiers(self):
        hits = []
        for path in tracked_files():
            for lineno, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                for label, rx in PATTERNS.items():
                    if rx.search(line):
                        hits.append(f"{path.relative_to(ROOT)}:{lineno} ({label})")
        self.assertEqual(hits, [], "personal data found:\n" + "\n".join(hits[:40]))


if __name__ == "__main__":
    unittest.main()
