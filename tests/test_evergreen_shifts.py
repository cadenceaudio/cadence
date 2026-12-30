"""Unit tests for Evergreen by Shift (`evergreen_shifts`) Continuous playlist mode."""
import os
import sys
import unittest
from datetime import datetime
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from core import playlist_classes as pc  # noqa: E402
from core import playlist_registry as reg  # noqa: E402
from dj import archive_labels  # noqa: E402
import plex_roster  # noqa: E402
from pulse import adoption, context, living, retention, retention_jellyfin  # noqa: E402


def _reset_registry():
    for path in (reg._path(), reg._path() + ".lock"):
        if os.path.exists(path):
            os.remove(path)


class TestEvergreenShiftClassificationAndRotation(unittest.TestCase):
    def setUp(self):
        _reset_registry()

    def tearDown(self):
        _reset_registry()

    def test_shift_titles_classify_as_continuous_and_not_managed(self):
        for title in pc.CONTINUOUS_SHIFT_TITLES:
            self.assertTrue(pc.is_continuous(title), title)
            self.assertTrue(pc.is_daily_pulse(title), title)
            self.assertEqual(pc.classify(title), "continuous", title)
            self.assertFalse(pc.is_managed(title), title)
            self.assertTrue(plex_roster.is_daily_title(title), title)

    def test_continuous_title_for_and_active_daily_titles(self):
        self.assertEqual(pc.continuous_title_for("evergreen", "afternoon"), "[Continuum] - Flow")
        self.assertEqual(pc.continuous_title_for("evergreen_shifts", "pre_morning"), "[Continuum] - Flow · Morning")
        self.assertEqual(pc.continuous_title_for("evergreen_shifts", "morning"), "[Continuum] - Flow · Morning")
        self.assertEqual(pc.continuous_title_for("evergreen_shifts", "afternoon"), "[Continuum] - Flow · Afternoon")
        self.assertEqual(pc.continuous_title_for("evergreen_shifts", "evening"), "[Continuum] - Flow · Evening")
        self.assertEqual(pc.continuous_title_for("evergreen_shifts", "night"), "[Continuum] - Flow · Evening")

        self.assertEqual(pc.active_daily_titles("evergreen", "Friday"), ["[Continuum] - Flow"])
        self.assertEqual(pc.active_daily_titles("rolling", "Friday"), ["[Continuum] - Daily • Friday"])
        self.assertEqual(
            pc.active_daily_titles("evergreen_shifts", "Friday"),
            list(pc.CONTINUOUS_SHIFT_TITLES),
        )
        # Legacy [Cadence] prefixes remain recognized so existing playlists are not orphaned
        self.assertEqual(pc.continuous_slot("[Cadence] - Continuous"), "single")
        self.assertEqual(pc.continuous_slot("[Cadence] - Continuous · Afternoon"), "afternoon")
        self.assertEqual(pc.classify("[Cadence] - Daily • Monday"), "daily")
        self.assertEqual(pc.classify("[Cadence AI] - Mix"), "managed")
        self.assertEqual(pc.classify("[Cadence Fit] - Push"), "managed")
        self.assertTrue(pc.is_cadence_pick("[Cadence] - Picks · Jazz"))

    def test_rotation_victims_dedupes_continuous_per_slot_and_survives_rename(self):
        reg.record("plex", "m-old-renamed", "[Continuum] - Flow · Morning")
        reg.record("plex", "m-new", "[Continuum] - Flow · Morning")
        reg.record("plex", "a-1", "[Continuum] - Flow · Afternoon")
        reg.record("plex", "e-1", "[Continuum] - Flow · Evening")

        items = [
            {"rating_key": "m-old-renamed", "title": "My Renamed Morning Mix", "updated_at": 100},
            {"rating_key": "a-1", "title": "[Continuum] - Flow · Afternoon", "updated_at": 150},
            {"rating_key": "e-1", "title": "[Continuum] - Flow · Evening", "updated_at": 200},
            {"rating_key": "m-new", "title": "[Continuum] - Flow · Morning", "updated_at": 300},
        ]
        victims = pc.rotation_victims(
            items,
            kind_of=lambda p: reg.kind_of("plex", p["rating_key"], p["title"]),
            sort_key=lambda p: p["updated_at"],
            window=5,
            slot_of=lambda p: reg.continuous_slot_of("plex", p["rating_key"], p["title"]),
        )
        self.assertEqual([v["rating_key"] for v in victims], ["m-old-renamed"])
        self.assertEqual(reg.continuous_slot_of("plex", "m-old-renamed", "My Renamed Morning Mix"), "morning")

    def test_plex_roster_exempts_all_continuous_shifts(self):
        playlists = [
            {"rating_key": "1", "title": "[Continuum] - Flow · Morning", "updated_at": 10},
            {"rating_key": "2", "title": "[Continuum] - Flow · Afternoon", "updated_at": 20},
            {"rating_key": "3", "title": "[Continuum] - Flow · Evening", "updated_at": 30},
            {"rating_key": "4", "title": "[Continuum AI] - Old Mix", "updated_at": 40},
            {"rating_key": "5", "title": "[Continuum AI] - Newer Mix", "updated_at": 50},
        ]
        victims = plex_roster.roster_victims(playlists, limit=2)
        self.assertEqual([v["rating_key"] for v in victims], ["4"])

    def test_archive_labels_do_not_double_suffix_shift_titles(self):
        shift_title = "[Continuum] - Flow · Afternoon"
        stage = archive_labels.cycle_stage_for(shift_title, pushed_at_iso="2026-11-14T19:00:00Z")
        self.assertEqual(stage, "afternoon")
        self.assertEqual(archive_labels.display_title(shift_title, stage), shift_title)
        self.assertEqual(
            archive_labels.display_title("[Continuum] - Flow", "afternoon"),
            "[Continuum] - Flow · Afternoon",
        )


