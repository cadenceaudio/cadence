"""Pool of persistent warm CLI worker processes for fast web API dispatch."""
from __future__ import annotations

import atexit
import itertools
import json
import os
import queue
import subprocess
import sys
import threading
from typing import Any, Dict, List, Optional

import config
from core import test_env

_WORKER_SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "warm_worker.py")
_MAX_WORKERS = 3
_REQ_IDS = itertools.count(1)


def is_enabled() -> bool:
    """Enabled in live server runs; in unit tests opt in with CADENCE_ENABLE_WARM_WORKERS=1."""
    flag = os.environ.get("CADENCE_ENABLE_WARM_WORKERS", "").strip().lower()
    if flag in ("0", "false", "no"):
        return False
    if flag in ("1", "true", "yes"):
        return True
    return not test_env.is_test_env()


class _WarmWorker:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc = subprocess.Popen(
            [sys.executable, _WORKER_SCRIPT],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
            cwd=config.PROJECT_DIR,
        )
        self.alive = True

    def _read_line(self, timeout: float) -> Optional[str]:
        res_q: "queue.Queue[Optional[str]]" = queue.Queue(maxsize=1)

        def _reader() -> None:
            try:
                res_q.put(self._proc.stdout.readline() if self._proc.stdout else "")
            except Exception:
                res_q.put("")

        t = threading.Thread(target=_reader, daemon=True)
        t.start()
        try:
            return res_q.get(timeout=timeout)
        except queue.Empty:
            return None

    def call(self, argv: List[str], timeout: float) -> Optional[Dict[str, Any]]:
        with self._lock:
            if not self.alive or self._proc.poll() is not None or not self._proc.stdin:
                self.alive = False
                return None
            req_id = next(_REQ_IDS)
            frame = json.dumps({"id": req_id, "argv": argv}, separators=(",", ":")) + "\n"
            try:
                self._proc.stdin.write(frame)
                self._proc.stdin.flush()
            except OSError:
                self.close()
                return None

            raw = self._read_line(float(timeout))
            if raw is None:
                # Timed out: terminate this worker cleanly rather than falling behind on protocol sync
                self.close()
                return {"success": False, "error": f"Timed out after {timeout}s"}
            if not raw:
                self.close()
                return None
            try:
                msg = json.loads(raw)
            except ValueError:
                self.close()
                return None
            if msg.get("id") != req_id:
                self.close()
                return None
            if msg.get("stale_config"):
                self.close()
                return None
            if not msg.get("ok"):
                return {"success": False, "error": msg.get("error") or "Worker error"}
            return msg.get("data")

    def close(self) -> None:
        self.alive = False
        proc = self._proc
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=1.5)
            except Exception:
                try:
                    proc.kill()
                    proc.wait(timeout=1.0)
                except Exception:
                    pass
        for pipe in (proc.stdin, proc.stdout):
            if pipe:
                try:
                    pipe.close()
                except Exception:
                    pass


class _WorkerPool:
    def __init__(self, max_workers: int = _MAX_WORKERS) -> None:
        self._max = max_workers
        self._lock = threading.Lock()
        self._idle: List[_WarmWorker] = []
        self._count = 0
        self._closed = False

    def run(self, argv: List[str], timeout: float) -> Optional[Dict[str, Any]]:
        if not is_enabled():
            return None
        for attempt in range(2):
            worker = self._checkout()
            if worker is None:
                return None
            reusable = True
            try:
                res = worker.call(argv, timeout)
                if res is None:
                    reusable = False
                    if attempt == 0:
                        continue  # retry once if worker hit stale_config or died cleanly
                return res
            finally:
                self._checkin(worker, reusable and worker.alive)
        return None

    def _checkout(self) -> Optional[_WarmWorker]:
        with self._lock:
            if self._closed:
                return None
            while self._idle:
                w = self._idle.pop()
                if w.alive and w._proc.poll() is None:
                    return w
                self._count = max(0, self._count - 1)
                w.close()
            if self._count >= self._max:
                return None
            self._count += 1
        try:
            return _WarmWorker()
        except Exception:
            with self._lock:
                self._count = max(0, self._count - 1)
            return None

    def _checkin(self, worker: _WarmWorker, keep: bool) -> None:
        if keep:
            with self._lock:
                if not self._closed and len(self._idle) < self._max:
                    self._idle.append(worker)
                    return
        worker.close()
        with self._lock:
            self._count = max(0, self._count - 1)

    def shutdown(self) -> None:
        with self._lock:
            self._closed = True
            workers = list(self._idle)
            self._idle.clear()
            self._count = 0
        for w in workers:
            w.close()


_POOL = _WorkerPool()
atexit.register(_POOL.shutdown)


def run_warm(argv: List[str], timeout: float) -> Optional[Dict[str, Any]]:
    """Attempts to run argv on a pre-warmed worker; returns None if unavailable or saturated."""
    return _POOL.run(argv, timeout)


def shutdown_pool() -> None:
    _POOL.shutdown()
