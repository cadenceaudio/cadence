"""
src/dj/local_liner_notes.py
Zero-cost grounded DJ liner notes for deterministic mixes using Local LLM (zero JIT).
Silently returns the default rationale whenever Local LLM is disabled, offline, or ungrounded.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Sequence

from dj import local_llm_client


def _sample_tracks(tracks: Sequence[Dict[str, Any]], limit: int = 12) -> Sequence[Dict[str, Any]]:
    if len(tracks) <= limit:
        return tracks
    step = (len(tracks) - 1) / float(limit - 1)
    return [tracks[round(i * step)] for i in range(limit)]


def enrich_rationale(
    default_rationale: str,
    tracks: Sequence[Dict[str, Any]],
    context_label: str = "",
    timeout: float = 8.0,
) -> str:
    """Returns a grounded 2-sentence Local LLM liner note, or default_rationale on skip/failure."""
    if not tracks or not local_llm_client.is_local_llm_configured():
        return default_rationale
    ok, _ = local_llm_client.check_local_llm_health()
    if not ok:
        return default_rationale

    sampled = _sample_tracks(tracks, limit=12)
    track_lines = []
    grounding_tokens = set()
    for idx, t in enumerate(sampled, 1):
        artist = str(t.get("artist") or "").strip()
        title = str(t.get("title") or "").strip()
        if artist:
            grounding_tokens.add(artist.lower())
        if title and len(title) >= 4:
            grounding_tokens.add(title.lower())
        if artist or title:
            track_lines.append(f"{idx}. {artist} - {title}".strip(" -"))

    if not track_lines or not grounding_tokens:
        return default_rationale

    ctx_part = f" for '{context_label}'" if context_label else ""
    prompt = (
        f"Write a concise, engaging 2-sentence DJ liner note{ctx_part} based ONLY on these tracks. "
        "Mention at least one artist or track title from the list, and do NOT invent any other artists, "
        "albums, genres, or claims not supported by the list:\n" + "\n".join(track_lines)
    )
    try:
        raw = local_llm_client.call_local_llm_text(
            prompt=prompt,
            max_tokens=160,
            timeout=timeout,
            reasoning_effort="off",
        )
    except Exception:
        return default_rationale

    if not raw:
        return default_rationale
    note = re.sub(r"^[\"'\s]+|[\"'\s]+$", "", raw).strip()
    note = re.sub(r"\s+", " ", note)
    if not (35 <= len(note) <= 450):
        return default_rationale
    low = note.lower()
    if not any(tok in low for tok in grounding_tokens):
        return default_rationale
    return note
