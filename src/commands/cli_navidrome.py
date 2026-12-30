"""Navidrome CLI commands: sync the Navidrome library into its own cache, whichever server is main."""
from commands.cli_common import emit_json
import library_bpm
import navidrome_client
import ratings_sync_auto


def run_sync_navidrome(args):
    res = navidrome_client.sync_navidrome_library(force_full=bool(getattr(args, "force_full_sync", False)))
    if isinstance(res, dict) and res.get("success"):
        try:
            res["bpm"] = library_bpm.hydrate_all(db_path=res.get("db_path"), budget_s=15.0)
        except Exception:
            pass
    emit_json(res)
    ratings_sync_auto.maybe_auto_sync()
    return True
