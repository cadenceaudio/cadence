import os
import sys
import unittest
from unittest.mock import MagicMock, patch

SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import daily_pulse  # noqa: E402


def setUpModule():
    try:
        import _hermetic
    except ImportError:
        from tests import _hermetic
    _hermetic.offline_weather()


class TestDailyPulseSingleByDefault(unittest.TestCase):
    @patch("pulse.orchestrator.generate_dj_candidates")
    @patch("pulse.orchestrator.StateRepository")
    def test_non_dual_run_forces_single_provider_when_global_provider_is_both(self, mock_repo_cls, mock_gen):
        """AI_PROVIDER=both/compare must not turn a scheduled (non-dual) Daily Cadence into a shootout."""
        from state.models import ModelCandidatePayload, StagedPlaylistEnvelope, StagedTrack
        mock_repo_cls.return_value = MagicMock()
        cand = ModelCandidatePayload(
            model_id="gemini-3.5-flash", provider="gemini", playlist_title="T", rationale="r",
            tracks=[StagedTrack(rating_key=1, title="S", artist="A")], track_count=1, duration_minutes=3.0,
        )
        mock_gen.return_value = StagedPlaylistEnvelope(candidate_a=cand, origin="daily_pulse", prompt_used="p")
        real_get = daily_pulse.get_config
        with patch("pulse.orchestrator.get_config",
                   side_effect=lambda k, d="": "both" if k == "AI_PROVIDER" else real_get(k, d)):
            daily_pulse.generate_daily_pulse(duration_minutes=60, dual_compare=False, push_immediately=False)
        kwargs = mock_gen.call_args.kwargs
        self.assertFalse(kwargs["compare_dual"])
        self.assertEqual(kwargs["provider"], "gemini")


if __name__ == "__main__":
    unittest.main()
