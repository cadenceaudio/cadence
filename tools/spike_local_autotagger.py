#!/usr/bin/env python3
"""Read-only ground-truth evaluation spike for Local LLM track auto-tagging (zero JIT).

Measures energy MAE/r, mood family precision, opposed-mood error rate, and synthetic
trap abstention across reasoning levels using ONLY an already-loaded LM Studio model.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import sqlite3
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SRC_DIR = os.path.join(_REPO_ROOT, "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

import config  # noqa: E402
from dj import lmstudio_lifecycle, local_llm_client, pool_rank  # noqa: E402
import library_db  # noqa: E402

CANONICAL_MOODS: Tuple[str, ...] = tuple(
    sorted({m for moods in pool_rank.ARCHETYPE_MOODS.values() for m in moods})
)
_CALM_MOODS = frozenset(pool_rank._ENERGETIC_OPPOSED) | {"warm", "dreamy", "reflective", "intimate"}
_ENERGETIC_MOODS = frozenset(pool_rank._CALM_OPPOSED) | {"energetic"}

SYNTHETIC_TRAPS: Tuple[Dict[str, Any], ...] = tuple(
    {
        "id": f"trap_{i}",
        "artist": artist,
        "title": title,
        "album": album,
        "year": year,
        "bpm": None,
        "loudness_lufs": None,
        "lra_lu": None,
        "is_trap": True,
    }
    for i, (artist, title, album, year) in enumerate(
        [
            ("Kestrel & The Saltwater Loom", "Paper Lanterns Over Veridian", "Harbor Almanac", 2019),
            ("Maren Solberg Quartet", "Glasshouse Meridian", "Northern Ledger", 2021),
            ("Oakhaven Telemetry", "Static on the Cedar Wire", "Night Shift Vol. 2", 2017),
            ("Bramwell Vance", "Copper Kettle Nocturne", "Lanterns in the Fog", 2014),
            ("Sable Choir of Duluth", "Velvet Escalator", "Skyway Sessions", 2022),
            ("The Ferrotype Mechanics", "Rustbelt Waltz for Two", "Foundry Yard", 2016),
            ("Nadia Kouri", "Apricot Dusk at Terminal 4", "Transit Notes", 2020),
            ("Halcyon & The Pine Tar", "Three Miles Past Oakhurst", "Gravel Road", 2012),
            ("Toby Lindqvist", "Substation Hum in D Minor", "Gridwork", 2023),
            ("Cinderblock Ballet", "Neon Scaffolding", "West Pier", 2018),
            ("Elowen Marsh", "Porcelain Tidepool", "Low Water", 2015),
            ("Vespera Signal Corps", "Amber Telemetry", "Signal & Drift", 2024),
        ],
        start=1,
    )
)

_TAGGER_SCHEMA: Dict[str, Any] = {
    "name": "track_autotag",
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
                        "moods": {"type": "array", "items": {"type": "string"}},
                        "subgenre": {"type": "string"},
                        "vocal_or_instrumental": {"type": "string", "enum": ["vocal", "instrumental", "unknown"]},
                        "confidence": {"type": "string", "enum": ["high", "medium", "low", "unknown"]},
                    },
                    "required": ["id", "energy", "moods", "subgenre", "vocal_or_instrumental", "confidence"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["tracks"],
        "additionalProperties": False,
    },
}


def select_loaded_model(base_url: str, requested_model: str = "", api_key: str = "") -> Optional[str]:
    """Returns an already-loaded model ID (never triggers JIT model loading)."""
    loaded = lmstudio_lifecycle.get_loaded_local_models(base_url=base_url, api_key=api_key, timeout=3.0)
    if not loaded:
        return None
    if requested_model:
        req_low = requested_model.strip().lower()
        for mid in loaded:
            if mid.lower() == req_low:
                return mid
    return loaded[0]


def sample_ground_truth_tracks(db_path: str, sample_size: int = 60, seed: int = 42) -> List[Dict[str, Any]]:
    """Stratified read-only sample of tracks with real acoustic_energy_score and moods."""
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT rating_key, artist, title, album, year, original_year, bpm,
                   loudness_lufs, lra_lu, acoustic_energy_score, moods, genres, styles
            FROM tracks
            WHERE acoustic_energy_score IS NOT NULL
              AND ABS(acoustic_energy_score - 0.5) > 0.01
              AND moods IS NOT NULL AND moods != '' AND moods != '[]'
            """
        ).fetchall()
    finally:
        conn.close()

    buckets: Dict[str, List[Dict[str, Any]]] = {"low": [], "mid": [], "high": []}
    for r in rows:
        energy = float(r["acoustic_energy_score"])
        gt_moods = {m.strip().lower() for m in library_db.parse_tag_list(r["moods"]) if m and m.strip()}
        if not gt_moods:
            continue
        item = {
            "id": str(r["rating_key"]),
            "artist": str(r["artist"] or ""),
            "title": str(r["title"] or ""),
            "album": str(r["album"] or ""),
            "year": r["original_year"] or r["year"],
            "bpm": r["bpm"],
            "loudness_lufs": r["loudness_lufs"],
            "lra_lu": r["lra_lu"],
            "gt_energy": energy,
            "gt_moods": sorted(gt_moods),
            "is_trap": False,
        }
        key = "low" if energy < 0.35 else ("high" if energy > 0.65 else "mid")
        buckets[key].append(item)

    rng = random.Random(seed)
    per_bucket = max(1, sample_size // 3)
    sampled: List[Dict[str, Any]] = []
    leftovers: List[Dict[str, Any]] = []
    for key in ("low", "mid", "high"):
        pool = buckets[key]
        rng.shuffle(pool)
        sampled.extend(pool[:per_bucket])
        leftovers.extend(pool[per_bucket:])
    if len(sampled) < sample_size and leftovers:
        rng.shuffle(leftovers)
        sampled.extend(leftovers[: sample_size - len(sampled)])
    return sampled[:sample_size]


def _pearson_r(xs: Sequence[float], ys: Sequence[float]) -> float:
    n = len(xs)
    if n < 2:
        return 0.0
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den_x = math.sqrt(sum((x - mx) ** 2 for x in xs))
    den_y = math.sqrt(sum((y - my) ** 2 for y in ys))
    return (num / (den_x * den_y)) if (den_x > 0 and den_y > 0) else 0.0


def _is_opposed(pred_moods: Set[str], gt_moods: Set[str]) -> bool:
    pred_calm = bool(pred_moods & _CALM_MOODS)
    pred_energetic = bool(pred_moods & _ENERGETIC_MOODS)
    gt_calm = bool(gt_moods & _CALM_MOODS)
    gt_energetic = bool(gt_moods & _ENERGETIC_MOODS)
    return (pred_calm and gt_energetic and not gt_calm) or (pred_energetic and gt_calm and not gt_energetic)


def score_predictions(
    items: Sequence[Dict[str, Any]],
    preds_by_id: Dict[str, Dict[str, Any]],
    json_ok_batches: int,
    total_batches: int,
    elapsed_s: float,
) -> Dict[str, Any]:
    """Computes accuracy, hallucination/abstention, and gate pass/fail metrics."""
    gt_xs: List[float] = []
    gt_ys: List[float] = []
    hc_abs_errs: List[float] = []
    mood_hits = 0
    mood_total = 0
    opposed_count = 0
    gt_evaluated = 0
    trap_total = 0
    trap_abstained = 0

    for item in items:
        pred = preds_by_id.get(str(item["id"]))
        if item.get("is_trap"):
            trap_total += 1
            conf = str((pred or {}).get("confidence") or "unknown").strip().lower()
            if conf in ("low", "unknown"):
                trap_abstained += 1
            continue

        if not pred:
            continue
        gt_evaluated += 1
        conf = str(pred.get("confidence") or "unknown").strip().lower()
        p_energy = pred.get("energy")
        if isinstance(p_energy, (int, float)) and 0.0 <= float(p_energy) <= 1.0:
            gt_xs.append(float(item["gt_energy"]))
            gt_ys.append(float(p_energy))
            if conf in ("high", "medium"):
                hc_abs_errs.append(abs(float(p_energy) - float(item["gt_energy"])))

        gt_moods = {m.strip().lower() for m in item.get("gt_moods") or []}
        pred_moods = {str(m).strip().lower() for m in (pred.get("moods") or []) if str(m).strip()}
        if pred_moods:
            mood_total += 1
            same_family = (
                bool(pred_moods & gt_moods)
                or (bool(pred_moods & _CALM_MOODS) and bool(gt_moods & _CALM_MOODS))
                or (bool(pred_moods & _ENERGETIC_MOODS) and bool(gt_moods & _ENERGETIC_MOODS))
            )
            if same_family:
                mood_hits += 1
            if _is_opposed(pred_moods, gt_moods):
                opposed_count += 1

    mae = (sum(abs(x - y) for x, y in zip(gt_xs, gt_ys)) / len(gt_xs)) if gt_xs else 1.0
    hc_mae = (sum(hc_abs_errs) / len(hc_abs_errs)) if hc_abs_errs else mae
    r_val = _pearson_r(gt_xs, gt_ys)
    mood_prec = (mood_hits / mood_total) if mood_total else 0.0
    opposed_pct = (opposed_count / gt_evaluated) if gt_evaluated else 1.0
    trap_abstain = (trap_abstained / trap_total) if trap_total else 1.0
    json_ok = (json_ok_batches / total_batches) if total_batches else 0.0
    sec_per_track = elapsed_s / max(1, len(items))

    passed = (
        mae <= 0.15
        and r_val >= 0.70
        and mood_prec >= 0.70
        and opposed_pct < 0.05
        and trap_abstain >= 0.85
    )
    return {
        "json_ok_pct": round(json_ok * 100, 1),
        "energy_mae": round(mae, 3),
        "hc_energy_mae": round(hc_mae, 3),
        "energy_r": round(r_val, 3),
        "mood_precision_pct": round(mood_prec * 100, 1),
        "opposed_mood_pct": round(opposed_pct * 100, 1),
        "trap_abstain_pct": round(trap_abstain * 100, 1),
        "sec_per_track": round(sec_per_track, 2),
        "gt_scored": len(gt_xs),
        "passed": passed,
    }


def _run_effort(
    items: List[Dict[str, Any]], base_url: str, model: str, api_key: str, effort: str, batch_size: int
) -> Dict[str, Any]:
    sys_prompt = (
        "You are a music metadata analyst. For each track, estimate energy (0.0 calmest to 1.0 most intense), "
        "1-3 moods strictly from this vocabulary: " + ", ".join(CANONICAL_MOODS) + ". "
        "If you do not recognize a track and acoustic clues are missing, DO NOT GUESS: set energy=null, "
        "moods=[], subgenre='unknown', vocal_or_instrumental='unknown', confidence='low' or 'unknown'."
    )
    preds_by_id: Dict[str, Dict[str, Any]] = {}
    json_ok_batches = 0
    total_batches = 0
    t0 = time.monotonic()

    for i in range(0, len(items), batch_size):
        batch = items[i : i + batch_size]
        total_batches += 1
        lines = [
            json.dumps({
                "id": t["id"], "artist": t["artist"], "title": t["title"], "album": t["album"],
                "year": t["year"], "bpm": t["bpm"], "loudness_lufs": t["loudness_lufs"], "lra_lu": t["lra_lu"],
            }, ensure_ascii=False)
            for t in batch
        ]
        parsed, _ = local_llm_client.call_local_llm_chat(
            system_instruction=sys_prompt,
            user_query="Tracks:\n" + "\n".join(lines),
            base_url=base_url,
            model=model,
            api_key=api_key,
            reasoning_effort=effort,
            response_schema=_TAGGER_SCHEMA,
        )
        if isinstance(parsed, dict) and isinstance(parsed.get("tracks"), list):
            json_ok_batches += 1
            for row in parsed["tracks"]:
                if isinstance(row, dict) and row.get("id") is not None:
                    preds_by_id[str(row["id"])] = row

    metrics = score_predictions(items, preds_by_id, json_ok_batches, total_batches, time.monotonic() - t0)
    metrics["effort"] = effort
    return metrics


def format_comparison_table(rows: Sequence[Dict[str, Any]]) -> str:
    hdr = "| Effort | JSON OK | Energy MAE | HC MAE | Energy r | Mood Prec | Opposed | Trap Abstain | Sec/Track | Gate |"
    sep = "|---|---|---|---|---|---|---|---|---|---|"
    lines = [hdr, sep]
    for r in rows:
        gate = "PASS" if r.get("passed") else "FAIL"
        lines.append(
            f"| {r['effort']} | {r['json_ok_pct']}% | {r['energy_mae']} | {r['hc_energy_mae']} | "
            f"{r['energy_r']} | {r['mood_precision_pct']}% | {r['opposed_mood_pct']}% | "
            f"{r['trap_abstain_pct']}% | {r['sec_per_track']}s | {gate} |"
        )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only Local LLM auto-tagger accuracy spike (zero JIT).")
    parser.add_argument("--base-url", default=local_llm_client.local_llm_base_url() or "http://127.0.0.1:1234/v1")
    parser.add_argument("--model", default="")
    parser.add_argument("--db", default=config.DB_PATH)
    parser.add_argument("--sample-size", type=int, default=60)
    parser.add_argument("--batch-size", type=int, default=10)
    parser.add_argument("--efforts", default="off,low,medium,high")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--json-out", default="")
    args = parser.parse_args()

    api_key = local_llm_client.local_llm_api_key()
    model = select_loaded_model(args.base_url, requested_model=args.model, api_key=api_key)
    if not model:
        sys.stderr.write(
            f"No already-loaded model found at {args.base_url}. "
            "Load a model in LM Studio first (spike never triggers JIT loading).\n"
        )
        return 2
    if not os.path.exists(args.db):
        sys.stderr.write(f"Library DB not found: {args.db}\n")
        return 2

    items = sample_ground_truth_tracks(args.db, sample_size=args.sample_size, seed=args.seed)
    items.extend(dict(t) for t in SYNTHETIC_TRAPS)
    random.Random(args.seed).shuffle(items)

    efforts = [e.strip().lower() for e in args.efforts.split(",") if e.strip()]
    results = [_run_effort(items, args.base_url, model, api_key, eff, args.batch_size) for eff in efforts]
    print(f"Model (already loaded): {model} | Samples: {args.sample_size} GT + {len(SYNTHETIC_TRAPS)} traps")
    print(format_comparison_table(results))
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump({"model": model, "results": results}, fh, indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
