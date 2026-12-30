"""Edition and privacy policy flags for personal vs. public open-source builds.

Set CADENCE_PUBLIC_EDITION=1 (or true/yes) to enforce public-release boundaries:
  - Equilibrium bridge integration is disabled.
  - Biometric / wearable values never reach LLM prompts (local rule-based only).
"""
from __future__ import annotations

import os


def _env_truthy(name: str) -> bool:
    return (os.environ.get(name) or "").strip().lower() in ("1", "true", "yes")


def is_public_edition() -> bool:
    return _env_truthy("CADENCE_PUBLIC_EDITION")


def is_equilibrium_enabled() -> bool:
    if is_public_edition():
        return False
    return (os.environ.get("ENABLE_EQUILIBRIUM_SYNC") or "true").strip().lower() in ("1", "true", "yes")


def allow_biometrics_in_llm_prompt() -> bool:
    if is_public_edition() or _env_truthy("CADENCE_NO_BIOMETRIC_LLM_PROMPTS"):
        return False
    return True
