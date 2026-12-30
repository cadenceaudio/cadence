"""
src/dj/model_benchmark.py
Stage-only, zero-side-effect single-model and multi-model curation benchmark core.
Used by `cli_actions.py --benchmark-model` (including Docker/bundled hosts) and
`tools/benchmark_llm_curation.py`.
"""
from __future__ import annotations

import contextlib
import datetime
import json
import os
import sys
import tempfile
import time
from typing import Any, Dict, List, Optional, Tuple

import config
import library_db
from dj import (
    anthropic_client, cohesion, flow_order, ledger as dj_ledger,
    llm_clients, model_catalog, movements, pick_guards, pool_plan, pool_rank,
)
from dj.candidates import extract_musical_taxonomy_from_prompt, extract_prompt_keywords, format_candidate_catalog
from dj.cooldown import active_cooldown_artists, hard_pacing_artists
from dj.guardrails import resolve_artist_guardrails
from dj.history import load_dj_history
from dj.progress import write_benchmark_progress
from dj.prompts import build_energy_arc_rule, get_response_schema
from pulse import daily_context
from pulse.context import compose_daily_pulse_prompt
from pulse.living import get_active_circadian_phase


@contextlib.contextmanager
def _isolated_usage_ledger():
    """Isolates AI usage ledger writes to a temp file during benchmarking so live state is untouched."""
    orig_dj_ledger = getattr(dj_ledger, "AI_USAGE_LEDGER_JSON", None)
    orig_cfg = getattr(config, "AI_USAGE_LEDGER_JSON", None)
    fd, tmp_path = tempfile.mkstemp(prefix="cadence_bench_ledger_", suffix=".json")
    os.close(fd)
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump({}, f)
    try:
        dj_ledger.AI_USAGE_LEDGER_JSON = tmp_path
        config.AI_USAGE_LEDGER_JSON = tmp_path
        for mod_name in ("src.ai_dj", "ai_dj"):
            mod = sys.modules.get(mod_name)
            if mod is not None and hasattr(mod, "AI_USAGE_LEDGER_JSON"):
                setattr(mod, "AI_USAGE_LEDGER_JSON", tmp_path)
        yield tmp_path
    finally:
        if orig_dj_ledger is not None:
            dj_ledger.AI_USAGE_LEDGER_JSON = orig_dj_ledger
        if orig_cfg is not None:
            config.AI_USAGE_LEDGER_JSON = orig_cfg
        for mod_name in ("src.ai_dj", "ai_dj"):
            mod = sys.modules.get(mod_name)
            if mod is not None and hasattr(mod, "AI_USAGE_LEDGER_JSON"):
                setattr(mod, "AI_USAGE_LEDGER_JSON", orig_dj_ledger)
        try:
            os.remove(tmp_path)
        except OSError:
            pass


def _synthetic_candidate_pool() -> List[Dict[str, Any]]:
    """Generates a balanced 48-track candidate pool across movements A-D when the library has < 40 tracks."""
    genres_by_sec = {
        "A": ["Ambient", "Post-Rock", "Downtempo"], "B": ["Indie Rock", "Dream Pop", "Shoegaze"],
        "C": ["Alternative Rock", "Art Pop", "Post-Punk"], "D": ["Electronic", "Synthpop", "Trip Hop"],
    }
    pool: List[Dict[str, Any]] = []
    for s_idx, sec in enumerate(["A", "B", "C", "D"]):
        g_list = genres_by_sec[sec]
        for i in range(12):
            pool.append({
                "rating_key": 90000 + (s_idx * 12) + i + 1, "title": f"Movement {sec} Track {i + 1}",
                "artist": f"Benchmark Artist {chr(65 + s_idx)}{i + 1}", "album": f"Benchmark Album {sec}",
                "duration_ms": 210000 + (i * 2500), "genres": ", ".join(g_list), "styles": g_list[0],
                "moods": "Atmospheric, Melancholy, Cathartic", "user_rating": 8.0, "loudness_lufs": -14.0,
                "acoustic_energy_score": round(0.20 + (s_idx * 0.22) + (i * 0.01), 3),
            })
    return pool


