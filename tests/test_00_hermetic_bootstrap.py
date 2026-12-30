"""First module unittest discovery loads, so the hermetic guard is installed before any Cadence module imports.

`unittest discover tests` imports test files as top-level modules and never runs tests/__init__.py, so the bootstrap
must also happen here. Both entry points share one guard (see _hermetic.py).
"""
import os
import sys

os.environ["CADENCE_ENV"] = "test"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _hermetic  # noqa: E402,F401
