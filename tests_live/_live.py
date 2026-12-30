"""Live tier bootstrap: run Cadence's clients against your own servers, with nothing else reachable.

Opt-in only. `scripts/test_live.sh` sets CADENCE_TEST_LIVE=1. Settings come from a mode-600 env file OUTSIDE the repo
(default ~/.config/cadence-dev/live.env, see tests_live/live_env.example). The run uses the same hermetic
bootstrap as the offline suite (scrubbed environment, throwaway HOME and support dir) plus an allowlist of exactly the
hosts named in that file. Nothing is printed that identifies a server.
"""
import os
import pwd
import stat
import sys
from pathlib import Path
from urllib.parse import urlparse

_REAL_HOME = Path(pwd.getpwuid(os.getuid()).pw_dir)  # captured before the bootstrap fakes HOME
ENV_FILE = Path(os.environ.get("CADENCE_LIVE_ENV") or _REAL_HOME / ".config" / "cadence-dev" / "live.env")
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "src"), str(HERE.parent / "tests")]

VALUES = {}
AVAILABLE = False
REASON = "live tier not enabled (run scripts/test_live.sh)"


def _load():
    global AVAILABLE, REASON
    if os.environ.get("CADENCE_TEST_LIVE") != "1":
        return
    if not ENV_FILE.is_file():
        REASON = "no live env file (see tests_live/live_env.example)"
        return
    if ENV_FILE.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        REASON = "live env file must be private (chmod 600)"
        return
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, val = line.split("=", 1)
            VALUES[key.strip()] = val.strip().strip("\"'")
    hosts = {urlparse(v).hostname for k, v in VALUES.items() if k.endswith("_URL") and urlparse(v).hostname}
    os.environ["CADENCE_LIVE_ALLOW"] = ",".join(sorted(hosts))
    AVAILABLE, REASON = True, ""


_load()
import _hermetic  # noqa: E402,F401  (scrubs the environment, fakes HOME, installs the allowlisted network guard)

os.environ.update(VALUES)  # after the scrub, so only the live.env values exist


def configured(*keys):
    return all(VALUES.get(k) for k in keys)
