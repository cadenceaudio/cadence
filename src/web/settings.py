"""Remote web settings: config file, pairing key, iCloud pointer."""
import hashlib
import json
import os
import re
import secrets
import socket
import ssl
import tempfile
import time

import config

DEFAULT_SUBNETS = [
    "127.0.0.0/8",      # this Mac
    "192.168.0.0/16",   # home LAN
    "10.0.0.0/8",
    "172.16.0.0/12",
    "100.64.0.0/10",    # Tailscale (CGNAT range)
    "fd7a:115c:a1e0::/48",  # Tailscale IPv6
    "::1/128",
]

DEFAULTS = {
    "enabled": False,
    "port": 8765,
    "bind": "0.0.0.0",
    "allowed_subnets": DEFAULT_SUBNETS,
    "trust_tailscale_serve": False,
    "tailscale_owner": "",
    "log_retention_days": 30,
    "icloud_mirror": True,
    "muted_alerts": [],
    "tailscale_only": False,
    "tls": False,
    "key": "",
    "host_mode": False,
    "companion_enabled": False,
    "host_name": "",
    "public_fqdn": "",
    "trust_reverse_proxy": False,
}


def settings_path():
    return os.path.join(config.APP_SUPPORT_DIR, "web_remote.json")


def icloud_dir():
    override = os.environ.get("CADENCE_ICLOUD_DIR")
    base = override or os.path.expanduser("~/Library/Mobile Documents/com~apple~CloudDocs/Cadence")
    return os.path.join(base, "Remote")


def _atomic_write(path, text, mode=0o600):
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def load():
    data = dict(DEFAULTS)
    try:
        with open(settings_path(), "r", encoding="utf-8") as f:
            data.update(json.load(f))
    except (OSError, ValueError):
        pass
    return data


def save(data):
    clean = {k: data.get(k, v) for k, v in DEFAULTS.items()}
    _atomic_write(settings_path(), json.dumps(clean, indent=2))
    return clean


def ensure_key():
    s = load()
    if not s["key"]:
        s["key"] = secrets.token_urlsafe(32)
        save(s)
    return s["key"]


def rotate_key(new_key=None):
    s = load()
    s["key"] = new_key or secrets.token_urlsafe(32)
    save(s)
    return s["key"]


def rotate_key_safely():
    """New key goes to iCloud first and is verified; only then does it replace the old one.
    If iCloud cannot be written the key is left unchanged, so a remote user is never locked out."""
    new = secrets.token_urlsafe(32)
    if load()["icloud_mirror"]:
        try:
            write_icloud_pointer(key=new)
            with open(os.path.join(icloud_dir(), host_file_name()), "r", encoding="utf-8") as f:
                if json.load(f).get("key") != new:
                    raise OSError("verification failed")
        except (OSError, ValueError) as exc:
            try:
                write_icloud_pointer()  # put the still-valid key back
            except OSError:
                pass
            return None, str(exc)
    rotate_key(new)
    return new, ""


def lan_ip():
    import socket
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("10.255.255.255", 1))  # no packet is sent
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def tailscale_info():
    """Returns {"ip": "100.x.y.z", "ipv6": "fd7a:...", "dns": "mac.tailnet.ts.net"}; empty strings when unavailable."""
    import shutil
    import subprocess
    info = {"ip": "", "ipv6": "", "dns": ""}
    cli = next((c for c in (shutil.which("tailscale"), "/usr/local/bin/tailscale", "/opt/homebrew/bin/tailscale",
                            "/Applications/Tailscale.app/Contents/MacOS/Tailscale") if c and os.path.exists(c)), None)
    if not cli:
        return info
    try:
        out = subprocess.run([cli, "status", "--json"], capture_output=True, text=True, timeout=6).stdout
        me = json.loads(out).get("Self") or {}
        raw_ips = me.get("TailscaleIPs") or []
        ips = [i for i in raw_ips if "." in i]
        ip6s = [i for i in raw_ips if ":" in i]
        info["ip"] = ips[0] if ips else ""
        info["ipv6"] = ip6s[0] if ip6s else ""
        info["dns"] = (me.get("DNSName") or "").rstrip(".")
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return info


def custom_public_url(cfg=None):
    """Normalized custom FQDN/URL (preserving explicit scheme and optional custom port for Caddy/nginx)."""
    s = cfg or load()
    raw = str(s.get("public_fqdn") or "").strip().rstrip("/")
    if not raw:
        return ""
    if raw.lower().startswith(("http://", "https://")):
        return f"{raw}/"
    scheme = url_scheme(s)
    if ":" in raw:
        return f"{scheme}://{raw}/"
    return f"{scheme}://{raw}:{s['port']}/"


def connection_addresses():
    """Ways to reach this host: home network, Tailscale, and optional custom FQDN/URL."""
    s = load()
    port, ts, scheme = s["port"], tailscale_info(), url_scheme(s)
    out = {"lan": f"{scheme}://{lan_ip()}:{port}/"}
    out["tailscale"] = f"{scheme}://{ts['ip']}:{port}/" if ts["ip"] else ""
    out["tailscale_name"] = f"{scheme}://{ts['dns']}:{port}/" if ts["dns"] else ""
    custom = custom_public_url(s)
    if custom:
        out["custom"] = custom
    return out


