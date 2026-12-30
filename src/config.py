#!/usr/bin/env python3
"""
Central configuration manager for Cadence.
Zero external dependencies: loads environment variables and manages credential files
without third-party packages.
Manages candidate paths in Application Support, data/creds, and root.
"""
import atexit
import fcntl
import json
import logging
import os
import re
import shutil
import sys
import tempfile
import zipfile
from core import runtime_paths, test_env
from core.env_file import write_env_file_locked

from hevy_padding import (  # noqa: F401 (re-exported for callers)
    DEFAULT_HEVY_DURATION_PADDING_PCT,
    HEVY_PADDING_CHOICES,
    snap_hevy_padding_pct,
)

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(SRC_DIR)
APP_NAME = os.environ.get("CADENCE_APP_NAME", "Cadence")
_default_support_dir = os.path.expanduser(f"~/Library/Application Support/{APP_NAME}")

_is_test_env = test_env.is_test_env()
if _is_test_env and not os.environ.get("CADENCE_APP_SUPPORT_DIR"):
    _test_tmp = tempfile.mkdtemp(prefix="cadence_test_sandbox_")
    os.environ["CADENCE_APP_SUPPORT_DIR"] = _test_tmp
    atexit.register(lambda: shutil.rmtree(_test_tmp, ignore_errors=True))

# Test mode keeps data/ and credentials inside the sandbox: nothing in the repo or the real profile is read.
DATA_DIR = (os.path.join(os.environ["CADENCE_APP_SUPPORT_DIR"], "data") if _is_test_env
            else runtime_paths.data_dir(PROJECT_DIR))
CREDS_DIR = os.path.join(DATA_DIR, "creds")
os.makedirs(CREDS_DIR, exist_ok=True)
APP_SUPPORT_DIR = os.environ.get("CADENCE_APP_SUPPORT_DIR") or _default_support_dir
APP_SUPPORT_CACHE_DIR = os.path.join(APP_SUPPORT_DIR, "cache")
APP_SUPPORT_STATE_DIR = os.path.join(APP_SUPPORT_DIR, "state")
os.makedirs(APP_SUPPORT_DIR, exist_ok=True)
os.makedirs(APP_SUPPORT_CACHE_DIR, exist_ok=True)
os.makedirs(APP_SUPPORT_STATE_DIR, exist_ok=True)

# Unified cache directory in standard macOS Application Support
CACHE_DIR = APP_SUPPORT_CACHE_DIR

def _migrate_legacy_data_file(legacy_path: str, new_path: str):
    """Seamlessly migrates legacy state/cache file to Application Support on first boot."""
    if os.path.exists(legacy_path) and not os.path.exists(new_path):
        try:
            os.makedirs(os.path.dirname(new_path), exist_ok=True)
            shutil.copy2(legacy_path, new_path)
            try:
                os.remove(legacy_path)
            except Exception:
                pass
        except Exception:
            pass
    elif os.path.exists(legacy_path) and os.path.exists(new_path):
        # Already migrated; remove legacy duplicate to avoid state resurrection
        try:
            os.remove(legacy_path)
        except Exception:
            pass

# Migrate SQLite DBs and state files if present in repo data/
SYNC_PROGRESS_FILE = os.path.join(APP_SUPPORT_STATE_DIR, "sync_progress.json")
GENERATION_PROGRESS_FILE = os.path.join(APP_SUPPORT_STATE_DIR, "generation_progress.json")
BENCHMARK_PROGRESS_FILE = os.path.join(APP_SUPPORT_STATE_DIR, "benchmark_progress.json")
GRAPH_SYNC_PROGRESS_FILE = os.path.join(APP_SUPPORT_STATE_DIR, "graph_sync_progress.json")
_migrate_legacy_data_file(os.path.join(DATA_DIR, "library_cache.sqlite"), os.path.join(APP_SUPPORT_CACHE_DIR, "library_cache.sqlite"))
_migrate_legacy_data_file(os.path.join(DATA_DIR, "daily_pulse_state.json"), os.path.join(APP_SUPPORT_STATE_DIR, "daily_pulse_state.json"))
_migrate_legacy_data_file(os.path.join(DATA_DIR, "ai_usage_ledger.json"), os.path.join(APP_SUPPORT_STATE_DIR, "ai_usage_ledger.json"))
_migrate_legacy_data_file(os.path.join(DATA_DIR, "pending_playlist.json"), os.path.join(APP_SUPPORT_STATE_DIR, "pending_playlist.json"))
_migrate_legacy_data_file(os.path.join(DATA_DIR, "ai_dj_history.json"), os.path.join(APP_SUPPORT_STATE_DIR, "ai_dj_history.json"))

