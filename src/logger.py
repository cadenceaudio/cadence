#!/usr/bin/env python3
"""
Central Logging & Diagnostics Engine for Cadence.
Zero external dependencies (Python stdlib only).
Provides:
  - macOS standard persistent log file: ~/Library/Logs/Cadence/cadence.log
  - Automatic log rotation (5MB, 3 backups)
  - Automatic Secret Scrubber (redacts tokens & API keys)
  - Live stderr streaming for Swift LogManager ingestion
  - System and service diagnostic probes
"""
import json
import logging
import os
import platform
import re
import sqlite3
import sys
import tempfile
import time
import urllib.error
import urllib.request
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional, Dict, Any

_IS_TEST_RUN = (
    os.environ.get("CADENCE_ENV") == "test"
    or "pytest" in sys.modules
    or "unittest" in sys.modules
)
# Tests must never write to the live app log (hermetic-test rule).
LOG_DIR = (
    Path(tempfile.gettempdir()) / "cadence_test_logs"
    if _IS_TEST_RUN
    else Path.home() / "Library" / "Logs" / "Cadence"
)
LOG_FILE = LOG_DIR / "cadence.log"

LOG_FORMAT = "[%(asctime)s.%(msecs)03d] [%(levelname)s] [%(category)s] %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

class SecretScrubberFilter(logging.Filter):
    """Redacts API keys, Plex tokens, and sensitive credentials from log records."""

    PATTERNS = [
        (re.compile(r"((?:X-Plex-Token|api_key|api-key|key|token)=)([^&\s\"']+)", re.IGNORECASE), r"\1[REDACTED]"),
        (re.compile(r"\b(AIza[0-9A-Za-z\-_]{20,})\b"), "[REDACTED_GEMINI_KEY]"),
        (re.compile(r"\b(AQ\.[0-9A-Za-z\-_]{20,})\b"), "[REDACTED_GEMINI_KEY]"),
        (re.compile(r"(Authorization\s*:\s*(?:Bearer\s+)?)([^\s\"',}]+)", re.IGNORECASE), r"\1[REDACTED]"),
        (re.compile(r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})", re.IGNORECASE), r"[UUID_\1]"),
    ]

    def __init__(self, category: str = "APP"):
        super().__init__()
        self.default_category = category

    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "category"):
            record.category = self.default_category

        msg = record.getMessage()
        for pattern, replacement in self.PATTERNS:
            msg = pattern.sub(replacement, msg)

        record.msg = msg
        record.args = ()
        return True

def get_logger(name: str = "cadence", category: str = "APP") -> logging.Logger:
    """
    Returns a category-tagged logger that writes to:
      1. ~/Library/Logs/Cadence/cadence.log (Rotating 5MB x 3)
      2. sys.stderr (captured live by Swift AppStateManager)
    """
    logger_name = f"cadence.{category.lower()}.{name}"
    logger = logging.getLogger(logger_name)

    if logger.handlers:
        return logger

    logger.setLevel(logging.DEBUG)
    logger.propagate = False

    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass

    formatter = logging.Formatter(fmt=LOG_FORMAT, datefmt=DATE_FORMAT)
    scrubber = SecretScrubberFilter(category=category.upper())

    # 1. File Handler
    try:
        file_handler = RotatingFileHandler(
            str(LOG_FILE),
            maxBytes=5 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(formatter)
        file_handler.addFilter(scrubber)
        logger.addHandler(file_handler)
    except Exception as e:
        sys.stderr.write(f"[WARN] [SYSTEM] Failed to initialize log file at {LOG_FILE}: {e}\n")

    # 2. stderr Stream Handler (Swift reads in real-time)
    stderr_handler = logging.StreamHandler(sys.stderr)
    stderr_handler.setLevel(logging.INFO)
    stderr_handler.setFormatter(formatter)
    stderr_handler.addFilter(scrubber)
    logger.addHandler(stderr_handler)

    return logger

# Module-level default loggers
app_logger = get_logger("core", category="SYSTEM")
plex_logger = get_logger("plex", category="PLEX")
navidrome_logger = get_logger("navidrome", category="NAVIDROME")
audiomuse_logger = get_logger("audiomuse", category="AUDIOMUSE")
lastfm_logger = get_logger("lastfm", category="LASTFM")
listenbrainz_logger = get_logger("listenbrainz", category="LISTENBRAINZ")
sync_logger = get_logger("ratings_sync", category="SYNC")
ai_logger = get_logger("ai", category="AI")
hevy_logger = get_logger("hevy", category="HEVY")
diag_logger = get_logger("diag", category="DIAG")
db_logger = get_logger("db", category="DB")

# Module-level logging facade functions
def info(msg: str, *args, **kwargs) -> None:
    app_logger.info(msg, *args, **kwargs)

def warn(msg: str, *args, **kwargs) -> None:
    app_logger.warning(msg, *args, **kwargs)

def warning(msg: str, *args, **kwargs) -> None:
    app_logger.warning(msg, *args, **kwargs)

def error(msg: str, *args, **kwargs) -> None:
    app_logger.error(msg, *args, **kwargs)

def debug(msg: str, *args, **kwargs) -> None:
    app_logger.debug(msg, *args, **kwargs)

# -----------------------------------------------------------------------------
# System Diagnostics Runner
# -----------------------------------------------------------------------------

def run_system_diagnostics(config_module, db_path: Optional[str] = None) -> Dict[str, Any]:
    """
    Runs connectivity, authentication, and database health checks.
    Returns structured JSON-serializable dictionary.
    """
    app_logger.info("Executing comprehensive system diagnostics check...")
    
    plex_res = _check_plex(config_module)
    navidrome_res = _check_navidrome(config_module)
    jellyfin_res = _check_jellyfin(config_module)
    hevy_res = _check_hevy(config_module)
    gemini_res = _check_gemini(config_module)
    audiomuse_res = _check_audiomuse(config_module)
    db_res = _check_database(db_path or getattr(config_module, "DB_PATH", None))

    log_size_kb = 0.0
    if LOG_FILE.exists():
        try:
            log_size_kb = round(LOG_FILE.stat().st_size / 1024, 1)
        except Exception:
            pass

    results = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "environment": {
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "arch": platform.machine(),
            "log_file_path": str(LOG_FILE),
            "log_file_size_kb": log_size_kb,
        },
        "services": {
            "plex": plex_res,
            "navidrome": navidrome_res,
            "jellyfin": jellyfin_res,
            "hevy": hevy_res,
            "gemini": gemini_res,
            "audiomuse": audiomuse_res,
            "database": db_res,
        },
    }
    app_logger.info("System diagnostics completed successfully.")
    return results