def url_scheme(cfg=None):
    return "https" if (cfg or load()).get("tls") else "http"


def connection_url(host=None):
    s = load()
    if host is None:
        custom = custom_public_url(s)
        if custom:
            return f"{custom}#key={s['key']}"
    host = host or lan_ip()
    return f"{url_scheme(s)}://{host}:{s['port']}/#key={s['key']}"


TAILSCALE_SUBNETS = ["127.0.0.0/8", "::1/128", "100.64.0.0/10", "fd7a:115c:a1e0::/48"]


def effective_subnets(cfg):
    """Networks allowed to connect: Tailscale + this Mac only when `tailscale_only` is on."""
    return TAILSCALE_SUBNETS if cfg.get("tailscale_only") else cfg["allowed_subnets"]


def _atomic_write_bytes(path, data, mode=0o644):
    try:
        with open(path, "rb") as f:
            if f.read() == data:
                return
    except OSError:
        pass
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp_")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _local_ca_der():
    ca_pem = os.path.join(config.APP_SUPPORT_DIR, "tls", "ca.pem")
    try:
        with open(ca_pem, "r", encoding="ascii") as f:
            return ssl.PEM_cert_to_DER_cert(f.read())
    except (OSError, ValueError):
        return None


def host_file_name():
    return "remote-" + re.sub(r"[^A-Za-z0-9._-]", "-", socket.gethostname().split(".")[0]) + ".json"


def ca_file_name():
    return "cadence-ca-" + re.sub(r"[^A-Za-z0-9._-]", "-", socket.gethostname().split(".")[0]) + ".cer"


def pointer_payload(key=None):
    s = load()
    addrs = connection_addresses()
    key = key or s["key"]

    def entry(url):
        return {"url": url, "pair_url": f"{url}#key={key}" if url else ""}

    primary_url = addrs.get("custom") or addrs["lan"]
    addresses = {
        "home_network": entry(addrs["lan"]),
        "tailscale": entry(addrs["tailscale"]),
        "tailscale_name": entry(addrs["tailscale_name"]),
    }
    if addrs.get("custom"):
        addresses["custom"] = entry(addrs["custom"])

    out = {
        "host": socket.gethostname(), "updated": int(time.time()), "port": s["port"],
        "url": primary_url, "pair_url": f"{primary_url}#key={key}", "key": key,
        "addresses": addresses,
        "note": "Cadence remote web pairing. Open pair_url once per browser. Rotate the key in the Mac app to revoke.",
    }
    if s.get("tls"):
        der = _local_ca_der()
        if der:
            digest = hashlib.sha256(der).hexdigest().upper()
            out["ca_file"] = ca_file_name()
            out["ca_fingerprint"] = ":".join(digest[i:i + 2] for i in range(0, len(digest), 2))
    return out


def write_icloud_pointer(key=None):
    """Writes this Mac's own remote-<host>.json (never conflicts with other Macs).
    remote.json mirrors it only while this Mac owns it, and lists the other Macs' files."""
    s = load()
    if not s["key"]:
        ensure_key()
    payload = pointer_payload(key)
    d = icloud_dir()
    os.makedirs(d, exist_ok=True)
    own = os.path.join(d, host_file_name())
    _atomic_write(own, json.dumps(payload, indent=2))
    der = _local_ca_der() if s.get("tls") else None
    if der:
        _atomic_write_bytes(os.path.join(d, ca_file_name()), der, mode=0o644)
    legacy = os.path.join(d, "remote.json")
    owner = None
    try:
        with open(legacy, "r", encoding="utf-8") as f:
            owner = json.load(f).get("host")
    except (OSError, ValueError):
        pass
    if owner in (None, payload["host"]):
        others = sorted(n for n in os.listdir(d) if n.startswith("remote-") and n.endswith(".json") and n != host_file_name())
        legacy_payload = dict(payload, other_macs=others)
        if der:
            _atomic_write_bytes(os.path.join(d, "cadence-ca.cer"), der, mode=0o644)
            legacy_payload["ca_file"] = "cadence-ca.cer"
        _atomic_write(legacy, json.dumps(legacy_payload, indent=2))
        return legacy
    return own


def sync_icloud():
    """Writes remote.json (when mirroring is on) and reads it back to confirm the current key is saved."""
    s = load()
    if not s["icloud_mirror"]:
        return {"icloud_saved": False, "icloud_error": "iCloud mirroring is off"}
    try:
        write_icloud_pointer()
        with open(os.path.join(icloud_dir(), host_file_name()), "r", encoding="utf-8") as f:
            ok = json.load(f).get("key") == load()["key"]
        return {"icloud_saved": ok, "icloud_error": "" if ok else "Verification failed"}
    except (OSError, ValueError) as exc:
        return {"icloud_saved": False, "icloud_error": str(exc)}
