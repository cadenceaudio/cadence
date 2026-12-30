#!/usr/bin/env python3
"""
tests/test_cli_smoke.py
Automated CLI smoke tests and Python scope validation for cli_actions.py.
Prevents regressions where shadowed imports or scope errors trigger 'Plex Server Offline' banners.
"""
import ast
import json
import os
import subprocess
import sys
import unittest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestCLISmoke(unittest.TestCase):
    def test_cli_status_returns_success_and_valid_json(self):
        """Verifies 'python3 cli_actions.py --status' runs cleanly and outputs valid JSON."""
        cmd = [sys.executable, os.path.join(ROOT_DIR, "cli_actions.py"), "--status"]
        env = dict(os.environ)
        env["PYTHONPATH"] = os.path.join(ROOT_DIR, "src")

        res = subprocess.run(
            cmd,
            cwd=ROOT_DIR,
            capture_output=True,
            text=True,
            env=env,
            timeout=25,
        )

        self.assertEqual(
            res.returncode,
            0,
            f"cli_actions.py --status failed with code {res.returncode}.\nStderr: {res.stderr}\nStdout: {res.stdout}",
        )

        try:
            data = json.loads(res.stdout)
        except json.JSONDecodeError as exc:
            self.fail(f"cli_actions.py --status did not return valid JSON: {exc}\nRaw output: {res.stdout}")

        self.assertTrue(data.get("success"), f"Expected success=True in status payload, got: {data}")
        self.assertIn("plex_configured", data)
        self.assertIn("library_source", data)
        self.assertIn("enable_plex", data)
        self.assertIn("enable_navidrome", data)
        self.assertIn("enable_lastfm", data)
        self.assertIn("capabilities", data)
        self.assertIn("music_providers", data)

    def test_no_shadowed_imports_in_cli_main(self):
        """
        AST audit: Ensures no module imported at the file root of cli_actions.py
        is re-imported inside def main(), which causes Python UnboundLocalError shadowing.
        """
        cli_path = os.path.join(ROOT_DIR, "cli_actions.py")
        with open(cli_path, "r", encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename="cli_actions.py")

        root_imports = set()
        for node in tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root_imports.add(alias.name)
            elif isinstance(node, ast.ImportFrom) and node.module:
                root_imports.add(node.module)

        # Inspect inside def main()
        main_func = None
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name == "main":
                main_func = node
                break

        self.assertIsNotNone(main_func, "Could not find 'def main():' in cli_actions.py")

        shadowed = []
        for inner_node in ast.walk(main_func):
            if isinstance(inner_node, ast.Import):
                for alias in inner_node.names:
                    if alias.name in root_imports:
                        shadowed.append((alias.name, inner_node.lineno))
            elif isinstance(inner_node, ast.ImportFrom) and inner_node.module:
                if inner_node.module in root_imports:
                    shadowed.append((inner_node.module, inner_node.lineno))

        self.assertEqual(
            shadowed,
            [],
            f"Found shadowed imports inside main() that conflict with top-level imports: {shadowed}. "
            "Remove duplicate import statements to prevent UnboundLocalError.",
        )


if __name__ == "__main__":
    unittest.main()
