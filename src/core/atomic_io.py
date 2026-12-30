"""
src/core/atomic_io.py
Shared atomic file-write helpers using sibling temporary files + os.replace().
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any


def atomic_write_text(path: str | Path, text: str, mode: int = 0o644) -> None:
    """Atomically writes UTF-8 text via a sibling temp file and os.replace()."""
    target = Path(path).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(
        dir=str(target.parent),
        prefix=f".{target.name}.",
        suffix=".tmp",
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, str(target))
    except Exception:
        if os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        raise


def atomic_write_json(path: str | Path, payload: Any, indent: int = 2, mode: int = 0o644) -> None:
    """Atomically serializes JSON payload via atomic_write_text()."""
    text = json.dumps(payload, indent=indent, ensure_ascii=False)
    atomic_write_text(path, text, mode=mode)
