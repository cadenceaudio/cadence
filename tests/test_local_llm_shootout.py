import io
import json
import os
import sys
import unittest
import urllib.error
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from dj import engine, judge, local_llm_client, providers, shootout_history  # noqa: E402


def _fake_pool_ctx():
    cands = [
        {"rating_key": 100 + i, "title": f"Track {i}", "artist": f"Artist {i}", "album": "Alb",
         "duration_ms": 210000, "genres": "Indie Rock", "moods": "Warm", "acoustic_energy_score": 0.6}
        for i in range(6)
    ]
    lookup = {c["rating_key"]: c for c in cands}
    return {
        "candidates": cands,
        "ranked_pool": cands,
        "taxonomy": {"clean_keywords": ["warm"], "genres": [], "styles": [], "moods": []},
        "pool_notes": [],
        "guardrails": {"max_per_artist": 1, "min_artist_spacing": 0, "prompt_rule_text": "1 per artist"},
        "coh": mock.MagicMock(prompt_rule="", mode="balanced"),
        "active_method": "adaptive",
        "m_notes": [],
        "excluded_genres_list": [],
        "catalog_text": "\n".join(f"{c['rating_key']}|{c['title']}|{c['artist']}|Indie Rock|Warm|0.6" for c in cands),
        "lookup": lookup,
        "target_prof": {"moods": {"warm"}, "opposed": set()},
        "is_workout": False,
        "enable_cooldown": False,
        "response_schema": {"type": "OBJECT"},
        "arc_rule": "2. LISTENING ARC",
    }


def _fake_ai_payload(title: str, keys=(100, 101, 102)):
    return {
        "playlist_title": title,
        "dj_rationale": "Smooth arc.",
        "target_phases": [{"phase_name": "flow", "rating_key": k, "reason": "Fits"} for k in keys],
    }


def _fake_staged(keys=(100, 101, 102)):
    tracks = [
        {"rating_key": k, "title": f"Track {k - 100}", "artist": f"Artist {k - 100}", "duration_ms": 210000, "phase": "flow"}
        for k in keys
    ]
    return tracks, len(tracks) * 210000


