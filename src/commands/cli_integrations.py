"""Diagnostics, AudioMuse, song path, sonic depth, Last.fm, ListenBrainz and test-runner commands.

Moved out of cli_actions.main(); each run_<flag>(args) returns True when the original block returned.
"""
from commands.cli_common import emit_json
from commands import status_cache
import config
import library_db
import listenbrainz_client
import listenbrainz_fallback
import logger
import play_ledger_auto
import scrobble_health


def run_diagnostics(args):
    emit_json(logger.run_system_diagnostics(config, config.DB_PATH))
    return True


def run_test_audiomuse(args):
    from dj import audiomuse_client
    target_url = getattr(args, "url", None)
    target_token = getattr(args, "token", None)
    health = audiomuse_client.check_audiomuse_health(base_url=target_url, token=target_token)
    sample_similar = []
    if health.get("status") == "ok":
        pool = library_db.query_candidate_pool(pool_limit=1)
        if pool:
            sample_rk = pool[0]["rating_key"]
            sample_similar = audiomuse_client.get_sonically_similar_tracks(
                sample_rk, limit=5, base_url=target_url, token=target_token
            )
    emit_json({
        "success": health.get("status") == "ok",
        "health": health,
        "sample_similar_keys": sample_similar,
    })
    return True


def run_audiomuse_status(args):
    from dj import audiomuse_client
    target_url = getattr(args, "url", None)
    target_token = getattr(args, "token", None)
    status_data = audiomuse_client.get_audiomuse_status(base_url=target_url, token=target_token)
    emit_json(status_data)
    return True


def run_audiomuse_summary(args):
    from dj import audiomuse_client
    summary = audiomuse_client.get_dashboard_summary()
    emit_json({"success": True, "summary": summary})
    return True


def run_generate_song_path(args):
    from dj import sonic_journey
    res = sonic_journey.generate_song_path_journey(
        start_key=args.start_key,
        end_key=args.end_key,
        target_mood=args.end_mood or args.start_mood,
        transition_style=args.journey_style,
        steps=args.journey_steps,
        ancestry_dive=args.ancestry_dive,
    )
    emit_json(res)
    return True


def run_generate_sonic_depth(args):
    from dj import sonic_journey
    res = sonic_journey.generate_sonic_depth_mix(
        seed_key=args.seed_key,
        depth_mode=args.depth_mode,
        limit=args.depth_limit,
        spread=args.radial_spread,
    )
    emit_json(res)
    return True


def run_search_library_tracks(args):
    from dj import sonic_journey
    q = args.query or args.prompt or ""
    limit = args.limit if hasattr(args, "limit") and args.limit else 10
    tracks = sonic_journey.search_library_tracks_autocomplete(query=q, limit=limit)
    emit_json({"success": True, "tracks": tracks})
    return True


def run_test_lastfm(args):
    import lastfm_client
    target_key = getattr(args, "lastfm_api_key", None)
    target_user = getattr(args, "lastfm_username", None)
    res = lastfm_client.test_connection(api_key=target_key, username=target_user)
    should_check_health = (
        (res.get("success") and res.get("user_verified"))
        or (res.get("status") in ("pro_required", "key_suspended") and config.lastfm_enabled())
    )
    if should_check_health:
        try:
            res["scrobble_health"] = scrobble_health.check_provider("lastfm")
        except Exception:
            pass
    emit_json(res)
    return True


def run_sync_lastfm_similarity(args):
    import lastfm_client
    # Query top artists from SQLite and sync community similarity edges
    conn = library_db.get_connection()
    top_artists = [r[0] for r in conn.execute("SELECT DISTINCT artist FROM tracks WHERE artist != '' ORDER BY view_count DESC LIMIT 50;").fetchall()]
    conn.close()
    stored_edges = 0
    similarity_tuples = []
    for art in top_artists:
        sims = lastfm_client.get_similar_artists(art, limit=12)
        for s in sims:
            s_name = s.get("name")
            m_score = s.get("match_score", 0.0)
            if s_name:
                similarity_tuples.append((art, s_name, m_score, "lastfm"))
    if similarity_tuples:
        stored_edges = library_db.populate_artist_similarity_with_scores(similarity_tuples)
    emit_json({
        "success": True,
        "artists_checked": len(top_artists),
        "similarity_edges_stored": stored_edges,
    })
    return True


