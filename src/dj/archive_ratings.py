"""Explicit user ratings (up / ok / down) for Generation Archive playlists.

Persists ratings on archive JSON envelopes (and collapsed destination twins) and
syncs bidirectionally with linked `daily_pulse_history.json` entries + `pulse_outcomes.json`
when the archived playlist came from Daily Cadence.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import config
from core.atomic_io import atomic_write_json
from dj import archive_labels, playlist_rating_store
from dj.archive_dedupe import collapse_twins
from pulse import history as pulse_history, mix_ratings

VALID_RATINGS: Tuple[str, ...] = ("up", "ok", "down")
_CLEAR_TOKENS = ("", "clear", "none", "null")
_MATCH_WINDOW_SECONDS = 120.0


def _title_slug(title: str) -> str:
    return re.sub(r"[^\w]+", "_", (title or "").lower()).strip("_")


def _clean_saved_rating(raw: Any) -> Optional[str]:
    s = str(raw or "").strip().lower()
    return s if s in VALID_RATINGS else None


def _normalize_rating(raw: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
    s = str(raw or "").strip().lower()
    if s in _CLEAR_TOKENS:
        return None, None
    if s in VALID_RATINGS:
        return s, None
    return None, f"Invalid mix rating '{raw}'; expected up, ok, down, or clear"


def _parse_iso(ts: Any) -> Optional[datetime]:
    raw = str(ts or "").strip()
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _closest_within_window(
    target_dt: datetime,
    candidates: Iterable[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    best: Optional[Dict[str, Any]] = None
    best_delta = _MATCH_WINDOW_SECONDS + 1.0
    for item in candidates:
        p_dt = _parse_iso(item.get("timestamp"))
        if p_dt is None:
            continue
        delta = abs((p_dt - target_dt).total_seconds())
        if delta <= _MATCH_WINDOW_SECONDS and delta < best_delta:
            best = item
            best_delta = delta
    return best


def find_matching_pulse_entry(
    archive_entry: Dict[str, Any],
    pulse_entries: List[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Finds the `daily_pulse_history.json` entry corresponding to an archive item."""
    if not pulse_entries:
        return None

    candidate_ids: Set[str] = set()
    for key in ("archive_id", "playlist_id"):
        val = str(archive_entry.get(key) or "").strip()
        if val:
            candidate_ids.add(val)
    for twin in archive_entry.get("twin_ids") or []:
        val = str(twin or "").strip()
        if val:
            candidate_ids.add(val)

    arch_dt = _parse_iso(archive_entry.get("pushed_at"))

    if candidate_ids:
        id_matches = [
            e for e in pulse_entries
            if str(e.get("playlist_id") or "").strip() in candidate_ids
        ]
        if id_matches:
            if arch_dt is not None:
                near = _closest_within_window(arch_dt, id_matches)
                if near is not None:
                    return near
            if len(id_matches) == 1 and (
                arch_dt is None or _parse_iso(id_matches[0].get("timestamp")) is None
            ):
                return id_matches[0]

    titles = {
        str(archive_entry.get("title") or "").strip(),
        str(archive_entry.get("display_title") or "").strip(),
    } - {""}
    if arch_dt is not None and titles:
        title_matches = [
            e for e in pulse_entries
            if str(e.get("title") or "").strip() in titles
        ]
        return _closest_within_window(arch_dt, title_matches)

    return None


