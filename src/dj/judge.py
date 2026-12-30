"""
src/dj/judge.py
Objective Gemini Judge for Dual A/B Shootout playlist evaluation and Hevy Routine Evolution auditing.
"""
from __future__ import annotations

import json
import re
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from config import get_config
from dj.ledger import record_llm_usage
from dj.llm_clients import GEMINI_API_BASE, _gemini_thinking_config, call_openai_chat, get_model_candidate_list
from dj.providers import provider_label


def _sample_tracks(tracks: List[Dict[str, Any]], limit: int = 12) -> str:
    lines = []
    for idx, t in enumerate(tracks[:limit], 1):
        title = t.get("title", "Unknown")
        artist = t.get("artist", "Unknown")
        genre = t.get("genre", "")
        phase = t.get("phase", "")
        meta_parts = [p for p in [genre, phase] if p]
        meta_suffix = f" ({', '.join(meta_parts)})" if meta_parts else ""
        lines.append(f"{idx}. {artist} - {title}{meta_suffix}")
    return "\n".join(lines)


def _build_deterministic_evolution_bullet(
    new_tracks: List[Dict[str, Any]],
    routine_delta: Optional[Dict[str, Any]] = None,
    previous_playlist_tracks: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Builds a concrete before/after sonic evolution sentence when LLM is offline or skipped."""
    new_genres: List[str] = []
    for t in new_tracks:
        g = str(t.get("genre") or "").split(",")[0].strip()
        if g and g not in new_genres:
            new_genres.append(g)
    new_genre_str = ", ".join(new_genres[:3]) if new_genres else "focused workout grooves"

    r_title = str((routine_delta or {}).get("routine_title") or "").lower()
    curr_muscles = str((routine_delta or {}).get("current_muscles") or "target muscle groups")
    curr_dur = int((routine_delta or {}).get("current_duration_minutes") or 45)
    added_ex = (routine_delta or {}).get("added_exercises") or []

    if previous_playlist_tracks:
        prev_artists = {str(t.get("artist") or "").strip().lower() for t in previous_playlist_tracks if t.get("artist")}
        new_artists = {str(t.get("artist") or "").strip().lower() for t in new_tracks if t.get("artist")}
        fresh_count = len(new_artists - prev_artists)
        prev_genres: List[str] = []
        for t in previous_playlist_tracks:
            g = str(t.get("genre") or "").split(",")[0].strip()
            if g and g not in prev_genres:
                prev_genres.append(g)
        prev_genre_str = ", ".join(prev_genres[:2]) if prev_genres else "the previous rotation"

        if "deload" in r_title:
            return (
                f"Retires {prev_genre_str} tracks in favor of {new_genre_str} ({fresh_count} fresh artists), "
                f"dialing in steady, controlled cadence without jarring tempo spikes for your {curr_dur}m deload protocol."
            )
        if added_ex:
            ex_str = ", ".join(added_ex[:2])
            return (
                f"Shifts from {prev_genre_str} into {new_genre_str} with {fresh_count} fresh artist selections, "
                f"extending peak working-set momentum to support {ex_str} across {curr_dur}m."
            )
        return (
            f"Refreshes {prev_genre_str} with {new_genre_str} ({fresh_count} new artists vs previous playlist), "
            f"aligning the {curr_dur}m energy arc with {curr_muscles}."
        )

    if "deload" in r_title:
        return (
            f"Tailors a controlled {curr_dur}m {new_genre_str} progression for deload recovery, "
            f"maintaining steady eccentric pacing across {curr_muscles} without premature cooldown drops."
        )
    return (
        f"Shapes a cohesive {curr_dur}m {new_genre_str} arc tailored to {curr_muscles}, "
        f"sustaining working-set drive from warm-up ignition through final sets."
    )


def _judge_text(provider: str, key: str, prompt: str, max_tokens: int) -> Optional[str]:
    """Free-text completion from a non-Gemini judge (OpenAI, Claude, or Local LLM)."""
    if provider == "local":
        from dj.local_llm_client import call_local_llm_text
        effort = str(get_config("LOCAL_LLM_JUDGE_REASONING", "low") or "low").strip().lower()
        return call_local_llm_text(prompt, base_url=key or None, max_tokens=max_tokens, reasoning_effort=effort)
    if provider == "anthropic":
        from dj.anthropic_client import call_anthropic_text
        return call_anthropic_text(prompt, key, max_tokens=max_tokens)
    raw, _model = call_openai_chat(
        system_instruction="You are an impartial music curator. Follow the output format exactly.",
        user_query=prompt,
        key=key,
        response_schema={
            "name": "ab_summary",
            "strict": True,
            "schema": {
                "type": "object",
                "properties": {"summary": {"type": "string"}},
                "required": ["summary"],
                "additionalProperties": False,
            },
        },
    )
    summary = raw.get("summary") if isinstance(raw, dict) else None
    return (summary.strip() or None) if isinstance(summary, str) else None


def _format_ab_summary(summary: str, draft_a_model: str, draft_b_model: str) -> str:
    """Normalizes bullets and labels Option A/B with the producing provider's name."""
    summary = summary.strip()
    label_a = provider_label(draft_a_model)
    label_b = provider_label(draft_b_model)
    cleaned = re.sub(r"(?m)^[\*\-]\s+", "• ", summary)
    cleaned = re.sub(r"\n{2,}", "\n\n", cleaned)
    cleaned = re.sub(r"• \*\*Option A\*\*:\s*Option A\s+", "• **Option A**: ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"• \*\*Option B\*\*:\s*Option B\s+", "• **Option B**: ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"(• \*\*Option [AB]\*\*:\s*)([a-z])", lambda m: m.group(1) + m.group(2).upper(), cleaned)
    formatted = cleaned.replace("**Option A**", f"**Option A ({label_a})**").replace("**Option B**", f"**Option B ({label_b})**")
    formatted = re.sub(r"Option A(?!\s*\()", f"Option A ({label_a})", formatted)
    return re.sub(r"Option B(?!\s*\()", f"Option B ({label_b})", formatted)


def _generate_ab_comparison_summary(
    draft_a_tracks: List[Dict[str, Any]],
    draft_a_model: str,
    draft_b_tracks: List[Dict[str, Any]],
    draft_b_model: str,
    prompt: str,
    gemini_key: Optional[str],
    routine_delta: Optional[Dict[str, Any]] = None,
    previous_playlist_tracks: Optional[List[Dict[str, Any]]] = None,
    judge: Optional[Tuple[str, str]] = None,
) -> Optional[str]:
    """
    Uses Gemini from an impartial, objective perspective (Option A vs Option B)
    to summarize the concrete sonic, pacing, and vibe differences between two playlist drafts.
    When `routine_delta` or `previous_playlist_tracks` are provided, also evaluates how the
    new curation evolves from the previous workout playlist to match the updated Hevy routine.
    """
    judge_provider, judge_key = judge if judge else ("gemini", gemini_key)
    if not judge_key:
        return None
    gemini_key = judge_key

    tracks_a_str = _sample_tracks(draft_a_tracks)
    tracks_b_str = _sample_tracks(draft_b_tracks)

    has_routine_context = bool(routine_delta or previous_playlist_tracks)
    routine_context_block = ""
    evolution_template_block = ""

    if has_routine_context:
        delta_line = (routine_delta or {}).get("summary_line") or "Hevy workout routine re-curation."
        prev_str = (
            _sample_tracks(previous_playlist_tracks, limit=8)
            if previous_playlist_tracks
            else "No previous archived tracklist available (first tracked snapshot or metadata-only)."
        )
        routine_context_block = (
            f"Hevy Routine Update Context:\n{delta_line}\n\n"
            f"Previous Workout Playlist ({len(previous_playlist_tracks or [])} tracks):\n{prev_str}\n\n"
        )
        evolution_template_block = (
            "\n\n• **Routine Evolution**: [1-2 concise sentences comparing the new draft(s) against the previous "
            "workout playlist and explaining how the new curation accommodates the routine's updated exercises, "
            "duration, and intensity/recovery focus]"
        )

    bullet_count_word = "four" if has_routine_context else "three"

    user_query = (
        f'You are an impartial, objective music curator analyzing two alternative playlist drafts created for the prompt: "{prompt}".\n\n'
        f"{routine_context_block}"
        f"Option A ({len(draft_a_tracks)} tracks):\n{tracks_a_str}\n\n"
        f"Option B ({len(draft_b_tracks)} tracks):\n{tracks_b_str}\n\n"
        "Write a concise, unbiased comparison of the concrete differences in vibe, genre direction, energy pacing, "
        "and prompt adherence between Option A and Option B.\n\n"
        f"Format your response as EXACTLY {bullet_count_word} bullet points separated by blank lines, using this exact template:\n"
        "• **Option A**: [1 concise sentence on its sonic aesthetic, pacing, and standout traits without repeating the words 'Option A']\n\n"
        "• **Option B**: [1 concise sentence on its sonic aesthetic, pacing, and standout traits without repeating the words 'Option B']\n\n"
        "• **The Trade-off**: [1 concise sentence summarizing the choice for the listener without declaring a winner]"
        f"{evolution_template_block}\n\n"
        f"Output ONLY the {bullet_count_word} bullet points. Do not include introductory or concluding text."
    )

    if judge_provider != "gemini":
        try:
            text = _judge_text(judge_provider, judge_key, user_query, 1024)
            return _format_ab_summary(text, draft_a_model, draft_b_model) if text else None
        except Exception:
            return None

    candidate_models = get_model_candidate_list("gemini-3.5-flash-lite")
    for target_model in candidate_models:
        gen_cfg: Dict[str, Any] = {
            "temperature": 0.3,
            "maxOutputTokens": 1024,
        }
        tcfg = _gemini_thinking_config(target_model)
        if tcfg:
            gen_cfg["thinkingConfig"] = tcfg
        req_payload = {
            "contents": [{"parts": [{"text": user_query}]}],
            "generationConfig": gen_cfg,
        }
        url = f"{GEMINI_API_BASE}/{target_model}:generateContent?key={gemini_key}"
        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(req_payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                u_meta = data.get("usageMetadata", {})
                record_llm_usage(
                    provider="gemini",
                    model=target_model,
                    prompt_tokens=u_meta.get("promptTokenCount", 0),
                    completion_tokens=u_meta.get("candidatesTokenCount", 0),
                    status="ok",
                )
                candidates = data.get("candidates", [])
                if candidates and candidates[0].get("content"):
                    summary = candidates[0]["content"]["parts"][0]["text"].strip()
                    return _format_ab_summary(summary, draft_a_model, draft_b_model)
        except Exception:
            continue
    return None


def extract_or_build_routine_delta_audit(
    comparison_summary: Optional[str],
    routine_delta: Optional[Dict[str, Any]],
    new_tracks: List[Dict[str, Any]],
    previous_playlist_tracks: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[Optional[str], Optional[str]]:
    """
    Separates the 3-bullet A/B comparison summary from the 2-bullet Hevy Routine Delta & Evolution Audit
    card so both cards render cleanly in the Review Window (and works even in single-model mode).
    """
    if not routine_delta and not previous_playlist_tracks:
        return comparison_summary, None

    delta_line = (routine_delta or {}).get("summary_line") or "Updated Hevy workout routine parameters."
    evolution_text: Optional[str] = None
    cleaned_comp = comparison_summary

    if comparison_summary:
        lines = [ln.strip() for ln in comparison_summary.splitlines() if ln.strip()]
        ab_lines: List[str] = []
        for ln in lines:
            m = re.match(r"^•\s*\*\*(?:Routine Evolution|Evolution vs Previous Playlist)\*\*:\s*(.+)$", ln, flags=re.IGNORECASE)
            if m:
                evolution_text = m.group(1).strip()
            else:
                ab_lines.append(ln)
        cleaned_comp = "\n\n".join(ab_lines) if ab_lines else None

    if not evolution_text:
        evolution_text = _build_deterministic_evolution_bullet(
            new_tracks=new_tracks,
            routine_delta=routine_delta,
            previous_playlist_tracks=previous_playlist_tracks,
        )

    evo_label = "Evolution vs Previous Playlist" if (previous_playlist_tracks or (routine_delta or {}).get("has_previous")) else "Workout Alignment"
    routine_audit = (
        f"• **Routine Delta**: {delta_line}\n\n"
        f"• **{evo_label}**: {evolution_text}"
    )
    return cleaned_comp, routine_audit
