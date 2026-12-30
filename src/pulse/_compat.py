"""
src/pulse/_compat.py
Dynamic symbol resolution bridge between `src/pulse/` submodules and the `src/daily_pulse.py` facade.
Guarantees 100% compatibility with legacy test monkeypatching (e.g. `unittest.mock.patch("daily_pulse.X")`).
"""
from __future__ import annotations

import sys
from typing import Any, TypeVar

T = TypeVar("T")
_MISSING = object()

def resolve_hook(name: str, local_default: T) -> T:
    """
    Returns the monkeypatched symbol from `daily_pulse` if a test overrode it;
    otherwise returns `local_default`.
    """
    for mod_name in ("src.daily_pulse", "daily_pulse"):
        facade_mod = sys.modules.get(mod_name)
        if facade_mod is None:
            continue

        facade_val = getattr(facade_mod, name, _MISSING)
        if facade_val is _MISSING:
            continue

        initial_exports = getattr(facade_mod, "_INITIAL_EXPORTS", None)
        if isinstance(initial_exports, dict) and name in initial_exports:
            # If the value on the facade has changed since module load, it was monkeypatched!
            if facade_val is not initial_exports[name]:
                return facade_val
        elif facade_val is not local_default:
            return facade_val

    return local_default
