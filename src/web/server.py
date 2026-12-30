"""Cadence remote web server: LAN/Tailscale only, subnet allowlist + pairing key."""
import json
import os
import signal
import socket
import ssl
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import config
import daemon_scheduler
import listenbrainz_fallback
import play_ledger_auto
import scrobble_health
from web import access_log, actions, admin_vault, alerts, art, companion_routes, devices, http_codec, jobs, m3u_handler, permissions, publish_audit, read_cache, settings, tls, warm_pool
from web.auth import Throttle, bearer, ip_allowed, key_ok
from web.static_routes import STATIC, STATIC_DIR, _resolve_static

QUIET = {"ping", "jobs", "art", "m3u", "now_playing"}  # polled often; successful calls are not logged
MAX_BODY = 64 * 1024
CSP = ("default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")

_throttle = Throttle()
_scheduler = daemon_scheduler.HostScheduler()
_stream_lock = threading.Lock()
_active_streams = 0


class Handler(BaseHTTPRequestHandler):
    server_version = "CadenceRemote"
    protocol_version = "HTTP/1.1"
    timeout = 30  # bound idle HTTP/1.1 keep-alive reads and TLS handshakes from sleeping clients

    def log_message(self, *args):  # silence stderr noise; access_log is the record
        pass

    # --- helpers -----------------------------------------------------------------
    def _send(self, status, body, ctype="application/json", extra=None):
        raw = body if isinstance(body, bytes) else body.encode("utf-8")
        data, enc_headers = http_codec.maybe_gzip(self.headers, ctype, raw) if status == 200 else (raw, {})
        hdrs = {"Cache-Control": "no-store", **(extra or {}), **enc_headers}
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CSP)
        for k, v in hdrs.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _json(self, status, payload):
        self._send(status, json.dumps(payload))

    _device = None
    _device_id = None
    _can_edit = False

    def _client(self, cfg):
        peer = self.client_address[0]
        ts_user = ""
        ip = peer
        if cfg["trust_tailscale_serve"] and peer in ("127.0.0.1", "::1"):
            ts_user = self.headers.get("Tailscale-User-Login", "")
            fwd = (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
            if ts_user and fwd:
                ip = fwd
        return peer, ip, ts_user

    def _log(self, ip, action, result, status, ts_user=""):
        name = getattr(self, "_device", None) or access_log.device_label(self.headers.get("User-Agent"))
        access_log.record(ip, name, action, result, status, ts_user, self.command)

    # --- routing -----------------------------------------------------------------
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        url = urlparse(self.path)
        if url.path.startswith("/api/"):
            return self._api(url)
        if url.path in ("/download/cert", "/download/cadence-ca.cer", "/download/cadence-remote.cer"):
            return self._cert_download()
        target, ctype = _resolve_static(url.path)
        if target:
            return self._static(target, ctype)
        self._json(404, {"success": False, "error": "Not found"})

    def _cert_download(self):
        cfg = settings.load()
        _, ip, ts_user = self._client(cfg)
        if not ip_allowed(ip, settings.effective_subnets(cfg)):
            self._log(ip, "cert_download", "blocked_subnet", 403, ts_user)
            return self._json(403, {"success": False, "error": "Forbidden"})
        der = tls.cert_der()
        if not der:
            return self._json(404, {"success": False, "error": "No TLS certificate available"})
        self._send(200, der, ctype="application/x-x509-ca-cert",
                   extra={"Content-Disposition": 'attachment; filename="cadence-ca.cer"'})

    def do_POST(self):
        url = urlparse(self.path)
        if url.path.startswith("/api/"):
            return self._api(url)
        self._json(404, {"success": False, "error": "Not found"})

    def _static(self, target_or_path, ctype=None):
        cfg = settings.load()
        _, ip, ts_user = self._client(cfg)
        if not ip_allowed(ip, settings.effective_subnets(cfg)):
            self._log(ip, "page", "blocked_subnet", 403, ts_user)
            return self._json(403, {"success": False, "error": "Forbidden"})
        if ctype is None:
            target, ctype = _resolve_static(target_or_path)
            if not target:
                return self._json(404, {"success": False, "error": "Not found"})
        else:
            target = target_or_path
        try:
            st = os.stat(target)
            etag = f'"{st.st_mtime_ns}-{st.st_size}"'
            inm = self.headers.get("If-None-Match", "").strip()
            if inm and (inm == etag or etag in [x.strip() for x in inm.split(",")]):
                self.send_response(304)
                self.send_header("ETag", etag)
                self.send_header("Cache-Control", "no-cache")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Security-Policy", CSP)
                self.end_headers()
                return
            with open(target, "rb") as f:
                data = f.read()
            self._send(200, data, ctype=ctype, extra={"ETag": etag, "Cache-Control": "no-cache"})
        except OSError:
            self._json(404, {"success": False, "error": "Not found"})

    def _stream_job(self, jid, ip, ts_user):
        global _active_streams
        with _stream_lock:
            if _active_streams >= 8:
                self._log(ip, f"jobs/{jid}/stream", "rate_limited", 429, ts_user)
                return self._json(429, {"success": False, "error": "Stream limit reached. Fall back to polling."})
            _active_streams += 1
        self._log(ip, f"jobs/{jid}/stream", "ok", 200, ts_user)
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache, no-transform")
            self.send_header("Connection", "keep-alive")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("Content-Security-Policy", CSP)
            self.end_headers()

            last_ping = time.time()
            last_payload = None

            while True:
                job = jobs.get_job(jid)
                if not job:
                    self.wfile.write(b"event: error\ndata: {\"error\":\"Unknown job\"}\n\n")
                    self.wfile.flush()
                    break
                curr_payload = json.dumps({"job": job})
                if curr_payload != last_payload:
                    self.wfile.write(f"data: {curr_payload}\n\n".encode("utf-8"))
                    self.wfile.flush()
                    last_payload = curr_payload
                if job.get("status") != "running":
                    break
                time.sleep(0.5)
                if time.time() - last_ping >= 12:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    last_ping = time.time()
        except (BrokenPipeError, ConnectionResetError, ssl.SSLError, OSError):
            pass
        finally:
            with _stream_lock:
                _active_streams -= 1

    def _api(self, url):
        cfg = settings.load()
        peer, ip, ts_user = self._client(cfg)
        route = url.path[len("/api/"):].strip("/")
        head = route.split("/")[0]

        if not ip_allowed(ip, settings.effective_subnets(cfg)) or not ip_allowed(peer, settings.effective_subnets(cfg)):
            if self.command == "POST":
                self.close_connection = True
            self._log(ip, route, "blocked_subnet", 403, ts_user)
            alerts.add("blocked_network", f"Blocked a connection from {ip}", ip)
            return self._json(403, {"success": False, "error": "Forbidden"})
        if cfg["trust_tailscale_serve"] and cfg["tailscale_owner"] and ts_user \
                and ts_user.lower() != cfg["tailscale_owner"].lower():
            if self.command == "POST":
                self.close_connection = True
            self._log(ip, route, "blocked_subnet", 403, ts_user)
            return self._json(403, {"success": False, "error": "Forbidden"})
        if _throttle.blocked(ip):
            if self.command == "POST":
                self.close_connection = True
            self._log(ip, route, "rate_limited", 429, ts_user)
            return self._json(429, {"success": False, "error": "Too many failed attempts. Try again in a few minutes."})
        if head == "companion":
            return companion_routes.handle_companion(self, route, url, cfg, peer, ip, ts_user, _throttle, _scheduler.status)
        if route == "pair" and self.command == "POST":
            return self._pair(ip, ts_user)
        q_tok = parse_qs(url.query or "").get("token", [""])[0] or parse_qs(url.query or "").get("key", [""])[0]
        presented = bearer(self.headers.get("Authorization")) or q_tok
        device = None if key_ok(presented, cfg["key"]) else devices.verify(presented)
        if not key_ok(presented, cfg["key"]) and not device:
            if self.command == "POST":
                cl = int(self.headers.get("Content-Length") or 0)
                if 0 < cl <= MAX_BODY:
                    try:
                        self.rfile.read(cl)
                    except Exception:
                        self.close_connection = True
                else:
                    self.close_connection = True
            if _throttle.fail(ip):
                alerts.add("login_burst", f"Too many failed sign-ins from {ip}; blocked for a few minutes", ip)
            self._log(ip, route, "bad_key", 401, ts_user)
            return self._json(401, {"success": False, "error": "Pairing key required"})
        _throttle.ok(ip)
        self._device, self._device_id = (device["name"], device["id"]) if device else (None, None)
        self._ip, self._ts_user = ip, ts_user or ""
        self._can_edit = device is None or bool(device.get("can_edit"))  # the master key always has Edit

        if head == "jobs" and route.endswith("/stream"):
            parts = route.split("/")
            if len(parts) == 3:
                return self._stream_job(parts[1], ip, ts_user)

        if head == "admin": return admin_vault.handle_admin(self, route, ip, ts_user, _throttle)
        if head == "art" and self.command == "GET": return art.handle_art(self, url, cfg)
        if head == "m3u": return m3u_handler.handle_m3u(self, url, cfg, ip, ts_user)

        status, payload, result = self._dispatch(head, route, url, cfg)
        if result != "ok" or head not in QUIET:
            self._log(ip, route, result, status, ts_user)
        self._json(status, payload)

    def _pair(self, ip, ts_user):
        """Trades a one-time code from the Mac app for a per-device token."""
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 2048)) or b"{}")
            code = str(body.get("code", ""))
        except (ValueError, AttributeError):
            return self._json(400, {"success": False, "error": "Invalid request"})
        label = access_log.device_label(self.headers.get("User-Agent"))
        res = devices.redeem(code, str(body.get("name") or label))
        if not res:
            if _throttle.fail(ip):
                alerts.add("login_burst", f"Too many wrong pairing codes from {ip}", ip)
            self._log(ip, "pair", "bad_key", 401, ts_user)
            return self._json(401, {"success": False, "error": "That code is wrong or has expired"})
        _throttle.ok(ip)
        self._log(ip, "pair", "ok", 200, ts_user)
        alerts.add("device_paired", f"{label} paired from {ip}", ip)
        self._json(200, {"success": True, "token": res["token"], "device_id": res["id"]})

    def _dispatch(self, head, route, url, cfg):
        """Returns (http_status, payload, log_result)."""
        if route == "logout":
            if self._device_id:
                devices.revoke(self._device_id)  # this browser's token stops working server-side too
            return 200, {"success": True}, "ok"
        if route == "devices":
            return 200, {"success": True, "devices": devices.list_devices()}, "ok"
        if route == "ping":
            return 200, {"success": True, "name": socket.gethostname(), "can_edit": self._can_edit, "headless_admin": admin_vault.is_enabled()}, "ok"
        if route == "vibes":
            from pulse.vibe_archetypes import VIBE_ARCHETYPES
            return 200, {"success": True, "vibes": [
                {
                    "key": v.key,
                    "name": v.name,
                    "category": v.category,
                    "icon": v.icon,
                    "pacing": v.pacing_texture,
                    "context": v.context_triggers,
                    "prompt_modifier": v.prompt_modifier,
                    "min_energy": v.min_energy,
                    "max_energy": v.max_energy,
                } for v in VIBE_ARCHETYPES]}, "ok"
        if route == "access-log":
            q = parse_qs(url.query)
            rows = access_log.read(min(int(q.get("limit", ["200"])[0] or 200), 1000), (q.get("result") or [None])[0])
            return 200, {"success": True, "entries": rows, "devices": access_log.devices()}, "ok"
        if route == "publish-audit":
            q = parse_qs(url.query)
            return 200, {"success": True, "entries": publish_audit.read(min(int((q.get("limit") or ["100"])[0] or 100), 500))}, "ok"
        if route == "alerts/clear" and self.command == "POST":
            if not self._can_edit: return 403, {"success": False, "error": permissions.READ_ONLY_MESSAGE, "code": "edit_not_allowed"}, "edit_forbidden"
            alerts.clear()
            return 200, {"success": True, "now": time.time()}, "ok"
        if route == "alerts":
            q = parse_qs(url.query)
            try:
                since = float((q.get("since") or ["0"])[0])
            except ValueError:
                since = 0.0
            return 200, {"success": True, "alerts": alerts.read(since), "now": time.time(),
                         "kinds": alerts.KINDS, "scrobble_health": scrobble_health.current_status(),
                         "listenbrainz_provenance": listenbrainz_fallback.get_provenance()}, "ok"
        if route == "jobs":
            return 200, {"success": True, "jobs": jobs.recent_jobs()}, "ok"
        if head == "jobs":
            job = jobs.get_job(route.split("/")[-1])
            if not job:
                return 404, {"success": False, "error": "Unknown job"}, "error"
            return 200, {"success": True, "job": job}, "ok"

        name = route
        try:
            params = {k: v[0] for k, v in parse_qs(url.query).items()}
            if self.command == "POST":
                if "application/json" not in (self.headers.get("Content-Type") or ""):
                    self.close_connection = True
                    return 415, {"success": False, "error": "JSON required"}, "error"
                length = int(self.headers.get("Content-Length") or 0)
                if length > MAX_BODY:
                    self.close_connection = True
                    return 413, {"success": False, "error": "Body too large"}, "error"
                params = json.loads(self.rfile.read(length) or b"{}")
                if not isinstance(params, dict):
                    raise actions.ActionError("Body must be an object")
            kind, argv, timeout = actions.build(name, params)
        except (actions.ActionError, ValueError) as exc:
            code = 404 if str(exc) == "Unknown action" else 400
            return code, {"success": False, "error": str(exc)}, "error"

        if (kind == "read") != (self.command == "GET"):
            return 405, {"success": False, "error": "Wrong method"}, "error"

        blocked = permissions.denied(name, self._can_edit)
        if blocked:
            return 403, blocked, "edit_forbidden"

        if kind != "read":
            if jobs.busy():
                return 409, {"success": False, "error": "Another job is still running", "job_id": jobs.busy()}, "error"

        actor = {"device": self._device or access_log.device_label(self.headers.get("User-Agent")),
                 "device_id": self._device_id or "", "ip": getattr(self, "_ip", ""), "user": getattr(self, "_ts_user", "")}
        if kind == "job":
            job, active = jobs.start_job(name, argv, timeout, actor=actor, params=params)
            if not job:
                return 409, {"success": False, "error": "Another job is still running", "job_id": active}, "error"
            return 202, {"success": True, "job_id": job["id"]}, "ok"
        if kind == "read":
            res = read_cache.get_or_fetch(name, params, lambda: actions.slim(name, jobs.run_cli(argv, timeout)))
        else:
            res = actions.slim(name, jobs.run_cli(argv, timeout))
            read_cache.invalidate(name)
        publish_audit.record(actor, name, params, res)
        return 200, res, "ok" if res.get("success") else "error"


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    address_family = socket.AF_INET

    def handle_error(self, request, client_address):
        """Failed TLS handshakes (browser rejected the cert, plain-HTTP probe) are routine, not tracebacks."""
        if isinstance(sys.exc_info()[1], (ssl.SSLError, ConnectionError, TimeoutError)):
            return
        super().handle_error(request, client_address)


