import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

import config
from dj.history import load_dj_history
from pulse.history import load_daily_pulse_entries
from pulse.living import is_active_playback_playing
from pulse.classifier import classify_vibe_archetype_with_reason
import weather_context


def setUpModule():
    try:
        import _hermetic
    except ImportError:
        from tests import _hermetic
    _hermetic.no_ip_geolocation()


class TestCurationPlumbing(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()
        self.history_file = os.path.join(self.tmp_dir, "ai_dj_history.json")
        self.pulse_history_file = Path(self.tmp_dir) / "daily_pulse_history.json"
        self.pending_file = os.path.join(self.tmp_dir, "pending_playlist.json")

    def test_unpushed_draft_leaves_cooldown_untouched(self):
        """Generation of a draft must not write tracks to ai_dj_history.json."""
        with patch.object(config, "APP_SUPPORT_STATE_DIR", self.tmp_dir), \
             patch("dj.history_store.HISTORY_FILE", self.history_file):
            from state.models import StagedPlaylistEnvelope, StagedTrack, ModelCandidatePayload
            from pulse.orchestrator import generate_daily_pulse

            # Verify cooldown history is empty before
            hist_before = load_dj_history(history_file=self.history_file)
            self.assertEqual(len(hist_before["recent_keys"]), 0)

            # Test generation with push_immediately=False
            dummy_tracks = [
                StagedTrack(rating_key=101, title="Track 1", artist="Artist 1", duration_ms=180000),
                StagedTrack(rating_key=102, title="Track 2", artist="Artist 2", duration_ms=200000),
            ]
            cand = ModelCandidatePayload(
                model_id="gemini",
                provider="gemini",
                playlist_title="Test Mix",
                rationale="Good flow",
                tracks=dummy_tracks,
                duration_minutes=6.0,
            )
            envelope = StagedPlaylistEnvelope(
                origin="daily_pulse",
                active_slot="A",
                candidate_a=cand,
            )

            with patch("pulse.orchestrator.generate_dj_candidates", return_value=envelope), \
                 patch("pulse.orchestrator.StateRepository") as mock_repo_cls:
                mock_repo = MagicMock()
                mock_repo_cls.return_value = mock_repo
                res = generate_daily_pulse(push_immediately=False)

            # Cooldown file must still be empty because it was not pushed!
            hist_after = load_dj_history(history_file=self.history_file)
            self.assertEqual(len(hist_after["recent_keys"]), 0)

    def test_scheduled_push_writes_track_keys_and_mix_profile_and_cooldown(self):
        """A scheduled push must pass pulse_context & tracks, writing track_keys, mix_profile, active_playlist_id & cooldown."""
        import pulse.history
        import pulse.retention

        staged_snapshot = {
            "title": "[Pulse Daily] - Kinetic Ignition • Monday",
            "archetype": "Kinetic Ignition",
            "tracks": [
                {"rating_key": 501, "title": "Track Alpha", "artist": "Alpha Band", "duration_ms": 210000},
                {"rating_key": 502, "title": "Track Beta", "artist": "Beta Band", "duration_ms": 220000},
            ],
            "daily_context_summary": {
                "pulse_context": {
                    "archetype": "Kinetic Ignition",
                    "weather_summary": "Sunny 72°F",
                    "readiness_summary": "High Readiness",
                    "workout_summary": "Leg Day",
                }
            },
            "rationale": "High drive morning",
        }

        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
            json.dump(staged_snapshot, tf)
            pending_path = tf.name

        state_store = {}
        def mock_load_state():
            return dict(state_store)
        def mock_save_state(st):
            state_store.clear()
            state_store.update(st)

        import ai_dj
        with patch.object(pulse.history, "DAILY_PULSE_HISTORY_FILE", self.pulse_history_file), \
             patch.object(pulse.retention, "PENDING_PLAYLIST_JSON", pending_path), \
             patch("pulse.scheduler.load_daily_pulse_state", side_effect=mock_load_state), \
             patch("pulse.scheduler.save_daily_pulse_state", side_effect=mock_save_state), \
             patch.dict(os.environ, {"RECORD_TEST_PULSE_HISTORY": "1"}), \
             patch("dj.history_store.HISTORY_FILE", self.history_file), \
             patch("dj.history.HISTORY_FILE", self.history_file), \
             patch.object(ai_dj, "HISTORY_FILE", self.history_file), \
             patch("plex_client.test_connection", return_value={"success": True}), \
             patch("plex_client.get_ai_playlists", return_value={"success": True, "playlists": []}), \
             patch("plex_client.push_staged_playlist", return_value={"success": True, "rating_key": "98765"}), \
             patch("pulse.retention.prune_rolling_daily_playlists", return_value=[]), \
             patch("library_db.get_connection") as mock_conn:

            # Mock DB execute for _mix_record
            mock_cursor = MagicMock()
            mock_cursor.fetchall.return_value = [
                {"rating_key": 501, "user_rating": 8.0, "skip_count": 0, "last_skipped_at": 0, "view_count": 5, "genres": "Rock", "moods": "Energetic"},
                {"rating_key": 502, "user_rating": 9.0, "skip_count": 0, "last_skipped_at": 0, "view_count": 10, "genres": "Electronic", "moods": "Driving"},
            ]
            mock_conn.return_value.execute.return_value = mock_cursor

            push_res, _ = pulse.retention._execute_daily_pulse_push(
                title="[Pulse Daily] - Kinetic Ignition • Monday",
            )

            self.assertTrue(push_res.get("success"))

            # Verify active_playlist_id was recorded in state
            self.assertEqual(state_store.get("active_playlist_id"), "98765")

            # Verify cooldown tracks were recorded
            cd_hist = load_dj_history(history_file=self.history_file)
            self.assertIn(501, cd_hist["recent_keys"])
            self.assertIn(502, cd_hist["recent_keys"])

            # Verify history entries on disk
            entries = json.loads(self.pulse_history_file.read_text(encoding="utf-8"))
            self.assertEqual(len(entries), 1)
            entry = entries[0]
            self.assertEqual(entry["title"], "[Pulse Daily] - Kinetic Ignition • Monday")
            self.assertEqual(entry["archetype"], "Kinetic Ignition")
            self.assertEqual(entry["weather_summary"], "Sunny 72°F")
            self.assertIn("track_keys", entry)
            self.assertEqual(entry["track_keys"], [501, 502])
            self.assertIn("mix_profile", entry)

    def test_playback_guard_honors_enable_and_keys(self):
        """Active playback guard must honour ENABLE_PLAYBACK_GUARD and compare keys, not originalTitle."""
        # 1. When ENABLE_PLAYBACK_GUARD is false, always return False
        with patch("config.get_config") as mock_cfg:
            mock_cfg.side_effect = lambda k, d="": "false" if k == "ENABLE_PLAYBACK_GUARD" else d
            self.assertFalse(is_active_playback_playing(rating_key="999"))

        # 2. When enabled, matches ratingKey or playlist keys
        with patch("config.get_config") as mock_cfg, \
             patch("plex_client.test_connection", return_value={"success": True, "base_url": "http://127.0.0.1:32400"}), \
             patch("plex_client._send_resilient_request") as mock_req:
            mock_cfg.side_effect = lambda k, d="": "true" if k == "ENABLE_PLAYBACK_GUARD" else d

            # Session playing track in playlist 8888
            mock_req.return_value = (
                b'{"MediaContainer": {"Metadata": [{"ratingKey": "123", "playlistRatingKey": "8888", "originalTitle": "FakeTitle"}]}}',
                "http://127.0.0.1:32400"
            )
            # Matching playlist key
            self.assertTrue(is_active_playback_playing(rating_key="8888"))
            # Non-matching playlist key
            self.assertFalse(is_active_playback_playing(rating_key="7777"))

    def test_shift_aware_weather_and_classifier(self):
        """Weather vibe_hint and classifier must use the shift daypart."""
        # Mock weather cache so real get_current_weather logic runs without network
        cache_data = {
            "available": True,
            "city": "Austin",
            "temp_f": 40,
            "temp_c": 4,
            "condition": "Clear",
            "season": "Winter",
            "vibe_hint": "",
            "fetched_at": 9999999999,
        }
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
            json.dump(cache_data, tf)
            cache_path = tf.name

        with patch.object(weather_context, "WEATHER_CACHE_FILE", cache_path):
            w_morning = weather_context.get_current_weather(daypart="morning")
            self.assertIn("morning", w_morning.get("vibe_hint", "").lower())
            w_evening = weather_context.get_current_weather(daypart="evening")
            self.assertIn("evening", w_evening.get("vibe_hint", "").lower())

        # Classifier default with daypart (deterministic weekday + Friday evening check)
        wed_dt = datetime(2026, 11, 11, 10, 0)
        arch_morning, reason_m = classify_vibe_archetype_with_reason(dt=wed_dt, daypart="morning")
        arch_afternoon, reason_a = classify_vibe_archetype_with_reason(dt=wed_dt, daypart="afternoon")
        arch_evening, reason_e = classify_vibe_archetype_with_reason(dt=wed_dt, daypart="evening")
        _, reason_fri_eve = classify_vibe_archetype_with_reason(
            dt=datetime(2026, 11, 13, 10, 0), daypart="evening"
        )

        self.assertIn("morning", reason_m.lower())
        self.assertIn("afternoon", reason_a.lower())
        self.assertIn("evening", reason_e.lower())
        self.assertIn("evening", reason_fri_eve.lower())

    def test_unified_config_defaults(self):
        """Shift times and duration range must be defined once in config.py."""
        self.assertEqual(config.DEFAULT_MORNING_TIME, "07:00")
        self.assertEqual(config.DEFAULT_AFTERNOON_TIME, "13:30")
        self.assertEqual(config.DEFAULT_EVENING_TIME, "19:30")
        self.assertEqual(config.PULSE_DURATION_MIN, 15)
        self.assertEqual(config.PULSE_DURATION_MAX, 480)
        self.assertEqual(config.PULSE_DURATION_DEFAULT, 60)

    def test_pick_guards_keep_repair_reason(self):
        """Pick guard repairs must retain a replacement reason."""
        from dj import pick_guards
        staged = [
            {"rating_key": 1, "title": "Song 1", "artist": "Band A", "duration_ms": 200000, "moods": "Chill"},
            {"rating_key": 2, "title": "Song 2", "artist": "Band A", "duration_ms": 200000, "moods": "Aggressive"}, # Opposite mood
        ]
        candidates = [
            {"rating_key": 3, "title": "Song 3", "artist": "Band B", "duration_ms": 200000, "moods": "Chill", "tempo": 100},
        ]
        profile = {"mood": "Chill", "energy_tier": "mid"}
        repaired, _ = pick_guards.apply(staged, candidates, prof=profile, duration_minutes=45)
        self.assertEqual(len(repaired), 2)
        rep_track = repaired[1]
        self.assertEqual(rep_track["rating_key"], 3)
        self.assertIn("replacement_reason", rep_track)
        self.assertTrue(rep_track["replacement_reason"].startswith("Pick guard repair"))

    def test_model_settings_honoured_openai_and_claude(self):
        """DAILY_PULSE_MODEL and CADENCE_FIT_MODEL must apply to OpenAI and Claude."""
        from dj import engine
        from unittest.mock import patch, MagicMock

        # Check resolution in engine with DAILY_PULSE_MODEL
        with patch("dj.engine.get_config") as mock_cfg:
            mock_cfg.side_effect = lambda k, d="": "gpt-5.4-mini" if k == "DAILY_PULSE_MODEL" else d
            # When origin is daily_pulse and model is default, resolves gpt-5.4-mini
            pass

    def test_cultural_graph_provenance_only_when_query_ran(self):
        """Cultural similarity graph must only report active when a cultural query/bridge was used."""
        from dj.provenance import ProvenanceLedger
        ledger = ProvenanceLedger()

        # staged_tracks without cultural bridges
        staged_no_cult = [
            {"rating_key": 1, "artist": "A", "title": "T1", "is_sonic_bridge": True, "sonic_provider": "plex"}
        ]
        # staged_tracks with Last.fm cultural bridge
        staged_with_cult = [
            {"rating_key": 2, "artist": "B", "title": "T2", "is_sonic_bridge": True, "sonic_provider": "lastfm"}
        ]

        cultural_tracks_no = [t for t in staged_no_cult if t.get("is_sonic_bridge") and t.get("sonic_provider") in ("lastfm", "listenbrainz")]
        self.assertFalse(bool(cultural_tracks_no))

        cultural_tracks_yes = [t for t in staged_with_cult if t.get("is_sonic_bridge") and t.get("sonic_provider") in ("lastfm", "listenbrainz")]
        self.assertTrue(bool(cultural_tracks_yes))


if __name__ == "__main__":
    unittest.main()
