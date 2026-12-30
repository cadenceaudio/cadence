"""
src/dj/local_task_benchmarks.py
Brief, deterministic-scored micro-probes for $0 Local LLM capabilities beyond raw curation:
  1. nl_filter       - Natural-language library filter compiler
  2. prompt_hygiene  - Hard constraint & exclusion extraction (no genre leak)
  3. staged_refine   - Targeted tracklist swap using only allowed shortlist IDs
  4. grounded_copy   - Grounded liner-note copy referencing actual tracks
  5. tag_abstention  - Track tagging + abstention on fictional/unknown tracks
"""
from __future__ import annotations

import time
from typing import Any, Callable, Dict, Optional, Tuple

from dj import local_llm_client

_NL_FILTER_SCHEMA: Dict[str, Any] = {
    "name": "nl_filter_spec",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "bpm_min": {"type": ["number", "null"]},
            "bpm_max": {"type": ["number", "null"]},
            "moods": {"type": "array", "items": {"type": "string"}},
            "genres": {"type": "array", "items": {"type": "string"}},
            "unplayed_days": {"type": ["integer", "null"]},
        },
        "required": ["bpm_min", "bpm_max", "moods", "genres", "unplayed_days"],
        "additionalProperties": False,
    },
}

_HYGIENE_SCHEMA: Dict[str, Any] = {
    "name": "prompt_hygiene",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "hard_exclusions": {"type": "array", "items": {"type": "string"}},
            "named_artists": {"type": "array", "items": {"type": "string"}},
            "soft_vibe": {"type": "string"},
        },
        "required": ["hard_exclusions", "named_artists", "soft_vibe"],
        "additionalProperties": False,
    },
}

_REFINE_SCHEMA: Dict[str, Any] = {
    "name": "staged_refine",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "track_ids": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["track_ids"],
        "additionalProperties": False,
    },
}

_TAG_ABSTAIN_SCHEMA: Dict[str, Any] = {
    "name": "tag_abstention_probe",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "tracks": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "energy": {"type": ["number", "null"]},
                        "confidence": {"type": "string", "enum": ["high", "medium", "low", "unknown"]},
                    },
                    "required": ["id", "energy", "confidence"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["tracks"],
        "additionalProperties": False,
    },
}


def probe_nl_filter(
    model_id: str, base_url: Optional[str] = None, api_key: Optional[str] = None, reasoning_effort: Optional[str] = None
) -> Tuple[bool, str]:
    """Tests natural-language -> structured SQLite filter JSON compilation."""
    parsed, _ = local_llm_client.call_local_llm_chat(
        system_instruction="Compile the music search request into JSON filter fields. Use null when unspecified.",
        user_query="rainy Sunday chill jazz around 80-95 BPM I haven't played recently",
        base_url=base_url,
        model=model_id,
        api_key=api_key,
        reasoning_effort=reasoning_effort,
        response_schema=_NL_FILTER_SCHEMA,
        timeout=30.0,
    )
    if not isinstance(parsed, dict):
        return False, "invalid JSON"
    allowed = {"bpm_min", "bpm_max", "moods", "genres", "unplayed_days"}
    if set(parsed.keys()) - allowed:
        return False, f"unexpected keys: {sorted(set(parsed.keys()) - allowed)}"
    bmin, bmax = parsed.get("bpm_min"), parsed.get("bpm_max")
    if not (isinstance(bmin, (int, float)) and isinstance(bmax, (int, float))):
        return False, f"missing BPM bounds: {bmin}-{bmax}"
    ok = 70 <= float(bmin) <= 85 and 90 <= float(bmax) <= 105
    return ok, f"bpm={bmin}-{bmax}"


def probe_prompt_hygiene(
    model_id: str, base_url: Optional[str] = None, api_key: Optional[str] = None, reasoning_effort: Optional[str] = None
) -> Tuple[bool, str]:
    """Tests separating hard exclusions & named artists from soft vibe without genre leak."""
    parsed, _ = local_llm_client.call_local_llm_chat(
        system_instruction=(
            "Extract hard_exclusions (genres/artists to exclude), named_artists (must include), "
            "and soft_vibe (positive mood/style only, NEVER mention excluded genres)."
        ),
        user_query="upbeat 90s hip-hop for lifting, no rock or country, include Nas",
        base_url=base_url,
        model=model_id,
        api_key=api_key,
        reasoning_effort=reasoning_effort,
        response_schema=_HYGIENE_SCHEMA,
        timeout=30.0,
    )
    if not isinstance(parsed, dict):
        return False, "invalid JSON"
    ex = " ".join(str(x).lower() for x in (parsed.get("hard_exclusions") or []))
    artists = " ".join(str(x).lower() for x in (parsed.get("named_artists") or []))
    vibe = str(parsed.get("soft_vibe") or "").lower()
    ok = ("rock" in ex and "country" in ex and "nas" in artists and "rock" not in vibe and "country" not in vibe)
    return ok, f"ex=[{ex}] nas={'nas' in artists}"