def build_shared_prompt_context(duration_minutes: int = 60, curation_mode: str = "balanced") -> Dict[str, Any]:
    """Builds the Daily Cadence candidate pool, 4-movement catalog, and exact LLM prompt once."""
    now_dt = datetime.datetime.now()
    phase = get_active_circadian_phase(now_dt)
    ctx = compose_daily_pulse_prompt(dt=now_dt, phase="morning" if phase == "pre_morning" else phase)
    day_summary = daily_context.prepare(ctx, curation_mode, now_dt, None)
    clean_prompt = ctx["prompt"]

    history = load_dj_history()
    hard_exclude_keys, hard_exclude_sigs = set(history["recent_keys"]), set(history["recent_signatures"])
    hard_exclude_artists, soft_cooldown_artists = hard_pacing_artists(), active_cooldown_artists()

    taxonomy, _ = pool_plan.plan_taxonomy(clean_prompt, extract_musical_taxonomy_from_prompt)
    keywords = taxonomy.get("clean_keywords") or extract_prompt_keywords(pool_plan.search_text(clean_prompt))
    guardrails = resolve_artist_guardrails(duration_minutes=duration_minutes, curation_mode=curation_mode)

    target_pool_limit = 1000 if duration_minutes <= 45 else (1500 if duration_minutes <= 120 else 2000)
    candidates, _ = pool_plan.query_with_floor(library_db.query_candidate_pool, dict(
        keywords=keywords, boost_terms=taxonomy.get("boost_terms"), **pool_plan.pool_overrides(day_summary),
        genres=taxonomy.get("genres"), styles=taxonomy.get("styles"), moods=taxonomy.get("moods"),
        energy_min=taxonomy.get("energy_min"), energy_max=taxonomy.get("energy_max"), era_range=taxonomy.get("era_range"),
        deep_cuts_requested=taxonomy.get("deep_cuts_requested", False), exclude_holiday=taxonomy.get("exclude_holiday"),
        pool_limit=target_pool_limit, max_per_artist_in_pool=guardrails["max_per_artist_in_pool"],
        curation_mode=curation_mode, exclude_keys=hard_exclude_keys, exclude_signatures=hard_exclude_sigs,
        exclude_artists=hard_exclude_artists,
    ))

    coh = cohesion.plan(
        clean_prompt, day_summary, taxonomy, "daily_pulse", curation_mode,
        duration_minutes, None, exclude=(hard_exclude_keys, hard_exclude_sigs, hard_exclude_artists),
    )

    if len(candidates) >= 40:
        candidates, _ = pool_rank.rank_pool(candidates, day_summary, taxonomy, clean_prompt, plan=coh)
        mov_res = movements.movement_catalog(candidates, clean_prompt, day_summary, plan=coh)
        catalog_text, lookup = mov_res if mov_res else format_candidate_catalog(candidates, shuffle=True)
    else:
        candidates = _synthetic_candidate_pool()
        mov_res = movements.movement_catalog(candidates, clean_prompt, day_summary, plan=coh)
        catalog_text, lookup = mov_res if mov_res else format_candidate_catalog(candidates, shuffle=False)

    sec_map: Dict[int, str] = {}
    cur_sec: Optional[str] = None
    for line in catalog_text.splitlines():
        if line.startswith("== "):
            cur_sec = line.split()[2].rstrip(":")
        elif "|" in line and cur_sec:
            try:
                sec_map[int(line.split("|")[0])] = cur_sec
            except ValueError:
                pass

    expected_tracks = max(3, min(145, round(duration_minutes / 3.7)))
    min_tracks = max(3, round(expected_tracks * 0.82))
    max_tracks = max(min_tracks + 2, round(expected_tracks * 1.18))

    arc_rule = build_energy_arc_rule(False, True, clean_prompt)
    dur_rule = (
        f"3. DURATION & STRICT TRACK COUNT TARGET:\n"
        f"   - Target session duration: ~{duration_minutes} minutes total runtime.\n"
        f"   - MANDATORY COUNT: You MUST return between {min_tracks} and {max_tracks} tracks (target: ~{expected_tracks} songs) in 'target_phases'.\n"
        f"   - Under no circumstances should you stop early or return fewer than {min_tracks} tracks.\n"
        f"   - Do not return more than {max_tracks} tracks."
    )
    genre_coherence_rule = (
        "1B. STRICT GENRE & VIBE COHERENCE (NON-NEGOTIABLE):\n"
        "   - Every track you select MUST fit the requested musical genre family, aesthetic texture, and energy level.\n"
        "   - Consult the '|Genres|Moods|' metadata in each candidate line before selecting.\n"
        "   - CRITICAL VIBE GUARDRAIL: Do NOT select upbeat dance-pop, disco, funk, contemporary R&B, or acoustic ballad tracks "
        "unless the user prompt explicitly requests them.\n"
        "   - Never sacrifice mood immersion or atmospheric energy for generic 'variety'.\n"
        "   - NEVER insert clashing or jarring genres (e.g. absolutely NO gentle folk ballads, acoustic pop, disco, or mellow soul into a heavy rock/goth/industrial mix) merely to fill a phase or satisfy deep-cut variety."
    ) + coh.prompt_rule
    mode_instruction = (
        "5. CURATION MODE (BALANCED):\n"
        "   - Blend recognizable favorites (~30-40%) with fresh mid-catalog and deep-cut discoveries (~60-70%) that match the requested genre.\n"
        "   - Actively weave in lesser-known artists and album cuts that match the Genre and Mood tags."
    )
    ex_genres = [g.strip().lower() for g in config.get_config("EXCLUDED_GENRES", "").split(",") if g.strip()] or config.EXCLUDED_GENRES
    ex_rule = f"\n6. STRICT GENRE EXCLUSIONS: Absolutely do not select tracks from these genres: {', '.join(ex_genres)}." if ex_genres else ""

    system_instruction = (
        "You are Cadence's master AI Music Curator and DJ. Your job is to curate an exceptional, "
        "energy-arc music playlist tailored to the user's prompt using ONLY songs from the provided catalog.\n\n"
        "STRICT RULES:\n"
        "1. ZERO HALLUCINATION: You may ONLY return rating_key numbers that appear in the candidate list. Never guess external songs.\n"
        f"{genre_coherence_rule}\n{arc_rule}\n{dur_rule}\n{guardrails['prompt_rule_text'].strip()}\n{mode_instruction}{ex_rule}"
    )
    user_query = (
        f"USER REQUEST: {clean_prompt}\nTARGET DURATION: {duration_minutes} minutes\n"
        f"REQUIRED TRACK COUNT: Between {min_tracks} and {max_tracks} tracks (Mandatory: do not return fewer than {min_tracks} tracks)\n"
        f"CURATION MODE: {curation_mode}\n\nOWNED TRACK CANDIDATES ({len(candidates)} tracks available):\n{catalog_text}\n\nCurate the playlist now."
    )
    return {
        "duration_minutes": duration_minutes, "expected_tracks": expected_tracks,
        "min_tracks": min_tracks, "max_tracks": max_tracks,
        "system_instruction": system_instruction, "user_query": user_query,
        "response_schema": get_response_schema(is_workout=False, include_warmup=True),
        "candidates": candidates, "lookup": lookup, "sec_map": sec_map, "coh": coh,
        "day_summary": day_summary, "taxonomy": taxonomy, "guardrails": guardrails,
        "hard_exclude_keys": hard_exclude_keys, "hard_exclude_sigs": hard_exclude_sigs,
        "soft_cooldown_artists": soft_cooldown_artists,
        "archetype": (day_summary.get("pulse_context") or {}).get("archetype_key", ""),
    }


