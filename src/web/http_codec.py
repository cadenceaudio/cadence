"""HTTP response compression helpers for web/server.py."""
from __future__ import annotations

import gzip
from typing import Any, Dict, Tuple

_COMPRESSIBLE_PREFIXES = (
    "application/json",
    "application/javascript",
    "text/",
    "image/svg+xml",
)


def accepts_gzip(headers: Any) -> bool:
    raw = ""
    try:
        raw = headers.get("Accept-Encoding") or ""
    except Exception:
        return False
    return "gzip" in raw.lower()


def maybe_gzip(headers: Any, ctype: str, data: bytes, min_bytes: int = 1024) -> Tuple[bytes, Dict[str, str]]:
    """Compresses compressible payloads >= min_bytes when client accepts gzip."""
    if not data or len(data) < min_bytes or not accepts_gzip(headers):
        return data, {}
    ct = (ctype or "").lower()
    if not any(ct.startswith(p) for p in _COMPRESSIBLE_PREFIXES):
        return data, {}
    try:
        compressed = gzip.compress(data, compresslevel=5)
    except Exception:
        return data, {}
    if len(compressed) >= len(data):
        return data, {}
    return compressed, {"Content-Encoding": "gzip", "Vary": "Accept-Encoding"}
