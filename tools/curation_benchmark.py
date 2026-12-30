"""Isolated stage-only Daily Pulse run on a COPY of the app data.
usage: curation_benchmark.py <run_dir> <model> <label> [minutes]; use tools/curation_benchmark_run.sh to copy the snapshot and run."""
import json, os, sys, time, collections, statistics
run_dir, model, label = sys.argv[1:4]
minutes = int(sys.argv[4]) if len(sys.argv) > 4 else 180
os.environ["CADENCE_APP_SUPPORT_DIR"] = run_dir
os.environ["DAILY_PULSE_MODEL"] = model
sys.path.insert(0, os.environ.get("HARNESS_SRC", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")))
import config, library_db  # noqa: E402
from dj import flow_order, pool_rank  # noqa: E402
from pulse.orchestrator import generate_daily_pulse  # noqa: E402
os.environ["DAILY_PULSE_MODEL"] = model  # config import injects the vault value over the env: set it again after import

def ledger():
    try:
        return json.load(open(os.path.join(config.APP_SUPPORT_STATE_DIR, "ai_usage_ledger.json"))).get("per_model_30d", {})
    except Exception:
        return {}

from dj import movements  # noqa: E402
_orig_mc = movements.movement_catalog
_cap = {}
def _wrap(*a, **k):
    r = _orig_mc(*a, **k)
    if r:
        _cap["text"] = r[0]
    return r
movements.movement_catalog = _wrap
before = ledger()
t0 = time.time()
try:
    res = generate_daily_pulse(duration_minutes=minutes, curation_mode="balanced", push_immediately=False,
                               dual_compare=False, manual_push=True)
    err = None if res.get("success", True) else str(res.get("error"))
except Exception as exc:  # noqa: BLE001
    res, err = {}, f"{type(exc).__name__}: {exc}"
elapsed = round(time.time() - t0, 1)
out = {"label": label, "model": model, "env_model_seen": os.environ.get("DAILY_PULSE_MODEL"), "minutes": minutes, "elapsed_s": elapsed, "error": err}
pp = config.PENDING_PLAYLIST_JSON
try:
    env = json.load(open(pp))
    tracks = env["tracks"]
    real = [t for t in tracks if not t.get("is_sonic_bridge")]
    rep = flow_order.flow_report(real)
    backfill = sum(1 for t in real if "Extended session" in str(t.get("reason", "")))
    names = [flow_order._artist(t) for t in real]
    adj = sum(1 for a, b in zip(names, names[1:]) if a and a == b)
    sc = (env.get("daily_context_summary") or {})
    key = (sc.get("pulse_context") or {}).get("archetype_key", "")
    prof = pool_rank.target_profile({"pulse_context": {"archetype_key": key}}, {})
    on = opp = known = 0
    for t in real:
        row = library_db.get_track_by_rating_key(t["rating_key"]) or {}
        m = pool_rank._tags(row.get("moods"))
        if m:
            known += 1
            on += bool(m & prof["moods"]); opp += bool(m & prof["opposed"])
    gc = collections.Counter()
    for t in real:
        row = library_db.get_track_by_rating_key(t["rating_key"]) or {}
        for g in list(flow_order._specific(row))[:1]: gc[g] += 1
    sec, cur = {}, None
    for line in (_cap.get("text") or "").splitlines():
        if line.startswith("== "):
            cur = line.split()[2].rstrip(":")
        elif "|" in line and cur:
            try:
                sec[int(line.split("|")[0])] = cur
            except ValueError:
                pass
    seq = "".join(sec.get(int(t["rating_key"]), "-") for t in real)
    idx = [ord(c) for c in seq if c != "-"]
    out["section_seq"] = seq
    out["section_monotonic"] = round(sum(1 for a, b in zip(idx, idx[1:]) if b >= a) / max(1, len(idx) - 1), 2)
    out["section_runs"] = sum(1 for a, b in zip(seq, seq[1:]) if a != b) + 1
    prov = {m["module_id"]: str(m.get("data_returned"))[:200] for m in (env.get("curation_provenance") or {}).get("modules", [])}
    out.update({
        "created": env.get("created_at_iso"), "provider": env.get("provider"), "model_used": env.get("model"),
        "archetype": key, "tracks": len(tracks), "bridges": len(tracks) - len(real), "llm_tracks": len(real) - backfill, "backfill_tracks": backfill,
        "duration_min": env.get("duration_minutes"), "mean_step": rep.get("mean_step"), "jump_share": round(rep["jumps"] / max(1, rep["transitions"]), 2),
        "sonic_adjacent": rep.get("sonic_adjacent"), "sonic_build": {k: v for k, v in __import__("dj.sonic_graph", fromlist=["x"]).LAST_BUILD.items() if k != "seed_names"},
        "style_families": rep.get("style_families"), "era_span": rep.get("era_span"), "adjacent_same_artist": adj,
        "max_repeat_artist": max(collections.Counter(names).values()) if names else 0,
        "on_theme_mood_share": round(on / max(1, known), 2), "opposed_mood_share": round(opp / max(1, known), 2),
        "top_styles": gc.most_common(5), "title": env.get("title"), "rationale": str(env.get("rationale"))[:240],
        "llm_curator": prov.get("llm_curator"), "worst": rep.get("worst"),
        "order": [f"{t['artist']} - {t['title']}" for t in tracks],
    })
except Exception as exc:  # noqa: BLE001
    out["analysis_error"] = f"{type(exc).__name__}: {exc}"
after = ledger()
out["ledger_delta"] = {k: v for k, v in after.items() if v != before.get(k)}
json.dump(out, open(os.path.join(os.path.dirname(os.path.dirname(run_dir.rstrip("/"))), "results", f"{label}.json"), "w"), indent=1, default=str)
print(json.dumps({k: out.get(k) for k in ("label", "model", "elapsed_s", "error", "tracks", "llm_tracks", "backfill_tracks", "mean_step", "jump_share", "adjacent_same_artist", "on_theme_mood_share", "opposed_mood_share")}))
