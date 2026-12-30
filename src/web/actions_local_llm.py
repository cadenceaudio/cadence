"""Allowlisted web actions for Local-LLM-only features (kept separate from actions.py)."""
from __future__ import annotations


def build_local_llm_actions(_text, _int):
    return {
        "nl_search": (
            "write",
            lambda p: ["--nl-search=" + _text(p, "query", 240), "--nl-limit=" + str(_int(p, "limit", 1, 100, 40))],
            30,
        ),
        "refine_staged": (
            "write",
            lambda p: ["--refine-staged=" + _text(p, "instruction", 400)]
            + (["--refine-seam-index=" + str(_int(p, "seam_index", 0, 500))] if p.get("seam_index") is not None else []),
            45,
        ),
        "undo_refine_staged": ("write", lambda p: ["--undo-refine-staged"], 15),
        "weekly_digest": (
            "write",
            lambda p: ["--weekly-digest", "--digest-days=" + str(_int(p, "days", 1, 30, 7))]
            + (["--force-digest"] if p.get("force") else []),
            45,
        ),
    }
