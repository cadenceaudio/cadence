"""src/lastfm_errors.py — Last.fm HTTP/API error parsing, classification, and recent-error tracking."""
from __future__ import annotations

import json
import threading
from typing import Any, Dict, Optional, Tuple

PRO_REQUIRED_CODE = 33
KEY_SUSPENDED_CODE = 26

PRO_REQUIRED_REASON = "Last.fm API requires Last.fm Pro (Error 33) for read access"
PRO_REQUIRED_HINT = "Upgrade to Last.fm Pro, or pause Last.fm and use ListenBrainz (free, no API key)."
KEY_SUSPENDED_REASON = "Last.fm API key suspended (Error 26)"

_lock = threading.Lock()
_last_error: Optional[Dict[str, Any]] = None


def parse_http_error_payload(raw_text: str) -> Tuple[Optional[int], str]:
    """Extracts Last.fm JSON `error` code and `message` from non-200 HTTP response text."""
    if not raw_text:
        return None, ""
    try:
        payload = json.loads(raw_text)
    except (ValueError, TypeError):
        return None, ""
    if not isinstance(payload, dict):
        return None, ""
    raw_code = payload.get("error")
    try:
        code = int(raw_code) if raw_code is not None else None
    except (TypeError, ValueError):
        code = None
    msg = str(payload.get("message") or "").strip()
    return code, msg


def classify_error(
    code: Optional[int],
    http_status: Optional[int],
    raw_error: str,
) -> Tuple[str, str]:
    """Maps Last.fm API error codes / HTTP statuses to (status, user-facing message)."""
    if code == PRO_REQUIRED_CODE:
        return (
            "pro_required",
            "Last.fm Pro Required (Error 33): Last.fm now requires a paid Last.fm Pro subscription "
            "for read API access (scrobbles & similarity). Use ListenBrainz (free, no API key) or upgrade to Last.fm Pro.",
        )
    if code == KEY_SUSPENDED_CODE:
        return (
            "key_suspended",
            "Last.fm API Key Suspended (Error 26): This API key is no longer permitted to query Last.fm.",
        )
    if code in (4, 10, 14) or http_status in (401, 403):
        return "unauthorized", f"API Key Validation Failed: {raw_error}"
    return "error", f"API Key Validation Failed: {raw_error}"


def record_last_error(
    code: Optional[int],
    message: str,
    http_status: Optional[int] = None,
) -> None:
    """Records the latest Last.fm API error for downstream health classification."""
    global _last_error
    with _lock:
        _last_error = {
            "code": code,
            "message": str(message or "").strip(),
            "http_status": http_status,
        }


def get_last_error() -> Optional[Dict[str, Any]]:
    """Returns a copy of the most recently recorded Last.fm API error, if any."""
    with _lock:
        return dict(_last_error) if _last_error is not None else None


def clear_last_error() -> None:
    """Clears any recorded Last.fm API error after a successful response."""
    global _last_error
    with _lock:
        _last_error = None