def hydrate_archive_ratings(
    entries: List[Dict[str, Any]],
    history_entries: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Attaches `user_rating` and `pulse_entry_id` to listed archive entries."""
    if not entries:
        return entries
    pulse_entries = history_entries if history_entries is not None else pulse_history.load_daily_pulse_entries()
    for entry in entries:
        match = find_matching_pulse_entry(entry, pulse_entries)
        if match is not None:
            entry["pulse_entry_id"] = str(match.get("id") or "") or None
            entry["user_rating"] = _clean_saved_rating(match.get("user_rating"))
        else:
            entry["pulse_entry_id"] = None
            entry["user_rating"] = _clean_saved_rating(entry.get("user_rating"))
    return entries


def _resolve_twin_group(arch_dir: Path, target_id: str) -> Tuple[Set[str], List[str]]:
    """Returns (all archive stems in target's twin group, twin_ids excluding target_id)."""
    summaries: List[Dict[str, Any]] = []
    for f in arch_dir.glob("*.json"):
        if f.name.startswith("_title_"):
            continue
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or not data.get("tracks"):
            continue
        tracks = data.get("tracks") or []
        summaries.append({
            "archive_id": f.stem,
            "title": data.get("title", ""),
            "pushed_at": data.get("pushed_at", ""),
            "track_count": len(tracks),
            "duration_ms": sum(int(t.get("duration_ms") or 0) for t in tracks),
            "model": data.get("model", ""),
        })

    for group_rep in collapse_twins(summaries):
        group_ids = {group_rep["archive_id"], *(group_rep.get("twin_ids") or [])}
        if target_id in group_ids:
            return group_ids, [aid for aid in group_ids if aid != target_id]
    return {target_id}, []


def _apply_rating_to_file(path: Path, rating: Optional[str], rating_at: str) -> None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(data, dict):
        return
    if rating is not None:
        data["user_rating"] = rating
        data["user_rating_at"] = rating_at
    else:
        data.pop("user_rating", None)
        data.pop("user_rating_at", None)
    atomic_write_json(path, data)


def _load_pulse_entries(history_file: Optional[Path]) -> List[Dict[str, Any]]:
    if history_file is None:
        return pulse_history.load_daily_pulse_entries()
    path = Path(history_file)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return data
        if isinstance(data, dict) and isinstance(data.get("entries"), list):
            return data["entries"]
    except (OSError, ValueError):
        pass
    return []


def rate_archived_playlist(
    archive_id: str,
    rating: Optional[str],
    archive_dir: Optional[Path] = None,
    history_file: Optional[Path] = None,
    outcomes_file: Optional[Path] = None,
    ratings_file: Optional[Path] = None,
    now: Optional[float] = None,
) -> Dict[str, Any]:
    """Sets or clears `user_rating` on an archived playlist and syncs with Daily Cadence if linked."""
    target_id = str(archive_id or "").strip()
    if not target_id:
        return {"success": False, "error": "Missing archive_id"}

    normalized, err = _normalize_rating(rating)
    if err is not None:
        return {"success": False, "error": err}

    arch_dir = Path(archive_dir) if archive_dir is not None else (Path(config.APP_SUPPORT_STATE_DIR) / "playlist_archive")
    target_path = arch_dir / f"{target_id}.json"
    if not target_path.exists():
        return {"success": False, "error": f"Archived playlist '{target_id}' not found"}

    try:
        target_data = json.loads(target_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"success": False, "error": f"Failed reading archive '{target_id}': {exc}"}
    if not isinstance(target_data, dict):
        return {"success": False, "error": f"Invalid archive payload for '{target_id}'"}

    now_ts = float(now if now is not None else datetime.now(timezone.utc).timestamp())
    rating_at = datetime.fromtimestamp(now_ts, tz=timezone.utc).isoformat()

    group_ids, twin_ids = _resolve_twin_group(arch_dir, target_id)
    for aid in sorted(group_ids):
        p = arch_dir / f"{aid}.json"
        if p.exists():
            _apply_rating_to_file(p, normalized, rating_at)

    title = str(target_data.get("title") or "")
    slug = _title_slug(title)
    if slug:
        slug_path = arch_dir / f"_title_{slug}.json"
        if slug_path.exists():
            try:
                slug_data = json.loads(slug_path.read_text(encoding="utf-8"))
                same_gen = (
                    isinstance(slug_data, dict)
                    and (
                        str(slug_data.get("playlist_id") or "") == str(target_data.get("playlist_id") or "")
                        or str(slug_data.get("pushed_at") or "") == str(target_data.get("pushed_at") or "")
                    )
                )
                if same_gen:
                    _apply_rating_to_file(slug_path, normalized, rating_at)
            except (OSError, ValueError):
                pass

    pushed_at = str(target_data.get("pushed_at") or "")
    stage = archive_labels.cycle_stage_for(title, pushed_at, explicit=target_data.get("cycle_stage"))
    arch_meta = {
        "archive_id": target_id,
        "playlist_id": str(target_data.get("playlist_id") or target_id),
        "twin_ids": twin_ids,
        "title": title,
        "display_title": archive_labels.display_title(title, stage),
        "pushed_at": pushed_at,
    }

    pulse_entries = _load_pulse_entries(history_file)
    match = find_matching_pulse_entry(arch_meta, pulse_entries)
    pulse_id = str(match.get("id") or "") if match else ""
    synced = False
    if pulse_id:
        pulse_res = mix_ratings.rate_daily_pulse_entry(
            pulse_id,
            normalized if normalized is not None else "clear",
            history_file=history_file,
            outcomes_file=outcomes_file,
            now=now_ts,
        )
        synced = bool(pulse_res.get("success"))

    if archive_dir is None or ratings_file is not None:
        sync_ids = group_ids | ({str(target_data.get("playlist_id") or "")} - {""})
        playlist_rating_store.sync_existing_sidecar_rating(sync_ids, normalized, title=title, ratings_file=ratings_file, now_ts=now_ts)

    return {
        "success": True,
        "archive_id": target_id,
        "user_rating": normalized,
        "pulse_entry_id": pulse_id or None,
        "synced_to_daily_pulse": synced,
    }
