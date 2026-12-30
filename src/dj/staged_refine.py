"""
src/dj/staged_refine.py
Interactive Staged Playlist Refinement & Seam Surgery powered by $0 Local LLM (zero JIT).
Validates all returned track IDs against the current playlist + candidate slice and keeps an undo snapshot.
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

import config
from core.atomic_io import atomic_write_json
import library_db
from dj import local_llm_client, nl_library_search

_REFINE_SCHEMA: Dict[str, Any] = {
    "name": "staged_playlist_refinement",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "track_ids": {"type": "array", "items": {"type": "string"}},
            "summary": {"type": "string"},
        },
        "required": ["track_ids", "summary"],
        "additionalProperties": False,
    },
}


def _undo_path() -> str:
    return os.path.join(config.APP_SUPPORT_STATE_DIR, "pending_playlist_refine_undo.json")


def _load_pending_raw() -> Optional[Dict[str, Any]]:
    path = config.PENDING_PLAYLIST_JSON
    if not path or not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _extract_tracks(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    tracks = data.get("tracks")
    if isinstance(tracks, list) and tracks:
        return tracks
    cand_a = data.get("candidate_a")
    if isinstance(cand_a, dict) and isinstance(cand_a.get("tracks"), list):
        return cand_a["tracks"]
    return []


def _format_track_line(t: Dict[str, Any]) -> str:
    rk = str(t.get("rating_key") or t.get("id") or "")
    artist = str(t.get("artist") or "Unknown")
    title = str(t.get("title") or "Unknown")
    year = t.get("original_year") or t.get("year") or ""
    bpm = f"{int(round(float(t['bpm'])))}BPM" if isinstance(t.get("bpm"), (int, float)) else ""
    genres = str(t.get("genres") or t.get("styles") or "")[:40]
    meta = ", ".join(p for p in (str(year) if year else "", bpm, genres) if p)
    return f"{rk}: {artist} - {title}" + (f" ({meta})" if meta else "")


def refine_staged_playlist(
    instruction: str,
    seam_index: Optional[int] = None,
    timeout: float = 25.0,
) -> Dict[str, Any]:
    """Refines the currently staged playlist using Local LLM with zero-hallucination ID checks."""
    ok, reason = nl_library_search.is_available()
    if not ok:
        return {
            "success": False,
            "disabled": True,
            "error": f"Staged refinement requires Local LLM to be enabled and online ({reason}).",
        }
    clean_instr = str(instruction or "").strip()
    if not clean_instr:
        return {"success": False, "error": "Refinement instruction cannot be empty."}

    raw_pending = _load_pending_raw()
    current_tracks = _extract_tracks(raw_pending) if raw_pending else []
    if not raw_pending or not current_tracks:
        return {"success": False, "error": "No staged playlist found to refine."}

    current_by_id = {str(t.get("rating_key") or t.get("id")): t for t in current_tracks if t.get("rating_key") or t.get("id")}
    current_keys = {int(k) for k in current_by_id if str(k).isdigit()}

    seam_hint = ""
    keywords = [w for w in clean_instr.split() if len(w) >= 3][:6]
    if seam_index is not None and 0 <= seam_index < len(current_tracks) - 1:
        a_t, b_t = current_tracks[seam_index], current_tracks[seam_index + 1]
        seam_hint = f"\nFocus on the transition seam between #{seam_index + 1} ({_format_track_line(a_t)}) and #{seam_index + 2} ({_format_track_line(b_t)})."
        for tag in str(a_t.get("genres") or "").split(",")[:2]:
            if tag.strip():
                keywords.append(tag.strip())

    pool = library_db.query_candidate_pool(
        keywords=keywords or None,
        pool_limit=45,
        exclude_keys=current_keys,
    )
    cand_by_id = {str(t.get("rating_key")): t for t in pool if t.get("rating_key") and str(t.get("rating_key")) not in current_by_id}
    cand_slice = list(cand_by_id.values())[:35]

    user_query = (
        "Current Playlist:\n"
        + "\n".join(_format_track_line(t) for t in current_tracks)
        + "\n\nReplacement Candidates:\n"
        + ("\n".join(_format_track_line(t) for t in cand_slice) or "(none)")
        + f"\n\nInstruction: {clean_instr}{seam_hint}"
    )

    parsed, _ = local_llm_client.call_local_llm_chat(
        system_instruction=(
            "Edit the playlist according to the user's instruction. "
            "Return track_ids using ONLY IDs from Current Playlist or Replacement Candidates, "
            "and a 1-sentence summary of what changed."
        ),
        user_query=user_query,
        temperature=0.2,
        response_schema=_REFINE_SCHEMA,
        timeout=timeout,
        reasoning_effort="low",
    )
    if not isinstance(parsed, dict) or not isinstance(parsed.get("track_ids"), list):
        return {"success": False, "error": "Local LLM returned an invalid refinement response."}

    allowed = {**current_by_id, **cand_by_id}
    new_tracks: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for raw_id in parsed["track_ids"]:
        sid = str(raw_id).strip()
        if sid in allowed and sid not in seen:
            seen.add(sid)
            new_tracks.append(allowed[sid])

    if not new_tracks:
        return {"success": False, "error": "Refinement produced no valid track IDs from the pool."}

    old_ids = [str(t.get("rating_key") or t.get("id")) for t in current_tracks]
    new_ids = [str(t.get("rating_key") or t.get("id")) for t in new_tracks]
    if old_ids == new_ids:
        return {"success": False, "error": "No changes were made to the staged tracklist."}

    atomic_write_json(_undo_path(), raw_pending)

    updated = dict(raw_pending)
    if isinstance(updated.get("tracks"), list):
        updated["tracks"] = new_tracks
        updated["track_count"] = len(new_tracks)
        updated["duration_minutes"] = round(sum(int(t.get("duration_ms") or 0) for t in new_tracks) / 60000.0, 1)
    if isinstance(updated.get("candidate_a"), dict):
        updated["candidate_a"] = dict(updated["candidate_a"])
        updated["candidate_a"]["tracks"] = new_tracks
        updated["candidate_a"]["track_count"] = len(new_tracks)
    atomic_write_json(config.PENDING_PLAYLIST_JSON, updated)

    added = [sid for sid in new_ids if sid not in set(old_ids)]
    removed = [sid for sid in old_ids if sid not in set(new_ids)]
    return {
        "success": True,
        "summary": str(parsed.get("summary") or "Refined staged playlist."),
        "diff": {
            "added": added,
            "removed": removed,
            "before_count": len(old_ids),
            "after_count": len(new_ids),
        },
        "tracks": new_tracks,
        "undo_available": True,
    }


def undo_last_refinement() -> Dict[str, Any]:
    """Restores pending_playlist.json from the last refinement undo snapshot."""
    undo = _undo_path()
    if not os.path.exists(undo):
        return {"success": False, "error": "No staged refinement undo snapshot available."}
    try:
        with open(undo, "r", encoding="utf-8") as fh:
            prev = json.load(fh)
        atomic_write_json(config.PENDING_PLAYLIST_JSON, prev)
        os.remove(undo)
        return {"success": True, "message": "Restored previous staged playlist."}
    except Exception as exc:
        return {"success": False, "error": f"Undo failed: {exc}"}
