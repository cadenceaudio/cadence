"""Builds the list of rating writes for a Plex <-> Navidrome sync (pure: no network, no disk).

Inputs are already-fetched data; `search_plex(title, artist)` is injected for the Navidrome-only pass.
Returns a plan dict; ratings_sync.py applies it and updates the pair snapshot.
"""
from typing import Any, Callable, Dict, List

import ratings_merge as rm
from core import ratings

CLEAR_GUARD_MIN = 20  # never clear more than max(20, 10% of snapshot pairs) in one run


def _nav_stars(song: Dict[str, Any], plex_10: float = 0.0) -> int:
    stars = int(song.get("userRating") or song.get("rating") or 0)
    if stars == 0 and song.get("starred") and ratings.whole_stars(plex_10) == 5:
        return 5  # a starred track already counts as 5 stars on the Navidrome side
    return stars


def build_plan(plex_rated, matcher, nav_songs, nav_rated, nav_starred, pairs, search_plex: Callable) -> Dict[str, Any]:
    plan: Dict[str, Any] = {
        "to_nav": [], "to_plex": [], "to_plex_artists": {}, "agreed": {}, "conflicts": [],
        "ambiguous_items": [], "clears_blocked": 0, "synced_nav_ids": set(),
        "in_sync": 0, "in_sync_approx": 0, "unmatched": 0, "ambiguous": 0,
        "matched_by_file_path": 0, "matched_by_metadata": 0, "errors": 0,
    }
    nav_by_id = {str(s.get("id")): s for s in nav_songs}
    seen_rks = set()

    def route(action, value, sid, rk, title, artist):
        if action == rm.TO_NAV:
            plan["to_nav"].append((sid, value, title, artist, rk))
        elif action == rm.TO_PLEX:
            plan["to_plex"].append((rk, value, title, sid))
            if artist:
                plan["to_plex_artists"][rk] = artist

    for t in plex_rated:
        try:
            title, artist = t.get("title") or "", t.get("grandparentTitle") or t.get("originalTitle") or ""
            r10, rk = ratings.clamp(t.get("userRating")), str(t.get("ratingKey") or "")
            if r10 <= 0 or not title or not rk:
                continue
            seen_rks.add(rk)
            hit, method = matcher.match_plex_track(t)
            if not hit:
                plan["unmatched"] += 1
                continue
            plan["matched_by_file_path" if method in ("canonical_relative_path", "unique_filename", "filename_and_album") else "matched_by_metadata"] += 1
            sid, n_stars = str(hit.get("id") or ""), _nav_stars(hit, r10)
            plan["synced_nav_ids"].add(sid)
            base = (pairs.get(rk) or {}).get("r10")
            action, value, reason = rm.decide(r10, n_stars, base, t.get("lastRatedAt"), hit.get("ratedAt"))
            if action == rm.NONE:
                plan["in_sync"] += 1
                plan["in_sync_approx"] += not ratings.is_exact("navidrome", r10, n_stars)
                plan["agreed"][rk] = {"nav_id": sid, "r10": r10}
            elif action == rm.CONFLICT:
                plan["conflicts"].append({
                    "title": title, "artist": artist, "plex": r10,
                    "navidrome_stars": n_stars, "rating_key": rk, "nav_id": sid,
                })
            else:
                route(action, value, sid, rk, title, artist)
        except Exception:
            plan["errors"] += 1

    # Ratings cleared in Plex: paired tracks that are no longer in the rated list.
    cleared = []
    if plex_rated:  # an empty Plex answer means "could not read", never "everything cleared"
        for rk, entry in pairs.items():
            hit = nav_by_id.get(str(entry.get("nav_id")))
            if rk in seen_rks or not hit or float(entry.get("r10") or 0) <= 0:
                continue
            plan["synced_nav_ids"].add(str(hit.get("id")))
            action, value, _ = rm.decide(0, _nav_stars(hit), entry.get("r10"))
            if action == rm.TO_NAV:
                cleared.append((str(hit.get("id")), 0.0, hit.get("title") or "", hit.get("artist") or "", rk))
    if len(cleared) > max(CLEAR_GUARD_MIN, len(pairs) // 10):
        plan["clears_blocked"] = len(cleared)
    else:
        plan["to_nav"].extend(cleared)

    # Navidrome-only: rated/starred there, not reached from the Plex side.
    seen_nav = set(plan["synced_nav_ids"])
    for s in list(nav_rated) + list(nav_starred):
        sid = str(s.get("id") or "")
        if not sid or sid in seen_nav:
            continue
        seen_nav.add(sid)
        try:
            n_stars = _nav_stars(s)
            n10 = ratings.from_stars(n_stars) if n_stars > 0 else (10.0 if s.get("starred") else 0.0)
            if n10 <= 0:
                continue
            p = search_plex(s.get("title") or "", s.get("artist") or "")
            if not p:
                plan["unmatched"] += 1
                continue
            if not rm.accept_match(s, p):
                plan["ambiguous"] += 1
                if len(plan["ambiguous_items"]) < 50:
                    plan["ambiguous_items"].append({
                        "title": s.get("title") or "",
                        "artist": s.get("artist") or "",
                        "plex_title": p.get("title") or "",
                        "plex_artist": p.get("grandparentTitle") or p.get("originalTitle") or "",
                        "navidrome_stars": n_stars,
                    })
                continue
            rk = str(p.get("ratingKey") or "")
            p10 = ratings.clamp(p.get("userRating"))
            base = (pairs.get(rk) or {}).get("r10")
            action, value, _ = rm.decide(p10, int(round(n10 / 2.0)) if n_stars == 0 else n_stars, base)
            if action == rm.CONFLICT:
                plan["conflicts"].append({
                    "title": s.get("title"), "artist": s.get("artist"), "plex": p10,
                    "navidrome_stars": n_stars, "rating_key": rk, "nav_id": sid,
                })
            elif action == rm.NONE:
                plan["agreed"][rk] = {"nav_id": sid, "r10": p10}
                plan["in_sync"] += 1
            elif rk:
                route(action, value, sid, rk, s.get("title") or "", s.get("artist") or "")
        except Exception:
            plan["errors"] += 1
    return plan


def describe(plan: Dict[str, Any], stats: Dict[str, Any], elapsed: float, dry_run: bool = False):
    """(one-line summary, change list) for the sync status shown in the apps."""
    n_nav, n_plex = stats["plex_to_navidrome_updated"], stats["navidrome_to_plex_updated"]
    parts = [f"{n_nav} → Navidrome, {n_plex} → Plex" if (n_nav or n_plex) else "No rating changes"]
    sync = f"{plan['in_sync']:,} in sync"
    parts.append(sync + (f" ({plan['in_sync_approx']:,} half-star approx)" if plan["in_sync_approx"] else ""))
    for count, label in ((len(plan["conflicts"]), "conflict(s) left for you"), (plan["ambiguous"], "skipped (no exact match)"),
                         (plan["unmatched"], "unmatched"), (plan["clears_blocked"], "clears held back"), (stats["errors"], "error(s)")):
        if count:
            parts.append(f"{count:,} {label}")
    parts.append(f"{elapsed:.0f}s" + (" (preview, nothing written)" if dry_run else ""))
    changes = [{"direction": "to_navidrome", "artist": a, "title": t, "stars": v / 2.0}
               for _sid, v, t, a, _rk in plan["to_nav"][:25]]
    to_plex_artists = plan.get("to_plex_artists", {})
    changes += [{"direction": "to_plex", "artist": to_plex_artists.get(rk, ""), "title": t, "stars": v / 2.0}
                for rk, v, t, _sid in plan["to_plex"][:25]]
    return " · ".join(parts), changes
