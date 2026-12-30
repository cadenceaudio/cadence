"""CLI handler for --hydrate-loudness (Seamless Volume Matching data)."""
import library_loudness
from commands.cli_common import emit_json


def run_hydrate_loudness(args):
    seconds = float(getattr(args, "loudness_seconds", None) or 600)
    result = library_loudness.hydrate_for(seconds)
    emit_json({"success": "error" not in result, **result})
    return True