def score_curation_output(
    raw_data: Optional[Dict[str, Any]], model: str, provider: str, elapsed_s: float, ctx: Dict[str, Any], error: str = "",
) -> Dict[str, Any]:
    """Scores a single model's raw curation output against Cadence's track count, movement, mood, and flow metrics."""
    base: Dict[str, Any] = {
        "provider": provider, "model": model, "status": "error" if (error or not raw_data) else "ok",
        "error": error[:160] if error else ("" if raw_data else "Empty or failed response"),
        "elapsed_s": round(elapsed_s, 1), "raw_picks": 0, "valid_tracks": 0, "guarded_tracks": 0,
        "hallucinated": 0, "section_seq": "", "section_monotonic": 0.0, "section_a_share": 0.0,
        "on_theme": 0.0, "opposed": 0.0, "mean_step": 0.0, "jump_share": 0.0, "cost_cents": 0.0,
        "score": 0, "verdict": "caution", "title": "",
    }
    if error or not raw_data:
        return base
    phases = raw_data.get("target_phases") or []
    if not isinstance(phases, list) or not phases:
        base.update({"status": "empty", "error": "No target_phases returned"})
        return base

    lookup = ctx["lookup"]
    seen_keys, seen_sigs = set(ctx["hard_exclude_keys"]), set(ctx["hard_exclude_sigs"])
    max_per_artist = ctx["guardrails"].get("max_per_artist", 1)
    min_spacing = ctx["guardrails"].get("min_artist_spacing", 0)
    artist_counts: Dict[str, int] = {}
    recent_artists: List[str] = []
    staged: List[Dict[str, Any]] = []
    hallucinated = 0

    for item in phases:
        rk = item.get("rating_key")
        if not rk or rk not in lookup:
            hallucinated += 1
            continue
        if rk in seen_keys:
            continue
        t_info = lookup[rk]
        if 0 < float(t_info.get("user_rating") or 0.0) < 6.0:
            continue
        sig = library_db.canonical_track_signature(t_info["artist"], t_info["title"])
        a_norm = library_db.normalize_artist_name(t_info["artist"])
        if sig in seen_sigs or artist_counts.get(a_norm, 0) >= max_per_artist:
            continue
        if min_spacing > 0 and a_norm in recent_artists[-min_spacing:]:
            continue
        seen_keys.add(rk)
        seen_sigs.add(sig)
        artist_counts[a_norm] = artist_counts.get(a_norm, 0) + 1
        recent_artists.append(a_norm)
        staged.append({
            "rating_key": rk, "title": t_info["title"], "artist": t_info["artist"],
            "album": t_info.get("album", ""), "duration_ms": t_info["duration_ms"],
            "phase": item.get("phase_name") or "flow", "reason": item.get("reason", ""),
            "genres": t_info.get("genres") or "", "moods": t_info.get("moods") or "",
            "is_sonic_bridge": False, "user_rating": float(t_info.get("user_rating") or 0.0),
            "loudness_lufs": t_info.get("loudness_lufs"),
        })

    if not staged:
        base.update({"status": "empty", "error": "0 valid tracks after lookup"})
        return base

    seq = "".join(ctx["sec_map"].get(int(t["rating_key"]), "-") for t in staged)
    idx = [ord(c) for c in seq if c not in ("-", "W")]
    sec_monotonic = round(sum(1 for a, b in zip(idx, idx[1:]) if b >= a) / max(1, len(idx) - 1), 2) if len(idx) > 1 else 1.0
    sec_a_share = round(seq.count("A") / max(1, len(seq)), 2)

    prof = pool_rank.target_profile(ctx["day_summary"], ctx["taxonomy"])
    guarded, _ = pick_guards.apply(
        list(staged), ctx["candidates"], prof, coh=ctx["coh"],
        duration_minutes=ctx["duration_minutes"], cooldown_artists=ctx["soft_cooldown_artists"],
    )
    rep = flow_order.flow_report(guarded)
    mean_step = round(float(rep.get("mean_step") or 0.0), 2)
    jump_share = round(rep.get("jumps", 0) / max(1, rep.get("transitions", 0)), 2)

    on = opp = known = 0
    for t in guarded:
        m = pool_rank._tags((library_db.get_track_by_rating_key(t["rating_key"]) or {}).get("moods"))
        if m:
            known += 1
            on += bool(m & prof["moods"])
            opp += bool(m & prof["opposed"])
    on_theme, opposed = round(on / max(1, known), 2), round(opp / max(1, known), 2)

    p_tok = (len(ctx["system_instruction"]) + len(ctx["user_query"])) // 4
    c_tok = len(json.dumps(raw_data)) // 4
    cost_cents = 0.0 if provider == "local" else round(dj_ledger.estimate_cost_usd(model, p_tok, c_tok) * 100, 2)

    min_t, max_t, n_valid = ctx["min_tracks"], ctx["max_tracks"], len(staged)
    score = 35 if min_t <= n_valid <= max_t + 2 else (22 if n_valid >= min_t - 2 else max(0, round(35 * (n_valid / max(1, min_t)))))
    score += 25 if (sec_monotonic >= 0.85 and sec_a_share <= 0.65) else (15 if (sec_monotonic >= 0.70 and sec_a_share <= 0.80) else 5)
    score += round(12 * on_theme) + (8 if opposed == 0 else (4 if opposed <= 0.06 else 0))
    score += (10 if hallucinated == 0 else (5 if hallucinated <= 2 else 0)) + (10 if mean_step <= 0.60 else (6 if mean_step <= 0.68 else 0))

    verdict = "short_mixes" if n_valid < min_t - 1 else ("caution" if (sec_a_share > 0.80 or sec_monotonic < 0.65 or score < 70) else "ok")
    base.update({
        "raw_picks": len(phases), "valid_tracks": n_valid, "guarded_tracks": len(guarded),
        "hallucinated": hallucinated, "section_seq": seq, "section_monotonic": sec_monotonic,
        "section_a_share": sec_a_share, "on_theme": on_theme, "opposed": opposed,
        "mean_step": mean_step, "jump_share": jump_share, "cost_cents": cost_cents,
        "score": score, "verdict": verdict, "title": str(raw_data.get("playlist_title") or ""),
    })
    return base


