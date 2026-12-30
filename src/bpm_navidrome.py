"""
src/bpm_navidrome.py
Direct live Navidrome BPM tag hydration (sorted descending by BPM so paging stops at untagged tracks)
with offline SQLite cache fallback and AudioMuse octave-reconciliation.
"""
from __future__ import annotations

import os
import re
import sqlite3
import time
from typing import Any, Dict, Optional, Tuple

import config
import library_db
import navidrome_client


def norm_sig(artist: Any, title: Any) -> Tuple[str, str]:
    """Return normalized (artist, title) signature for cross-server track matching."""
    na = library_db.normalize_artist_name(str(artist or "")).strip().lower()
    nt = re.sub(r"\s*[\(\[].*?[\)\]]", "", str(title or "").strip().lower())
    nt = re.sub(r"[^a-z0-9]+", " ", nt).strip()
    return na, nt


def agrees_with_tag(am_bpm: float, nav_bpm: float, tol: float = 0.08) -> bool:
    """True when AudioMuse tempo matches an embedded Navidrome tag directly or within a 2x/0.5x octave."""
    if am_bpm <= 0 or nav_bpm <= 0:
        return False
    direct = abs(am_bpm - nav_bpm) / max(am_bpm, nav_bpm)
    if direct <= tol:
        return True
    double_diff = abs(am_bpm * 2.0 - nav_bpm) / max(am_bpm * 2.0, nav_bpm)
    half_diff = abs(am_bpm * 0.5 - nav_bpm) / max(am_bpm * 0.5, nav_bpm)
    return min(double_diff, half_diff) <= tol


def fetch_live_navidrome_bpm_tags(budget_s: float = 15.0) -> Dict[Tuple[str, str], Tuple[float, int]]:
    """Page /api/song?_sort=bpm&_order=DESC from live Navidrome until bpm <= 0."""
    enabled = config.get_config("ENABLE_NAVIDROME", "false").lower() in ("true", "1", "yes")
    if not enabled:
        return {}
    b_url = navidrome_client._get_base_url()
    user = config.get_config("NAVIDROME_USER", "")
    pw = config.get_config("NAVIDROME_PASSWORD", "")
    if not b_url or not user or not pw:
        return {}

    jwt = navidrome_client.get_navidrome_jwt_token(base_url=b_url, username=user, password=pw)
    if not jwt:
        return {}

    headers = {"x-nd-authorization": f"Bearer {jwt}"}
    out: Dict[Tuple[str, str], Tuple[float, int]] = {}
    deadline = time.monotonic() + max(2.0, budget_s)
    batch_size = 1000
    start = 0

    try:
        while time.monotonic() < deadline:
            timeout = min(8.0, max(2.0, deadline - time.monotonic()))
            url = f"{b_url}/api/song?_start={start}&_end={start + batch_size}&_sort=bpm&_order=DESC"
            res = navidrome_client.requests.get(url, headers=headers, timeout=timeout)
            if res.status_code != 200:
                break
            items = res.json()
            if not isinstance(items, list) or not items:
                break

            reached_untagged = False
            for s in items:
                try:
                    raw_bpm = float(s.get("bpm") or 0)
                except (TypeError, ValueError):
                    raw_bpm = 0.0
                if raw_bpm <= 0:
                    reached_untagged = True
                    break
                if not (40.0 <= raw_bpm <= 240.0):
                    continue

                art = (s.get("artist") or "").strip()
                if not art and isinstance(s.get("participants"), dict):
                    part_artists = s["participants"].get("artist")
                    if isinstance(part_artists, list) and part_artists:
                        art = (part_artists[0].get("name") or "").strip()
                title = (s.get("title") or "").strip()
                dur_ms = int(float(s.get("duration") or 0.0) * 1000)
                sig = norm_sig(art, title)
                if sig[0] and sig[1] and sig not in out:
                    out[sig] = (round(raw_bpm, 2), dur_ms)

            if reached_untagged or len(items) < batch_size:
                break
            start += batch_size
    except Exception:
        return out

    return out


def load_cached_navidrome_bpm_tags(active_db_path: str) -> Dict[Tuple[str, str], Tuple[float, int]]:
    """Offline fallback reading BPM tags already synced into navidrome_library_cache.sqlite."""
    nav_path = getattr(config, "NAVIDROME_DB_PATH", "")
    if not nav_path or os.path.abspath(active_db_path) == os.path.abspath(nav_path) or not os.path.exists(nav_path):
        return {}
    nav_conn = sqlite3.connect(nav_path, timeout=10.0)
    nav_conn.row_factory = sqlite3.Row
    try:
        nav_cols = {r["name"] for r in nav_conn.execute("PRAGMA table_info(tracks)").fetchall()}
        if "bpm" not in nav_cols:
            return {}
        nav_rows = nav_conn.execute(
            "SELECT artist, title, duration_ms, bpm FROM tracks WHERE bpm BETWEEN 40 AND 240"
        ).fetchall()
    finally:
        nav_conn.close()

    out: Dict[Tuple[str, str], Tuple[float, int]] = {}
    for r in nav_rows:
        sig = norm_sig(r["artist"], r["title"])
        if sig[0] and sig[1] and sig not in out:
            out[sig] = (float(r["bpm"]), int(r["duration_ms"] or 0))
    return out


def sync_navidrome_bpm_into_db(db_path: Optional[str] = None, budget_s: float = 15.0) -> int:
    """Hydrate missing BPMs and reconcile octave-drifted AudioMuse tempos from live + cached Navidrome tags."""
    path = db_path or config.get_active_db_path() or library_db.DB_PATH
    library_db.init_db(path)

    nav_by_sig = fetch_live_navidrome_bpm_tags(budget_s=budget_s)
    cached_by_sig = load_cached_navidrome_bpm_tags(path)
    for sig, val in cached_by_sig.items():
        nav_by_sig.setdefault(sig, val)
    if not nav_by_sig:
        return 0

    conn = library_db.get_connection(path)
    try:
        rows = conn.execute("SELECT rating_key, artist, title, duration_ms, bpm, bpm_source FROM tracks").fetchall()
        updates = []
        for r in rows:
            hit = nav_by_sig.get(norm_sig(r["artist"], r["title"]))
            if not hit:
                continue
            nav_bpm, nav_dur = hit
            dur_ms = int(r["duration_ms"] or 0)
            if dur_ms > 0 and nav_dur > 0 and abs(dur_ms - nav_dur) > 8000:
                continue
            rounded_nav = round(nav_bpm, 2)
            cur_bpm, cur_src = r["bpm"], str(r["bpm_source"] or "")
            if cur_bpm is None or float(cur_bpm) <= 0:
                updates.append((rounded_nav, "navidrome_tag", int(r["rating_key"])))
            elif cur_src in ("audiomuse", "audiomuse+navidrome") and agrees_with_tag(float(cur_bpm), nav_bpm):
                if cur_src != "audiomuse+navidrome" or round(float(cur_bpm), 2) != rounded_nav:
                    updates.append((rounded_nav, "audiomuse+navidrome", int(r["rating_key"])))
        if updates:
            with conn:
                conn.executemany(
                    "UPDATE tracks SET bpm = ?, bpm_source = ?, updated_at = CURRENT_TIMESTAMP WHERE rating_key = ?",
                    updates,
                )
        return len(updates)
    finally:
        conn.close()
