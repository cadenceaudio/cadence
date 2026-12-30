import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

import ai_dj
import library_db

class TestAIDJ(unittest.TestCase):
    def test_history_tracking(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            test_history_file = os.path.join(tmpdir, "test_history.json")
            orig_file = ai_dj.HISTORY_FILE
            ai_dj.HISTORY_FILE = test_history_file

            try:
                # Initially empty
                hist = ai_dj.load_dj_history()
                self.assertEqual(len(hist["recent_keys"]), 0)
                self.assertEqual(len(hist["recent_signatures"]), 0)
                self.assertEqual(len(hist["recent_artists"]), 0)

                # Record some tracks with metadata
                sample_tracks = [
                    {"rating_key": 101, "artist": "Daft Punk", "title": "One More Time"},
                    {"rating_key": 102, "artist": "Washed Out", "title": "Feel It All Around"},
                ]
                ai_dj.record_used_tracks(sample_tracks)
                loaded_hist = ai_dj.load_dj_history()

                self.assertEqual(loaded_hist["recent_keys"], {101, 102})
                self.assertIn("daftpunk::onemoretime", loaded_hist["recent_signatures"])
                self.assertIn("daftpunk", loaded_hist["recent_artists"])
                self.assertIn("washedout", loaded_hist["recent_artists"])

                # Check backward compatible helpers
                keys = ai_dj.load_recent_rating_keys()
                self.assertEqual(keys, {101, 102})

                # Append more keys, check deduplication & order
                ai_dj.record_used_rating_keys([102, 103, 104])
                loaded2 = ai_dj.load_recent_rating_keys()
                self.assertEqual(loaded2, {101, 102, 103, 104})
            finally:
                ai_dj.HISTORY_FILE = orig_file

    def test_post_processing_signature_deduplication_and_artist_limits(self):
        # Mock lookup dictionary mimicking owned tracks
        lookup = {
            1: {"rating_key": 1, "title": "New Theory", "artist": "Washed Out", "album": "Life Of Leisure", "duration_ms": 170000},
            2: {"rating_key": 2, "title": "New Theory (Remastered)", "artist": "Washed Out", "album": "Life of Leisure", "duration_ms": 170000},
            3: {"rating_key": 3, "title": "Feel It All Around", "artist": "Washed Out", "album": "Life of Leisure", "duration_ms": 190000},
            4: {"rating_key": 4, "title": "Army Of Me", "artist": "Björk", "album": "Post", "duration_ms": 230000},
            5: {"rating_key": 5, "title": "Hyperballad", "artist": "Björk", "album": "Post", "duration_ms": 320000},
            6: {"rating_key": 6, "title": "the hand that feeds", "artist": "Nine Inch Nails", "album": "with teeth", "duration_ms": 210000},
            7: {"rating_key": 7, "title": "The Hand That Feeds", "artist": "Nine Inch Nails", "album": "With Teeth", "duration_ms": 210000},
        }

        # Simulated raw LLM phases proposing duplicate editions and duplicate artists
        proposed_phases = [
            {"phase_name": "warmup", "rating_key": 1},
            {"phase_name": "warmup", "rating_key": 2}, # Duplicate song edition of 1 -> MUST BE DROPPED
            {"phase_name": "warmup", "rating_key": 3}, # 2nd track by Washed Out for <= 60m session -> MUST BE DROPPED
            {"phase_name": "peak", "rating_key": 4},
            {"phase_name": "peak", "rating_key": 5},   # 2nd track by Björk for <= 60m session -> MUST BE DROPPED
            {"phase_name": "peak", "rating_key": 6},
            {"phase_name": "peak", "rating_key": 7},   # Duplicate song edition of 6 -> MUST BE DROPPED
        ]

        # Emulate the post-processing filter logic in ai_dj.py
        staged_tracks = []
        seen_keys = set()
        seen_signatures = set()
        artist_counts = {}
        max_per_artist = 1  # 30-min workout duration <= 60m

        for item in proposed_phases:
            rk = item.get("rating_key")
            if not rk or rk not in lookup or rk in seen_keys:
                continue

            track_info = lookup[rk]
            sig = library_db.canonical_track_signature(track_info["artist"], track_info["title"])
            if sig in seen_signatures:
                continue

            artist_norm = (track_info["artist"] or "").strip().lower()
            if artist_counts.get(artist_norm, 0) >= max_per_artist:
                continue

            seen_keys.add(rk)
            seen_signatures.add(sig)
            artist_counts[artist_norm] = artist_counts.get(artist_norm, 0) + 1
            staged_tracks.append(track_info)

        # Expected: exactly 3 tracks, each by a different artist, zero duplicate songs
        staged_rks = [t["rating_key"] for t in staged_tracks]
        self.assertEqual(staged_rks, [1, 4, 6])
        artists = [t["artist"] for t in staged_tracks]
        self.assertEqual(len(artists), len(set(artists)))

    def test_is_workout_prompt_discrimination(self):
        # Workouts
        self.assertTrue(ai_dj.is_workout_prompt("90s rock workout"))
        self.assertTrue(ai_dj.is_workout_prompt("Heavy Lift"))
        self.assertTrue(ai_dj.is_workout_prompt("Tempo Run"))
        self.assertTrue(ai_dj.is_workout_prompt("Core & Abs strength"))
        self.assertTrue(ai_dj.is_workout_prompt("something", routine_title="[Gym] Upper Body"))

        # Lifestyle & Ambient
        self.assertFalse(ai_dj.is_workout_prompt("Deep Focus synthwave for coding"))
        self.assertFalse(ai_dj.is_workout_prompt("Late Night Chill ambient downtempo"))
        self.assertFalse(ai_dj.is_workout_prompt("Sunset Drive indie rock"))
        self.assertFalse(ai_dj.is_workout_prompt("Sunday morning jazz"))
        self.assertFalse(ai_dj.is_workout_prompt("Daily Soundtrack for Monday (Oct 26, 2026). Atmosphere: Crisp, clear autumn day (52°F). Autonomic State: HIGH Readiness — Unlocked peak vitality, uplifting tempo. Strict exclusions: Absolutely no country."))

    def test_openai_connection_validation(self):
        # Without key should fail gracefully
        res = ai_dj.test_openai_connection(key="")
        self.assertFalse(res["success"])
        self.assertIn("No OpenAI API key", res["error"])

    def test_llm_usage_ledger_rate_headers_and_daily_cap(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            orig_ledger = ai_dj.AI_USAGE_LEDGER_JSON
            ai_dj.AI_USAGE_LEDGER_JSON = os.path.join(tmpdir, "test_usage_ledger.json")
            try:
                ai_dj.reset_ai_usage_ledger()
                summary0 = ai_dj.get_ai_usage_summary()
                self.assertEqual(summary0["today_requests"], 0)
                self.assertEqual(summary0["days30_tokens"], 0)

                # Record a Gemini Flash Lite call (2,000 prompt + 500 completion tokens)
                ai_dj.record_llm_usage(
                    provider="gemini",
                    model="gemini-3.5-flash-lite",
                    prompt_tokens=2000,
                    completion_tokens=500,
                    status="ok",
                )
                # Record an OpenAI call with live rate-limit headers
                ai_dj.record_llm_usage(
                    provider="openai",
                    model="gpt-4o-mini",
                    prompt_tokens=1500,
                    completion_tokens=300,
                    status="ok",
                    rate_headers={
                        "x-ratelimit-limit-requests": "500",
                        "x-ratelimit-remaining-requests": "498",
                        "x-ratelimit-limit-tokens": "200000",
                        "x-ratelimit-remaining-tokens": "198200",
                    },
                )
                # Record a 429 hit
                ai_dj.record_llm_rate_limit_hit("gemini", "gemini-3.8-flash", "HTTP 429 Quota exceeded")

                s1 = ai_dj.get_ai_usage_summary()
                self.assertEqual(s1["today_requests"], 2)
                self.assertEqual(s1["today_tokens"], 4300)
                self.assertEqual(s1["today_429_hits"], 1)
                self.assertGreater(s1["today_cost_usd"], 0.0)
                self.assertEqual(s1["live_rate_limits"]["openai"]["remaining_requests"], 498)
                self.assertEqual(s1["live_rate_limits"]["openai"]["remaining_tokens"], 198200)
                self.assertEqual(s1["live_rate_limits"]["gemini"]["last_429_model"], "gemini-3.8-flash")

                # Reset ledger and verify zeroed
                s_reset = ai_dj.reset_ai_usage_ledger()
                self.assertEqual(s_reset["today_requests"], 0)
                self.assertEqual(s_reset["days30_tokens"], 0)
            finally:
                ai_dj.AI_USAGE_LEDGER_JSON = orig_ledger

    def test_artist_guardrails_duration_scaling_and_policies(self):
        from dj.guardrails import resolve_artist_guardrails

        # Dynamic policy across duration milestones
        g_45 = resolve_artist_guardrails(duration_minutes=45)
        self.assertEqual(g_45["max_per_artist"], 1)
        self.assertEqual(g_45["min_artist_spacing"], 0)

        g_90 = resolve_artist_guardrails(duration_minutes=90)
        self.assertEqual(g_90["max_per_artist"], 2)
        self.assertGreaterEqual(g_90["min_artist_spacing"], 3)

        g_180 = resolve_artist_guardrails(duration_minutes=180)
        self.assertEqual(g_180["max_per_artist"], 3)
        self.assertGreaterEqual(g_180["min_artist_spacing"], 5)

        g_300 = resolve_artist_guardrails(duration_minutes=300)
        self.assertEqual(g_300["max_per_artist"], 4)
        self.assertGreaterEqual(g_300["min_artist_spacing"], 5)

        g_480 = resolve_artist_guardrails(duration_minutes=480)
        self.assertEqual(g_480["max_per_artist"], 5)
        self.assertGreaterEqual(g_480["min_artist_spacing"], 5)

        # Discovery mode capping rule
        g_180_disc = resolve_artist_guardrails(duration_minutes=180, curation_mode="discovery")
        self.assertEqual(g_180_disc["max_per_artist"], 2)

        # Strict policy override
        g_strict = resolve_artist_guardrails(duration_minutes=180, policy_override="strict")
        self.assertEqual(g_strict["max_per_artist"], 1)

        # Relaxed policy override
        g_relaxed_short = resolve_artist_guardrails(duration_minutes=30, policy_override="relaxed")
        self.assertEqual(g_relaxed_short["max_per_artist"], 2)

        g_relaxed_long = resolve_artist_guardrails(duration_minutes=90, policy_override="relaxed")
        self.assertEqual(g_relaxed_long["max_per_artist"], 3)

        # Unrestricted policy override
        g_unrestricted = resolve_artist_guardrails(duration_minutes=180, policy_override="unrestricted")
        self.assertEqual(g_unrestricted["max_per_artist"], 999)
        self.assertGreater(g_unrestricted["min_artist_spacing"], 0)

    def test_judge_with_routine_evolution(self):
        from unittest.mock import patch, MagicMock
        from dj.judge import _generate_ab_comparison_summary, extract_or_build_routine_delta_audit

        draft_a = [
            {"title": "Midnight City", "artist": "M83", "genre": "Synthpop", "phase": "warmup"},
            {"title": "Obstacle 1", "artist": "Interpol", "genre": "Alternative Rock", "phase": "peak"},
        ]
        draft_b = [
            {"title": "Genesis", "artist": "Justice", "genre": "Electronic", "phase": "warmup"},
            {"title": "Steady As She Goes", "artist": "The Raconteurs", "genre": "Garage Rock", "phase": "peak"},
        ]
        prev_tracks = [
            {"title": "Helicopter", "artist": "Bloc Party", "genre": "Dance-Punk", "phase": "peak"},
        ]
        routine_delta = {
            "has_previous": True,
            "routine_title": "[Dumbbell] Post-Op Extremity Bridge (Week 2 Deload)",
            "previous_duration_minutes": 28,
            "current_duration_minutes": 33,
            "duration_delta_minutes": 5,
            "added_exercises": ["Standing Calf Raise", "Front Raise"],
            "removed_exercises": [],
            "current_muscles": "Back, Shoulders, Arms",
            "summary_line": "Updated '[Dumbbell] Post-Op Extremity Bridge (Week 2 Deload)'; target duration shifted from 28m → 33m (+5m); added Standing Calf Raise, Front Raise.",
        }

        mock_llm_response = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": (
                                    "• **Option A**: Blends atmospheric synthpop with steady post-punk guitar drive.\n\n"
                                    "• **Option B**: Features punchier French electro and riff-driven garage rock.\n\n"
                                    "• **The Trade-off**: Choose between hypnotic alternative flow or gritty rhythmic punch.\n\n"
                                    "• **Routine Evolution**: Retires frantic dance-punk in favor of controlled mid-tempo rock, matching the 33m deload protocol and added Standing Calf Raise sets."
                                )
                            }
                        ]
                    }
                }
            ],
            "usageMetadata": {"promptTokenCount": 320, "candidatesTokenCount": 95},
        }

        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps(mock_llm_response).encode("utf-8")
        mock_resp.__enter__.return_value = mock_resp
        mock_resp.__exit__.return_value = False

        captured_reqs = []

        def _fake_urlopen(req, *args, **kwargs):
            captured_reqs.append(json.loads(req.data.decode("utf-8")))
            return mock_resp

        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            comp = _generate_ab_comparison_summary(
                draft_a_tracks=draft_a,
                draft_a_model="gemini-3.5-flash-lite",
                draft_b_tracks=draft_b,
                draft_b_model="gpt-4.1-mini",
                prompt="Hevy Routine: [Dumbbell] Post-Op Extremity Bridge (Week 2 Deload)",
                gemini_key="test-key",
                routine_delta=routine_delta,
                previous_playlist_tracks=prev_tracks,
            )

        self.assertTrue(captured_reqs)
        gen_cfg = captured_reqs[0]["generationConfig"]
        self.assertEqual(gen_cfg["maxOutputTokens"], 1024)
        self.assertEqual(gen_cfg["thinkingConfig"], {"thinkingLevel": "MINIMAL"})

        self.assertIsNotNone(comp)
        self.assertIn("**Option A (Gemini)**", comp)
        self.assertIn("**Option B (ChatGPT)**", comp)
        self.assertIn("**Routine Evolution**", comp)

        cleaned_comp, routine_audit = extract_or_build_routine_delta_audit(
            comparison_summary=comp,
            routine_delta=routine_delta,
            new_tracks=draft_a,
            previous_playlist_tracks=prev_tracks,
        )
        self.assertIsNotNone(cleaned_comp)
        self.assertNotIn("Routine Evolution", cleaned_comp)
        self.assertIsNotNone(routine_audit)
        self.assertIn("• **Routine Delta**:", routine_audit)
        self.assertIn("28m → 33m", routine_audit)
        self.assertIn("• **Evolution vs Previous Playlist**:", routine_audit)
        self.assertIn("Standing Calf Raise", routine_audit)

    def test_is_openai_reasoning_model(self):
        self.assertTrue(ai_dj.is_openai_reasoning_model("o3-mini"))
        self.assertTrue(ai_dj.is_openai_reasoning_model("o1"))
        self.assertTrue(ai_dj.is_openai_reasoning_model("o1-mini"))
        self.assertTrue(ai_dj.is_openai_reasoning_model("O3-MINI"))
        self.assertFalse(ai_dj.is_openai_reasoning_model("gpt-4o"))
        self.assertFalse(ai_dj.is_openai_reasoning_model("gpt-4o-mini"))
        self.assertFalse(ai_dj.is_openai_reasoning_model("gemini-3.5-flash"))

    def test_openai_reasoning_model_omits_temperature_and_sets_reasoning_effort(self):
        from unittest.mock import MagicMock, patch
        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps({
            "choices": [{
                "message": {
                    "content": json.dumps({
                        "playlist_title": "[AI] Test",
                        "dj_rationale": "Rationale",
                        "target_phases": [{"phase_name": "flow", "rating_key": 1, "reason": "Good"}]
                    })
                }
            }],
            "usage": {"prompt_tokens": 100, "completion_tokens": 50}
        }).encode("utf-8")
        mock_resp.__enter__.return_value = mock_resp
        mock_resp.__exit__.return_value = False

        captured_requests = []
        def fake_urlopen(req, timeout=None):
            captured_requests.append(json.loads(req.data.decode("utf-8")))
            return mock_resp

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            data, model = ai_dj.call_openai_chat(
                system_instruction="System",
                user_query="Query",
                key="test-key",
                model="o3-mini",
                temperature=0.20,
            )

        self.assertIsNotNone(data)
        self.assertEqual(model, "o3-mini")
        self.assertEqual(len(captured_requests), 1)
        req_payload = captured_requests[0]
        self.assertEqual(req_payload["model"], "o3-mini")
        self.assertNotIn("temperature", req_payload)
        self.assertEqual(req_payload.get("reasoning_effort"), "low")

    def test_openai_completion_model_includes_temperature(self):
        from unittest.mock import MagicMock, patch
        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps({
            "choices": [{
                "message": {
                    "content": json.dumps({
                        "playlist_title": "[AI] Test",
                        "dj_rationale": "Rationale",
                        "target_phases": [{"phase_name": "flow", "rating_key": 1, "reason": "Good"}]
                    })
                }
            }],
            "usage": {"prompt_tokens": 100, "completion_tokens": 50}
        }).encode("utf-8")
        mock_resp.__enter__.return_value = mock_resp
        mock_resp.__exit__.return_value = False

        captured_requests = []
        def fake_urlopen(req, timeout=None):
            captured_requests.append(json.loads(req.data.decode("utf-8")))
            return mock_resp

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            data, model = ai_dj.call_openai_chat(
                system_instruction="System",
                user_query="Query",
                key="test-key",
                model="gpt-4o-mini",
                temperature=0.20,
            )

        self.assertIsNotNone(data)
        self.assertEqual(model, "gpt-4o-mini")
        self.assertEqual(len(captured_requests), 1)
        req_payload = captured_requests[0]
        self.assertEqual(req_payload["model"], "gpt-4o-mini")
        self.assertIn("temperature", req_payload)
        self.assertEqual(req_payload["temperature"], 0.20)
        self.assertNotIn("reasoning_effort", req_payload)

    def test_test_openai_connection_reasoning_payload(self):
        from unittest.mock import MagicMock, patch
        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps({
            "choices": [{"message": {"content": "{\"status\": \"ok\", \"app\": \"Cadence\"}"}}],
            "usage": {"prompt_tokens": 15, "completion_tokens": 10}
        }).encode("utf-8")
        mock_resp.__enter__.return_value = mock_resp
        mock_resp.__exit__.return_value = False

        captured_requests = []
        def fake_urlopen(req, timeout=None):
            captured_requests.append(json.loads(req.data.decode("utf-8")))
            return mock_resp

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            res = ai_dj.test_openai_connection(key="test-key", model="o3-mini")

        self.assertTrue(res["success"])
        self.assertEqual(len(captured_requests), 1)
        req_payload = captured_requests[0]
        self.assertNotIn("temperature", req_payload)
        self.assertEqual(req_payload.get("reasoning_effort"), "low")
        self.assertIn("max_completion_tokens", req_payload)

    def test_gemini_model_candidate_list_and_pricing(self):
        # Candidate list prioritization
        cands = ai_dj.get_model_candidate_list("gemini-2.5-pro")
        self.assertEqual(cands[0], "gemini-2.5-pro")
        self.assertIn("gemini-3.5-flash-lite", cands)

        # Pricing check for gemini-2.5-pro
        cost_pro = ai_dj.estimate_cost_usd("gemini-2.5-pro", 10000, 500)
        # 10k * $1.25/1M ($0.0125) + 500 * $10.00/1M ($0.005) = $0.0175
        self.assertAlmostEqual(cost_pro, 0.0175, places=4)

if __name__ == "__main__":
    unittest.main()
