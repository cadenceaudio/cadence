"""
Atomic, locked environment file operations for Cadence.
Zero third-party dependencies: uses standard library fcntl, tempfile, os, re.
"""
import fcntl
import os
import re
import tempfile
from typing import List


def write_env_file_locked(key: str, clean_val: str, candidates: List[str], default_target: str) -> None:
    """Writes key=clean_val into existing candidate env files (or default_target)
    under an exclusive flock using atomic tempfile + os.replace."""
    existing_targets = [p for p in candidates if os.path.exists(p)]
    if not existing_targets:
        existing_targets = [default_target]

    pattern = rf'^{re.escape(key)}=.*$'
    comment_pattern = rf'^#\s*{re.escape(key)}=.*$'

    for target_env in existing_targets:
        tdir = os.path.dirname(os.path.abspath(target_env))
        os.makedirs(tdir, exist_ok=True)
        lock_path = os.path.join(tdir, f".{os.path.basename(target_env)}.lock")

        with open(lock_path, "w") as lock_file:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            try:
                content = ""
                if os.path.exists(target_env):
                    with open(target_env, "r", encoding="utf-8") as f:
                        content = f.read()

                if re.search(pattern, content, flags=re.MULTILINE):
                    new_content = re.sub(pattern, f'{key}={clean_val}', content, flags=re.MULTILINE)
                elif re.search(comment_pattern, content, flags=re.MULTILINE):
                    new_content = re.sub(comment_pattern, f'{key}={clean_val}', content, flags=re.MULTILINE, count=1)
                else:
                    new_content = (content.rstrip() + f"\n{key}={clean_val}\n") if content.strip() else f"{key}={clean_val}\n"

                fd, tmp_path = tempfile.mkstemp(dir=tdir, prefix=f".{os.path.basename(target_env)}.tmp", text=True)
                with os.fdopen(fd, "w", encoding="utf-8") as tf:
                    tf.write(new_content)
                os.replace(tmp_path, target_env)
            finally:
                try:
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
                except Exception:
                    pass