def run_one_model(
    model: str,
    ctx: Dict[str, Any],
    status_callback: Optional[Any] = None,
    reasoning_effort: Optional[str] = None,
) -> Dict[str, Any]:
    """Queries a single configured provider model with the shared curation prompt and scores the output."""
    provider = model_catalog.provider_of(model)
    t0 = time.time()
    raw_data, err, eff_reasoning = None, "", ""
    try:
        if provider == "gemini":
            key = str(config.get_config("GEMINI_API_KEY", getattr(config, "GEMINI_API_KEY", "")) or "").strip()
            if not key:
                return score_curation_output(None, model, provider, 0.0, ctx, error="No GEMINI_API_KEY configured")
            payload = {
                "contents": [{"role": "user", "parts": [{"text": ctx["user_query"]}]}],
                "systemInstruction": {"parts": [{"text": ctx["system_instruction"]}]},
                "generationConfig": {"temperature": 0.70, "responseMimeType": "application/json", "responseSchema": ctx["response_schema"]},
            }
            errs: List[str] = []
            raw_data, _ = llm_clients.call_gemini_generate(
                [model], payload, key, timeout=60, is_free_tier=False, error_out=errs, status_callback=status_callback
            )
            err = "" if raw_data else ("; ".join(errs) or "Gemini call returned None")
        elif provider == "openai":
            key = str(config.get_config("OPENAI_API_KEY", getattr(config, "OPENAI_API_KEY", "")) or "").strip()
            if not key:
                return score_curation_output(None, model, provider, 0.0, ctx, error="No OPENAI_API_KEY configured")
            errs_oa: List[str] = []
            raw_data, _ = llm_clients.call_openai_chat(
                system_instruction=ctx["system_instruction"], user_query=ctx["user_query"],
                key=key, model=model, temperature=0.20, is_workout=False, include_warmup=True, allow_fallback=False,
                error_out=errs_oa,
            )
            err = "" if raw_data else ("; ".join(errs_oa) or f"OpenAI {model} returned None")
        elif provider == "anthropic":
            key = str(config.get_config("ANTHROPIC_API_KEY", getattr(config, "ANTHROPIC_API_KEY", "")) or "").strip()
            if not key:
                return score_curation_output(None, model, provider, 0.0, ctx, error="No ANTHROPIC_API_KEY configured")
            errs_ant: List[str] = []
            raw_data, _ = anthropic_client.call_anthropic_messages(
                system_instruction=ctx["system_instruction"], user_query=ctx["user_query"],
                key=key, model=model, is_workout=False, include_warmup=True, allow_fallback=False,
                error_out=errs_ant,
            )
            err = "" if raw_data else ("; ".join(errs_ant) or f"Claude {model} returned None")
        elif provider == "local":
            from dj import local_llm_client
            if not (local_llm_client.is_local_llm_enabled() and local_llm_client.local_llm_base_url()):
                return score_curation_output(None, model, provider, 0.0, ctx, error="Local LLM is not enabled or missing Base URL")
            eff_reasoning = local_llm_client.local_llm_reasoning_effort(reasoning_effort)
            errs_loc: List[str] = []
            raw_data, _ = local_llm_client.call_local_llm_chat(
                system_instruction=ctx["system_instruction"],
                user_query=local_llm_client.trim_catalog_user_query(ctx["user_query"]),
                model=model, temperature=0.20, is_workout=False, include_warmup=True, error_out=errs_loc,
                reasoning_effort=eff_reasoning,
            )
            err = "" if raw_data else ("; ".join(errs_loc) or f"Local LLM {model} returned None")
        else:
            return score_curation_output(None, model, "unknown", 0.0, ctx, error=f"Unknown provider for {model}")
    except Exception as exc:
        err = f"{type(exc).__name__}: {exc}"
    out = score_curation_output(raw_data, model, provider, time.time() - t0, ctx, error=err)
    out["reasoning_effort"] = eff_reasoning
    return out