# Migrate all secondary cache files from legacy repo data/cache/ to Application Support
LEGACY_CACHE_DIR = os.path.join(DATA_DIR, "cache")
for _cf in [
    "hevy_routines_cache.json",
    "plex_server_connections.json",
    "weather_cache.json",
]:
    _migrate_legacy_data_file(os.path.join(LEGACY_CACHE_DIR, _cf), os.path.join(APP_SUPPORT_CACHE_DIR, _cf))

# Clean up stale SQLite journal/lock files and empty cache directory in repo
for _stale in [
    os.path.join(DATA_DIR, "library_cache.sqlite-wal"),
    os.path.join(DATA_DIR, "library_cache.sqlite-shm"),
]:
    if os.path.exists(_stale):
        try:
            os.remove(_stale)
        except Exception:
            pass

if os.path.exists(LEGACY_CACHE_DIR) and not os.listdir(LEGACY_CACHE_DIR):
    try:
        os.rmdir(LEGACY_CACHE_DIR)
    except Exception:
        pass

# Candidate credential files in order of priority (Application Support takes precedence)
ENV_CANDIDATES = [
    os.path.join(APP_SUPPORT_DIR, "credentials.env"),
    os.path.join(APP_SUPPORT_DIR, ".env"),
    os.path.join(CREDS_DIR, "credentials.env"),
    os.path.join(CREDS_DIR, ".env"),
    os.path.join(DATA_DIR, "credentials.env"),
    os.path.join(DATA_DIR, ".env"),
    os.path.join(PROJECT_DIR, "credentials.env"),
    os.path.join(PROJECT_DIR, ".env"),
]

if _is_test_env:  # only sandbox files; never the repo .env, data/creds or the real profile
    ENV_CANDIDATES = [p for p in ENV_CANDIDATES if p.startswith(APP_SUPPORT_DIR)]

def get_active_env_file():
    """Finds first existing env file or defaults to Application Support."""
    for p in ENV_CANDIDATES:
        if os.path.exists(p):
            return p
    return os.path.join(APP_SUPPORT_DIR, "credentials.env")

# Auto-hydrate process memory from zero-plaintext Credential Vault if present and unlocked
try:
    from core.credential_vault import CredentialVault
    if not _is_test_env:  # tests never unlock the real vault or Keychain
        CredentialVault().load_into_environ()
except Exception:
    pass

