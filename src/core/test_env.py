"""Test-mode detection shared by config, logger and readiness.

Test mode means: nothing outside the temp sandbox is read (no live user files, no repo data/, no vault
or Keychain) and nothing is written outside it.
"""
import os
import sys


def is_test_env() -> bool:
    """True for unittest/pytest runs and anything started with CADENCE_ENV=test."""
    return (
        os.environ.get("CADENCE_ENV") == "test"
        or "pytest" in sys.modules
        or "unittest" in sys.modules
        or any("unittest" in arg or "pytest" in arg for arg in sys.argv)
    )
