"""Which media servers are active, which is 'main', and where pushes go.

Any number of servers may be configured, but at most MAX_ACTIVE may be enabled at
once. The 'main' server (LIBRARY_SOURCE) drives the curation library; if it is not
enabled the first enabled server (fixed order) takes over. When more than MAX_ACTIVE
are enabled in the env file, only main plus the first other one count.

Reads settings through ``config.get_config`` at call time so tests can patch it; every
function also takes an optional ``cfg`` callable (``cfg(key, default)``) for callers that
already resolve their own config hook.
"""
import config

SERVERS = ("plex", "navidrome", "jellyfin")
MAX_ACTIVE = 2
_TRUE = ("true", "1", "yes")
_ENABLE_DEFAULT = {"plex": "true", "navidrome": "false", "jellyfin": "false"}
DISPLAY_NAMES = {"plex": "Plex", "navidrome": "Navidrome", "jellyfin": "Jellyfin"}


def _get(cfg, key, default):
    return (cfg or config.get_config)(key, default)


def _flag(cfg, key, default):
    return str(_get(cfg, key, default) or default).strip().lower() in _TRUE


def is_enabled(server, cfg=None):
    return _flag(cfg, f"ENABLE_{server.upper()}", _ENABLE_DEFAULT[server])


def main_server(cfg=None):
    """The enabled server that owns the curation library (falls back in SERVERS order)."""
    src = (_get(cfg, "LIBRARY_SOURCE", "plex") or "plex").strip().lower()
    src = src if src in SERVERS else "plex"
    on = [s for s in SERVERS if is_enabled(s, cfg)]
    if not on or src in on:
        return src
    return on[0]


def enabled_servers(cfg=None):
    """Enabled servers, main first, clamped to MAX_ACTIVE."""
    on = [s for s in SERVERS if is_enabled(s, cfg)]
    if not on:
        return []
    main = main_server(cfg)
    ordered = [main] + [s for s in on if s != main]
    return ordered[:MAX_ACTIVE]


def _push_default(server, main, cfg):
    if server == "navidrome":
        solo = main == "navidrome" and not is_enabled("plex", cfg)
        return "true" if solo else str(_get(cfg, "NAVIDROME_MIRROR_PUSH", "false"))
    if server == "jellyfin":
        return "true" if main == "jellyfin" else "false"
    return "true"


def push_plan(cfg=None):
    """Return ``(main, targets)`` where targets are the servers a push should hit.

    Each enabled server is included when its PUSH_TO_<SERVER> flag is on. If every flag
    is off, the push falls back to main so a push is never silently dropped.
    """
    main = main_server(cfg)
    active = enabled_servers(cfg)
    targets = [
        s for s in active
        if _flag(cfg, f"PUSH_TO_{s.upper()}", _push_default(s, main, cfg))
    ]
    if not targets and active:
        targets = [main if main in active else active[0]]
    return main, targets


FIT_PUSH_MODES = ("global", "plex", "navidrome", "jellyfin", "all")


def fit_push_plan(cfg=None):
    """Return ``(main, targets)`` for Cadence Fit pushes, honoring ``CADENCE_FIT_PUSH_TARGETS``."""
    main, default_targets = push_plan(cfg)
    mode = str(_get(cfg, "CADENCE_FIT_PUSH_TARGETS", "global") or "global").strip().lower()
    if mode in ("", "global"):
        return main, default_targets
    active = enabled_servers(cfg)
    if mode == "all":
        return main, active or default_targets
    if mode in SERVERS and mode in active:
        return main, [mode]
    return main, default_targets
