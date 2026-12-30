"""Server-side 24/7 background scheduler for Cadence Host Mode and headless --daemon.

Owns periodic Daily Cadence checks (which also piggyback Picks auto-publish,
play-ledger auto-sync, and scrobble health) plus optional Hevy auto-curate checks,
and publishes companion SSE events whenever a shift/playlist completes.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import threading
import time
from typing import Any, Callable, Dict, Optional

import config
from web import companion_events, mdns_advertiser, settings

logger = logging.getLogger("cadence.daemon_scheduler")

PULSE_INTERVAL_S = 60.0
HEVY_INTERVAL_S = 900.0
BACKUP_INTERVAL_S = 21600.0  # 6 hours
CMD_TIMEOUT_S = 300.0
PULSE_EVENT_ACTIONS = frozenset({
    "generated",
    "pushed",
    "staged",
    "auto_pushed",
    "generated_and_pushed",
    "pushed_pending",
    "pushed_pending_staged",
    "staged_awaiting_review",
    "queued_offline_push",
})
PUSHED_ACTIONS = frozenset({
    "pushed",
    "auto_pushed",
    "generated_and_pushed",
    "pushed_pending",
    "pushed_pending_staged",
})


class HostScheduler:
    """Single-flight background scheduler running inside the Cadence Host process."""

    def __init__(
        self,
        runner: Optional[Callable[[list, float], Dict[str, Any]]] = None,
        pulse_interval_s: float = PULSE_INTERVAL_S,
        hevy_interval_s: float = HEVY_INTERVAL_S,
    ) -> None:
        self._runner = runner or self._run_cli_json
        self._pulse_interval_s = pulse_interval_s
        self._hevy_interval_s = hevy_interval_s
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._active = False
        self._last_tick_at: float = 0.0
        self._last_hevy_at: float = 0.0
        self._last_backup_at: float = 0.0
        self._last_pulse_action: str = ""
        self._last_error: str = ""

    @staticmethod
    def _run_cli_json(argv: list, timeout: float) -> Dict[str, Any]:
        cli_path = os.path.join(config.PROJECT_DIR, "cli_actions.py")
        proc = subprocess.run(
            [sys.executable, cli_path] + list(argv),
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=config.PROJECT_DIR,
            check=False,
        )
        for line in reversed((proc.stdout or "").splitlines()):
            line = line.strip()
            if line.startswith("{"):
                try:
                    return json.loads(line)
                except ValueError:
                    break
        return {"success": False, "error": f"CLI exit {proc.returncode}"}

    def start(self) -> None:
        with self._lock:
            if self._active:
                return
            self._stop.clear()
            self._active = True
            self._thread = threading.Thread(target=self._loop, name="cadence-host-scheduler", daemon=True)
            self._thread.start()
        mdns_advertiser.advertiser.start()

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            self._active = False
        mdns_advertiser.advertiser.stop()

    def status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "active": self._active,
                "last_tick_at": self._last_tick_at,
                "last_pulse_action": self._last_pulse_action,
                "last_error": self._last_error,
            }

    def tick_once(self, now: Optional[float] = None) -> Dict[str, Any]:
        """Executes one scheduler tick (pulse check + periodic Hevy check)."""
        now_ts = now if now is not None else time.time()
        res: Dict[str, Any] = {}
        try:
            res = self._runner(["--daily-pulse-check"], CMD_TIMEOUT_S)
            action = str(res.get("action") or "")
            with self._lock:
                self._last_tick_at = now_ts
                self._last_pulse_action = action
                self._last_error = "" if res.get("success", True) else str(res.get("error") or "")

            if action in PULSE_EVENT_ACTIONS:
                companion_events.publish(
                    "pulse_generated",
                    {
                        "action": action,
                        "title": str(res.get("title") or res.get("playlist_title") or "Daily Cadence"),
                        "track_count": int(res.get("track_count") or 0),
                        "destinations": res.get("destinations") or [],
                        "pushed": action in PUSHED_ACTIONS or bool(res.get("pushed")),
                    },
                )
        except Exception as exc:
            logger.debug("HostScheduler pulse tick failed: %s", exc)
            with self._lock:
                self._last_tick_at = now_ts
                self._last_error = str(exc)

        if now_ts - self._last_hevy_at >= self._hevy_interval_s:
            self._last_hevy_at = now_ts
            self._maybe_check_hevy()

        if now_ts - self._last_backup_at >= BACKUP_INTERVAL_S:
            self._last_backup_at = now_ts
            self._maybe_check_backup()

        return res

    def _maybe_check_backup(self) -> None:
        try:
            self._runner(["--backup-daily-check"], 60.0)
        except Exception as exc:
            logger.debug("HostScheduler backup check failed: %s", exc)

    def _maybe_check_hevy(self) -> None:
        if str(config.get_config("HEVY_AUTO_CURATE", "false")).strip().lower() not in ("true", "1", "yes"):
            return
        if not config.get_config("HEVY_API_KEY", ""):
            return
        try:
            res = self._runner(["--auto-sync-hevy-playlists"], CMD_TIMEOUT_S)
            total = int(res.get("created_count") or 0) + int(res.get("updated_count") or 0)
            if total > 0:
                companion_events.publish("hevy_curated", {"count": total})
        except Exception as exc:
            logger.debug("HostScheduler Hevy check failed: %s", exc)

    def _loop(self) -> None:
        # Initial settle delay so server binds and becomes reachable immediately
        if self._stop.wait(10.0):
            return
        while not self._stop.is_set():
            cfg = settings.load()
            if cfg.get("host_mode") or os.environ.get("CADENCE_DAEMON_MODE") == "1":
                self.tick_once()
            if self._stop.wait(self._pulse_interval_s):
                break