def run_lastfm_recent(args):
    import lastfm_client
    target_user = getattr(args, "lastfm_username", None)
    scrobbles = lastfm_client.get_user_recent_tracks(username=target_user, limit=50)
    emit_json({
        "success": True,
        "count": len(scrobbles),
        "scrobbles": scrobbles,
    })
    return True


def run_test_listenbrainz(args):
    if getattr(args, "test_listenbrainz_backup", False):
        res = listenbrainz_fallback.test_backup_connection(
            backup_url=getattr(args, "listenbrainz_backup_url", None),
            username=getattr(args, "listenbrainz_backup_username", None),
            user_token=getattr(args, "listenbrainz_backup_token", None),
        )
        res["provenance"] = listenbrainz_fallback.get_provenance()
        status_cache.invalidate("provider_summaries")
        emit_json(res)
        return True

    target_user = getattr(args, "listenbrainz_username", None)
    target_tok = getattr(args, "listenbrainz_token", None)
    target_url = getattr(args, "listenbrainz_server_url", None)
    backup_url = getattr(args, "listenbrainz_backup_url", None)
    backup_user = getattr(args, "listenbrainz_backup_username", None)
    backup_tok = getattr(args, "listenbrainz_backup_token", None)
    res = listenbrainz_client.test_connection(
        username=target_user,
        user_token=target_tok,
        server_url=target_url,
        backup_url=backup_url,
        backup_username=backup_user,
        backup_token=backup_tok,
    )
    if res.get("success") or res.get("fallback_ready"):
        try:
            res["scrobble_health"] = scrobble_health.check_provider("listenbrainz")
        except Exception:
            pass
    res["provenance"] = listenbrainz_fallback.get_provenance()
    status_cache.invalidate("provider_summaries")
    emit_json(res)
    return True


def run_listenbrainz_recent(args):
    target_user = getattr(args, "listenbrainz_username", None)
    target_tok = getattr(args, "listenbrainz_token", None)
    target_url = getattr(args, "listenbrainz_server_url", None)
    listens = listenbrainz_client.get_user_listens(
        username=target_user, count=50, user_token=target_tok, server_url=target_url
    )
    emit_json({
        "success": True,
        "count": len(listens),
        "provenance": listenbrainz_fallback.get_provenance(),
        "listens": listens,
    })
    return True


def run_clear_scrobble_cache(args):
    deleted_lfm = library_db.clear_scrobble_telemetry(provider="lastfm")
    deleted_lb = library_db.clear_scrobble_telemetry(provider="listenbrainz")
    try:
        import lastfm_client
        lastfm_client.clear_cached_scrobbles()
    except Exception:
        pass
    try:
        listenbrainz_client.clear_cached_listens()
    except Exception:
        pass
    total_deleted = deleted_lfm + deleted_lb
    emit_json({
        "success": True,
        "message": f"Successfully cleared external scrobble telemetry ({total_deleted} records purged).",
        "purged_records": total_deleted
    })
    return True


def run_sync_play_ledger(args):
    force = bool(getattr(args, "force_full_sync", False))
    emit_json(play_ledger_auto.run_sync_now(force=force))
    return True


def run_run_tests(args):
    import io
    import unittest
    stream = io.StringIO()
    loader = unittest.defaultTestLoader
    suite = loader.discover(start_dir="tests", pattern="test_*.py")
    runner = unittest.TextTestRunner(stream=stream, verbosity=2)
    result = runner.run(suite)
    emit_json({
        "success": result.wasSuccessful(),
        "tests_run": result.testsRun,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "report": stream.getvalue(),
    })
    return True
