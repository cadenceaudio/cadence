"""2-tier local PKI (Root CA + signed leaf cert) and hot-reloading TLS for the LAN remote web server.

A persistent local Root CA (`ca.pem` / `ca-key.pem`) signs the RSA 2048 server leaf cert (`server.pem` / `server.key`)
with full SAN coverage. Installing `ca.pem` once in macOS System Keychain or iOS Certificate Trust Settings avoids
browser warnings across leaf regenerations and satisfies Chromium/Electron's CA:TRUE requirement.
"""
import base64
import hashlib
import ipaddress
import os
import re
import shutil
import socket
import ssl
import subprocess
import tempfile
import threading
import time

import config
from web import settings

CA_VALID_DAYS = 3650
VALID_DAYS = 825
RENEW_WITHIN_DAYS = 14
_OPENSSL_CANDIDATES = ("/usr/bin/openssl", "/opt/homebrew/bin/openssl", "/usr/local/bin/openssl")


class TlsError(Exception):
    """TLS could not be set up; the caller leaves the server on plain HTTP and reports the reason."""


def tls_dir():
    return os.path.join(config.APP_SUPPORT_DIR, "tls")


def cert_path():
    return os.path.join(tls_dir(), "server.pem")


def key_path():
    return os.path.join(tls_dir(), "server.key")


def ca_path():
    return os.path.join(tls_dir(), "ca.pem")


def ca_key_path():
    return os.path.join(tls_dir(), "ca-key.pem")


def fullchain_path():
    return os.path.join(tls_dir(), "fullchain.pem")


def _openssl():
    found = next((c for c in _OPENSSL_CANDIDATES if os.access(c, os.X_OK)), None) or shutil.which("openssl")
    if not found:
        raise TlsError("openssl was not found on this Mac")
    return found


def _is_ip(value):
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return False


def _strip_host(raw):
    text = str(raw or "").strip().lower()
    if not text:
        return ""
    text = re.sub(r"^https?://", "", text).split("/")[0].strip()
    if text.startswith("["):
        return text[1:].split("]")[0].strip()
    if text.count(":") == 1:
        return text.split(":")[0].strip()
    return text


def _all_lan_ipv4s():
    found = []
    primary = settings.lan_ip()
    if primary and not primary.startswith(("127.", "169.254.")):
        found.append(primary)
    for cmd in (["ifconfig"], ["ip", "-4", "addr"]):
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=3)
            if out.returncode == 0 and out.stdout:
                for m in re.findall(r"(?:inet\s+|inet\s+addr:)(\d+\.\d+\.\d+\.\d+)", out.stdout):
                    if not m.startswith(("127.", "169.254.")):
                        found.append(m)
                break
        except (OSError, subprocess.SubprocessError):
            continue
    if not found and primary:
        found.append(primary)
    return list(dict.fromkeys(found))


def _san_entries():
    """DNS names and IPs the leaf cert covers, plus the primary CN host."""
    raw_host = socket.gethostname() or ""
    short = re.sub(r"[^A-Za-z0-9.-]", "-", raw_host.split(".")[0]) or "cadence"
    dns = ["localhost", short, f"{short}.local"]
    ips = ["127.0.0.1", "::1"]
    if raw_host and not _is_ip(raw_host):
        dns.append(raw_host)
    try:
        fqdn_os = socket.getfqdn()
        if fqdn_os and not any(c.isspace() for c in fqdn_os) and not _is_ip(fqdn_os):
            dns.append(fqdn_os)
    except OSError:
        pass

    cfg = settings.load()
    fqdn = _strip_host(cfg.get("public_fqdn"))
    if fqdn:
        (ips if _is_ip(fqdn) else dns).append(fqdn)
    host_slug = re.sub(r"[^A-Za-z0-9-]", "-", str(cfg.get("host_name") or "").strip().lower()).strip("-")
    if host_slug:
        dns.extend([host_slug, f"{host_slug}.local"])

    ts = settings.tailscale_info()
    if ts.get("dns"):
        dns.append(ts["dns"])
    if ts.get("ip"):
        ips.append(ts["ip"])
    if ts.get("ipv6"):
        ips.append(ts["ipv6"])
    ips.extend(_all_lan_ipv4s())

    primary = (fqdn if fqdn and not _is_ip(fqdn) else "") or host_slug or short or "localhost"
    return list(dict.fromkeys(dns)), list(dict.fromkeys(ips)), primary


def _read_pem(path=None):
    with open(path or cert_path(), "r", encoding="ascii") as f:
        return f.read()


def _der_fingerprint(der):
    digest = hashlib.sha256(der).hexdigest().upper()
    return ":".join(digest[i:i + 2] for i in range(0, len(digest), 2))


def cert_der():
    """Return the Local Root CA certificate in DER (.cer) bytes, or None when unavailable."""
    try:
        return ssl.PEM_cert_to_DER_cert(_read_pem(ca_path()))
    except (OSError, ValueError):
        return None


