"""Live ListenBrainz & Koito summary telemetry for Cadence settings/status views.
Stdlib-only; runs short-timeout probes across configured Primary and Backup sources.
"""
from __future__ import annotations

import concurrent.futures
import os
import sqlite3
import time
import urllib.parse
from typing import Any, Dict, List, Optional

import config
import koito_adapter
import listenbrainz_client
import listenbrainz_fallback

PROBE_TIMEOUT_S = 3.0

_SOURCE_LABELS = {
    "koito_primary": "Koito Primary Server",
    "koito_backup": "Koito Backup Mirror",
    "custom_primary": "Custom Mirror (Primary)",
    "custom_mirror": "Custom Backup Mirror",
}


def _format_num(n: Optional[int]) -> str:
    if n is None:
        return "0"
    return f"{n:,}"


def _format_listen_age(uts: Optional[int], now: Optional[float] = None) -> str:
    if not uts or uts <= 0:
        return ""
    cur = time.time() if now is None else now
    delta = max(0, int(cur - uts))
    if delta < 60:
        return "just now"
    if delta < 3600:
        return f"{max(1, delta // 60)}m ago"
    if delta < 48 * 3600:
        return f"{max(1, delta // 3600)}h ago"
    return f"{delta // 86400}d ago"


def _truncate(text: str, limit: int = 44) -> str:
    s = " ".join(str(text or "").split())
    if len(s) <= limit:
        return s
    return s[: limit - 1].rstrip() + "…"


def _get_local_ledger_count() -> int:
    seen_paths: List[str] = []
    for candidate in (config.get_active_db_path(), config.DB_PATH):
        if candidate and candidate not in seen_paths:
            seen_paths.append(candidate)
    for db_path in seen_paths:
        if not os.path.exists(db_path):
            continue
        conn = None
        try:
            conn = sqlite3.connect(db_path, timeout=1.0)
            row = conn.execute(
                "SELECT COUNT(*) FROM play_events WHERE source = 'listenbrainz';"
            ).fetchone()
            count = int(row[0] or 0) if row else 0
            if count > 0:
                return count
        except sqlite3.Error:
            pass
        finally:
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass
    return 0


def _probe_lb_v1_source(
    base_url: str,
    username: str,
    token: str,
    kind: str = "official",
    timeout: float = PROBE_TIMEOUT_S,
) -> Dict[str, Any]:
    empty = {
        "reachable": False, "kind": kind, "scrobble_count": None,
        "latest_ts": None, "latest_track": "", "latency_ms": 0,
    }
    if not username:
        return empty
    base = base_url.rstrip("/")
    quoted_user = urllib.parse.quote(username)
    listens_url = f"{base}/user/{quoted_user}/listens?count=1"
    count_url = f"{base}/user/{quoted_user}/listen-count"

    ok, payload, status, latency_ms = koito_adapter.http_get_json(
        listens_url, token=token, timeout=timeout
    )
    if not ok or not isinstance(payload, dict):
        empty["status"] = status
        return empty

    p_obj = payload.get("payload") if isinstance(payload.get("payload"), dict) else {}
    raw_listens = p_obj.get("listens") if isinstance(p_obj.get("listens"), list) else []
    latest_ts: Optional[int] = None
    raw_latest = p_obj.get("latest_listen_ts")
    if isinstance(raw_latest, (int, float)) and raw_latest > 0:
        latest_ts = int(raw_latest)
    latest_track = ""
    if raw_listens and isinstance(raw_listens[0], dict):
        first = raw_listens[0]
        if latest_ts is None and isinstance(first.get("listened_at"), (int, float)):
            latest_ts = int(first["listened_at"])
        meta = first.get("track_metadata") if isinstance(first.get("track_metadata"), dict) else {}
        artist = str(meta.get("artist_name") or "").strip()
        title = str(meta.get("track_name") or "").strip()
        if artist and title:
            latest_track = f"{artist} — {title}"
        elif title or artist:
            latest_track = title or artist

    scrobble_count: Optional[int] = None
    c_ok, c_payload, _, _ = koito_adapter.http_get_json(
        count_url, token=token, timeout=timeout
    )
    if c_ok and isinstance(c_payload, dict):
        c_val = (c_payload.get("payload") or {}).get("count") if isinstance(c_payload.get("payload"), dict) else None
        if isinstance(c_val, (int, float)) and not isinstance(c_val, bool) and int(c_val) >= 0:
            scrobble_count = int(c_val)

    return {
        "reachable": True,
        "kind": kind,
        "scrobble_count": scrobble_count,
        "latest_ts": latest_ts,
        "latest_track": latest_track,
        "latency_ms": latency_ms,
    }


