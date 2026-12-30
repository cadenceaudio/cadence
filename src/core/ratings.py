"""Ratings contract: one canonical scale and one set of conversions for every server.

Canonical value: 0-10 (Plex style). 0 means unrated. Stars = value / 2, half stars allowed.
Servers differ in what they can store, so every conversion goes through this module:

  plex        0-10, half stars native
  navidrome   Subsonic setRating, whole stars 0-5 only
  jellyfin    no per-user star rating (not supported yet)

Rounding is half UP (2.5 -> 3, 3.5 -> 4), never Python's banker's rounding.
"""
from typing import Optional

CANONICAL_MAX = 10.0
HALF_STARS = {"plex": True, "navidrome": False}


def clamp(r10) -> float:
    try:
        value = float(r10 or 0.0)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(CANONICAL_MAX, value))


def to_stars(r10) -> float:
    """Canonical 0-10 to stars 0-5 (half stars kept)."""
    return clamp(r10) / 2.0


def whole_stars(r10) -> int:
    """Canonical 0-10 to whole stars 0-5, rounding half up."""
    return int(to_stars(r10) + 0.5)


def from_stars(stars) -> float:
    """Stars 0-5 (may be fractional) to canonical 0-10."""
    return clamp(float(stars or 0.0) * 2.0)


def supports_half_stars(server: str) -> bool:
    return HALF_STARS.get(server, False)


def to_server(server: str, r10) -> Optional[float]:
    """Value to send to a server: Plex gets 0-10, Navidrome whole stars 0-5, others None (unsupported)."""
    if server == "plex":
        return clamp(r10)
    if server == "navidrome":
        return float(whole_stars(r10))
    return None


def from_server(server: str, value) -> float:
    """Value read from a server back to canonical 0-10."""
    if server == "plex":
        return clamp(value)
    if server == "navidrome":
        return from_stars(value)
    return 0.0


def is_exact(server: str, canonical, server_value) -> bool:
    return abs(clamp(canonical) - from_server(server, server_value)) < 0.01


def is_approx_equal(server: str, canonical, server_value) -> bool:
    """True when the server holds a value it can represent that is within half a star of the canonical rating
    (3.5 stars held as 3 or 4 on a whole-star server). Older builds rounded half stars down."""
    if server != "navidrome":
        return is_exact(server, canonical, server_value)
    return abs(float(server_value or 0.0) - to_stars(canonical)) <= 0.5 + 1e-9
