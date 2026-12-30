"""Which web actions need a device's Edit permission.

Read-only devices can browse, generate, publish and sync. Edit is required to change settings, delete
playlists/archives, and edit the staged queue or wishlist. The master pairing key always has Edit.
"""

EDIT_ACTIONS = frozenset({
    # settings and schedule
    "app_settings_update", "fit_genres_set", "fit_routine_clear", "set_staged_bridges", "toggle_push",
    "clear_daily_pulse_history", "reset_mix_ratings", "skip_next_shift",
    "set_location", "clear_location",
    # destructive
    "delete_playlist", "delete_archived", "picks_remove", "personal_mix_remove",
    # staged queue
    "move_track", "add_track", "remove_track", "swap_track", "swap_pending", "clear_pending",
    "queue_park", "queue_activate", "queue_discard",
    # wishlist & ratings conflicts
    "wishlist_add", "wishlist_remove", "wishlist_dismiss", "wishlist_clear_acquired",
    "ratings_resolve_conflict",
})

READ_ONLY_MESSAGE = "This device is read-only. Enable Edit for it in Remote Web Access on the Mac."


def denied(name, can_edit):
    """Returns the 403 payload when `name` needs Edit and the caller lacks it, else None."""
    if name in EDIT_ACTIONS and not can_edit:
        return {"success": False, "error": READ_ONLY_MESSAGE, "code": "edit_not_allowed"}
    return None
