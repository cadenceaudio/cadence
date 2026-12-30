"""Runs cli_actions.py as a subprocess (same IPC the Mac app uses) and tracks long jobs."""
import json
import os
import subprocess
import sys
import threading
import time
import uuid

import config
import ipc_worker
from web import alerts, progress, publish_audit, read_cache, warm_pool

CLI = os.path.join(config.PROJECT_DIR, "cli_actions.py")
_state_lock = threading.Lock()
_jobs = {}
_active = None  # id of the running long job


def _try_fast_playback_dispatch(argv):
    """Runs allowlisted high-frequency playback/rating calls in-process to avoid cold Python spawn lag."""
    if not argv:
        return None
    if argv == ["--now-playing"]:
        return ipc_worker.dispatch_request("now_playing", {})
    if argv[0].startswith("--playback-control="):
        params = {"command": argv[0].split("=", 1)[1]}
        for arg in argv[1:]:
            if arg.startswith("--control-backend="):
                params["backend"] = arg.split("=", 1)[1]
            elif arg.startswith("--control-target="):
                params["target"] = arg.split("=", 1)[1]
            elif arg.startswith("--control-volume="):
                params["volume"] = int(arg.split("=", 1)[1])
            elif arg.startswith("--control-offset-ms="):
                params["offset_ms"] = int(arg.split("=", 1)[1])
        return ipc_worker.dispatch_request("playback_control", params)
    if argv[0] == "--rate-track" and len(argv) >= 3:
        scale = "auto"
        for arg in argv[3:]:
            if arg.startswith("--rating-scale="):
                scale = arg.split("=", 1)[1]
        return ipc_worker.dispatch_request("rate_track", {"rating_key": argv[1], "rating": argv[2], "scale": scale})
    return None