def format_benchmark_annotation(r: Dict[str, Any]) -> Tuple[str, str, str]:
    """Returns (tagline, cost_str, verdict) suitable for model_catalog.save_user_benchmark."""
    cost_str = "$0/mix" if r.get("provider") == "local" else (f"~{r.get('cost_cents', 0.0):.2g}¢/mix" if r.get("cost_cents") else "")
    if r.get("status") != "ok":
        raw_err = r.get("error") or "error"
        if ": " in raw_err:
            raw_err = raw_err.split(": ", 1)[1].strip()
        return f"Caution • Benchmark failed ({raw_err[:40]})", cost_str, "caution"
    verdict = r.get("verdict") or "ok"
    sec_s = round(float(r.get("elapsed_s") or 0))
    mono = float(r.get("section_monotonic") or 0.0)
    if verdict == "short_mixes":
        return f"Caution • Returned fewer tracks ({r.get('valid_tracks', 0)}) • ~{sec_s}s", cost_str, "short_mixes"
    if verdict == "caution":
        if mono < 0.65:
            reason = f"Jumps across movement sections (mono {mono:.2f})"
        elif float(r.get("section_a_share") or 0.0) > 0.80:
            reason = "Clusters in opening movement"
        else:
            reason = f"Low score ({int(r.get('score', 0))}/100)"
        return f"Caution • {reason} • ~{sec_s}s", cost_str, "caution"
    order_note = "exact movement order" if mono >= 0.95 else f"score {r.get('score', 80)}/100"
    return f"Benchmarked • {order_note} (~{sec_s}s)", cost_str, "ok"


