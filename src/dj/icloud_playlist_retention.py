"""
src/dj/icloud_playlist_retention.py
Scope filtering, counting, and age/count pruning for iCloud Drive/Cadence/Playlists/.
"""
from __future__ import annotations

import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import config

VALID_SCOPES = ("all", "daily_and_ai", "continuous_only")
PLAYLIST_EXTENSIONS = (".playlisty.json", ".plif", ".m3u8")
MANAGED_SUBFOLDERS = ("latest", "inbox", "processed")

DEFAULT_MAX_COUNT = 15
DEFAULT_MAX_AGE_DAYS = 14

_PLACEHOLDER_PATTERNS = (
    re.compile(r"^playlist\s+\d+$", re.IGNORECASE),
    re.compile(r"available\s+slot", re.IGNORECASE),
)


def get_icloud_playlists_scope() -> str:
    raw = str(config.get_config("ICLOUD_PLAYLISTS_SCOPE", "all") or "all").strip().lower()
    return raw if raw in VALID_SCOPES else "all"


def _parse_non_negative_int(raw: Any, default: int) -> int:
    try:
        val = int(str(raw).strip())
        return max(0, val)
    except (ValueError, TypeError):
        return default


def get_icloud_playlists_max_count() -> int:
    return _parse_non_negative_int(
        config.get_config("ICLOUD_PLAYLISTS_MAX_COUNT", str(DEFAULT_MAX_COUNT)),
        DEFAULT_MAX_COUNT,
    )


def get_icloud_playlists_max_age_days() -> int:
    return _parse_non_negative_int(
        config.get_config("ICLOUD_PLAYLISTS_MAX_AGE_DAYS", str(DEFAULT_MAX_AGE_DAYS)),
        DEFAULT_MAX_AGE_DAYS,
    )


def get_icloud_playlists_base_dir(base_dir: Optional[str | Path] = None) -> Path:
    if base_dir is not None and str(base_dir).strip():
        return Path(base_dir).expanduser()
    return Path(config.CLOUD_SYNC_DIR) / "Playlists"


def is_placeholder_playlist_title(title: str) -> bool:
    clean = " ".join(str(title or "").split()).strip()
    if not clean:
        return True
    return any(pat.search(clean) for pat in _PLACEHOLDER_PATTERNS)


def should_auto_export_title(title: str, scope: Optional[str] = None) -> bool:
    """Returns True if a pushed playlist should be auto-exported to iCloud Drive."""
    if is_placeholder_playlist_title(title):
        return False

    active_scope = (scope or get_icloud_playlists_scope()).strip().lower()
    if active_scope == "all":
        return True

    low = " ".join(str(title or "").split()).strip().lower()
    if active_scope == "continuous_only":
        return low.startswith("[cadence] - continuous") or low.startswith("[cadence] - daily")

    if active_scope == "daily_and_ai":
        if low.startswith("[cadence] - picks"):
            return False
        return (
            low.startswith("[cadence]")
            or low.startswith("[cadence ai]")
            or low.startswith("[pulse ai]")
        )

    return True


def _playlist_stem(filename: str) -> Optional[str]:
    if not filename or filename.startswith("."):
        return None
    for ext in PLAYLIST_EXTENSIONS:
        if filename.endswith(ext):
            return filename[: -len(ext)]
    return None


def _group_folder_files(folder: Path) -> Dict[str, List[Tuple[Path, float]]]:
    groups: Dict[str, List[Tuple[Path, float]]] = {}
    if not folder.is_dir():
        return groups
    for entry in folder.iterdir():
        if not entry.is_file():
            continue
        stem = _playlist_stem(entry.name)
        if not stem:
            continue
        try:
            mtime = entry.stat().st_mtime
        except OSError:
            continue
        groups.setdefault(stem, []).append((entry, mtime))
    return groups


def get_icloud_playlists_stats(base_dir: Optional[str | Path] = None) -> Dict[str, Any]:
    """Returns current playlist and file counts across latest/, inbox/, and processed/."""
    root = get_icloud_playlists_base_dir(base_dir)
    if not root.exists():
        return {
            "playlist_count": 0,
            "file_count": 0,
            "latest_count": 0,
            "inbox_count": 0,
            "processed_count": 0,
        }

    active_stems = set()
    counts: Dict[str, int] = {}
    total_files = 0
    for sub in MANAGED_SUBFOLDERS:
        groups = _group_folder_files(root / sub)
        counts[sub] = len(groups)
        total_files += sum(len(items) for items in groups.values())
        if sub in ("latest", "inbox"):
            active_stems.update(groups.keys())

    return {
        "playlist_count": len(active_stems),
        "file_count": total_files,
        "latest_count": counts.get("latest", 0),
        "inbox_count": counts.get("inbox", 0),
        "processed_count": counts.get("processed", 0),
    }


def prune_icloud_playlists(
    base_dir: Optional[str | Path] = None,
    max_count: Optional[int] = None,
    max_age_days: Optional[int] = None,
    dry_run: bool = False,
    now_ts: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Prunes old and excess playlist files in latest/, inbox/, and processed/.
    Never touches Shortcuts/ or dotfiles.
    """
    root = get_icloud_playlists_base_dir(base_dir)
    eff_max_count = get_icloud_playlists_max_count() if max_count is None else max(0, int(max_count))
    eff_max_age = get_icloud_playlists_max_age_days() if max_age_days is None else max(0, int(max_age_days))
    now = time.time() if now_ts is None else float(now_ts)
    max_age_secs = eff_max_age * 86400.0

    removed_files = 0
    removed_stems: set[str] = set()
    remaining_active_stems: set[str] = set()
    remaining_files = 0
    by_folder: Dict[str, Dict[str, int]] = {}

    for sub in MANAGED_SUBFOLDERS:
        groups = _group_folder_files(root / sub)
        if not groups:
            by_folder[sub] = {"removed_playlists": 0, "removed_files": 0, "remaining_playlists": 0}
            continue

        stems_to_remove: set[str] = set()
        survivors: List[Tuple[str, float]] = []

        for stem, items in groups.items():
            newest_mtime = max(mt for _, mt in items)
            if eff_max_age > 0 and (now - newest_mtime) > max_age_secs:
                stems_to_remove.add(stem)
            else:
                survivors.append((stem, newest_mtime))

        if eff_max_count > 0 and len(survivors) > eff_max_count:
            survivors.sort(key=lambda pair: pair[1], reverse=True)
            for stem, _ in survivors[eff_max_count:]:
                stems_to_remove.add(stem)
            survivors = survivors[:eff_max_count]

        folder_removed_files = 0
        for stem in stems_to_remove:
            removed_stems.add(stem)
            for path, _ in groups[stem]:
                if not dry_run:
                    try:
                        path.unlink(missing_ok=True)
                    except OSError:
                        continue
                folder_removed_files += 1
                removed_files += 1

        for stem, _ in survivors:
            remaining_files += len(groups[stem])
            if sub in ("latest", "inbox"):
                remaining_active_stems.add(stem)

        by_folder[sub] = {
            "removed_playlists": len(stems_to_remove),
            "removed_files": folder_removed_files,
            "remaining_playlists": len(survivors),
        }

    return {
        "success": True,
        "dry_run": bool(dry_run),
        "base_dir": str(root),
        "max_count": eff_max_count,
        "max_age_days": eff_max_age,
        "removed_files": removed_files,
        "removed_playlists": len(removed_stems),
        "remaining_playlists": len(remaining_active_stems),
        "remaining_files": remaining_files,
        "by_folder": by_folder,
    }
