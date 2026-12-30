"""CLI handlers for Local-LLM-only interactive features (Ask My Library & Staged Refine)."""
from __future__ import annotations

from commands.cli_common import emit_json
from dj import nl_library_search, staged_refine, weekly_digest


def run_nl_search(args) -> bool:
    limit = int(getattr(args, "nl_limit", 40) or 40)
    emit_json(nl_library_search.search_library_nl(args.nl_search, limit=limit))
    return True


def run_refine_staged(args) -> bool:
    seam = getattr(args, "refine_seam_index", None)
    emit_json(staged_refine.refine_staged_playlist(args.refine_staged, seam_index=seam))
    return True


def run_undo_refine_staged(_args) -> bool:
    emit_json(staged_refine.undo_last_refinement())
    return True


def run_weekly_digest(args) -> bool:
    days = int(getattr(args, "digest_days", 7) or 7)
    force = bool(getattr(args, "force_digest", False))
    emit_json(weekly_digest.generate_weekly_digest(days=days, force=force))
    return True