def _pidfile():
    return os.path.join(config.APP_SUPPORT_DIR, "web_server.pid")


def _is_web_server(pid):
    """True only when the pid is a live Cadence web server (guards against pid reuse)."""
    import subprocess
    try:
        out = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return "cli_actions.py" in out and ("--web-server" in out or "--daemon" in out)


def stale_servers(own_pid=None):
    """PIDs recorded by an earlier server of THIS app-support dir (left behind by a force-quit app)."""
    own_pid = own_pid or os.getpid()
    try:
        with open(_pidfile(), "r", encoding="utf-8") as f:
            pid = int(json.load(f)["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        return []
    return [pid] if pid != own_pid and _alive(pid) and _is_web_server(pid) else []


def reap_stale():
    """Stops the older server (SIGTERM, then SIGKILL after 3s). Returns the PIDs that were stopped."""
    pids = stale_servers()
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    deadline = time.time() + 3
    while time.time() < deadline and any(_alive(p) for p in pids):
        time.sleep(0.1)
    for pid in pids:
        if _alive(pid):
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
    return pids


def _refresh_pointer_loop(stop):
    """Rewrites this Mac's iCloud pairing file when its addresses change (checked every 2 minutes)."""
    if sys.platform != "darwin" and not os.environ.get("CADENCE_ICLOUD_DIR"):
        return
    last = None
    while not stop.wait(120 if last else 5):
        cfg = settings.load()
        if not cfg["icloud_mirror"]:
            continue
        snap = (json.dumps(settings.connection_addresses(), sort_keys=True), cfg["key"], cfg["port"])
        if snap != last:
            try:
                settings.write_icloud_pointer()
                last = snap
            except OSError:
                pass


def _scrobble_health_loop(stop):
    """Checks ListenBrainz/Last.fm freshness and play ledger catch-up while the server runs."""
    while not stop.wait(1800):
        scrobble_health.check_quietly()
        play_ledger_auto.maybe_auto_sync()


def _alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def run(port=None, daemon=False):
    cfg = settings.load()
    if daemon and not (cfg.get("host_mode") and cfg.get("companion_enabled")):
        cfg.update({"host_mode": True, "companion_enabled": True, "enabled": True})
        settings.save(cfg)
    settings.ensure_key()
    access_log.prune(int(cfg["log_retention_days"]))
    port = int(port or cfg["port"])
    reap_stale()
    settings._atomic_write(_pidfile(), json.dumps({"pid": os.getpid(), "port": port}))
    if ":" in cfg["bind"]:
        _Server.address_family = socket.AF_INET6
    httpd = _Server((cfg["bind"], port), Handler)
    if cfg.get("tls"):
        try:
            httpd.socket = tls.wrap_server_socket(httpd.socket)
        except tls.TlsError as exc:  # fail closed: never fall back to plain HTTP when HTTPS was requested
            httpd.server_close()
            print(json.dumps({"success": False, "error": f"HTTPS is on but unavailable: {exc}"}), flush=True)
            return
    stop_refresh = threading.Event()
    threading.Thread(target=_refresh_pointer_loop, args=(stop_refresh,), daemon=True).start()
    threading.Thread(target=_scrobble_health_loop, args=(stop_refresh,), daemon=True).start()
    if daemon or cfg.get("host_mode"):
        _scheduler.start()
    print(json.dumps({"success": True, "listening": f"{cfg['bind']}:{port}",
                      "url": f"{settings.url_scheme(cfg)}://{settings.lan_ip()}:{port}/"}), flush=True)
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=httpd.shutdown, daemon=True).start())
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        warm_pool.shutdown_pool()
        _scheduler.stop()
        stop_refresh.set()
        httpd.server_close()
        try:
            os.unlink(_pidfile())
        except OSError:
            pass