def _check_plex(config_module) -> Dict[str, Any]:
    plex_url = getattr(config_module, "PLEX_URL", "").rstrip("/")
    plex_token = getattr(config_module, "PLEX_TOKEN", "")
    if not plex_url or not plex_token:
        return {"status": "unconfigured", "latency_ms": None, "message": "Plex URL or Token not configured.", "hint": "Configure Plex in Setup."}

    start = time.monotonic()
    req = urllib.request.Request(
        f"{plex_url}/identity",
        headers={"X-Plex-Token": plex_token, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            latency = round((time.monotonic() - start) * 1000)
            data = json.loads(resp.read().decode("utf-8"))
            version = data.get("MediaContainer", {}).get("version", "Unknown")
            # "1.43.5.11079-b3b13735e" -> "1.43.5" for the card; full build string goes in the hint
            short_version = ".".join(str(version).split("-")[0].split(".")[:3])
            return {
                "status": "ok",
                "latency_ms": latency,
                "message": f"Connected (PMS v{short_version})",
                "hint": f"PMS build {version}",
            }
    except urllib.error.HTTPError as e:
        hint = "Verify your X-Plex-Token in Setup." if e.code == 401 else None
        return {"status": "error", "latency_ms": None, "message": f"HTTP {e.code}: {e.reason}", "hint": hint}
    except Exception as e:
        err_str = str(e)
        hint = None
        if "Errno 65" in err_str or "No route to host" in err_str:
            hint = "macOS route dropped or IP changed. Retry or verify Wi-Fi/LAN connection."
        elif "Errno 61" in err_str or "Connection refused" in err_str:
            hint = "Plex Media Server is not running at configured IP."
        return {"status": "error", "latency_ms": None, "message": err_str, "hint": hint}

def _check_navidrome(config_module) -> Dict[str, Any]:
    try:
        import navidrome_client
        res = navidrome_client.check_navidrome_health()
        if res.get("success"):
            return {
                "status": "ok",
                "latency_ms": res.get("latency_ms"),
                "message": f"Connected (Subsonic v{res.get('server_version', 'Unknown')})",
                "hint": None,
            }
        else:
            return {
                "status": "warn" if not res.get("configured", True) else "error",
                "latency_ms": None,
                "message": res.get("message", "Navidrome connection failed"),
                "hint": "Check Navidrome URL/credentials in Music Sources & Sync."
            }
    except Exception as e:
        return {"status": "error", "latency_ms": None, "message": str(e), "hint": None}

def _check_jellyfin(config_module) -> Dict[str, Any]:
    try:
        import jellyfin_client  # lazy: logger is imported everywhere, so a top-level import would cycle
        res = jellyfin_client.check_jellyfin_health()
        if res.get("success"):
            return {"status": "ok", "latency_ms": res.get("latency_ms"),
                    "message": f"Connected ({res.get('server_name') or 'Jellyfin'} v{res.get('version') or 'Unknown'})", "hint": None}
        if not res.get("configured", True):
            return {"status": "unconfigured", "latency_ms": None, "message": res.get("message"), "hint": "Configure Jellyfin in Music Sources & Sync."}
        return {"status": "error", "latency_ms": None, "message": res.get("message", "Jellyfin connection failed"),
                "hint": "Check the Jellyfin URL, API key and user in Music Sources & Sync."}
    except Exception as e:
        return {"status": "error", "latency_ms": None, "message": str(e), "hint": None}

def _check_hevy(config_module) -> Dict[str, Any]:
    # Check standalone key first, then discovered
    hevy_key = getattr(config_module, "HEVY_API_KEY", "")
    if not hevy_key:
        try:
            from hevy_bridge import get_hevy_api_key
            hevy_key = get_hevy_api_key() or ""
        except Exception:
            pass

    if not hevy_key:
        return {"status": "unconfigured", "latency_ms": None, "message": "Hevy API key not configured.", "hint": "Enter key in Setup → Hevy Integration."}

    start = time.monotonic()
    req = urllib.request.Request(
        "https://api.hevyapp.com/v1/workouts/count",
        headers={"api-key": hevy_key, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=6.0) as resp:
            latency = round((time.monotonic() - start) * 1000)
            data = json.loads(resp.read().decode("utf-8"))
            count = data.get("workout_count", 0)
            return {
                "status": "ok",
                "latency_ms": latency,
                "message": f"Authenticated ({count} workouts logged)",
                "hint": None,
            }
    except urllib.error.HTTPError as e:
        hint = "Ensure you have an active Hevy API key from hevy.com/settings?developer" if e.code in (401, 403) else None
        return {"status": "error", "latency_ms": None, "message": f"HTTP {e.code}: {e.reason}", "hint": hint}
    except Exception as e:
        return {"status": "error", "latency_ms": None, "message": str(e), "hint": "Check internet connectivity."}

def _check_gemini(config_module) -> Dict[str, Any]:
    key = getattr(config_module, "GEMINI_API_KEY", "")
    model = getattr(config_module, "AI_MODEL", "gemini-3.5-flash-lite")
    if not key:
        return {"status": "unconfigured", "latency_ms": None, "message": "Gemini API key not configured.", "hint": "Smart Mood DJ local fallback is active."}

    start = time.monotonic()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}?key={key}"
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=6.0) as resp:
            latency = round((time.monotonic() - start) * 1000)
            data = json.loads(resp.read().decode("utf-8"))
            display_name = data.get("displayName", model)
            return {
                "status": "ok",
                "latency_ms": latency,
                "message": f"Ready ({display_name})",
                "hint": None,
            }
    except urllib.error.HTTPError as e:
        hint = "Verify Gemini API key from aistudio.google.com" if e.code in (400, 403) else None
        return {"status": "error", "latency_ms": None, "message": f"HTTP {e.code}: {e.reason}", "hint": hint}
    except Exception as e:
        return {"status": "error", "latency_ms": None, "message": str(e), "hint": "Check internet connectivity."}

def _check_audiomuse(config_module) -> Dict[str, Any]:
    enabled = getattr(config_module, "AUDIOMUSE_ENABLED", False)
    url = getattr(config_module, "AUDIOMUSE_URL", "").rstrip("/")
    token = getattr(config_module, "AUDIOMUSE_TOKEN", "")

    if not enabled:
        return {
            "status": "unconfigured",
            "latency_ms": None,
            "message": "AudioMuse-AI optional sonic provider is disabled.",
            "hint": "Set AUDIOMUSE_ENABLED=true in credentials.env to activate.",
        }

    try:
        from dj.audiomuse_client import check_audiomuse_health
        return check_audiomuse_health(base_url=url, token=token)
    except Exception as e:
        return {
            "status": "error",
            "latency_ms": None,
            "message": str(e),
            "hint": "AudioMuse-AI health check failed.",
        }

def _check_database(db_path: Optional[str]) -> Dict[str, Any]:
    if not db_path or not os.path.exists(db_path):
        return {"status": "unconfigured", "latency_ms": None, "message": "Library database not initialized.", "hint": "Sync your Plex library in Setup."}

    start = time.monotonic()
    try:
        conn = sqlite3.connect(db_path, timeout=3.0)
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM tracks")
        total_tracks = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM tracks WHERE has_sonic = 1")
        sonic_tracks = cursor.fetchone()[0]
        conn.close()

        latency = round((time.monotonic() - start) * 1000)
        db_size_mb = round(os.path.getsize(db_path) / (1024 * 1024), 2)
        coverage = round((sonic_tracks / total_tracks * 100), 1) if total_tracks > 0 else 0.0

        return {
            "status": "ok",
            "latency_ms": latency,
            "message": f"{total_tracks:,} tracks ({coverage}% sonic)",
            "hint": f"{db_size_mb} MB · {db_path}",
        }
    except Exception as e:
        return {"status": "error", "latency_ms": None, "message": str(e), "hint": None}