def _probe_koito_source(
    server_url: str,
    token: str,
    timeout: float = PROBE_TIMEOUT_S,
) -> Dict[str, Any]:
    root = listenbrainz_fallback.normalize_server_root(server_url)
    empty = {
        "reachable": False, "kind": "koito", "scrobble_count": None,
        "latest_ts": None, "latest_track": "", "latency_ms": 0,
    }
    if not root:
        return empty
    listens_url = f"{root}/apis/web/v1/listens?period=all_time&limit=1"
    ok, payload, status, latency_ms = koito_adapter.http_get_json(
        listens_url, token=token, timeout=timeout
    )
    if not ok or not isinstance(payload, dict):
        empty["status"] = status
        return empty

    scrobble_count = koito_adapter.extract_koito_listen_count(payload)
    if scrobble_count is None:
        s_ok, s_payload, _, _ = koito_adapter.http_get_json(
            f"{root}/apis/web/v1/stats?period=all_time", token=token, timeout=timeout
        )
        if s_ok:
            scrobble_count = koito_adapter.extract_koito_listen_count(s_payload)

    rows = koito_adapter.normalize_koito_listens(payload, count=1, provider_source="koito")
    latest_ts = int(rows[0]["uts"]) if rows and rows[0].get("uts") else None
    latest_track = ""
    if rows:
        artist = str(rows[0].get("artist") or "").strip()
        title = str(rows[0].get("title") or "").strip()
        latest_track = f"{artist} — {title}" if (artist and title) else (title or artist)

    return {
        "reachable": True,
        "kind": "koito",
        "scrobble_count": scrobble_count,
        "latest_ts": latest_ts,
        "latest_track": latest_track,
        "latency_ms": latency_ms,
    }


def _probe_custom_or_koito(
    server_url: str,
    username: str,
    token: str,
    timeout: float = PROBE_TIMEOUT_S,
) -> Dict[str, Any]:
    lb_base = listenbrainz_fallback.normalize_lb_base_url(server_url, default="")
    prefer_koito = listenbrainz_fallback.is_known_koito(server_url) or not username
    if prefer_koito:
        res = _probe_koito_source(server_url, token, timeout=timeout)
        if res["reachable"] or not (lb_base and username):
            return res
        return _probe_lb_v1_source(lb_base, username, token, kind="custom", timeout=timeout)

    res = _probe_lb_v1_source(lb_base, username, token, kind="custom", timeout=timeout)
    if res["reachable"]:
        return res
    koito_res = _probe_koito_source(server_url, token, timeout=timeout)
    return koito_res if koito_res["reachable"] else res


def _kind_label(kind: str) -> str:
    if kind == "koito":
        return "Koito"
    if kind == "custom":
        return "Custom Mirror"
    return "ListenBrainz"


