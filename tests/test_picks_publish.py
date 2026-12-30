import json
import unittest
from datetime import datetime
from unittest import mock

import picks_publish as pp


def setUpModule():
    try:
        import _hermetic
    except ImportError:
        from tests import _hermetic
    _hermetic.no_ip_geolocation()


def _rows():
    return [{"rating_key": i, "title": f"S{i}", "artist": f"A{i % 10}", "album": "x", "year": 2000,
             "duration_ms": 200000, "genres": json.dumps(["Jazz"]), "styles": "[]", "user_rating": 0,
             "view_count": i % 4, "last_viewed_at": 0, "skip_count": 0, "is_live": 0, "is_holiday": 0}
            for i in range(60)]


class PublishTests(unittest.TestCase):
    def test_pushes_one_fixed_title_playlist(self):
        with mock.patch("picks_publish.genre_picks.load_rows", return_value=_rows()), \
                mock.patch("picks_publish.push_to_server", return_value={"success": True}) as push:
            out = pp.publish_pick("Jazz", "plex", now=datetime(2026, 11, 9))
        self.assertTrue(out["success"])
        server, payload = push.call_args[0][:2]
        self.assertEqual(server, "plex")
        self.assertEqual(payload["title"], "[Continuum] - Picks \u00b7 Jazz")
        self.assertIn("Jazz", payload["rationale"])
        self.assertGreater(len(payload["tracks"]), 0)
        self.assertEqual(push.call_args[1]["source"], "cadence_picks")

    def test_clears_older_picks_only_after_success(self):
        listing = ([(1, "[Continuum] - Picks \u2022 Funk"), (2, "[Continuum] - Picks \u2022 Jazz"),
                    (3, "[Continuum] - Flow"), (4, "My Mix")], mock.Mock())
        with mock.patch("picks_publish.genre_picks.load_rows", return_value=_rows()), \
                mock.patch("picks_publish.push_to_server", return_value={"success": True, "rating_key": 2}), \
                mock.patch("picks_publish._listing", return_value=listing):
            out = pp.publish_pick("Jazz", "plex", now=datetime(2026, 11, 9))
        listing[1].assert_called_once_with(1)
        self.assertEqual(out["replaced"], 1)

    def test_keep_two_removes_the_oldest_others(self):
        items = [(1, "[Continuum] - Picks \u2022 A"), (2, "[Continuum] - Picks \u2022 B"),
                 (3, "[Continuum] - Picks \u2022 C"), (9, "[Continuum] - Picks \u2022 New")]
        created = {1: 300, 2: 100, 3: 200}
        delete = mock.Mock()
        with mock.patch("picks_publish._listing", return_value=(items, delete)), \
                mock.patch("picks_publish.playlist_registry.lookup",
                           side_effect=lambda s, i: {"created_at": created.get(int(i), 0)}):
            removed = pp.prune_picks("plex", 9, 2)
        self.assertEqual(removed, 2)
        self.assertEqual([c.args[0] for c in delete.call_args_list], [2, 3])  # B then C; newest A and the new one stay

    def test_track_cap_setting_is_used(self):
        with mock.patch("picks_publish.genre_picks.load_rows", return_value=_rows()), \
                mock.patch("picks_publish.genre_picks.track_cap", return_value=25), \
                mock.patch("picks_publish.push_to_server", return_value={"success": True}) as push:
            pp.publish_pick("Jazz", "plex")
        self.assertLessEqual(len(push.call_args[0][1]["tracks"]), 25)

    def test_failed_send_deletes_nothing(self):
        with mock.patch("picks_publish.genre_picks.load_rows", return_value=_rows()), \
                mock.patch("picks_publish.push_to_server", return_value={"success": False, "error": "x"}), \
                mock.patch("picks_publish._listing") as lst:
            pp.publish_pick("Jazz", "plex")
        lst.assert_not_called()

    def test_existing_and_remove(self):
        listing = ([(1, "[Continuum] - Picks \u2022 Funk"), (2, "[Continuum] - Picks \u00b7 Art Pop"), (4, "My Mix")], mock.Mock())
        with mock.patch("picks_publish._listing", return_value=listing):
            self.assertEqual(pp.existing_picks("plex"), [
                {"id": "1", "title": "[Continuum] - Picks \u2022 Funk", "genre": "Funk"},
                {"id": "2", "title": "[Continuum] - Picks \u00b7 Art Pop", "genre": "Art Pop"},
            ])
            self.assertEqual(pp.remove_picks("plex")["removed"], 2)
        self.assertEqual([c.args[0] for c in listing[1].call_args_list], [1, 2])
        self.assertFalse(pp.remove_picks("spotify")["success"])

    def test_picks_title_sanitizes_hyphenated_genres(self):
        self.assertEqual(pp.picks_title("Hip-Hop"), "[Continuum] - Picks \u00b7 Hip\u2011Hop")
        self.assertEqual(pp.picks_title("Lo-Fi Beats"), "[Continuum] - Picks \u00b7 Lo\u2011Fi Beats")

    def test_status_only_lists_enabled_servers(self):
        with mock.patch("picks_publish.servers.is_enabled", side_effect=lambda s: s in ("plex", "navidrome")), \
                mock.patch("picks_publish.existing_picks", return_value=[]):
            self.assertEqual(set(pp.picks_status()["servers"]), {"plex", "navidrome"})

    def test_active_servers_honors_core_servers_is_enabled(self):
        with mock.patch("picks_publish.servers.is_enabled", side_effect=lambda s: s in ("plex", "jellyfin")):
            self.assertEqual(pp.active_servers(), ["plex", "jellyfin"])

    def test_today_top_genre_prefers_pinned(self):
        with mock.patch("picks_publish.genre_picks.load_rows", return_value=_rows()):
            genre = pp.today_top_genre(now=datetime(2026, 11, 9, 12))
        self.assertEqual(genre, "Jazz")  # the only genre big enough to be eligible in _rows()

    def test_today_top_genre_none_when_no_picks(self):
        with mock.patch("picks_publish.genre_picks.load_rows", return_value=[]):
            self.assertIsNone(pp.today_top_genre(now=datetime(2026, 11, 9, 12)))

    def test_publish_today_sends_top_genre_to_every_target(self):
        with mock.patch("picks_publish.genre_picks.load_rows", return_value=_rows()), \
                mock.patch("picks_publish.push_to_server", return_value={"success": True}) as push:
            out = pp.publish_today(targets=["plex", "navidrome"], now=datetime(2026, 11, 9, 12))
        self.assertTrue(out["success"])
        self.assertEqual(out["genre"], "Jazz")
        self.assertEqual(set(out["sent_to"]), {"plex", "navidrome"})
        self.assertEqual(push.call_count, 2)

    def test_publish_today_no_active_server(self):
        with mock.patch("picks_publish.genre_picks.load_rows", return_value=_rows()):
            out = pp.publish_today(targets=[], now=datetime(2026, 11, 9, 12))
        self.assertFalse(out["success"])
        self.assertEqual(out["genre"], "Jazz")

    def test_publish_today_no_picks_at_all(self):
        with mock.patch("picks_publish.genre_picks.load_rows", return_value=[]):
            out = pp.publish_today(targets=["plex"], now=datetime(2026, 11, 9, 12))
        self.assertFalse(out["success"])
        self.assertNotIn("genre", out)

    def test_auto_publish_off_by_default(self):
        with mock.patch("picks_publish.config.get_config", return_value="false"), \
                mock.patch("picks_publish.publish_today") as publish:
            out = pp.check_and_run_auto_publish()
        self.assertEqual(out, {"success": True, "action": "disabled"})
        publish.assert_not_called()

    def test_auto_publish_runs_once_per_day_when_enabled(self):
        with mock.patch("picks_publish.config.get_config", return_value="true"), \
                mock.patch("picks_publish.genre_picks.load_state", return_value={}), \
                mock.patch("picks_publish.genre_picks.save_state") as save, \
                mock.patch("picks_publish.publish_today", return_value={"success": True, "genre": "Jazz", "sent_to": ["plex"]}) as publish:
            out = pp.check_and_run_auto_publish(now=datetime(2026, 11, 9, 7))
        self.assertEqual(out["action"], "published")
        publish.assert_called_once()
        save.assert_called_once()
        self.assertEqual(save.call_args[0][0]["last_auto_published_date"], "2026-11-09")

    def test_auto_publish_skips_if_already_done_today(self):
        with mock.patch("picks_publish.config.get_config", return_value="true"), \
                mock.patch("picks_publish.genre_picks.load_state", return_value={"last_auto_published_date": "2026-11-09"}), \
                mock.patch("picks_publish.publish_today") as publish:
            out = pp.check_and_run_auto_publish(now=datetime(2026, 11, 9, 19))
        self.assertEqual(out["action"], "already_published_today")
        publish.assert_not_called()

    def test_rejects_unknown_genre_and_server(self):
        with mock.patch("picks_publish.genre_picks.load_rows", return_value=_rows()), \
                mock.patch("picks_publish.push_to_server") as push:
            self.assertFalse(pp.publish_pick("Polka", "plex")["success"])
            self.assertFalse(pp.publish_pick("Jazz", "spotify")["success"])
        push.assert_not_called()

    def test_existing_picks_includes_pushed_at_from_listing_and_registry(self):
        listing = (
            [(1, "[Continuum] - Picks \u2022 Funk", 1_765_000_000), (2, "[Continuum] - Picks \u00b7 Art Pop", 0)],
            mock.Mock(),
        )
        reg_map = {"2": {"updated_at": 1_764_900_000}}
        with mock.patch("picks_publish._listing", return_value=listing), \
                mock.patch("picks_publish.playlist_registry.lookup", side_effect=lambda sv, pid: reg_map.get(str(pid))):
            got = pp.existing_picks("plex")
        self.assertEqual(got, [
            {"id": "1", "title": "[Continuum] - Picks \u2022 Funk", "genre": "Funk", "pushed_at": 1_765_000_000},
            {"id": "2", "title": "[Continuum] - Picks \u00b7 Art Pop", "genre": "Art Pop", "pushed_at": 1_764_900_000},
        ])

    def test_remove_picks_by_genre_only_deletes_matching_genre(self):
        delete_mock = mock.Mock(return_value={"success": True})
        listing = (
            [(1, "[Continuum] - Picks \u2022 Funk", 100), (2, "[Continuum] - Picks \u00b7 Hip\u2011Hop", 200)],
            delete_mock,
        )
        with mock.patch("picks_publish._listing", return_value=listing), \
                mock.patch("picks_publish.playlist_registry.forget") as forget_mock:
            res = pp.remove_picks("plex", genre="Hip-Hop")
        self.assertTrue(res["success"])
        self.assertEqual(res["removed"], 1)
        delete_mock.assert_called_once_with(2)
        forget_mock.assert_called_once_with("plex", "2")

    def test_refresh_pushed_picks_by_genre_filters_matching_genre(self):
        existing = [
            {"id": "1", "title": "[Continuum] - Picks \u00b7 Downtempo", "genre": "Downtempo", "pushed_at": 100},
            {"id": "2", "title": "[Continuum] - Picks \u00b7 Post\u2011Punk", "genre": "Post\u2011Punk", "pushed_at": 200},
        ]
        with mock.patch("picks_publish.active_servers", return_value=["plex"]), \
                mock.patch("picks_publish.existing_picks", return_value=existing), \
                mock.patch("picks_publish.publish_pick", return_value={"success": True}) as pub_mock:
            res = pp.refresh_pushed_picks(genre="Post-Punk")
        self.assertTrue(res["success"])
        self.assertEqual(res["refreshed"], 1)
        pub_mock.assert_called_once()
        self.assertEqual(pub_mock.call_args[0][0], "Post\u2011Punk")

    def test_today_top_genre_rotates_past_pinned_when_unpinned_available(self):
        fake_picks = {
            "picks": [
                {"genre": "Lo-Fi", "reason": "pinned"},
                {"genre": "Soul", "reason": "morning, a favorite"},
            ]
        }
        with mock.patch("picks_publish.genre_picks.build_picks", return_value=fake_picks):
            self.assertEqual(pp.today_top_genre(now=datetime(2026, 11, 9, 8)), "Soul")

    def test_auto_publish_and_refresh_wait_for_morning_schedule(self):
        with mock.patch("picks_publish.config.get_config", side_effect=lambda k, d="": {
            "ENABLE_PICKS_AUTOPUBLISH": "true",
            "PICKS_REFRESH_PUSHED": "weekly",
            "DAILY_PULSE_TIME": "07:00",
        }.get(k, d)), \
                mock.patch("picks_publish.publish_today") as pub_mock, \
                mock.patch("picks_publish.refresh_pushed_picks") as ref_mock:
            out_pub = pp.check_and_run_auto_publish(now=datetime(2026, 11, 9, 0, 5))
            out_ref = pp.check_and_run_auto_refresh_pushed(now=datetime(2026, 11, 9, 0, 5))
        self.assertEqual(out_pub["action"], "before_schedule_time")
        self.assertEqual(out_ref["action"], "before_schedule_time")
        pub_mock.assert_not_called()
        ref_mock.assert_not_called()

    def test_auto_refresh_skips_genre_published_in_same_tick_or_day(self):
        existing = [
            {"id": "1", "title": "[Continuum] - Picks \u00b7 Jazz", "genre": "Jazz", "pushed_at": 100},
            {"id": "2", "title": "[Continuum] - Picks \u00b7 Soul", "genre": "Soul", "pushed_at": 200},
        ]
        state = {"last_auto_published_date": "2026-11-09", "last_auto_published_genre": "Soul"}
        with mock.patch("picks_publish.config.get_config", side_effect=lambda k, d="": {
            "PICKS_REFRESH_PUSHED": "weekly",
            "DAILY_PULSE_TIME": "07:00",
        }.get(k, d)), \
                mock.patch("picks_publish.active_servers", return_value=["plex"]), \
                mock.patch("picks_publish.existing_picks", return_value=existing), \
                mock.patch("picks_publish.genre_picks.load_state", return_value=dict(state)), \
                mock.patch("picks_publish.genre_picks.save_state"), \
                mock.patch("picks_publish.publish_pick", return_value={"success": True}) as pub_mock:
            res = pp.check_and_run_auto_refresh_pushed(now=datetime(2026, 11, 9, 8, 0), skip_genres=["Soul"])
        self.assertEqual(res["action"], "refreshed")
        self.assertEqual(res["refreshed"], 1)
        pub_mock.assert_called_once()
        self.assertEqual(pub_mock.call_args[0][0], "Jazz")

    def test_publish_pick_records_and_applies_recent_published_cooldown(self):
        import genre_picks_tracks as gpt
        state = {}
        now_ts = 1_700_000_000.0
        tracks_a = [{"rating_key": 1, "artist": "Artist A"}, {"rating_key": 2, "artist": "Artist B"}]
        gpt.record_published_pick(state, "Jazz", tracks_a, now_ts)
        self.assertEqual(len(state["recent_published"]), 1)
        artists, keys = gpt.recent_publish_penalties(state, now_ts + 86400)
        self.assertIn("artista", artists)
        self.assertEqual(keys, {1, 2})
        # Expired beyond 14 days
        artists_old, keys_old = gpt.recent_publish_penalties(state, now_ts + 15 * 86400)
        self.assertEqual(artists_old, {})
        self.assertEqual(keys_old, set())


if __name__ == "__main__":
    unittest.main()
