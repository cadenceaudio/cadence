"""Per-device pairing: one-time codes (5 min) are traded for a device token that can be revoked alone."""
import fcntl
import hashlib
import json
import os
import secrets
import threading
import time
from contextlib import contextmanager

import config
from web import settings

CODE_TTL = 300
MAX_CODES = 5
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no look-alikes (0/O, 1/I/L)
_tlock = threading.Lock()


def _path():
    return os.path.join(config.APP_SUPPORT_DIR, "web_devices.json")


def _hash(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


@contextmanager
def _locked():
    with _tlock:
        os.makedirs(config.APP_SUPPORT_DIR, exist_ok=True)
        with open(_path() + ".lock", "w") as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


def _load():
    try:
        with open(_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    data.setdefault("devices", [])
    data.setdefault("codes", [])
    return data


def _save(data):
    settings._atomic_write(_path(), json.dumps(data, indent=2))


def _norm(code):
    return "".join(c for c in (code or "").upper() if c in ALPHABET)


def create_code(now=None):
    now = now or time.time()
    code = "".join(secrets.choice(ALPHABET) for _ in range(8))
    with _locked():
        data = _load()
        data["codes"] = [c for c in data["codes"] if c["expires"] > now][-(MAX_CODES - 1):]
        data["codes"].append({"hash": _hash(code), "expires": now + CODE_TTL})
        _save(data)
    return {"code": f"{code[:4]}-{code[4:]}", "expires_at": now + CODE_TTL, "ttl": CODE_TTL}


def redeem(code, name, now=None):
    """Single-use. Returns {"id", "token"} or None."""
    now = now or time.time()
    h = _hash(_norm(code))
    with _locked():
        data = _load()
        live = [c for c in data["codes"] if c["expires"] > now]
        match = next((c for c in live if c["hash"] == h), None)
        data["codes"] = [c for c in live if c is not match]
        if not match:
            _save(data)
            return None
        token = secrets.token_urlsafe(32)
        dev = {"id": secrets.token_hex(4), "name": (name or "Device")[:40], "hash": _hash(token),
               "created": now, "last_seen": now, "can_edit": False}
        data["devices"].append(dev)
        _save(data)
    return {"id": dev["id"], "token": token}


def verify(token, now=None):
    """Returns the device dict (without hash) or None. last_seen is refreshed at most once a minute."""
    if not token:
        return None
    now = now or time.time()
    h = _hash(token)
    data = _load()
    dev = next((d for d in data["devices"] if secrets.compare_digest(d["hash"], h)), None)
    if not dev:
        return None
    if now - dev.get("last_seen", 0) > 60:
        with _locked():
            data = _load()
            for d in data["devices"]:
                if d["id"] == dev["id"]:
                    d["last_seen"] = now
            _save(data)
    return _public(dev)


def _public(dev):
    """Device dict without the token hash. Records from before the Edit permission existed keep full access."""
    out = {k: v for k, v in dev.items() if k != "hash"}
    out["can_edit"] = bool(dev.get("can_edit", True))
    return out


def list_devices():
    return [_public(d) for d in _load()["devices"]]


def set_device_edit(device_id, can_edit):
    """Grants or removes Edit for one device. Takes effect on its next request. False if the id is unknown."""
    with _locked():
        data = _load()
        for d in data["devices"]:
            if d["id"] == device_id:
                d["can_edit"] = bool(can_edit)
                _save(data)
                return True
        return False


def revoke(device_id):
    with _locked():
        data = _load()
        before = len(data["devices"])
        data["devices"] = [d for d in data["devices"] if d["id"] != device_id]
        _save(data)
        return len(data["devices"]) < before


def revoke_all():
    with _locked():
        data = _load()
        data["devices"], data["codes"] = [], []
        _save(data)