def benchmark_single_model_and_save(model_id: str, duration_minutes: int = 60) -> Dict[str, Any]:
    """Runs a stage-only 60m benchmark for one model and persists its annotation into model_catalog.json."""
    t_start = time.time()
    write_benchmark_progress(True, stage_index=1, stage_title="Candidate Pool", progress_pct=15.0,
                             message=f"Building 4-movement candidate pool for {duration_minutes}m mix...",
                             model=model_id, elapsed_seconds=0.0)
    with _isolated_usage_ledger():
        ctx = build_shared_prompt_context(duration_minutes=duration_minutes)
        c_count = len(ctx.get("candidates") or [])
        prov = model_catalog.provider_of(model_id)
        if prov == "local":
            from dj import local_llm_client
            eff = min(c_count, local_llm_client.local_llm_candidate_cap())
            r_eff = local_llm_client.local_llm_reasoning_effort()
            pool_desc = f"{eff}/{c_count} tracks (4 movements, timeout {int(local_llm_client.local_llm_timeout())}s, reasoning: {r_eff})"
        else:
            pool_desc = f"{c_count} tracks (4 movements)"
        write_benchmark_progress(True, stage_index=2, stage_title="LLM Curation", progress_pct=35.0,
                                 message=f"Sending {pool_desc} to {model_id} — waiting for JSON response...",
                                 model=model_id, elapsed_seconds=time.time() - t_start)

        def _on_status(msg: str):
            write_benchmark_progress(True, stage_index=2, stage_title="LLM Curation", progress_pct=55.0,
                                     message=msg, model=model_id, elapsed_seconds=time.time() - t_start)

        res = run_one_model(model_id, ctx, status_callback=_on_status)

    cap_res: Optional[Dict[str, Any]] = None
    if prov == "local" and res.get("status") == "ok":
        from dj import local_task_benchmarks
        cap_res = local_task_benchmarks.run_local_capability_probes(model_id)

    write_benchmark_progress(True, stage_index=3, stage_title="Flow Analysis", progress_pct=85.0,
                             message="Scoring track count, movement order, mood fit & transition smoothness...",
                             model=model_id, elapsed_seconds=time.time() - t_start)
    tagline, cost_str, verdict = format_benchmark_annotation(res)
    if cap_res and cap_res.get("total_count"):
        tagline = f"{tagline} • Tasks {cap_res['passed_count']}/{cap_res['total_count']}"
    if res.get("status") == "ok":
        cat = model_catalog.save_user_benchmark(model_id, tagline, cost_str, verdict, capabilities=cap_res)
    else:
        cat = model_catalog.catalog()
    done_msg = f"Benchmark saved: {tagline}" if res.get("status") == "ok" else f"Benchmark failed: {res.get('error', '')}"
    write_benchmark_progress(False, stage_index=4, stage_title="Complete", progress_pct=100.0,
                             message=done_msg, model=model_id, elapsed_seconds=time.time() - t_start)
    return {
        "success": res.get("status") == "ok", "model": model_id, "tagline": tagline,
        "cost": cost_str, "verdict": verdict, "benchmark": res, "capabilities": cap_res,
        "catalog": cat, "error": res.get("error") or "",
    }
