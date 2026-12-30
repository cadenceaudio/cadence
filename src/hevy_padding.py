"""src/hevy_padding.py — supported Hevy mix-padding choices and legacy-value snapping."""
from __future__ import annotations

DEFAULT_HEVY_DURATION_PADDING_PCT = 30
MIN_HEVY_DURATION_PADDING_PCT = 0
MAX_HEVY_DURATION_PADDING_PCT = 100
HEVY_PADDING_CHOICES = (0, 15, 30, 50, 75)


def snap_hevy_padding_pct(value: object) -> int:
    """Snaps any stored padding to supported choices (0/15/30/50/75). Nonzero never becomes 0."""
    try:
        parsed = int(str(value).strip())
    except (ValueError, TypeError):
        return DEFAULT_HEVY_DURATION_PADDING_PCT
    if parsed <= 0:
        return 0
    if parsed <= 7:
        return 0
    if parsed <= 22:
        return 15
    if parsed <= 40:
        return 30
    if parsed <= 62:
        return 50
    return 75
