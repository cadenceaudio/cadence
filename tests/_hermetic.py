"""Hermetic test bootstrap: no service secrets in the environment and no outbound network.

Imported by tests/__init__.py before any Cadence module. Loopback and Unix sockets stay open (the web-remote tests
run a local server). Anything else raises NetworkBlocked, an OSError, so clients behave as if offline, and the
attempt is recorded in BLOCKED for tests/test_zz_network_guard.py to report.

Live tier (tests_live/, scripts/test_live.sh): CADENCE_TEST_LIVE=1 plus CADENCE_LIVE_ALLOW=host1,host2 lets exactly
those hosts through.
"""
import atexit
import os
import shutil
import socket
import tempfile
import traceback

SECRET_PREFIXES = ("PLEX_", "NAVIDROME_", "LASTFM_", "LISTENBRAINZ_", "OPENAI_", "ANTHROPIC_", "GEMINI_", "GOOGLE_",
                   "XAI_", "HEVY_", "OURA_", "WHOOP_", "AUDIOMUSE_", "JELLYFIN_", "EMBY_", "OLLAMA_", "SPOTIFY_",
                   "TAILSCALE_", "CADENCE_VAULT")
# Shared through the socket module so every import style (tests._hermetic, _hermetic) sees one list and installs once.
BLOCKED = getattr(socket, "_cadence_blocked", None)
if BLOCKED is None:
    BLOCKED = socket._cadence_blocked = []  # (host, port) of every blocked attempt, in order
    _FIRST_IMPORT = True
else:
    _FIRST_IMPORT = False


class NetworkBlocked(OSError):
    """Raised for any non-loopback connection attempt during a hermetic test run."""


PROXY_VARS = ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")


def scrub_environment(environ=os.environ):
    """Drops service credentials, URLs and proxies inherited from the developer's shell.

    A proxy on localhost would otherwise look like loopback traffic and slip past the guard.
    """
    for key in [k for k in environ if k.startswith(SECRET_PREFIXES)]:
        del environ[key]
    for key in PROXY_VARS:
        environ.pop(key, None)
    environ["NO_PROXY"] = environ["no_proxy"] = "*"


def _allowed_hosts():
    if os.environ.get("CADENCE_TEST_LIVE") != "1":
        return set()
    return {h.strip().lower() for h in os.environ.get("CADENCE_LIVE_ALLOW", "").split(",") if h.strip()}


def _is_local(host):
    host = str(host or "").strip().lower().strip("[]")
    return host in ("localhost", "::1", "0.0.0.0", "") or host.startswith("127.") or host.endswith(".localhost")


def _check(address):
    if not isinstance(address, tuple) or not address:
        return  # AF_UNIX path or something non-IP
    host = address[0]
    if isinstance(host, bytes):
        host = host.decode("ascii", "ignore")
    if _is_local(host) or str(host).lower() in _allowed_hosts():
        return
    caller = next((f"{os.path.basename(f.filename)}:{f.lineno}" for f in reversed(traceback.extract_stack())
                   if os.path.basename(f.filename).startswith("test_")), "?")
    BLOCKED.append((str(host), address[1] if len(address) > 1 else None, caller))
    raise NetworkBlocked(f"network blocked in tests: {host}")


def install():
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    real_getaddrinfo = socket.getaddrinfo

    def connect(self, address):
        if self.type != socket.SOCK_DGRAM:  # a UDP connect sends nothing (used to learn the local address)
            _check(address)
        return real_connect(self, address)

    def connect_ex(self, address):
        if self.type != socket.SOCK_DGRAM:
            _check(address)
        return real_connect_ex(self, address)

    def getaddrinfo(host, *args, **kwargs):
        _check((host,))
        return real_getaddrinfo(host, *args, **kwargs)

    socket.socket.connect = connect
    socket.socket.connect_ex = connect_ex
    socket.getaddrinfo = getaddrinfo


DEFAULT_WEATHER = {"available": True, "temp_f": 65, "temp_c": 18, "condition": "Clear", "season": "Autumn", "vibe_hint": "clear and bright"}


def offline_weather():
    """Stubs the weather lookup for the current test module. Call from setUpModule."""
    import unittest
    from unittest import mock
    patcher = mock.patch("weather_context.get_current_weather", side_effect=lambda *a, **k: dict(DEFAULT_WEATHER))
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)


def no_ip_geolocation():
    """Stubs the ipapi.co location lookup for the current test module, keeping the real weather code path
    (it then reports weather as missing, exactly as it would offline). Call from setUpModule."""
    import unittest
    from unittest import mock
    patcher = mock.patch("weather_context.detect_local_coordinates", return_value=None)
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)


def isolate_home():
    """Points HOME at a throwaway directory so nothing reads the real ~/Library (iCloud, Equilibrium,
    live user data, logs). Path.home() and os.path.expanduser both follow HOME on macOS."""
    fake_home = tempfile.mkdtemp(prefix="cadence_test_home_")
    os.environ["HOME"] = fake_home
    atexit.register(shutil.rmtree, fake_home, ignore_errors=True)
    return fake_home


scrub_environment()
if _FIRST_IMPORT:
    isolate_home()
    install()
