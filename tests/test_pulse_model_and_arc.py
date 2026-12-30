import os
import socket
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

os.environ["CADENCE_ENV"] = "test"
if not os.environ.get("CADENCE_APP_SUPPORT_DIR"):
    os.environ["CADENCE_APP_SUPPORT_DIR"] = tempfile.mkdtemp(prefix="cadence_test_model_arc_")

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from dj import llm_clients
from pulse import daypart_arc


class TestGeminiFallback(unittest.TestCase):
    def test_timeout_retries_same_model_before_falling_back(self):
        calls = []

        def attempt(model, payload, key, timeout, free):
            calls.append(model)
            return ({"ok": 1}, "", "") if len(calls) == 2 else (None, "retryable", "x: timed out")

        with patch.object(llm_clients, "_gemini_attempt", side_effect=attempt):
            raw, model = llm_clients.call_gemini_generate(["gemini-3.5-flash", "gemini-3.5-flash-lite"], {}, "k")
        self.assertEqual(model, "gemini-3.5-flash")
        self.assertEqual(calls, ["gemini-3.5-flash", "gemini-3.5-flash"])

    def test_fallback_is_logged(self):
        seq = iter([(None, "fatal", "x: HTTP 400"), ({"ok": 1}, "", "")])
        with patch.object(llm_clients, "_gemini_attempt", side_effect=lambda *a: next(seq)), \
                patch.object(llm_clients.ai_logger, "warning") as warn:
            _, model = llm_clients.call_gemini_generate(["gemini-3.5-flash", "gemini-3.5-flash-lite"], {}, "k")
        self.assertEqual(model, "gemini-3.5-flash-lite")
        self.assertTrue(any("fell back" in str(c.args[0]) for c in warn.call_args_list))

    def test_socket_timeout_is_retryable(self):
        with patch("urllib.request.urlopen", side_effect=socket.timeout("slow")):
            raw, kind, detail = llm_clients._gemini_attempt("gemini-3.5-flash", {}, "k", 1, False)
        self.assertEqual((raw, kind), (None, "retryable"))
        self.assertIn("timed out", detail)

    def test_curation_timeout_is_long_enough_for_full_flash(self):
        self.assertGreaterEqual(llm_clients.GEMINI_CURATION_TIMEOUT, 90)


def _t(rk, genre):
    return SimpleNamespace(rating_key=rk, title=f"t{rk}", genre=genre, is_sonic_bridge=False)


class TestArcSwaps(unittest.TestCase):
    def setUp(self):
        # 12 tracks, evening bands; the last track's energy is far too high for the closing third
        self.tracks = [_t(i, "jazz" if i < 8 else "goth") for i in range(12)]
        self.energies = {i: 0.68 for i in range(4)}
        self.energies.update({i: 0.55 for i in range(4, 8)})
        self.energies.update({i: 0.35 for i in range(8, 12)})
        self.energies[11] = 0.72  # drifted

    def test_swaps_stay_within_span(self):
        out, notes = daypart_arc.enforce_arc(self.tracks, self.energies, "evening")
        for new_i, t in enumerate(out):
            self.assertLessEqual(abs(new_i - t.rating_key), daypart_arc.MAX_SWAP_SPAN)

    def test_swap_rejected_when_it_roughens_flow(self):
        cost = lambda a, b: 0.0 if a.genre == b.genre else 1.0  # noqa: E731
        out, notes = daypart_arc.enforce_arc(self.tracks, self.energies, "evening", step_cost=cost)
        # Moving the goth track 11 into the jazz block would add genre jumps, so it stays put.
        self.assertEqual([t.rating_key for t in out], list(range(12)))
        self.assertEqual(notes, [])

    def test_swap_allowed_when_flow_neutral(self):
        out, notes = daypart_arc.enforce_arc(self.tracks, self.energies, "evening", step_cost=lambda a, b: 0.0)
        self.assertTrue(notes)


if __name__ == "__main__":
    unittest.main()
