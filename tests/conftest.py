"""
Hermetic test sandbox for pytest (Project Engineering Constitution Rule 7).
Forces all data, cache, and credential storage paths into an ephemeral sandbox directory,
guaranteeing tests cannot pollute or mutate live ~/Library/Application Support state.
"""
import os
import pathlib
import sys

try:
    import pytest
except ImportError:
    pytest = None

if pytest is not None:
    @pytest.fixture(autouse=True)
    def _hermetic_storage_sandbox(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch):
        """Force all storage paths into an ephemeral temp dir and block live Application Support access."""
        sandbox_dir = tmp_path / "app_data_sandbox"
        sandbox_dir.mkdir(parents=True, exist_ok=True)

        monkeypatch.setenv("APP_ENV", "test")
        monkeypatch.setenv("APP_DATA_DIR", str(sandbox_dir))
        monkeypatch.setenv("CADENCE_DATA_DIR", str(sandbox_dir))
        monkeypatch.setenv("CADENCE_APP_SUPPORT_DIR", str(sandbox_dir))
        monkeypatch.setenv("EQUILIBRIUM_DATA_DIR", str(sandbox_dir))
        monkeypatch.setenv("EQUILIBRIUM_APP_SUPPORT_DIR", str(sandbox_dir))

        real_expanduser = os.path.expanduser

        def _guarded_expanduser(path: str) -> str:
            expanded = real_expanduser(path)
            # Guard against live user Application Support mutation during tests
            if "Library/Application Support" in expanded and str(sandbox_dir) not in expanded:
                # Redirect relative Application Support subpaths safely into the test sandbox
                rel_parts = expanded.split("Library/Application Support/", 1)[-1]
                safe_target = str(sandbox_dir / rel_parts)
                os.makedirs(os.path.dirname(safe_target), exist_ok=True)
                return safe_target
            return expanded

        monkeypatch.setattr(os.path, "expanduser", _guarded_expanduser)
