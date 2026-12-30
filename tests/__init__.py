"""
tests/__init__.py
Cadence Unit Test Suite Bootstrap.
Ensures a hermetic sandbox for all test runs (unittest and pytest)
so tests NEVER contaminate the user's real ~/Library/Application Support/Cadence state.
"""
import atexit
import os
import shutil
import tempfile

# Force test environment marker
os.environ["CADENCE_ENV"] = "test"

from tests import _hermetic  # noqa: E402,F401  (secrets scrubbed, outbound network blocked)

# Guarantee hermetic CADENCE_APP_SUPPORT_DIR for both unittest and pytest
_REAL_APP_SUPPORT = os.path.expanduser("~/Library/Application Support/Cadence")
_current_support_dir = os.environ.get("CADENCE_APP_SUPPORT_DIR", "")

if not _current_support_dir or os.path.abspath(_current_support_dir) == os.path.abspath(_REAL_APP_SUPPORT):
    _TEST_SANDBOX_DIR = tempfile.mkdtemp(prefix="cadence_test_sandbox_")
    os.environ["CADENCE_APP_SUPPORT_DIR"] = _TEST_SANDBOX_DIR

    def _cleanup_test_sandbox():
        if os.path.exists(_TEST_SANDBOX_DIR):
            shutil.rmtree(_TEST_SANDBOX_DIR, ignore_errors=True)

    atexit.register(_cleanup_test_sandbox)