def _load_env_file():
    """Parses candidate env files into a dictionary, with higher-priority sources overriding lower ones."""
    env_vars = {}
    for env_path in reversed(ENV_CANDIDATES):
        if os.path.exists(env_path):
            with open(env_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    env_vars[k.strip()] = v.strip().strip('"\'')
    return env_vars

_FILE_ENV = _load_env_file()

def get_config(key, default=None):
    """Retrieves config from os.environ first, then parsed .env files, then default."""
    val = os.environ.get(key)
    if val is not None and val != "":
        return val
    return _FILE_ENV.get(key, default)

def set_env_variable(key, value):
    """Persists a setting: secrets strictly in unlocked vault; non-secrets in credentials.env (+ vault mirror)."""
    from core.credential_vault import is_secret_key, vault, STATE_UNLOCKED
    clean_val = str(value).strip()
    _FILE_ENV[key] = clean_val
    os.environ[key] = clean_val
    st = vault.status()
    unlocked = st.get("state") == STATE_UNLOCKED
    if is_secret_key(key):
        if unlocked:
            ok, msg = vault.save_credentials({key: clean_val})
            if not ok:
                logging.getLogger(__name__).error("Vault error in set_env_variable: %s", msg)
                raise RuntimeError(f"Vault error saving {key}: {msg}")
            return
        write_env_file_locked(key, clean_val, ENV_CANDIDATES, get_active_env_file())
        return
    write_env_file_locked(key, clean_val, ENV_CANDIDATES, get_active_env_file())
    if unlocked and key in set(st.get("configured_key_names", [])):
        ok, msg = vault.save_credentials({key: clean_val})
        if not ok:
            logging.getLogger(__name__).error("Vault mirror error in set_env_variable: %s", msg)
            raise RuntimeError(f"Vault error saving {key}: {msg}")

def reload_config():
    """Reloads env variables from disk."""
    global _FILE_ENV
    _FILE_ENV = _load_env_file()

# Core Configuration Values
PLEX_URL = get_config("PLEX_URL", "http://127.0.0.1:32400")
PLEX_TOKEN = get_config("PLEX_TOKEN", "")
PLEX_SERVER_NAME = get_config("PLEX_SERVER_NAME", "")
PLEX_MUSIC_SECTION_ID = get_config("PLEX_MUSIC_SECTION_ID", "")
PLEX_MACHINE_IDENTIFIER = get_config("PLEX_MACHINE_IDENTIFIER", "")
PLEX_USE_HOSTED_WEB = get_config("PLEX_USE_HOSTED_WEB", "true").lower() in ("true", "1", "yes")

GEMINI_API_KEY = get_config("GEMINI_API_KEY", "")
ENABLE_GEMINI = get_config("ENABLE_GEMINI", "true").lower() in ("true", "1", "yes")
AI_MODEL = get_config("AI_MODEL", "gemini-3.5-flash")

OPENAI_API_KEY = get_config("OPENAI_API_KEY", "")
ENABLE_OPENAI = get_config("ENABLE_OPENAI", "true").lower() in ("true", "1", "yes")
OPENAI_MODEL = get_config("OPENAI_MODEL", "gpt-5.4-mini")
ANTHROPIC_API_KEY = get_config("ANTHROPIC_API_KEY", "")
ENABLE_ANTHROPIC = get_config("ENABLE_ANTHROPIC", "true").lower() in ("true", "1", "yes")
ANTHROPIC_MODEL = get_config("ANTHROPIC_MODEL", "claude-sonnet-5-5")
AI_PROVIDER = get_config("AI_PROVIDER", "gemini").lower()
AI_SHOOTOUT_PARTNER = get_config("AI_SHOOTOUT_PARTNER", "").lower()
AI_DAILY_REQUEST_LIMIT = int(get_config("AI_DAILY_REQUEST_LIMIT", "100") or "100")
AI_USAGE_LEDGER_JSON = os.path.join(APP_SUPPORT_STATE_DIR, "ai_usage_ledger.json")

ENABLE_OLLAMA = get_config("ENABLE_OLLAMA", "false").lower() in ("true", "1", "yes")
OLLAMA_BASE_URL = get_config("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = get_config("OLLAMA_MODEL", "llama3.3")

EXCLUDE_LIVE = get_config("EXCLUDE_LIVE", "true").lower() in ("true", "1", "yes")
EXCLUDE_HOLIDAY = get_config("EXCLUDE_HOLIDAY", "true").lower() in ("true", "1", "yes")
EXCLUDE_SKITS = get_config("EXCLUDE_SKITS", "true").lower() in ("true", "1", "yes")
EXCLUDED_GENRES = [g.strip().lower() for g in get_config("EXCLUDED_GENRES", "").split(",") if g.strip()]
USER_LOCATION = get_config("USER_LOCATION", "")
ATHLETE_NAME = get_config("ATHLETE_NAME", "").strip()
BASELINE_WAKE_TIME = get_config("BASELINE_WAKE_TIME", "07:00").strip() or "07:00"
BASELINE_BEDTIME = get_config("BASELINE_BEDTIME", "23:00").strip() or "23:00"
BASELINE_WORKOUT_TIME = get_config("BASELINE_WORKOUT_TIME", "flexible").strip().lower() or "flexible"
BASELINE_ENERGY_VIBE = get_config("BASELINE_ENERGY_VIBE", "balanced").strip().lower() or "balanced"
DEFAULT_MORNING_TIME = "07:00"
DEFAULT_AFTERNOON_TIME = "13:30"
DEFAULT_EVENING_TIME = "19:30"
PULSE_DURATION_MIN = 15
PULSE_DURATION_MAX = 480
PULSE_DURATION_DEFAULT = 60

ENABLE_DAILY_PULSE = get_config("ENABLE_DAILY_PULSE", "true").lower() in ("true", "1", "yes")
ENABLE_FIT_COOLDOWN_TAPER = get_config("ENABLE_FIT_COOLDOWN_TAPER", get_config("ENABLE_FIT_COOLDOWN", "false")).lower() in ("true", "1", "yes")
ENABLE_LIVING_PULSE = get_config("ENABLE_LIVING_PULSE", "true").lower() in ("true", "1", "yes")
PULSE_AFTERNOON_TIME = get_config("PULSE_AFTERNOON_TIME", DEFAULT_AFTERNOON_TIME).strip() or DEFAULT_AFTERNOON_TIME
PULSE_EVENING_TIME = get_config("PULSE_EVENING_TIME", DEFAULT_EVENING_TIME).strip() or DEFAULT_EVENING_TIME
ENABLE_PULSE_AFTERNOON = get_config("ENABLE_PULSE_AFTERNOON", "true").lower() in ("true", "1", "yes")
ENABLE_PULSE_EVENING = get_config("ENABLE_PULSE_EVENING", "true").lower() in ("true", "1", "yes")
ENABLE_DAILY_PULSE_BIOMETRICS = get_config("ENABLE_DAILY_PULSE_BIOMETRICS", "true").lower() in ("true", "1", "yes")
DAILY_PULSE_WINDOW = int(get_config("DAILY_PULSE_WINDOW", "5") or "5")
AI_PLAYLIST_RETENTION_LIMIT = int(get_config("AI_PLAYLIST_RETENTION_LIMIT", "20") or "20")
DAILY_PULSE_DURATION = int(get_config("DAILY_PULSE_DURATION", str(PULSE_DURATION_DEFAULT)) or str(PULSE_DURATION_DEFAULT))
DAILY_PULSE_TIME = get_config("DAILY_PULSE_TIME", DEFAULT_MORNING_TIME).strip() or DEFAULT_MORNING_TIME
DAILY_PULSE_MODEL = get_config("DAILY_PULSE_MODEL", "default").strip() or "default"
DAILY_PULSE_CURATION_MODE = (
    get_config("DAILY_PULSE_CURATION_MODE", get_config("CURATION_MODE", "balanced")).strip().lower()
    or "balanced"
)
DEFAULT_DUAL_COMPARE = get_config("DEFAULT_DUAL_COMPARE", "true").lower() in ("true", "1", "yes")
DAILY_PULSE_STATE_JSON = os.path.join(APP_SUPPORT_STATE_DIR, "daily_pulse_state.json")
MIN_RATING = int(get_config("MIN_RATING", "0"))
DEFAULT_DURATION_MINUTES = int(get_config("DEFAULT_DURATION_MINUTES", "45"))
MAX_AI_PLAYLISTS = int(get_config("MAX_AI_PLAYLISTS", "8"))
PREFER_SONIC_ANALYSIS = get_config("PREFER_SONIC_ANALYSIS", "true").lower() in ("true", "1", "yes")
SONIC_BRIDGE_MODE = get_config("SONIC_BRIDGE_MODE", "balanced").strip().lower() or "balanced"
DAILY_PULSE_BRIDGE_MODE = get_config("DAILY_PULSE_BRIDGE_MODE", "balanced").strip().lower() or "balanced"
CADENCE_FIT_BRIDGE_MODE = get_config("CADENCE_FIT_BRIDGE_MODE", "subtle").strip().lower() or "subtle"
CURATION_METHOD = get_config("CURATION_METHOD", "adaptive").strip().lower() or "adaptive"
DAILY_PULSE_METHOD = get_config("DAILY_PULSE_METHOD", "context_archetype").strip().lower() or "context_archetype"
CADENCE_FIT_METHOD = get_config("CADENCE_FIT_METHOD", "auto_routine").strip().lower() or "auto_routine"
CADENCE_FIT_MODEL = get_config("CADENCE_FIT_MODEL", "default").strip() or "default"

# AudioMuse-AI Sonic Intelligence Provider (Optional)
AUDIOMUSE_ENABLED = get_config("AUDIOMUSE_ENABLED", "false").lower() in ("true", "1", "yes")
AUDIOMUSE_URL = get_config("AUDIOMUSE_URL", "").rstrip("/")
AUDIOMUSE_TOKEN = get_config("AUDIOMUSE_TOKEN", "")
PREFER_AUDIOMUSE = get_config("PREFER_AUDIOMUSE", "true").lower() in ("true", "1", "yes")

# Artist Diversity & Repetition Guardrails
ARTIST_CAP_POLICY = get_config("ARTIST_CAP_POLICY", "dynamic").strip().lower() or "dynamic"
ENABLE_COOLDOWN_HISTORY = get_config("ENABLE_COOLDOWN_HISTORY", "true").lower() in ("true", "1", "yes")
def _parse_cooldown_days(raw) -> int:
    try:
        return max(1, min(90, int(str(raw).strip())))
    except (ValueError, TypeError):
        return 21


ARTIST_COOLDOWN_DAYS = _parse_cooldown_days(get_config("ARTIST_COOLDOWN_DAYS", "21"))
COOLDOWN_BYPASS_ARTISTS = [a.strip().lower() for a in get_config("COOLDOWN_BYPASS_ARTISTS", "").split(",") if a.strip()]
MIN_ARTIST_SEPARATION_TRACKS = int(get_config("MIN_ARTIST_SEPARATION_TRACKS", "5") or "5")

# Navidrome / Subsonic Integration (Optional Target & Mirror)
ENABLE_NAVIDROME = get_config("ENABLE_NAVIDROME", "false").lower() in ("true", "1", "yes")
NAVIDROME_URL = get_config("NAVIDROME_URL", "").rstrip("/")
NAVIDROME_USER = get_config("NAVIDROME_USER", "")
NAVIDROME_PASSWORD = get_config("NAVIDROME_PASSWORD", "")
NAVIDROME_MIRROR_PUSH = get_config("NAVIDROME_MIRROR_PUSH", "false").lower() in ("true", "1", "yes")
NAVIDROME_URI_CACHE_JSON = os.path.join(APP_SUPPORT_CACHE_DIR, "navidrome_uri_cache.json")

# Jellyfin Integration (Optional; API key auth, acts as the API key's user)
ENABLE_JELLYFIN = get_config("ENABLE_JELLYFIN", "false").lower() in ("true", "1", "yes")
JELLYFIN_URL = get_config("JELLYFIN_URL", "").rstrip("/")
JELLYFIN_API_KEY = get_config("JELLYFIN_API_KEY", "")
JELLYFIN_USER = get_config("JELLYFIN_USER", "")
JELLYFIN_URI_CACHE_JSON = os.path.join(APP_SUPPORT_CACHE_DIR, "jellyfin_uri_cache.json")

# Bidirectional Ratings Sync (Plex <-> Navidrome)
ENABLE_RATINGS_SYNC = get_config("ENABLE_RATINGS_SYNC", "true").lower() in ("true", "1", "yes")

# Last.fm Collaborative & Scrobble Intelligence Provider (Optional)
def lastfm_enabled() -> bool: return str(get_config("ENABLE_LASTFM", "false")).strip().lower() in ("true", "1", "yes") and bool(get_config("LASTFM_API_KEY", ""))  # toggle AND key, live
LASTFM_API_KEY = get_config("LASTFM_API_KEY", "")
LASTFM_USERNAME = get_config("LASTFM_USERNAME", "")
LASTFM_SCROBBLE_MODE = get_config("LASTFM_SCROBBLE_MODE", "differential").lower()
LASTFM_RATE_LIMIT_RPS = float(get_config("LASTFM_RATE_LIMIT_RPS", "10.0") or "10.0")

# ListenBrainz Open Collaborative & Telemetry Provider (Optional)
def listenbrainz_enabled() -> bool: return str(get_config("ENABLE_LISTENBRAINZ", "false")).strip().lower() in ("true", "1", "yes")  # the one on/off check (Settings toggle, live)
LISTENBRAINZ_USERNAME = get_config("LISTENBRAINZ_USERNAME", "")
LISTENBRAINZ_USER_TOKEN = get_config("LISTENBRAINZ_USER_TOKEN", "")
LISTENBRAINZ_SCROBBLE_MODE = get_config("LISTENBRAINZ_SCROBBLE_MODE", "differential").lower()

# Library source (main server: plex, navidrome or jellyfin; at most two servers enabled)
ENABLE_PLEX = get_config("ENABLE_PLEX", "true").lower() in ("true", "1", "yes")
LIBRARY_SOURCE = get_config("LIBRARY_SOURCE", "plex").lower()

# Playlist Publishing Targets (First-Class Multi-Destination Architecture)
PUSH_TO_PLEX = get_config("PUSH_TO_PLEX", "true").lower() in ("true", "1", "yes")
PUSH_TO_NAVIDROME = get_config("PUSH_TO_NAVIDROME", get_config("NAVIDROME_MIRROR_PUSH", "false")).lower() in ("true", "1", "yes")
PUSH_TO_JELLYFIN = get_config("PUSH_TO_JELLYFIN", "false").lower() in ("true", "1", "yes")

# Database & Staging Paths (Authoritative in ~/Library/Application Support/Cadence/cache/)
PLEX_DB_PATH = os.path.join(APP_SUPPORT_CACHE_DIR, "library_cache.sqlite")
NAVIDROME_DB_PATH = os.path.join(APP_SUPPORT_CACHE_DIR, "navidrome_library_cache.sqlite")
JELLYFIN_DB_PATH = os.path.join(APP_SUPPORT_CACHE_DIR, "jellyfin_library_cache.sqlite")

def get_active_db_path():
    """Returns the active SQLite path for the main server (LIBRARY_SOURCE) given the enable flags."""
    def on(key, default):
        return get_config(key, default).lower() in ("true", "1", "yes")

    paths = {"plex": PLEX_DB_PATH, "navidrome": NAVIDROME_DB_PATH, "jellyfin": JELLYFIN_DB_PATH}
    enabled = {"plex": on("ENABLE_PLEX", "true"), "navidrome": on("ENABLE_NAVIDROME", "false"),
               "jellyfin": on("ENABLE_JELLYFIN", "false")}
    src = (get_config("LIBRARY_SOURCE", LIBRARY_SOURCE) or "plex").strip().lower()

    if src != "plex" and enabled.get(src):
        return paths[src]
    if not enabled["plex"]:
        for name in ("navidrome", "jellyfin"):
            if enabled[name]:
                return paths[name]
    return PLEX_DB_PATH

DB_PATH = get_active_db_path()
PENDING_PLAYLIST_JSON = os.path.join(APP_SUPPORT_STATE_DIR, "pending_playlist.json")

# Equilibrium Cross-App Integration (Safe & Non-Breaking)
ENABLE_EQUILIBRIUM_SYNC = get_config("ENABLE_EQUILIBRIUM_SYNC", "true").lower() in ("true", "1", "yes")
EQUILIBRIUM_PATH = get_config("EQUILIBRIUM_PATH", os.path.expanduser("~/Library/Application Support/Equilibrium"))
EQUILIBRIUM_APP_SUPPORT = EQUILIBRIUM_PATH
EQUILIBRIUM_ICLOUD = os.path.expanduser("~/Library/Mobile Documents/com~apple~CloudDocs/Equilibrium")

def is_equilibrium_available():
    """Checks whether Equilibrium is installed and active on this Mac without crashing."""
    if os.environ.get("CADENCE_PUBLIC_EDITION", "").strip().lower() in ("1", "true", "yes"):
        return False
    return bool((EQUILIBRIUM_APP_SUPPORT and os.path.exists(EQUILIBRIUM_APP_SUPPORT)) or os.path.exists(EQUILIBRIUM_ICLOUD))

# Cloud & Disaster Recovery
ENABLE_CLOUD_SYNC = get_config("ENABLE_CLOUD_SYNC", "true").lower() in ("true", "1", "yes")
DEFAULT_CLOUD_SYNC_DIR = os.path.expanduser(f"~/Library/Mobile Documents/com~apple~CloudDocs/{APP_NAME}")
CLOUD_SYNC_DIR = os.path.expanduser(get_config("CLOUD_SYNC_DIR", DEFAULT_CLOUD_SYNC_DIR))
CLOUD_DATA_DIR = os.path.join(CLOUD_SYNC_DIR, "data")
CLOUD_BACKUP_DIR = os.path.join(CLOUD_SYNC_DIR, "Backups")

# Oura Cloud API v2 (OAuth2 Primary + Legacy PAT Fallback, shared methodology with Equilibrium)
OURA_DEFAULT_REDIRECT_URI = "http://localhost:8976/callback"
OURA_OAUTH_SCOPES = "email personal daily heartrate workout tag session spo2"
OURA_PERSONAL_ACCESS_TOKEN = (get_config("OURA_PERSONAL_ACCESS_TOKEN", "") or get_config("OURA_API_TOKEN", "")).strip()
OURA_CLIENT_ID = get_config("OURA_CLIENT_ID", "").strip()
OURA_CLIENT_SECRET = get_config("OURA_CLIENT_SECRET", "").strip()
OURA_OAUTH_ACCESS_TOKEN = get_config("OURA_OAUTH_ACCESS_TOKEN", "").strip()
OURA_OAUTH_REFRESH_TOKEN = get_config("OURA_OAUTH_REFRESH_TOKEN", "").strip()
OURA_REDIRECT_URI = get_config("OURA_REDIRECT_URI", OURA_DEFAULT_REDIRECT_URI).strip() or OURA_DEFAULT_REDIRECT_URI

OUTPUTS_DIR = APP_SUPPORT_CACHE_DIR
OURA_TELEMETRY_FILE = os.path.join(APP_SUPPORT_CACHE_DIR, "oura_telemetry.json")
APP_SUPPORT_OURA_FILE = os.path.join(APP_SUPPORT_DIR, "data", "oura_telemetry.json")
CLOUD_OURA_FILE = os.path.join(CLOUD_DATA_DIR, "oura_telemetry.json")
WHOOP_TELEMETRY_FILE = os.path.join(APP_SUPPORT_CACHE_DIR, "whoop_telemetry.json")
APP_SUPPORT_WHOOP_FILE = os.path.join(APP_SUPPORT_DIR, "data", "whoop_telemetry.json")
CLOUD_WHOOP_FILE = os.path.join(CLOUD_DATA_DIR, "whoop_telemetry.json")


def get_oura_config():
    """Returns dictionary of all Oura OAuth2 and legacy PAT settings."""
    pat = (get_config("OURA_PERSONAL_ACCESS_TOKEN", "") or get_config("OURA_API_TOKEN", "")).strip()
    return {
        "client_id": get_config("OURA_CLIENT_ID", "").strip(),
        "client_secret": get_config("OURA_CLIENT_SECRET", "").strip(),
        "access_token": get_config("OURA_OAUTH_ACCESS_TOKEN", "").strip(),
        "refresh_token": get_config("OURA_OAUTH_REFRESH_TOKEN", "").strip(),
        "redirect_uri": get_config("OURA_REDIRECT_URI", OURA_DEFAULT_REDIRECT_URI).strip() or OURA_DEFAULT_REDIRECT_URI,
        "personal_access_token": pat,
    }


def get_oura_token():
    """Gets Oura OAuth2 Access Token (primary) or legacy Personal Access Token (fallback)."""
    cfg = get_oura_config()
    return cfg.get("access_token") or cfg.get("personal_access_token", "")


def log_app(level: str, message: str, category: str = "SYSTEM"):
    """Appends an event to Cadence logger."""
    try:
        import logger
        logger.log(level, f"[{category}] {message}")
    except Exception:
        pass


# Playlisty & Apple Music Handoff
ENABLE_PLAYLISTY = get_config("ENABLE_PLAYLISTY", "false").lower() in ("true", "1", "yes")
PLAYLISTY_HANDOFF_MODE = get_config("PLAYLISTY_HANDOFF_MODE", "plif_preview")
PLAYLISTY_SHORTCUT_NAME = get_config("PLAYLISTY_SHORTCUT_NAME", "Cadence to Apple Music")
AUTO_EXPORT_ICLOUD_PLAYLISTS = get_config("AUTO_EXPORT_ICLOUD_PLAYLISTS", "false").lower() in ("true", "1", "yes")

DEFAULT_HEVY_ROUTINE_PLAYLISTS_LIMIT = 5
MIN_HEVY_ROUTINE_PLAYLISTS_LIMIT = 1
MAX_HEVY_ROUTINE_PLAYLISTS_LIMIT = 20
HEVY_PLAYLIST_STATE_PATH = os.path.join(APP_SUPPORT_STATE_DIR, "hevy_routine_playlists.json")

DEFAULT_HEVY_DURATION_MIN_BUFFER_MINUTES = 6

def clamp_hevy_routine_playlists_limit(value: object) -> int:
    """Clamps HEVY_ROUTINE_PLAYLISTS_LIMIT strictly to the integer range [1, 20]."""
    try:
        parsed = int(str(value).strip())
    except (ValueError, TypeError):
        return DEFAULT_HEVY_ROUTINE_PLAYLISTS_LIMIT
    return max(MIN_HEVY_ROUTINE_PLAYLISTS_LIMIT, min(MAX_HEVY_ROUTINE_PLAYLISTS_LIMIT, parsed))

def get_hevy_routine_playlists_limit() -> int:
    """Reads HEVY_ROUTINE_PLAYLISTS_LIMIT from config, defaulting to 5 (clamped 1-20)."""
    raw = get_config("HEVY_ROUTINE_PLAYLISTS_LIMIT", str(DEFAULT_HEVY_ROUTINE_PLAYLISTS_LIMIT))
    return clamp_hevy_routine_playlists_limit(raw)

def set_hevy_routine_playlists_limit(new_limit: object) -> int:
    """Updates and persists HEVY_ROUTINE_PLAYLISTS_LIMIT in credentials.env."""
    clamped = clamp_hevy_routine_playlists_limit(new_limit)
    os.environ["HEVY_ROUTINE_PLAYLISTS_LIMIT"] = str(clamped)
    set_env_variable("HEVY_ROUTINE_PLAYLISTS_LIMIT", str(clamped))
    return clamped

def get_hevy_duration_padding_pct() -> int:
    """Reads HEVY_DURATION_PADDING_PCT from config (0/25/50, default 25; legacy values snap)."""
    return snap_hevy_padding_pct(get_config("HEVY_DURATION_PADDING_PCT", str(DEFAULT_HEVY_DURATION_PADDING_PCT)))

def set_hevy_duration_padding_pct(new_pct: object) -> int:
    """Updates and persists HEVY_DURATION_PADDING_PCT (snapped to 0/25/50) in credentials.env."""
    snapped = snap_hevy_padding_pct(new_pct)
    os.environ["HEVY_DURATION_PADDING_PCT"] = str(snapped)
    set_env_variable("HEVY_DURATION_PADDING_PCT", str(snapped))
    return snapped

def get_hevy_auto_curate_enabled() -> bool:
    """Reads HEVY_AUTO_CURATE_PLAYLISTS from config, defaulting to True."""
    return get_config("HEVY_AUTO_CURATE_PLAYLISTS", "true").lower() in ("true", "1", "yes")

def set_hevy_auto_curate_enabled(enabled: bool) -> bool:
    """Updates and persists HEVY_AUTO_CURATE_PLAYLISTS in credentials.env."""
    val_str = "true" if enabled else "false"
    os.environ["HEVY_AUTO_CURATE_PLAYLISTS"] = val_str
    set_env_variable("HEVY_AUTO_CURATE_PLAYLISTS", val_str)
    return enabled