def run_cli(argv, timeout):
    """Returns the parsed JSON envelope. communicate() drains stdout and stderr (64 KB pipe rule)."""
    try:
        fast = _try_fast_playback_dispatch(argv)
        if fast is not None:
            return fast
        warm = warm_pool.run_warm(argv, timeout)
        if warm is not None:
            return warm
    except Exception:
        pass
    try:
        proc = subprocess.run([sys.executable, CLI] + argv, capture_output=True, text=True,
                              timeout=timeout, cwd=config.PROJECT_DIR)
    except subprocess.TimeoutExpired:
        return {"success": False, "error": f"Timed out after {timeout}s"}
    out = (proc.stdout or "").strip()
    for line in reversed(out.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                break
    err = (proc.stderr or "").strip().splitlines()[-1:] or ["no output"]
    return {"success": False, "error": f"Internal CLI Fault (exit {proc.returncode}): {err[0][:300]}"}


def run_cli_streaming(argv, timeout, on_line):
    """Like run_cli, but passes each stderr line to on_line. Both pipes are drained to EOF by threads."""
    proc = subprocess.Popen([sys.executable, CLI] + argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, cwd=config.PROJECT_DIR)
    out, errs = [], []

    def read_out():
        out.append(proc.stdout.read())

    def read_err():
        for line in proc.stderr:
            errs.append(line)
            del errs[:-20]
            try:
                on_line(line)
            except Exception:
                pass

    threads = [threading.Thread(target=read_out, daemon=True), threading.Thread(target=read_err, daemon=True)]
    [t.start() for t in threads]
    try:
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            [t.join(2) for t in threads]
            return {"success": False, "error": f"Timed out after {timeout}s"}
        [t.join(5) for t in threads]
    finally:
        for pipe in (proc.stdout, proc.stderr):
            if pipe:
                try:
                    pipe.close()
                except Exception:
                    pass
    for line in reversed("".join(out).strip().splitlines()):
        if line.strip().startswith("{"):
            try:
                return json.loads(line.strip())
            except ValueError:
                break
    tail = (errs[-1].strip() if errs else "no output")[:300]
    return {"success": False, "error": f"Internal CLI Fault (exit {proc.returncode}): {tail}"}


def busy():
    with _state_lock:
        return _active


def start_job(name, argv, timeout, actor=None, params=None):
    """Returns (job, None) or (None, active_job_id) when another long job is running."""
    global _active
    now = time.time()
    with _state_lock:
        if _active:
            return None, _active
        jid = uuid.uuid4().hex[:12]
        history = [{"phase": "Starting", "message": "", "time": now}]
        job = {"id": jid, "action": name, "status": "running", "started": now,
               "finished": None, "result": None,
               "progress": {"phase": "Starting", "message": "", "pct": None, "history": list(history)}}
        _jobs[jid] = job
        _active = jid
        for old in sorted(_jobs.values(), key=lambda j: j["started"])[:-30]:
            if old["status"] != "running":
                _jobs.pop(old["id"], None)

    def work():
        global _active
        try:
            def on_line(line):
                parsed = progress.parse_line(line, job["progress"]["phase"])
                if parsed:
                    phase, msg = parsed
                    with _state_lock:
                        if not history or history[-1]["phase"] != phase:
                            history.append({"phase": phase, "message": msg, "time": time.time()})
                            if len(history) > 20:
                                history.pop(0)
                        job["progress"]["phase"] = phase
                        job["progress"]["message"] = msg
                        job["progress"]["history"] = list(history)
            result = run_cli_streaming(argv, timeout, on_line)
            read_cache.invalidate(name)
        except Exception as exc:  # surfaced as a fault, never masked
            result = {"success": False, "error": f"Internal CLI Fault: {exc}"}
        with _state_lock:
            job["result"] = result
            job["status"] = "done" if result.get("success") else "error"
            job["finished"] = time.time()
            _active = None
        if not result.get("success"):
            alerts.add("job_failed", f"{name.replace('_', ' ')} failed: {str(result.get('error', 'unknown error'))[:120]}", name)
        if name in publish_audit.AUDIT_ACTIONS:
            publish_audit.record(actor, name, params, result)

    threading.Thread(target=work, daemon=True).start()
    return dict(job), None


def _with_live(j):
    j = dict(j, progress=dict(j["progress"]))
    if j["status"] == "running" and j["action"] == "library_sync":
        sp = progress.sync_percent()
        if sp:
            j["progress"].update(phase="Syncing library", pct=sp[0], message=sp[1])
            hist = j["progress"].get("history", [])
            if not hist or hist[-1].get("phase") != "Syncing library":
                hist = list(hist) + [{"phase": "Syncing library", "message": sp[1], "time": time.time()}]
                j["progress"]["history"] = hist
    elif j["status"] == "running" and j["action"] == "artist_graph_sync":
        gp = progress.graph_sync_progress()
        if gp:
            j["progress"].update(phase=gp[0], pct=gp[1], message=gp[2])
            hist = j["progress"].get("history", [])
            if not hist or hist[-1].get("phase") != gp[0]:
                hist = list(hist) + [{"phase": gp[0], "message": gp[2], "time": time.time()}]
                j["progress"]["history"] = hist[-20:]
    return j


def get_job(jid):
    with _state_lock:
        j = _jobs.get(jid)
        return _with_live(j) if j else None


def recent_jobs(limit=8):
    """Newest first, without results (they can be large)."""
    with _state_lock:
        rows = sorted(_jobs.values(), key=lambda x: x["started"], reverse=True)[:limit]
        out = [{k: v for k, v in _with_live(j).items() if k != "result"} | {"ok": (j["result"] or {}).get("success"),
               "error": (j["result"] or {}).get("error")} for j in rows]
    if not any(r.get("status") == "running" for r in out):
        try:
            from dj import progress as dj_progress
            act = dj_progress.read_llm_activity()
            if act and act.get("active"):
                lbl = act.get("label") or "AI Query"
                who = act.get("model") or act.get("provider") or ""
                title = f"{lbl} ({who})" if who else lbl
                out.insert(0, {
                    "id": "host-llm-activity",
                    "action": act.get("kind") or "curation",
                    "status": "running",
                    "started": float(act.get("started_at") or time.time()),
                    "progress": {
                        "phase": f"{title}: {act.get('stage_title') or 'Running'}",
                        "message": act.get("message") or "",
                        "pct": act.get("progress_pct") or 0,
                    },
                    "ok": None,
                    "error": None,
                })
        except Exception:
            pass
    return out[:limit]
