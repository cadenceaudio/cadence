"""
src/dj/track_filters.py
Shared track-variant and genre exclusion helpers (e.g., filtering '(Instrumental)' /
karaoke bonus versions by title and 'instrumental' by genre/style).
"""
from __future__ import annotations

import re
from typing import Any, Dict, Optional, Sequence

import config
import library_db

INSTRUMENTAL_TITLE_RE = re.compile(
    r"(?i)(?:[\(\[]\s*instrumental\b[^\)\]]*[\)\]]|(?:\s+-\s+|\s+)instrumental(?:\s+(?:version|mix|edit|dub|track))?\s*$)"
)


def is_instrumental_title(title: Optional[str]) -> bool:
    """True for title-tagged instrumental/karaoke variants like '(Instrumental)' or '[Instrumental Version]'."""
    return bool(title and INSTRUMENTAL_TITLE_RE.search(str(title)))


def exclude_instrumental_versions_enabled() -> bool:
    """Returns True when EXCLUDE_INSTRUMENTAL_VERSIONS is active (default True)."""
    raw = str(config.get_config("EXCLUDE_INSTRUMENTAL_VERSIONS", "true") or "true").strip().lower()
    return raw not in ("false", "0", "no", "off")


def prompt_requests_instrumental(prompt: Optional[str], curation_method: Optional[str] = None) -> bool:
    """True when the user prompt or active curation method explicitly wants instrumental tracks."""
    if str(curation_method or "").strip().lower() == "flow_instrumental":
        return True
    return "instrumental" in str(prompt or "").lower()


def is_instrumental_excluded(
    track: Dict[str, Any],
    *,
    excluded_genres: Optional[Sequence[str]] = None,
    allow_instrumental: bool = False,
    exclude_versions: Optional[bool] = None,
) -> bool:
    """
    True when a track should be excluded as an instrumental variant or instrumental genre.
    - If `exclude_versions` (or EXCLUDE_INSTRUMENTAL_VERSIONS) is True, rejects title-tagged
      `(Instrumental)` variants unless `allow_instrumental` is True.
    - If `"instrumental"` is in `excluded_genres`, rejects both title-tagged `(Instrumental)`
      variants and tracks tagged with `"instrumental"` in genres/styles.
    """
    if allow_instrumental or not track:
        return False

    ex_ver = exclude_instrumental_versions_enabled() if exclude_versions is None else bool(exclude_versions)
    title_hit = is_instrumental_title(track.get("title"))
    if ex_ver and title_hit:
        return True

    ex_genres = [str(g).strip().lower() for g in (excluded_genres or ()) if g and str(g).strip()]
    if any(eg == "instrumental" for eg in ex_genres):
        if title_hit:
            return True
        tags = (
            library_db.parse_tag_list(track.get("genres"))
            + library_db.parse_tag_list(track.get("styles"))
        )
        if any("instrumental" in str(tg).lower() for tg in tags):
            return True

    return False