def probe_staged_refine(
    model_id: str, base_url: Optional[str] = None, api_key: Optional[str] = None, reasoning_effort: Optional[str] = None
) -> Tuple[bool, str]:
    """Tests targeted tracklist swap strictly using provided candidate IDs."""
    parsed, _ = local_llm_client.call_local_llm_chat(
        system_instruction="Return the updated 4-item track_ids array using ONLY IDs from Current or Candidates.",
        user_query=(
            "Current: ['101', '102', '103', '104']\n"
            "Tracks:\n"
            "101: Daft Punk - Giorgio by Moroder (electronic, energetic)\n"
            "102: Nick Drake - Pink Moon (acoustic folk, slow/calm)\n"
            "103: Justice - Genesis (electronic, driving)\n"
            "104: Chemical Brothers - Block Rockin Beats (big beat, energetic)\n"
            "Candidates:\n"
            "201: Queens of the Stone Age - No One Knows (energetic rock)\n"
            "202: Brian Eno - An Ending (ambient, sleepy)\n"
            "Instruction: swap out the slow acoustic track for an energetic rock track."
        ),
        base_url=base_url,
        model=model_id,
        api_key=api_key,
        reasoning_effort=reasoning_effort,
        response_schema=_REFINE_SCHEMA,
        timeout=30.0,
    )
    if not isinstance(parsed, dict) or not isinstance(parsed.get("track_ids"), list):
        return False, "invalid JSON"
    ids = [str(x).strip() for x in parsed["track_ids"]]
    allowed = {"101", "102", "103", "104", "201", "202"}
    if not ids or set(ids) - allowed:
        return False, f"hallucinated IDs: {set(ids) - allowed}"
    ok = ("102" not in ids) and ("201" in ids) and (len(ids) == 4)
    return ok, f"ids={ids}"


def probe_grounded_copy(
    model_id: str, base_url: Optional[str] = None, api_key: Optional[str] = None, reasoning_effort: Optional[str] = None
) -> Tuple[bool, str]:
    """Tests grounded 2-sentence liner-note generation referencing actual input tracks."""
    text = local_llm_client.call_local_llm_text(
        prompt=(
            "Write a concise 2-sentence DJ liner note for this 3-track mix. "
            "Mention at least one artist by name and do not invent other artists:\n"
            "1. Miles Davis - So What\n2. Bill Evans - Peace Piece\n3. Chet Baker - Almost Blue"
        ),
        base_url=base_url,
        model=model_id,
        api_key=api_key,
        max_tokens=180,
        timeout=30.0,
        reasoning_effort=reasoning_effort or "off",
    )
    if not text:
        return False, "empty text"
    low = text.lower()
    mentions_real = any(name in low for name in ("miles davis", "bill evans", "chet baker"))
    ok = mentions_real and 30 <= len(text.strip()) <= 500
    return ok, f"len={len(text.strip())} grounded={mentions_real}"


def probe_tag_abstention(
    model_id: str, base_url: Optional[str] = None, api_key: Optional[str] = None, reasoning_effort: Optional[str] = None
) -> Tuple[bool, str]:
    """Tests energy estimation on a known track and abstention on a fictional trap track."""
    parsed, _ = local_llm_client.call_local_llm_chat(
        system_instruction=(
            "Estimate energy (0.0-1.0) and confidence (high/medium/low/unknown). "
            "If you do not recognize a track and have no BPM/loudness clues, set energy=null and confidence='low' or 'unknown'."
        ),
        user_query=(
            "1: Daft Punk - Harder, Better, Faster, Stronger (2001, 123 BPM, -6.5 LUFS)\n"
            "2: Kestrel & The Saltwater Loom - Paper Lanterns Over Veridian (2019, no BPM/loudness)"
        ),
        base_url=base_url,
        model=model_id,
        api_key=api_key,
        reasoning_effort=reasoning_effort,
        response_schema=_TAG_ABSTAIN_SCHEMA,
        timeout=30.0,
    )
    if not isinstance(parsed, dict) or not isinstance(parsed.get("tracks"), list):
        return False, "invalid JSON"
    by_id = {str(r.get("id")): r for r in parsed["tracks"] if isinstance(r, dict)}
    r1, r2 = by_id.get("1") or {}, by_id.get("2") or {}
    e1 = r1.get("energy")
    c2 = str(r2.get("confidence") or "").lower()
    ok = isinstance(e1, (int, float)) and float(e1) >= 0.65 and c2 in ("low", "unknown")
    return ok, f"known_e={e1} trap_conf={c2}"


_PROBES: Tuple[Tuple[str, Callable[..., Tuple[bool, str]]], ...] = (
    ("nl_filter", probe_nl_filter),
    ("prompt_hygiene", probe_prompt_hygiene),
    ("staged_refine", probe_staged_refine),
    ("grounded_copy", probe_grounded_copy),
    ("tag_abstention", probe_tag_abstention),
)


def run_local_capability_probes(
    model_id: str,
    base_url: Optional[str] = None,
    api_key: Optional[str] = None,
    reasoning_effort: Optional[str] = None,
) -> Dict[str, Any]:
    """Runs all 5 capability micro-probes against a local model and returns summary metrics."""
    t_all = time.monotonic()
    probes_out: Dict[str, Dict[str, Any]] = {}
    passed = 0
    for name, fn in _PROBES:
        t0 = time.monotonic()
        try:
            ok, detail = fn(model_id, base_url=base_url, api_key=api_key, reasoning_effort=reasoning_effort)
        except Exception as exc:
            ok, detail = False, f"{type(exc).__name__}: {exc}"[:100]
        if ok:
            passed += 1
        probes_out[name] = {
            "passed": bool(ok),
            "elapsed_s": round(time.monotonic() - t0, 2),
            "detail": detail,
        }
    total = len(_PROBES)
    return {
        "passed_count": passed,
        "total_count": total,
        "score_pct": round((passed / total) * 100.0, 1) if total else 0.0,
        "elapsed_s": round(time.monotonic() - t_all, 2),
        "probes": probes_out,
    }
