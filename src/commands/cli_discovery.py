"""Artist graph, taste profile, discoveries and wishlist commands.

Moved out of cli_actions.main(); each run_<flag>(args) returns True when the original block returned.
"""
import json
import os
import tempfile

from commands.cli_common import emit_json
import config
from dj import wishlist
from dj.discovery_styles import hydrate_discovery_styles, merge_discovery_sessions
import library_db
import plex_client


def run_sync_artist_graph(args):
    from dj import similarity_graph
    target_db = config.get_active_db_path()
    emit_json(similarity_graph.sync_similarity_graph(db_path=target_db))
    return True


def run_taste_profile(args):
    from dj import discovery
    emit_json({"success": True, "taste_profile": discovery.get_taste_profile(style_filter=args.style_lens)})
    return True


def _filter_dismissed_from_session(data: dict, dismissed_lower: set) -> bool:
    if not dismissed_lower or not isinstance(data, dict):
        return False
    changed = False
    for key in ("unowned_artists", "dormant_library_revisits"):
        items = data.get(key)
        if not isinstance(items, list):
            continue
        filtered = [
            item for item in items
            if not (isinstance(item, dict) and (item.get("artist_name") or "").strip().lower() in dismissed_lower)
        ]
        if len(filtered) != len(items):
            data[key] = filtered
            changed = True
    return changed


def run_last_discoveries(args):
    cache_path = os.path.join(config.APP_SUPPORT_CACHE_DIR, "last_crate_digger_session.json")
    if os.path.exists(cache_path):
        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            _filter_dismissed_from_session(data, set(wishlist.get_dismissed_artist_names()))
            unowned = data.get("unowned_artists") or []
            dormant = data.get("dormant_library_revisits") or []
            if any(not x.get("styles") for x in unowned + dormant if isinstance(x, dict)):
                hydrate_discovery_styles(unowned, dormant, style_lens=data.get("style_lens"))
            emit_json(data)
            return True
        except Exception:
            pass
    emit_json({"success": False, "error": "No cached discoveries found."})
    return True


def _write_cache_atomic(cache_path: str, payload: dict) -> None:
    cache_dir = os.path.dirname(cache_path)
    os.makedirs(cache_dir, exist_ok=True)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=cache_dir, prefix=".last_crate_digger.", suffix=".tmp", delete=False
        ) as f:
            tmp_path = f.name
            json.dump(payload, f, indent=2)
        os.replace(tmp_path, cache_path)
    except Exception:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def run_discover_artists(args):
    from dj import discovery
    res = discovery.discover_artists(
        style_lens=args.style_lens,
        lineage_focus=args.lineage_focus,
        provider=args.provider,
        model=args.model,
        unowned_count=args.unowned_count,
        dormant_count=args.dormant_count,
    )
    if res.get("success"):
        cache_path = os.path.join(config.APP_SUPPORT_CACHE_DIR, "last_crate_digger_session.json")
        if getattr(args, "append_discoveries", False) and os.path.exists(cache_path):
            try:
                with open(cache_path, "r", encoding="utf-8") as f:
                    cached = json.load(f)
                res = merge_discovery_sessions(cached, res)
            except Exception:
                pass
        _write_cache_atomic(cache_path, res)
    emit_json(res)
    return True


def run_wishlist(args):
    emit_json({"success": True, "wishlist": wishlist.get_wishlist_items()})
    return True


def run_wishlist_add(args):
    try:
        art_obj = json.loads(args.wishlist_add)
        if isinstance(art_obj, str):
            art_obj = {"artist_name": art_obj}
    except Exception:
        art_obj = {"artist_name": args.wishlist_add}
    ok = wishlist.add_to_wishlist(art_obj)
    emit_json({"success": ok, "wishlist": wishlist.get_wishlist_items()})
    return True


def run_wishlist_remove(args):
    ok = wishlist.remove_from_wishlist(args.wishlist_remove)
    emit_json({"success": ok, "wishlist": wishlist.get_wishlist_items()})
    return True


def run_wishlist_dismiss(args):
    ok = wishlist.dismiss_artist(args.wishlist_dismiss)
    if ok:
        cache_path = os.path.join(config.APP_SUPPORT_CACHE_DIR, "last_crate_digger_session.json")
        if os.path.exists(cache_path):
            try:
                with open(cache_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                dismissed_key = (args.wishlist_dismiss or "").strip().lower()
                if _filter_dismissed_from_session(data, {dismissed_key} if dismissed_key else set()):
                    _write_cache_atomic(cache_path, data)
            except Exception:
                pass
    emit_json({"success": ok, "dismissed": args.wishlist_dismiss})
    return True


def run_wishlist_export(args):
    emit_json({"success": True, "markdown": wishlist.export_wishlist_markdown()})
    return True


def run_wishlist_clear_acquired(args):
    emit_json(wishlist.clear_acquired_from_wishlist())
    return True
