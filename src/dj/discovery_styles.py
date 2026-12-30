"""Style-tag hydration and session merge helpers for Crate Digger discoveries."""
from __future__ import annotations

from collections import Counter
from typing import Any, Dict, List, Optional

from config import get_active_db_path
import library_db


def _dedupe_styles(raw_styles: Any, limit: int = 3) -> List[str]:
    out: List[str] = []
    seen = set()
    if not isinstance(raw_styles, list):
        return out
    for val in raw_styles:
        s = str(val or "").strip()
        if not s:
            continue
        low = s.lower()
        if low in seen:
            continue
        seen.add(low)
        out.append(s)
        if len(out) >= limit:
            break
    return out


def build_artist_style_map(db_path: Optional[str] = None) -> Dict[str, List[str]]:
    """Maps normalized library artist names to their top 3 styles (falling back to genres)."""
    target_db = db_path or get_active_db_path()
    library_db.init_db(target_db)
    conn = library_db.get_connection(target_db)
    try:
        rows = conn.execute("SELECT artist, styles, genres FROM tracks WHERE artist != '';").fetchall()
    except Exception:
        return {}
    finally:
        conn.close()

    per_artist: Dict[str, Dict[str, Counter]] = {}
    for r in rows:
        art = (r["artist"] or "").strip()
        norm = library_db.normalize_artist_name(art)
        if not norm:
            continue
        bucket = per_artist.setdefault(norm, {"styles": Counter(), "genres": Counter()})
        for s in library_db.parse_tag_list(r["styles"]):
            bucket["styles"][s] += 1
        for g in library_db.parse_tag_list(r["genres"]):
            bucket["genres"][g] += 1

    out: Dict[str, List[str]] = {}
    for norm, counts in per_artist.items():
        top = [s for s, _ in counts["styles"].most_common(3)]
        if not top:
            top = [g for g, _ in counts["genres"].most_common(3)]
        if top:
            out[norm] = top
    return out


def hydrate_discovery_styles(
    unowned: List[Dict[str, Any]],
    dormant: List[Dict[str, Any]],
    style_lens: Optional[str] = None,
    artist_style_map: Optional[Dict[str, List[str]]] = None,
    db_path: Optional[str] = None,
) -> None:
    """Ensures every unowned and dormant discovery item has up to 3 clean style tags."""
    style_map = artist_style_map if artist_style_map is not None else build_artist_style_map(db_path)
    lens = (style_lens or "").strip()
    is_specific_lens = bool(lens) and lens.lower() not in ("all", "all preferred styles")

    for item in dormant:
        if not isinstance(item, dict):
            continue
        norm = library_db.normalize_artist_name(item.get("artist_name") or "")
        combined = list(item.get("styles") or []) + list(style_map.get(norm, []))
        if is_specific_lens:
            combined = [lens] + combined
        item["styles"] = _dedupe_styles(combined, limit=3)

    for item in unowned:
        if not isinstance(item, dict):
            continue
        cleaned = _dedupe_styles(item.get("styles"), limit=3)
        if not cleaned:
            inferred: List[str] = []
            for conn_art in item.get("connected_library_artists") or []:
                c_norm = library_db.normalize_artist_name(conn_art)
                inferred.extend(style_map.get(c_norm, []))
            cleaned = _dedupe_styles(inferred, limit=3)
        if is_specific_lens and all(s.lower() != lens.lower() for s in cleaned):
            cleaned = _dedupe_styles([lens] + cleaned, limit=3)
        item["styles"] = cleaned


def _merge_artist_lists(incoming: List[Dict[str, Any]], existing: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    merged: List[Dict[str, Any]] = []
    seen = set()
    for item in list(incoming or []) + list(existing or []):
        if not isinstance(item, dict):
            continue
        name = (item.get("artist_name") or "").strip()
        norm = library_db.normalize_artist_name(name)
        if not norm or norm in seen:
            continue
        seen.add(norm)
        merged.append(item)
    return merged


def merge_discovery_sessions(existing: Dict[str, Any], incoming: Dict[str, Any]) -> Dict[str, Any]:
    """Merges a newly dug session into an existing cached session (new discoveries placed first)."""
    if not isinstance(existing, dict) or not existing.get("success"):
        return incoming
    merged_unowned = _merge_artist_lists(incoming.get("unowned_artists", []), existing.get("unowned_artists", []))
    merged_dormant = _merge_artist_lists(incoming.get("dormant_library_revisits", []), existing.get("dormant_library_revisits", []))

    services = incoming.get("connected_services") or existing.get("connected_services") or []
    inc_overview = (incoming.get("curation_overview") or "").strip()
    old_overview = (existing.get("curation_overview") or "").strip()
    if inc_overview and old_overview and inc_overview != old_overview:
        overview = f"{inc_overview} (Merged with earlier session — {len(merged_unowned)} unowned, {len(merged_dormant)} dormant total.)"
    else:
        overview = inc_overview or old_overview

    out = dict(incoming)
    out.update({
        "style_lens": "Merged Session",
        "curation_overview": overview,
        "connected_services": services,
        "unowned_artists": merged_unowned,
        "dormant_library_revisits": merged_dormant,
        "total_unowned": len(merged_unowned),
        "total_dormant": len(merged_dormant),
    })
    return out
