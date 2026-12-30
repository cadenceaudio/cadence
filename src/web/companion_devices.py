"""Companion-tier device pairing for native Mac clients (separate from Web devices).

Tokens stored here grant full admin access to /api/companion/* over HTTPS/LAN/Tailscale.
Tier-1 Web device tokens (web_devices.json) are strictly isolated and cannot authenticate here.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import secrets
import threading
import time
from contextlib import contextmanager
from typing import Any, Dict, List, Optional

import config
from web import settings

CODE_TTL = 300
MAX_CODES = 5
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # omits look-alikes (0/O, 1/I/L)
_tlock = threading.Lock()


def _path() -> str:
    return os.path.join(config.APP_SUPPORT_DIR, "companion_devices.json")


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


@contextmanager
def _locked():
    with _tlock:
        os.makedirs(config.APP_SUPPORT_DIR, exist_ok=True)
        with open(_path() + ".lock", "w", encoding="utf-8") as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


def _load() -> Dict[str, Any]:
    try:
        with open(_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("devices", [])
    data.setdefault("codes", [])
    return data


def _save(data: Dict[str, Any]) -> None:
    settings._atomic_write(_path(), json.dumps(data, indent=2), mode=0o600)


def _norm(code: str) -> str:
    return "".join(c for c in (code or "").upper() if c in ALPHABET)


def create_code(now: Optional[float] = None) -> Dict[str, Any]:
    """Generates a single-use 8-character pairing code valid for 5 minutes."""
    now = now if now is not None else time.time()
    code = "".join(secrets.choice(ALPHABET) for _ in range(8))
    with _locked():
        data = _load()
        data["codes"] = [c for c in data["codes"] if c.get("expires", 0) > now][-(MAX_CODES - 1):]
        data["codes"].append({"hash": _hash(code), "expires": now + CODE_TTL})
        _save(data)
    return {"code": f"{code[:4]}-{code[4:]}", "expires_at": now + CODE_TTL, "ttl": CODE_TTL}


def redeem(
    code: str,
    name: str,
    client_os: str = "",
    app_version: str = "",
    now: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    """Single-use redemption. Returns {'id', 'token', 'name'} or None if invalid/expired."""
    now = now if now is not None else time.time()
    normed = _norm(code)
    if len(normed) < 6:
        return None
    h = _hash(normed)
    with _locked():
        data = _load()
        live = [c for c in data["codes"] if c.get("expires", 0) > now]
        match = next((c for c in live if secrets.compare_digest(c.get("hash", ""), h)), None)
        data["codes"] = [c for c in live if c is not match]
        if not match:
            _save(data)
            return None
        token = secrets.token_urlsafe(36)
        clean_name = (name or "Mac Companion").strip()[:48] or "Mac Companion"
        dev = {
            "id": "mac_" + secrets.token_hex(4),
            "name": clean_name,
            "client_os": str(client_os or "")[:40],
            "app_version": str(app_version or "")[:24],
            "hash": _hash(token),
            "created": now,
            "last_seen": now,
        }
        data["devices"].append(dev)
        _save(data)
    return {"id": dev["id"], "token": token, "name": dev["name"]}


def verify(token: Optional[str], now: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """Verifies a companion bearer token. Returns public device metadata or None."""
    if not token:
        return None
    now = now if now is not None else time.time()
    h = _hash(token)
    data = _load()
    dev = next(
        (d for d in data["devices"] if secrets.compare_digest(d.get("hash", ""), h)),
        None,
    )
    if not dev:
        return None
    if now - float(dev.get("last_seen", 0)) > 60:
        with _locked():
            data = _load()
            for d in data["devices"]:
                if d.get("id") == dev.get("id"):
                    d["last_seen"] = now
            _save(data)
    return _public(dev)


def _public(dev: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in dev.items() if k != "hash"}


def list_devices() -> List[Dict[str, Any]]:
    return [_public(d) for d in _load()["devices"]]


def revoke(device_id: str) -> bool:
    with _locked():
        data = _load()
        before = len(data["devices"])
        data["devices"] = [d for d in data["devices"] if d.get("id") != device_id]
        _save(data)
        return len(data["devices"]) < before


def revoke_all() -> int:
    with _locked():
        data = _load()
        count = len(data["devices"])
        data["devices"] = []
        data["codes"] = []
        _save(data)
        return count