class TestEvergreenShiftPromptCleanupAndAdoption(unittest.TestCase):
    def test_compose_prompt_resolves_shift_title_by_phase(self):
        now = datetime(2026, 11, 14, 14, 0, 0)
        cfg = lambda k, d="": {"CADENCE_LIFECYCLE_MODEL": "evergreen_shifts"}.get(k, d)
        mock_snapshot = [
            {"name": "readiness", "status": "live", "source": "csv", "age_s": 0, "value": {"tier": "balanced", "summary": "Balanced readiness", "trained_today": False}},
            {"name": "workout", "status": "missing", "source": "none", "age_s": 0, "value": None},
            {"name": "weather", "status": "missing", "source": "none", "age_s": 0, "value": None},
            {"name": "listening", "status": "missing", "source": "none", "age_s": 0, "value": None},
        ]

        def fake_hook(name, default):
            return cfg if name == "get_config" else default

        with mock.patch("pulse.context.resolve_hook", side_effect=fake_hook), \
             mock.patch("pulse.signals.build_signal_snapshot", return_value=mock_snapshot):
            for phase, expected in [
                ("pre_morning", "[Continuum] - Flow · Morning"),
                ("morning", "[Continuum] - Flow · Morning"),
                ("afternoon", "[Continuum] - Flow · Afternoon"),
                ("evening", "[Continuum] - Flow · Evening"),
                ("night", "[Continuum] - Flow · Evening"),
            ]:
                out = context.compose_daily_pulse_prompt(dt=now, phase=phase)
                self.assertEqual(out["title"], expected)

    def test_clean_all_daily_playlists_preserves_all_shifts_when_keep_current(self):
        cfg = lambda k, d="": {
            "CADENCE_LIFECYCLE_MODEL": "evergreen_shifts",
            "ENABLE_PLEX": "true",
            "ENABLE_NAVIDROME": "true",
        }.get(k, d)
        plex_c = mock.MagicMock()
        plex_c.get_ai_playlists.return_value = {
            "success": True,
            "playlists": [
                {"rating_key": "1", "title": "[Continuum] - Flow · Morning"},
                {"rating_key": "2", "title": "[Continuum] - Flow · Afternoon"},
                {"rating_key": "3", "title": "[Continuum] - Flow · Evening"},
                {"rating_key": "4", "title": "[Continuum] - Flow"},
                {"rating_key": "5", "title": "[Continuum] - Daily • Monday"},
                {"rating_key": "6", "title": "[Continuum AI] - Synthwave"},
            ],
        }
        plex_c.delete_playlist.return_value = {"success": True}

        def fake_hook(name, default):
            return {"get_config": cfg, "plex_client": plex_c}.get(name, default)

        nav_lists = {
            "success": True,
            "playlists": [
                {"id": "n1", "name": "[Continuum] - Flow · Morning"},
                {"id": "n2", "name": "[Continuum] - Flow · Afternoon"},
                {"id": "n3", "name": "[Continuum] - Flow"},
                {"id": "n4", "name": "[Continuum Fit] - Push Day"},
            ],
        }
        with mock.patch("pulse.retention.resolve_hook", side_effect=fake_hook), \
             mock.patch("navidrome_client.get_navidrome_playlists", return_value=nav_lists), \
             mock.patch("navidrome_client.delete_navidrome_playlist", return_value={"success": True}) as nav_del:
            res = retention.clean_all_daily_playlists(keep_current=True, base_url="http://plex", token="tok")

        self.assertTrue(res["success"])
        plex_deleted = [call.args[0] for call in plex_c.delete_playlist.call_args_list]
        self.assertEqual(sorted(plex_deleted), ["4", "5"])
        nav_del.assert_called_once_with("n3")

    def test_plex_navidrome_jellyfin_adoption_across_shifts(self):
        sched = datetime(2026, 11, 14, 7, 30, 0)
        today_str = "2026-11-14"
        st = {"phases_completed": []}

        # Plex returns Morning and Afternoon updated today
        t_morning = int(datetime(2026, 11, 14, 8, 15, 0).timestamp())
        t_afternoon = int(datetime(2026, 11, 14, 13, 45, 0).timestamp())
        plex_playlists = [
            {"rating_key": "11", "title": "[Continuum] - Flow · Morning", "updated_at": t_morning},
            {"rating_key": "22", "title": "[Continuum] - Flow · Afternoon", "updated_at": t_afternoon},
        ]
        with mock.patch("pulse.adoption.get_active_circadian_phase", side_effect=["morning", "afternoon"]):
            adopted = adoption.adopt_plex_playlists(plex_playlists, st, sched, today_str, "Saturday")

        self.assertTrue(adopted)
        self.assertEqual(st["phases_completed"], ["morning", "afternoon"])
        self.assertEqual(st["active_playlist_ids"], {"morning": "11", "afternoon": "22"})
        self.assertEqual(st["active_playlist_id"], "22")
        self.assertEqual(st["last_completed_title"], "[Continuum] - Flow · Afternoon")

        now_afternoon = datetime(2026, 11, 14, 14, 0, 0)
        self.assertTrue(adoption.navidrome_adoptable(
            {"name": "[Continuum] - Flow · Evening", "changed": datetime(2026, 11, 14, 14, 0, 0).astimezone().isoformat()},
            today_str, now_afternoon, sched,
        ))
        self.assertTrue(adoption.jellyfin_adoptable(
            {"Name": "[Continuum] - Flow · Morning", "DateCreated": datetime(2026, 11, 14, 8, 15, 0).astimezone().isoformat()},
            today_str, now_afternoon, sched,
        ))

        jf_state, saved = {}, []
        cfg = lambda k, d="": {"ENABLE_JELLYFIN": "true"}.get(k, d)
        jf_list = {"success": True, "playlists": [
            {"Id": "jf-e", "Name": "[Continuum] - Flow · Evening", "DateCreated": datetime(2026, 11, 14, 19, 45, 0).astimezone().isoformat()},
        ]}
        with mock.patch("pulse.retention_jellyfin.jp.get_jellyfin_playlists", return_value=jf_list):
            out = retention_jellyfin.adopt_if_done(jf_state, now_afternoon, sched, today_str, cfg, saved.append, lambda **kw: {"ok": 1})
        self.assertEqual(out["action"], "already_completed")
        self.assertEqual(jf_state["active_playlist_ids"].get("evening"), "jf-e")

    def test_living_shift_playback_guard_checks_slot_id_and_title(self):
        cfg = lambda k, d="": {"CADENCE_LIFECYCLE_MODEL": "evergreen_shifts"}.get(k, d)
        fake_state = {
            "active_playlist_id": "morning-rk",
            "last_completed_title": "[Continuum] - Flow · Morning",
            "active_playlist_ids": {"morning": "morning-rk", "afternoon": "afternoon-rk"},
        }
        with mock.patch("pulse.living.resolve_hook", return_value=cfg), \
             mock.patch("pulse.scheduler.load_daily_pulse_state", return_value=fake_state), \
             mock.patch("pulse.scheduler.save_daily_pulse_state"), \
             mock.patch("pulse.living.is_active_playback_playing", return_value=False) as guard_mock, \
             mock.patch("pulse.living.calculate_shift_duration", return_value=90), \
             mock.patch("pulse.orchestrator.generate_daily_pulse", return_value={"success": True, "action": "pushed"}):
            res = living.execute_living_daypart_shift("afternoon", "2026-11-14", base_url="http://plex", token="tok")

        self.assertTrue(res["success"])
        guard_mock.assert_called_once_with(
            rating_key="afternoon-rk",
            playlist_title="[Continuum] - Flow · Afternoon",
            base_url="http://plex",
            token="tok",
        )


if __name__ == "__main__":
    unittest.main()
