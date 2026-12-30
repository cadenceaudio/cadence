"""Append-only connection history (JSONL). Never records keys, tokens or bodies."""
import json
import os
import re
import threading
import time

import config

MAX_BYTES = 1_000_000
KEEP_FILES = 5
_lock = threading.Lock()


def log_path():
    return os.path.join(config.APP_SUPPORT_STATE_DIR, "web_access.jsonl")


def device_label(user_agent):
    ua = user_agent or ""
    if "iPad" in ua:
        dev = "iPad"
    elif "iPhone" in ua:
        dev = "iPhone"
    elif "Android" in ua:
        dev = "Android"
    elif "Macintosh" in ua:
        dev = "Mac"
    elif "Windows" in ua:
        dev = "Windows"
    elif "Linux" in ua:
        dev = "Linux"
    elif ua.lower().startswith("curl"):
        return "curl"
    else:
        dev = "Unknown device"
    if "Edg/" in ua:
        br = "Edge"
    elif "Firefox/" in ua:
        br = "Firefox"
    elif "Chrome/" in ua or "CriOS" in ua:
        br = "Chrome"
    elif "Safari/" in ua:
        br = "Safari"
    else:
        br = ""
    return f"{dev} {br}".strip()


def _rotate(path):
    for i in range(KEEP_FILES - 1, 0, -1):
        src = f"{path}.{i}"
        if os.path.exists(src):
            if i + 1 >= KEEP_FILES:
                os.unlink(src)
            else:
                os.replace(src, f"{path}.{i + 1}")
    os.replace(path, f"{path}.1")


def record(ip, device, action, result, status, tailscale_user="", method="GET"):
    """result: ok | bad_key | blocked_subnet | rate_limited | error"""
    entry = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "ip": ip,
        "device": device,
        "user": tailscale_user or "",
        "method": method,
        "action": re.sub(r"[^A-Za-z0-9_/.\-]", "", action)[:80],
        "result": result,
        "status": status,
    }
    line = json.dumps(entry, separators=(",", ":")) + "\n"
    path = log_path()
    with _lock:
        try:
            if os.path.exists(path) and os.path.getsize(path) > MAX_BYTES:
                _rotate(path)
            with open(path, "a", encoding="utf-8") as f:
                f.write(line)
        except OSError:
            pass


def _all_lines(path):
    files = [f"{path}.{i}" for i in range(KEEP_FILES - 1, 0, -1)] + [path]
    for p in files:
        try:
            with open(p, "r", encoding="utf-8") as f:
                for line in f:
                    yield line
        except OSError:
            continue


def read(limit=200, result=None):
    """Newest first. Consecutive identical failures from one IP are collapsed with a count."""
    rows = []
    with _lock:
        lines = list(_all_lines(log_path()))
    for line in lines:
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    rows.reverse()
    if result:
        rows = [r for r in rows if r.get("result") == result]
    out = []
    for r in rows:
        prev = out[-1] if out else None
        if (prev and r["result"] != "ok" and prev["result"] == r["result"]
                and prev["ip"] == r["ip"] and prev["action"] == r["action"]):
            prev["count"] = prev.get("count", 1) + 1
            prev["first_ts"] = r["ts"]
            continue
        out.append(dict(r, count=1))
        if len(out) >= limit:
            break
    return out


def devices(rows=None):
    """Last-seen summary per (ip, device)."""
    seen = {}
    for r in (rows if rows is not None else read(1000)):
        k = (r["ip"], r["device"])
        s = seen.setdefault(k, {"ip": r["ip"], "device": r["device"], "last_seen": r["ts"],
                                "user": r.get("user", ""), "ok": 0, "failed": 0})
        if r["result"] == "ok":
            s["ok"] += r.get("count", 1)
        else:
            s["failed"] += r.get("count", 1)
    return sorted(seen.values(), key=lambda d: d["last_seen"], reverse=True)


def prune(days):
    cutoff = time.time() - days * 86400
    path = log_path()
    with _lock:
        keep = []
        for line in _all_lines(path):
            try:
                ts = time.mktime(time.strptime(json.loads(line)["ts"], "%Y-%m-%dT%H:%M:%SZ")) - time.timezone
            except (ValueError, KeyError):
                continue
            if ts >= cutoff:
                keep.append(line)
        with open(path, "w", encoding="utf-8") as f:
            f.writelines(keep)
        for i in range(1, KEEP_FILES):
            try:
                os.unlink(f"{path}.{i}")
            except OSError:
                pass


def clear():
    path = log_path()
    with _lock:
        for p in [path] + [f"{path}.{i}" for i in range(1, KEEP_FILES)]:
            try:
                os.unlink(p)
            except OSError:
                pass