def fingerprint():
    """SHA-256 of the current leaf cert (colon-separated hex), or '' when there is none."""
    try:
        return _der_fingerprint(ssl.PEM_cert_to_DER_cert(_read_pem(cert_path())))
    except (OSError, ValueError):
        return ""


def ca_fingerprint():
    """SHA-256 of the Local Root CA cert (colon-separated hex), or '' when there is none."""
    try:
        return _der_fingerprint(ssl.PEM_cert_to_DER_cert(_read_pem(ca_path())))
    except (OSError, ValueError):
        return ""


def expires_at(openssl=None, path=None):
    """Epoch seconds when the cert expires, or None when there is no readable cert."""
    target = path or cert_path()
    if not os.path.exists(target):
        return None
    try:
        out = subprocess.run([openssl or _openssl(), "x509", "-enddate", "-noout", "-in", target],
                             capture_output=True, text=True, timeout=15)
        if out.returncode != 0 or "notAfter=" not in out.stdout:
            return None
        return ssl.cert_time_to_seconds(out.stdout.split("notAfter=", 1)[1].strip())
    except (OSError, ValueError, subprocess.SubprocessError, TlsError):
        return None


def _cert_text(openssl, path):
    try:
        return subprocess.run([openssl, "x509", "-noout", "-text", "-in", path],
                              capture_output=True, text=True, timeout=15).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _is_rsa(openssl, path=None):
    """False for EC certs (rejected by Safari/SecureTransport over TLS 1.3); they get replaced."""
    return "rsaEncryption" in _cert_text(openssl, path or cert_path())


def cert_sans(openssl=None):
    """Return SAN entries (e.g. ['DNS:localhost', 'IP:127.0.0.1']) from the active leaf cert."""
    if not os.path.exists(cert_path()):
        return []
    try:
        lines = _cert_text(openssl or _openssl(), cert_path()).splitlines()
    except TlsError:
        return []
    for i, line in enumerate(lines):
        if "X509v3 Subject Alternative Name:" in line and i + 1 < len(lines):
            out = []
            for part in lines[i + 1].split(","):
                item = part.strip()
                if item.startswith("IP Address:"):
                    raw_ip = item[len("IP Address:"):].strip()
                    try:
                        item = f"IP:{ipaddress.ip_address(raw_ip)}"
                    except ValueError:
                        item = f"IP:{raw_ip}"
                if item:
                    out.append(item)
            return out
    return []


def _ca_usable(openssl):
    if not (os.path.exists(ca_path()) and os.path.exists(ca_key_path())):
        return False
    end = expires_at(openssl, ca_path())
    if not end or end - time.time() <= RENEW_WITHIN_DAYS * 86400:
        return False
    text = _cert_text(openssl, ca_path())
    return "rsaEncryption" in text and "CA:TRUE" in text


def _usable(openssl):
    if not (_ca_usable(openssl) and os.path.exists(cert_path()) and os.path.exists(key_path()) and os.path.exists(fullchain_path())):
        return False
    end = expires_at(openssl, cert_path())
    if not end or end - time.time() <= RENEW_WITHIN_DAYS * 86400 or not _is_rsa(openssl):
        return False
    try:
        ver = subprocess.run([openssl, "verify", "-CAfile", ca_path(), cert_path()],
                             capture_output=True, text=True, timeout=15)
        return ver.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _run_openssl(args, label):
    res = subprocess.run(args, capture_output=True, text=True, timeout=60)
    if res.returncode != 0:
        tail = (res.stderr or res.stdout).strip().splitlines()[-1:] or ["unknown error"]
        raise TlsError(f"openssl {label} failed: {tail[0]}")


def _ensure_ca(openssl, work, host):
    if _ca_usable(openssl):
        return ca_path(), ca_key_path()
    c_key = os.path.join(work, "ca-key.pem")
    c_crt = os.path.join(work, "ca.pem")
    c_cfg = os.path.join(work, "ca.cnf")
    with open(c_cfg, "w", encoding="ascii") as f:
        f.write(
            "[req]\nprompt = no\ndistinguished_name = dn\nx509_extensions = v3_ca\n"
            f"[dn]\nCN = Cadence Local CA ({host})\n"
            "[v3_ca]\nbasicConstraints = critical,CA:TRUE,pathlen:0\n"
            "keyUsage = critical,keyCertSign,cRLSign\nsubjectKeyIdentifier = hash\n"
        )
    _run_openssl([openssl, "req", "-x509", "-new", "-nodes", "-newkey", "rsa:2048", "-sha256",
                  "-days", str(CA_VALID_DAYS), "-config", c_cfg, "-keyout", c_key, "-out", c_crt], "CA")
    os.chmod(c_key, 0o600)
    os.chmod(c_crt, 0o644)
    os.replace(c_key, ca_key_path())
    os.replace(c_crt, ca_path())
    return ca_path(), ca_key_path()


