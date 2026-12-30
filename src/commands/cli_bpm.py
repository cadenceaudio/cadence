"""CLI handlers for --hydrate-bpm and --bpm-status."""
from commands.cli_common import emit_json
import library_bpm


def run_hydrate_bpm(args):
    try:
        res = library_bpm.hydrate_all(
            force_full=bool(getattr(args, "force_full_sync", False)),
            deezer_budget_s=float(getattr(args, "deezer_budget_seconds", 0.0) or 0.0),
        )
        emit_json(res)
    except Exception as exc:
        emit_json({"success": False, "error": str(exc)})
    return True


def run_bpm_status(args):
    try:
        emit_json({"success": True, **library_bpm.coverage()})
    except Exception as exc:
        emit_json({"success": False, "error": str(exc)})
    return True