class _DummyHTTPResp:
    def __init__(self, payload: dict):
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class LocalLLMClientTests(unittest.TestCase):
    def setUp(self):
        local_llm_client.reset_health_cache()

    def test_http_400_json_schema_retries_prompt_only_and_empty_content_returns_none(self):
        err400 = urllib.error.HTTPError("http://127.0.0.1:1234/v1/chat/completions", 400, "Bad Request", {}, io.BytesIO(b"schema unsupported"))
        good_resp = _DummyHTTPResp({
            "choices": [{"message": {"content": json.dumps(_fake_ai_payload("Local Mix"))}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 50},
        })
        with mock.patch("dj.local_llm_client.tls_policy.urlopen", side_effect=[err400, good_resp]), \
             mock.patch("dj.local_llm_client.record_llm_usage"):
            parsed, model = local_llm_client.call_local_llm_chat(
                "sys", "usr", base_url="http://127.0.0.1:1234/v1", model="qwen/qwen3-next-80b"
            )
        self.assertIsNotNone(parsed)
        self.assertEqual(model, "qwen/qwen3-next-80b")

        empty_resp = _DummyHTTPResp({
            "choices": [{"message": {"content": "", "reasoning_content": "still thinking..."}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 8192},
        })
        errs = []
        with mock.patch("dj.local_llm_client.tls_policy.urlopen", return_value=empty_resp), \
             mock.patch("dj.local_llm_client.record_llm_usage"):
            parsed2, mod2 = local_llm_client.call_local_llm_chat(
                "sys", "usr", base_url="http://127.0.0.1:1234/v1", model="google/gemma-4-12b-qat", error_out=errs
            )
        self.assertIsNone(parsed2)
        self.assertIsNone(mod2)
        self.assertTrue(errs)

    def test_health_probe_caches_unreachable_server(self):
        with mock.patch("dj.local_llm_client.tls_policy.urlopen", side_effect=urllib.error.URLError("offline")) as m_open:
            ok1, _ = local_llm_client.check_local_llm_health(base_url="http://127.0.0.1:1234/v1", ttl=60.0)
            ok2, _ = local_llm_client.check_local_llm_health(base_url="http://127.0.0.1:1234/v1", ttl=60.0)
        self.assertFalse(ok1)
        self.assertFalse(ok2)
        self.assertEqual(m_open.call_count, 2)

    def test_model_catalog_enabled_providers_includes_local_without_model(self):
        from dj import model_catalog
        cfg_map = {
            "ENABLE_LOCAL_LLM": "true",
            "LOCAL_LLM_BASE_URL": "http://127.0.0.1:1234",
            "LOCAL_LLM_MODEL": "",
            "ENABLE_GEMINI": "false",
            "ENABLE_OPENAI": "false",
            "ENABLE_ANTHROPIC": "false",
        }
        with mock.patch("dj.model_catalog.config.get_config", side_effect=lambda k, d="": cfg_map.get(k, d)), \
             mock.patch("dj.local_llm_client.get_config", side_effect=lambda k, d="": cfg_map.get(k, d)):
            provs = model_catalog.enabled_providers()
        self.assertEqual(provs.get("local"), "http://127.0.0.1:1234/v1")


class CloudLocalShootoutTests(unittest.TestCase):
    def setUp(self):
        local_llm_client.reset_health_cache()

    def test_pick_judge_prefers_cloud_over_local(self):
        keys = {"gemini": "g-key", "local": "http://127.0.0.1:1234/v1"}
        j = providers.pick_judge(("local", "gemini"), keys, active="local")
        self.assertEqual(j, ("gemini", "g-key"))

        keys3 = {"gemini": "g-key", "openai": "o-key", "local": "http://127.0.0.1:1234/v1"}
        j3 = providers.pick_judge(("local", "gemini"), keys3, active="local")
        self.assertEqual(j3, ("openai", "o-key"))

    def _run_shootout(self, gemini_side_effect, local_side_effect, judge_side_effect=None, local_healthy=True):
        cfg_map = {
            "ENABLE_GEMINI": "true",
            "GEMINI_API_KEY": "g-key",
            "ENABLE_OPENAI": "false",
            "ENABLE_ANTHROPIC": "false",
            "ENABLE_LOCAL_LLM": "true",
            "LOCAL_LLM_BASE_URL": "http://127.0.0.1:1234/v1",
            "LOCAL_LLM_MODEL": "qwen/qwen3-next-80b",
            "AI_PROVIDER": "gemini",
            "AI_SHOOTOUT_PARTNER": "local",
        }
        with mock.patch.object(engine, "get_config", side_effect=lambda k, d="": cfg_map.get(k, d)), \
             mock.patch.object(local_llm_client, "get_config", side_effect=lambda k, d="": cfg_map.get(k, d)), \
             mock.patch.object(local_llm_client, "check_local_llm_health", return_value=(local_healthy, "ok" if local_healthy else "offline")), \
             mock.patch.object(engine, "prepare_candidate_pool", return_value=_fake_pool_ctx()), \
             mock.patch.object(engine, "parse_raw_into_staged_tracks", side_effect=lambda *a, **kw: _fake_staged()), \
             mock.patch.object(engine, "finalize_staged_tracks", side_effect=lambda tracks, dur, *a, **kw: (tracks, dur)), \
             mock.patch.object(engine, "call_gemini_generate", side_effect=gemini_side_effect), \
             mock.patch.object(local_llm_client, "call_local_llm_chat", side_effect=local_side_effect), \
             mock.patch.object(engine, "_generate_ab_comparison_summary", side_effect=judge_side_effect or (lambda **kw: "• **Option A**: Clean.\n\n• **Option B**: Warm.\n\n• **The Trade-off**: Both fit.")), \
             mock.patch.object(engine, "is_daily_usage_limit_reached", return_value=False), \
             mock.patch.object(engine, "is_gemini_free_tier_available", return_value=(True, "")):
            return engine.generate_dj_candidates(
                prompt="Analog warmth evening",
                duration_minutes=20,
                compare_dual=True,
                provider="gemini",
            )

    def test_cloud_local_shootout_happy_path_and_history_telemetry(self):
        res = self._run_shootout(
            gemini_side_effect=lambda *a, **kw: (_fake_ai_payload("Cloud Mix"), "gemini-3.5-flash"),
            local_side_effect=lambda *a, **kw: (_fake_ai_payload("Local Mix", (103, 104, 105)), "qwen/qwen3-next-80b"),
        )
        self.assertEqual(res.active_candidate.model_id, "gemini-3.5-flash")
        self.assertIsNotNone(res.candidate_b)
        self.assertEqual(res.candidate_b.provider, "local")
        self.assertEqual(res.candidate_b.model_id, "qwen/qwen3-next-80b")

        with mock.patch.object(shootout_history, "load_shootout_entries", return_value=[
            {"decision": "B", "winner_model": "qwen/qwen3-next-80b", "candidate_a_model": "gemini-3.5-flash", "candidate_b_model": "qwen/qwen3-next-80b", "shared_picks_count": 1, "track_count": 16}
        ]):
            telem = shootout_history.get_shootout_telemetry()
        self.assertEqual(telem["local_wins"], 1)
        self.assertEqual(telem["local_win_rate_pct"], 100.0)

    def test_local_arm_timeout_or_error_delivers_cloud_without_crashing(self):
        res = self._run_shootout(
            gemini_side_effect=lambda *a, **kw: (_fake_ai_payload("Cloud Mix"), "gemini-3.5-flash"),
            local_side_effect=TimeoutError("local timed out"),
        )
        self.assertEqual(res.active_candidate.model_id, "gemini-3.5-flash")
        self.assertIn("Shootout fallback", res.active_candidate.rationale)

    def test_cloud_arm_failure_delivers_local_without_crashing(self):
        res = self._run_shootout(
            gemini_side_effect=RuntimeError("429 rate limited"),
            local_side_effect=lambda *a, **kw: (_fake_ai_payload("Local Mix", (103, 104, 105)), "qwen/qwen3-next-80b"),
        )
        self.assertEqual(res.active_candidate.model_id, "qwen/qwen3-next-80b")
        self.assertIn("Shootout fallback", res.active_candidate.rationale)

    def test_judge_exception_does_not_fail_shootout(self):
        res = self._run_shootout(
            gemini_side_effect=lambda *a, **kw: (_fake_ai_payload("Cloud Mix"), "gemini-3.5-flash"),
            local_side_effect=lambda *a, **kw: (_fake_ai_payload("Local Mix", (103, 104, 105)), "qwen/qwen3-next-80b"),
            judge_side_effect=RuntimeError("judge boom"),
        )
        self.assertIsNotNone(res.active_candidate)
        self.assertIsNotNone(res.candidate_b)

    def test_judge_text_local_and_exception_safety(self):
        with mock.patch("dj.local_llm_client.call_local_llm_text", return_value="• **Option A**: A\n\n• **Option B**: B\n\n• **The Trade-off**: C"):
            out = judge._generate_ab_comparison_summary(
                draft_a_tracks=[{"title": "T1", "artist": "A1"}],
                draft_a_model="qwen/qwen3-next-80b",
                draft_b_tracks=[{"title": "T2", "artist": "A2"}],
                draft_b_model="gemini-3.5-flash",
                prompt="warm",
                gemini_key="",
                judge=("local", "http://127.0.0.1:1234/v1"),
            )
        self.assertIn("Local LLM", out)

    def test_local_benchmark_cost_is_zero(self):
        from dj import model_benchmark
        tag, cost_str, verdict = model_benchmark.format_benchmark_annotation({
            "provider": "local", "status": "ok", "elapsed_s": 40.0,
            "section_monotonic": 1.0, "valid_tracks": 16, "score": 94,
            "verdict": "ok", "cost_cents": 0.0,
        })
        self.assertEqual(cost_str, "$0/mix")
        self.assertEqual(verdict, "ok")
        self.assertIn("40s", tag)

    def test_crate_digger_routes_local_provider(self):
        from dj import discovery
        fake_profile = {
            "top_artists": [{"name": "Boards of Canada", "score": 9.0}],
            "top_genres": ["Downtempo"],
            "owned_artists_lower": {"boards of canada"},
            "dormant_artists": [],
            "dismissed_artists": [],
        }
        fake_resp = {"unowned_artists": [{"name": "Tycho", "reason": "Warm synth", "bucket": "Contemporaries", "essential_album": "Dive"}], "dormant_gems": []}
        with mock.patch("dj.discovery.get_taste_profile", return_value=fake_profile), \
             mock.patch("dj.discovery.local_llm_client.check_local_llm_health", return_value=(True, "ok")), \
             mock.patch("dj.discovery.local_llm_client.call_local_llm_chat", return_value=(fake_resp, "qwen/qwen3-next-80b")) as m_loc, \
             mock.patch("dj.discovery.call_gemini_generate") as m_gem, \
             mock.patch("dj.discovery.hydrate_discovery_styles"), \
             mock.patch("dj.discovery.build_discovery_provenance", return_value={}):
            res = discovery.discover_artists(provider="local", model="qwen/qwen3-next-80b")
        m_loc.assert_called_once()
        m_gem.assert_not_called()
        self.assertTrue(res["success"])
        self.assertEqual(res["provider"], "local")
        self.assertEqual(res["model"], "qwen/qwen3-next-80b")

    def test_cached_local_model_without_slash_detected_before_save(self):
        from dj import model_catalog
        fake_cache = {"lists": {"local": {"ids": ["qwen3.8-27b", "gemma-4-31b-it-mlx:2"]}}}
        with mock.patch("dj.model_catalog._read_cache", return_value=fake_cache), \
             mock.patch("dj.local_llm_client.local_llm_model", return_value=""):
            self.assertEqual(model_catalog.provider_of("qwen3.8-27b"), "local")
            self.assertEqual(model_catalog.provider_of("gemma-4-31b-it-mlx:2"), "local")
            self.assertEqual(providers.provider_label("qwen3.8-27b"), "Local LLM")

    def test_benchmark_single_model_emits_detailed_stages(self):
        from dj import model_benchmark
        stages = []
        fake_ctx = {"candidates": [{"rating_key": 1}], "expected_tracks": 16}
        fake_res = {
            "provider": "local", "status": "ok", "elapsed_s": 12.0,
            "section_monotonic": 1.0, "valid_tracks": 16, "score": 94,
            "verdict": "ok", "cost_cents": 0.0, "error": "",
        }
        with mock.patch.object(model_benchmark, "write_benchmark_progress", side_effect=lambda *a, **kw: stages.append((kw.get("stage_index"), kw.get("stage_title")))), \
             mock.patch.object(model_benchmark, "build_shared_prompt_context", return_value=fake_ctx), \
             mock.patch.object(model_benchmark, "run_one_model", return_value=fake_res), \
             mock.patch("dj.model_catalog.save_user_benchmark", return_value={"models": []}):
            out = model_benchmark.benchmark_single_model_and_save("qwen/qwen3-next-80b")
        self.assertTrue(out["success"])
        self.assertEqual(out["cost"], "$0/mix")
        self.assertEqual([s[0] for s in stages], [1, 2, 3, 4])

    def test_lmstudio_v0_models_filters_to_loaded_only_with_v1_fallback(self):
        v0_resp = _DummyHTTPResp({
            "data": [
                {"id": "qwen/qwen3-next-80b", "state": "loaded", "type": "llm"},
                {"id": "qwen3.8-27b", "state": "not-loaded", "type": "llm"},
                {"id": "text-embedding-nomic", "state": "loaded", "type": "embeddings"},
            ]
        })
        with mock.patch("dj.local_llm_client.tls_policy.urlopen", return_value=v0_resp):
            loaded = local_llm_client.list_local_models(base_url="http://127.0.0.1:1234/v1")
        self.assertEqual(loaded, ["qwen/qwen3-next-80b"])

        err404 = urllib.error.HTTPError("http://127.0.0.1:1234/api/v0/models", 404, "Not Found", {}, io.BytesIO(b""))
        v1_resp = _DummyHTTPResp({"data": [{"id": "llama3.3"}, {"id": "nomic-embed-text"}]})
        with mock.patch("dj.local_llm_client.tls_policy.urlopen", side_effect=[err404, v1_resp]):
            fallback = local_llm_client.list_local_models(base_url="http://127.0.0.1:1234/v1")
        self.assertEqual(fallback, ["llama3.3"])

    def test_local_usage_stats_recorded_without_cloud_cap_and_scorecard_includes_local(self):
        import tempfile
        from dj import ledger, usage_report
        with tempfile.TemporaryDirectory() as d:
            lf = os.path.join(d, "ai_usage_ledger.json")
            with mock.patch("dj.ledger._resolve_ledger_file", return_value=lf), \
                 mock.patch("dj.ledger.get_daily_request_limit", return_value=2):
                for _ in range(3):
                    ledger.record_llm_usage(
                        provider="local",
                        model="qwen/qwen3-next-80b",
                        prompt_tokens=1000,
                        completion_tokens=400,
                        status="ok",
                        latency_ms=1500,
                    )
                self.assertFalse(ledger.is_daily_usage_limit_reached(ledger_file=lf))
                summary = ledger.get_ai_usage_summary(ledger_file=lf)
                self.assertEqual(summary["today_local_requests"], 3)
                self.assertEqual(summary["today_local_tokens"], 4200)
                self.assertEqual(summary["days30_local_requests"], 3)
                self.assertEqual(summary["days30_local_tokens"], 4200)
                self.assertEqual(summary["today_cost_usd"], 0.0)
                self.assertFalse(summary["limit_reached"])
                self.assertEqual(summary["live_rate_limits"]["local"]["active_model"], "qwen/qwen3-next-80b")

                with mock.patch("dj.usage_report.get_config", side_effect=lambda k, default="": "qwen/qwen3-next-80b" if k == "LOCAL_LLM_MODEL" else default), \
                     mock.patch("dj.usage_report.get_shootout_telemetry", return_value={}):
                    payload = usage_report.ai_usage_payload()
                local_row = next((r for r in payload["provider_scorecard"] if r["provider"] == "local"), None)
                self.assertIsNotNone(local_row)
                self.assertEqual(local_row["default_model"], "qwen/qwen3-next-80b")
                self.assertEqual(local_row["requests_30d"], 3)
                self.assertEqual(local_row["avg_cost_per_call_usd"], 0.0)

    def test_call_local_llm_text_logs_usage_with_token_estimation_fallback(self):
        recorded = []
        resp = _DummyHTTPResp({"choices": [{"message": {"content": "Winner: Mix A because flow is smooth."}}]})
        with mock.patch("dj.local_llm_client.tls_policy.urlopen", return_value=resp), \
             mock.patch("dj.local_llm_client.record_llm_usage", side_effect=lambda **kw: recorded.append(kw)):
            out = local_llm_client.call_local_llm_text(
                prompt="Compare Mix A and Mix B carefully.",
                base_url="http://127.0.0.1:1234/v1",
                model="qwen/qwen3-next-80b",
            )
        self.assertEqual(out, "Winner: Mix A because flow is smooth.")
        self.assertEqual(len(recorded), 1)
        self.assertEqual(recorded[0]["provider"], "local")
        self.assertGreater(recorded[0]["prompt_tokens"], 0)
        self.assertGreater(recorded[0]["completion_tokens"], 0)

    def test_reasoning_payload_fields_and_http_400_fallback(self):
        self.assertEqual(
            local_llm_client._reasoning_payload_fields("off"),
            {"reasoning_effort": "none", "chat_template_kwargs": {"enable_thinking": False}},
        )
        self.assertEqual(local_llm_client._reasoning_payload_fields("low"), {"reasoning_effort": "low"})
        self.assertEqual(local_llm_client._reasoning_payload_fields("medium"), {"reasoning_effort": "medium"})
        self.assertEqual(local_llm_client._reasoning_payload_fields("high"), {"reasoning_effort": "high"})
        self.assertEqual(local_llm_client._reasoning_payload_fields("on"), {"chat_template_kwargs": {"enable_thinking": True}})
        self.assertEqual(local_llm_client._reasoning_payload_fields("default"), {})
        self.assertEqual(local_llm_client.local_llm_reasoning_effort("medium"), "medium")
        self.assertEqual(local_llm_client.local_llm_reasoning_effort("high"), "high")

        seen_payloads = []
        err400 = urllib.error.HTTPError(
            "http://127.0.0.1:1234/v1/chat/completions", 400, "Bad Request", {},
            io.BytesIO(b'{"error":"unknown field reasoning_effort"}'),
        )
        ok_resp = _DummyHTTPResp({"choices": [{"message": {"content": '{"playlist_title":"X","target_phases":[]}'}}]})

        def fake_urlopen(req, timeout=30, allow_self_signed=True):
            seen_payloads.append(json.loads(req.data.decode("utf-8")))
            if len(seen_payloads) == 1:
                raise err400
            return ok_resp

        with mock.patch("dj.local_llm_client.tls_policy.urlopen", side_effect=fake_urlopen), \
             mock.patch("dj.local_llm_client.record_llm_usage"):
            parsed, used_model = local_llm_client.call_local_llm_chat(
                system_instruction="sys",
                user_query="usr",
                base_url="http://127.0.0.1:1234/v1",
                model="google/gemma-4-26b-a4b-qat",
                reasoning_effort="off",
            )
        self.assertEqual(used_model, "google/gemma-4-26b-a4b-qat")
        self.assertIsNotNone(parsed)
        self.assertEqual(seen_payloads[0]["reasoning_effort"], "none")
        self.assertEqual(seen_payloads[0]["chat_template_kwargs"], {"enable_thinking": False})
        self.assertNotIn("reasoning_effort", seen_payloads[1])
        self.assertNotIn("chat_template_kwargs", seen_payloads[1])

    def test_benchmark_run_one_model_forwards_reasoning_effort(self):
        from dj import model_benchmark
        captured = {}
        ctx = {
            "system_instruction": "sys", "user_query": "1 | A | T | 180s", "duration_minutes": 60,
            "min_tracks": 1, "max_tracks": 16, "expected_tracks": 1,
            "candidates": [{"rating_key": 1, "artist": "A", "title": "T", "duration_ms": 180000}],
            "sec_map": {1: "A"}, "day_summary": {}, "taxonomy": {}, "coh": "balanced",
            "soft_cooldown_artists": set(), "response_schema": {},
        }

        def fake_chat(**kwargs):
            captured.update(kwargs)
            return None, None

        with mock.patch("dj.model_catalog.provider_of", return_value="local"), \
             mock.patch("dj.local_llm_client.is_local_llm_enabled", return_value=True), \
             mock.patch("dj.local_llm_client.local_llm_base_url", return_value="http://127.0.0.1:1234/v1"), \
             mock.patch("dj.local_llm_client.call_local_llm_chat", side_effect=fake_chat):
            res = model_benchmark.run_one_model("qwen4-35b-a3b-mlx@4bit", ctx, reasoning_effort="off")
        self.assertEqual(captured["reasoning_effort"], "off")
        self.assertEqual(res["reasoning_effort"], "off")

    def test_call_local_llm_chat_recovers_json_from_reasoning_content(self):
        curation_json = '{"playlist_title":"Recovered Mix","target_phases":[{"rating_key":101,"phase_name":"warmup","reason":"open"}]}'
        resp_ok = _DummyHTTPResp({"choices": [{"message": {"content": "", "reasoning_content": curation_json}}]})
        with mock.patch("dj.local_llm_client.tls_policy.urlopen", return_value=resp_ok), \
             mock.patch("dj.local_llm_client.record_llm_usage"):
            parsed, used_model = local_llm_client.call_local_llm_chat(
                system_instruction="sys",
                user_query="usr",
                base_url="http://127.0.0.1:1234/v1",
                model="qwen/qwen4-35b-a3b",
                reasoning_effort="low",
            )
        self.assertEqual(used_model, "qwen/qwen4-35b-a3b")
        self.assertEqual(parsed, {"playlist_title": "Recovered Mix", "target_phases": [{"rating_key": 101, "phase_name": "warmup", "reason": "open"}]})

        resp_prose = _DummyHTTPResp({"choices": [{"message": {"content": "", "reasoning_content": 'Thinking... {"note": "not curation"}'}}]})
        errs = []
        with mock.patch("dj.local_llm_client.tls_policy.urlopen", return_value=resp_prose), \
             mock.patch("dj.local_llm_client.record_llm_usage"):
            parsed_prose, used_prose = local_llm_client.call_local_llm_chat(
                system_instruction="sys",
                user_query="usr",
                base_url="http://127.0.0.1:1234/v1",
                model="qwen/qwen4-35b-a3b",
                reasoning_effort="low",
                error_out=errs,
            )
        self.assertIsNone(parsed_prose)
        self.assertIsNone(used_prose)
        self.assertTrue(any("empty or invalid JSON" in e for e in errs))