def _generate(openssl):
    dns, ips, primary = _san_entries()
    san = ",".join([f"DNS:{d}" for d in dns] + [f"IP:{i}" for i in ips])
    os.makedirs(tls_dir(), mode=0o700, exist_ok=True)
    work = tempfile.mkdtemp(dir=tls_dir(), prefix=".tmp_")
    try:
        ca_crt, ca_k = _ensure_ca(openssl, work, primary)
        key = os.path.join(work, "server.key")
        csr = os.path.join(work, "server.csr")
        cert = os.path.join(work, "server.pem")
        full = os.path.join(work, "fullchain.pem")
        ext = os.path.join(work, "leaf.ext")
        _run_openssl([openssl, "req", "-new", "-nodes", "-newkey", "rsa:2048",
                      "-subj", f"/CN={primary}", "-keyout", key, "-out", csr], "CSR")
        with open(ext, "w", encoding="ascii") as f:
            f.write(
                "basicConstraints = critical,CA:FALSE\n"
                "keyUsage = critical,digitalSignature,keyEncipherment\n"
                "extendedKeyUsage = serverAuth\nsubjectKeyIdentifier = hash\n"
                "authorityKeyIdentifier = keyid,issuer\n"
                f"subjectAltName = {san}\n"
            )
        _run_openssl([openssl, "x509", "-req", "-in", csr, "-CA", ca_crt, "-CAkey", ca_k, "-CAcreateserial",
                      "-CAserial", os.path.join(work, "ca.srl"), "-out", cert, "-days", str(VALID_DAYS),
                      "-sha256", "-extfile", ext], "leaf cert")
        with open(cert, "r", encoding="ascii") as f1, open(ca_crt, "r", encoding="ascii") as f2, \
                open(full, "w", encoding="ascii") as fout:
            fout.write(f1.read().rstrip() + "\n" + f2.read().rstrip() + "\n")
        os.chmod(key, 0o600)
        os.chmod(cert, 0o644)
        os.chmod(full, 0o644)
        os.replace(key, key_path())
        os.replace(cert, cert_path())
        os.replace(full, fullchain_path())
    except (OSError, subprocess.SubprocessError) as exc:
        raise TlsError(f"certificate generation failed: {exc}") from exc
    finally:
        shutil.rmtree(work, ignore_errors=True)


def ensure_cert(force=False):
    """Returns (cert_path, key_path), creating or renewing the CA/leaf cert when needed. Raises TlsError on failure."""
    openssl = _openssl()
    if not force and _usable(openssl):
        return cert_path(), key_path()
    _generate(openssl)
    return cert_path(), key_path()


def _load_ssl_context():
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(fullchain_path(), key_path())
    return ctx


def make_context():
    """A server-side SSLContext loaded with fullchain.pem + server.key (TLS 1.2+). Raises TlsError on failure."""
    ensure_cert()
    try:
        return _load_ssl_context()
    except (OSError, ssl.SSLError) as exc:
        raise TlsError(f"could not load the certificate: {exc}") from exc


def _cert_stamp():
    try:
        st_c = os.stat(fullchain_path())
        st_k = os.stat(key_path())
        return (st_c.st_mtime_ns, st_c.st_ino, st_k.st_mtime_ns, st_k.st_ino)
    except OSError:
        return None


class _ReloadingTLSSocket:
    """Listening socket wrapper that reloads SSLContext when fullchain.pem/server.key are replaced on disk."""

    def __init__(self, sock, ctx):
        self._sock = sock
        self._ctx = ctx
        self._stamp = _cert_stamp()
        self._lock = threading.Lock()

    def _current_context(self):
        stamp = _cert_stamp()
        if stamp and stamp != self._stamp:
            with self._lock:
                stamp = _cert_stamp()
                if stamp and stamp != self._stamp:
                    try:
                        self._ctx = _load_ssl_context()
                        self._stamp = stamp
                    except (OSError, ssl.SSLError):
                        pass
        return self._ctx

    def accept(self):
        conn, addr = self._sock.accept()
        try:
            wrapped = self._current_context().wrap_socket(conn, server_side=True, do_handshake_on_connect=False)
            return wrapped, addr
        except Exception:
            conn.close()
            raise

    def __getattr__(self, name):
        return getattr(self._sock, name)


def wrap_server_socket(sock):
    """Validates TLS certs (fail-closed) and wraps the listening socket with hot-reload support."""
    return _ReloadingTLSSocket(sock, make_context())


def status():
    """Dict for the Mac pane / CLI: enabled flag, leaf + CA fingerprints, SANs, CA DER b64, expiry, and error."""
    der = cert_der()
    out = {
        "enabled": bool(settings.load().get("tls")),
        "fingerprint": fingerprint(),
        "ca_fingerprint": ca_fingerprint(),
        "expires": None,
        "error": "",
        "cert_path": cert_path() if os.path.exists(cert_path()) else "",
        "ca_path": ca_path() if os.path.exists(ca_path()) else "",
        "sans": cert_sans(),
        "ca_der_b64": base64.b64encode(der).decode("ascii") if der else "",
    }
    try:
        out["expires"] = expires_at(_openssl())
    except TlsError as exc:
        out["error"] = str(exc)
    return out