def get_listenbrainz_summary(allow_live_probe: Optional[bool] = None) -> Dict[str, Any]:
    """Returns live telemetry summary for ListenBrainz (primary + optional Koito/custom backup)."""
    username = config.get_config("LISTENBRAINZ_USERNAME", "")
    token = listenbrainz_client._get_configured_token()
    enabled = config.listenbrainz_enabled()
    prov = listenbrainz_fallback.get_provenance()
    is_custom = listenbrainz_fallback.is_custom_primary_url()
    primary_url = listenbrainz_fallback.get_primary_server_url()
    backup_url, backup_user, backup_tok = listenbrainz_fallback.get_backup_config()

    active_source = _SOURCE_LABELS.get(prov.get("provider_source", ""), "ListenBrainz API v1")
    account_val = f"@{username}" if username else ("Koito / Custom Primary" if is_custom else "Not configured")

    should_probe = (not listenbrainz_fallback._is_test_runner()) if allow_live_probe is None else bool(allow_live_probe)
    can_probe_primary = bool(enabled and should_probe and (is_custom or username))
    can_probe_backup = bool(enabled and should_probe and backup_url)

    primary_probe: Optional[Dict[str, Any]] = None
    backup_probe: Optional[Dict[str, Any]] = None

    if can_probe_primary or can_probe_backup:
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            p_fut = None
            b_fut = None
            if can_probe_primary:
                if is_custom:
                    p_fut = pool.submit(_probe_custom_or_koito, primary_url, username, token)
                else:
                    p_fut = pool.submit(_probe_lb_v1_source, primary_url, username, token, "official")
            if can_probe_backup:
                b_fut = pool.submit(_probe_custom_or_koito, backup_url, backup_user, backup_tok)
            if p_fut is not None:
                try:
                    primary_probe = p_fut.result(timeout=PROBE_TIMEOUT_S + 1.5)
                except Exception:
                    primary_probe = {"reachable": False, "kind": "custom" if is_custom else "official"}
            if b_fut is not None:
                try:
                    backup_probe = b_fut.result(timeout=PROBE_TIMEOUT_S + 1.5)
                except Exception:
                    backup_probe = {"reachable": False, "kind": "koito"}

    p_ok = bool(primary_probe and primary_probe.get("reachable"))
    b_ok = bool(backup_probe and backup_probe.get("reachable"))
    fallback_active = bool(prov.get("fallback_active"))

    active_probe: Optional[Dict[str, Any]] = None
    if fallback_active and b_ok:
        active_probe = backup_probe
    elif p_ok:
        active_probe = primary_probe
    elif b_ok:
        active_probe = backup_probe

    # Headline
    if active_probe and (p_ok or (fallback_active and b_ok)):
        if username and not (is_custom and not username):
            prefix = f"@{username}"
        else:
            prefix = "Koito Primary" if active_probe.get("kind") == "koito" else "Custom Mirror"
        parts = [prefix]
        cnt = active_probe.get("scrobble_count")
        if cnt is not None:
            parts.append(f"{_format_num(cnt)} scrobbles")
        age = _format_listen_age(active_probe.get("latest_ts"))
        if age:
            parts.append(f"Last listen {age}")
        headline = " • ".join(parts)
    elif primary_probe is not None and not p_ok and b_ok:
        b_cnt = backup_probe.get("scrobble_count") if backup_probe else None
        if b_cnt is not None:
            headline = f"Primary unreachable • Backup ready ({_format_num(b_cnt)} scrobbles)"
        else:
            headline = "Primary unreachable • Backup Mirror ready"
    elif (primary_probe is not None or backup_probe is not None) and not p_ok and not b_ok:
        headline = f"@{username} • Unreachable" if username else "ListenBrainz unreachable"
    else:
        headline = (
            f"Open crowd graph active for @{username}"
            if username
            else ("Koito / Custom primary active" if is_custom else "ListenBrainz Open Crowd Graph")
        )

    # Freshness badge
    if fallback_active and b_ok and backup_probe:
        ms = int(backup_probe.get("latency_ms") or 0)
        freshness = f"Backup Active • {ms}ms" if ms > 0 else "Backup Active"
    elif active_probe and active_probe.get("reachable"):
        ms = int(active_probe.get("latency_ms") or 0)
        freshness = f"Live • {ms}ms" if ms > 0 else "Live"
    elif primary_probe is not None or backup_probe is not None:
        freshness = "Unreachable"
    else:
        freshness = active_source

    # Pills (up to 6 rendered by ProviderDataHighlightCard)
    samples: List[Dict[str, str]] = [
        {"label": "Active Source", "value": active_source},
    ]
    if not (active_probe and active_probe.get("reachable")):
        samples.insert(0, {"label": "Account", "value": account_val})

    if active_probe and active_probe.get("latest_track"):
        samples.append({"label": "Latest Scrobble", "value": _truncate(active_probe["latest_track"])})

    samples.append({"label": "Auth Tier", "value": "Token (MBID Feedback)" if token else "Public Read-Only"})

    if primary_probe is not None and not p_ok and b_ok:
        samples.append({"label": "Primary", "value": "Offline"})

    if backup_url:
        if b_ok and backup_probe is not None:
            b_label = _kind_label(str(backup_probe.get("kind") or "koito"))
            if b_label.lower() in headline.lower():
                b_label = "Mirror"
            b_cnt = backup_probe.get("scrobble_count")
            b_ms = int(backup_probe.get("latency_ms") or 0)
            b_parts = [b_label]
            if b_cnt is not None:
                b_parts.append(f"{_format_num(b_cnt)} scrobbles")
            b_val = " • ".join(b_parts)
            if b_ms > 0:
                b_val += f" ({b_ms}ms)"
        elif backup_probe is not None:
            b_val = "Unreachable"
        else:
            b_val = "Configured"
        samples.append({"label": "Backup Mirror", "value": b_val})
    else:
        samples.append({"label": "Backup Mirror", "value": "None"})

    ledger_count = _get_local_ledger_count() if enabled else 0
    if ledger_count > 0:
        samples.append({"label": "Ledger Synced", "value": f"{_format_num(ledger_count)} plays"})

    return {
        "provider_id": "listenbrainz",
        "display_name": "ListenBrainz (MBID Graph)",
        "category": "intelligence",
        "status": "connected" if enabled else "disabled",
        "headline": headline,
        "active_usage": "Open cultural graph mapping and MusicBrainz ID acoustic similarity.",
        "sample_highlights": samples,
        "freshness": freshness,
        "provenance": prov,
    }
