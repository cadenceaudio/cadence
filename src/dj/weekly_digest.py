"""
src/dj/weekly_digest.py
Weekly Listening & Curation Health Digest powered by $0 Local LLM (zero JIT).
Aggregates grounded 7-day metrics from Daily Cadence history, outcomes, and library_db,
with a 24-hour atomic cache and clean metrics-only fallback when Local LLM is offline.
"""
from __future__ import annotations

import collections
import contextlib
import json
import os
import sqlite3
import time
from typing import Any, Dict, List, Optional

import config
from core.atomic_io import atomic_write_json
from dj import local_llm_client, nl_library_search
from pulse import history as pulse_history, outcomes as pulse_outcomes

_CACHE_TTL_S = 24 * 3600


def _digest_cache_path() -> str:
    return os.path.join(config.APP_SUPPORT_STATE_DIR, "weekly_digest.json")


def collect_weekly_metrics(days: int = 7, db_path: Optional[str] = None) -> Dict[str, Any]:
    """Collects grounded 7-day listening, Daily Cadence, and library health metrics."""
    now = time.time()
    cutoff = now - max(1, int(days)) * 86400

    # 1. Daily Cadence history
    entries = []
    try:
        entries = pulse_history.load_daily_pulse_entries() or []
    except Exception:
        entries = []

    ratings = {"up": 0, "ok": 0, "down": 0}
    archetypes: collections.Counter[str] = collections.Counter()
    providers: collections.Counter[str] = collections.Counter()
    recent_mixes = 0
    for e in entries:
        if not isinstance(e, dict):
            continue
        ts = float(e.get("pushed_at") or e.get("ts") or 0)
        if ts and ts < cutoff:
            continue
        recent_mixes += 1
        r = str(e.get("rating") or "").strip().lower()
        if r in ratings:
            ratings[r] += 1
        arch = str(e.get("archetype") or e.get("archetype_key") or "").strip()
        if arch:
            archetypes[arch] += 1
        prov = str(e.get("provider") or e.get("curator_model") or "").strip()
        if prov:
            providers[prov] += 1

    # 2. Pulse outcomes (decayed archetype/genre signals)
    top_positive: List[str] = []
    top_negative: List[str] = []
    try:
        out_data = pulse_outcomes.load_outcomes() or {}
        scored_arch: List[tuple[float, str]] = []
        for k, bucket in (out_data.get("archetypes") or {}).items():
            if isinstance(bucket, dict):
                sc = pulse_outcomes._score(bucket, now)
                if abs(sc) >= 0.5:
                    scored_arch.append((sc, str(k)))
        scored_arch.sort(reverse=True)
        top_positive = [k for sc, k in scored_arch[:3] if sc > 0]
        top_negative = [k for sc, k in reversed(scored_arch[-3:]) if sc < 0]
    except Exception:
        pass

    # 3. Library DB metrics (forgotten 4-5* gems, skip-heavy artists)
    unplayed_gems = 0
    total_tracks = 0
    top_skipped_artists: List[str] = []
    target_db = db_path or config.DB_PATH
    if target_db and os.path.exists(target_db):
        try:
            with contextlib.closing(sqlite3.connect(f"file:{target_db}?mode=ro", uri=True, timeout=5.0)) as conn:
                total_tracks = int(conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0] or 0)
                gem_cutoff = int(now) - 90 * 86400
                unplayed_gems = int(
                    conn.execute(
                        "SELECT COUNT(*) FROM tracks WHERE user_rating >= 8 AND (last_viewed_at IS NULL OR last_viewed_at = 0 OR last_viewed_at < ?)",
                        (gem_cutoff,),
                    ).fetchone()[0]
                    or 0
                )
                rows = conn.execute(
                    "SELECT artist, SUM(COALESCE(skip_count, 0)) AS sk FROM tracks GROUP BY artist HAVING sk > 0 ORDER BY sk DESC LIMIT 5"
                ).fetchall()
                top_skipped_artists = [str(r[0]) for r in rows if r and r[0]]
        except Exception:
            pass

    return {
        "days": int(days),
        "mix_count": recent_mixes,
        "ratings": ratings,
        "top_archetypes": [k for k, _ in archetypes.most_common(4)],
        "providers_used": [k for k, _ in providers.most_common(3)],
        "top_positive_archetypes": top_positive,
        "top_negative_archetypes": top_negative,
        "unplayed_high_rated_count": unplayed_gems,
        "top_skipped_artists": top_skipped_artists,
        "library_track_count": total_tracks,
    }


def _read_cached_digest(days: int) -> Optional[Dict[str, Any]]:
    path = _digest_cache_path()
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            return None
        if int(data.get("days") or 7) != int(days):
            return None
        if (time.time() - float(data.get("generated_at") or 0)) < _CACHE_TTL_S:
            return {**data, "cached": True}
    except Exception:
        pass
    return None


def generate_weekly_digest(
    days: int = 7,
    force: bool = False,
    reasoning_effort: Optional[str] = None,
    timeout: float = 35.0,
    base_url: Optional[str] = None,
    model: Optional[str] = None,
) -> Dict[str, Any]:
    """Generates (or returns cached) 7-day listening & curation digest (zero JIT)."""
    if not force:
        cached = _read_cached_digest(days)
        if cached:
            return cached

    metrics = collect_weekly_metrics(days=days)
    narrative: Optional[str] = None
    explicit_override = bool(base_url and model)
    available = explicit_override or nl_library_search.is_available()[0]

    if available:
        effort = reasoning_effort or str(config.get_config("LOCAL_LLM_DIGEST_REASONING", "medium") or "medium").strip().lower()
        prompt = (
            "Summarize this user's music & curation metrics in exactly 3 concise bullet points (starting with '• '). "
            "Cite ONLY the numbers, archetypes, and artist names present in the JSON below. "
            "Do NOT invent any numbers, tracks, or artists:\n"
            + json.dumps(metrics, ensure_ascii=False)
        )
        try:
            raw = local_llm_client.call_local_llm_text(
                prompt=prompt,
                base_url=base_url,
                model=model,
                max_tokens=320,
                timeout=timeout,
                reasoning_effort=effort,
            )
            if raw and len(raw.strip()) >= 30:
                narrative = raw.strip()
        except Exception:
            narrative = None

    payload: Dict[str, Any] = {
        "success": True,
        "cached": False,
        "days": int(days),
        "generated_at": int(time.time()),
        "metrics": metrics,
        "narrative": narrative,
        "local_llm_used": bool(narrative),
    }
    try:
        atomic_write_json(_digest_cache_path(), payload)
    except Exception:
        pass
    return payload
