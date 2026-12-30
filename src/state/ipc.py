from __future__ import annotations
import json
import sys
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Dict, Optional

IPC_VERSION = "2.0"

@contextmanager
def run_ipc_command(command_name: str):
    """
    Guarantees clean, uncorrupted JSON IPC communication between Python and Swift.
    Redirects incidental print() and stderr calls during command execution,
    reserving real stdout exclusively for emitting the final IPCEnvelope.
    """
    real_stdout = sys.stdout
    sys.stdout = sys.stderr
    try:
        def emitter(data: Any):
            _emit_envelope(real_stdout, command_name, "ok", data=data)
        yield emitter
    except Exception as exc:
        _emit_envelope(
            real_stdout,
            command_name,
            "error",
            error={"type": type(exc).__name__, "message": str(exc)},
        )
        sys.exit(1)
    finally:
        sys.stdout = real_stdout

def _emit_envelope(
    stream,
    command: str,
    status: str,
    data: Any = None,
    error: Optional[Dict[str, str]] = None,
):
    envelope = {
        "ipc_version": IPC_VERSION,
        "command": command,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "data": data,
        "error": error,
    }
    stream.write(json.dumps(envelope, ensure_ascii=False) + "\n")
    stream.flush()
