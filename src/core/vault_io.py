"""Small helpers for the credential vault: secret-key classification, file lock, atomic write."""
import fcntl
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

SECRET_KEY_NAMES = frozenset({
    "PLEX_TOKEN", "NAVIDROME_PASSWORD", "JELLYFIN_API_KEY", "AUDIOMUSE_TOKEN",
    "LASTFM_API_KEY", "LISTENBRAINZ_USER_TOKEN", "LISTENBRAINZ_BACKUP_TOKEN", "GEMINI_API_KEY", "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY", "HEVY_API_KEY", "OURA_API_TOKEN", "OURA_CLIENT_SECRET",
    "WHOOP_API_TOKEN", "WHOOP_ACCESS_TOKEN", "WHOOP_OAUTH_ACCESS_TOKEN",
    "WHOOP_REFRESH_TOKEN", "WHOOP_CLIENT_SECRET",
})
_SECRET_SUFFIXES = ("_KEY", "_TOKEN", "_SECRET", "_PASSWORD")


def is_secret_key(key: str) -> bool:
    """Mirror of Swift StorageManager.isSecretKey: secrets never go to plaintext files."""
    upper = str(key).upper()
    return upper in SECRET_KEY_NAMES or upper.endswith(_SECRET_SUFFIXES)


@contextmanager
def exclusive_lock(target: Path):
    """Cross-process flock on `<target>.lock` (created next to the target)."""
    lock_path = target.parent / (target.name + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "a") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def atomic_write_private(target: Path, text: str) -> None:
    """Unique temp file in the same dir, 0600, then os.replace."""
    fd, tmp_name = tempfile.mkstemp(dir=str(target.parent), prefix=".vault.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tf:
            tf.write(text)
        os.chmod(tmp, 0o600)
        os.replace(tmp, target)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
