"""The Daily Pulse prompt asks for cohesive movements, and that instruction never feeds the pool search."""
import unittest

from dj import pool_plan
from pulse.context import SELECTION_NOTE


class TestPromptMovements(unittest.TestCase):
    def test_note_asks_for_movements_mood_adjacency_and_era_limits(self):
        low = SELECTION_NOTE.lower()
        for phrase in ("cohesive movements", "sub-genre families", "15 years", "opposite mood", "tracks you actually chose"):
            self.assertIn(phrase, low)

    def test_note_is_one_sentence_the_pool_search_strips_completely(self):
        self.assertEqual(SELECTION_NOTE.count("."), 1)
        prompt = f"Daily Soundtrack for Sunday. Day Mood: Reflective. {SELECTION_NOTE} Energy target: balanced — x."
        text = pool_plan.search_text(prompt).lower()
        for leaked in ("movement", "sub-genre", "opposite mood", "selection note"):
            self.assertNotIn(leaked, text)
        self.assertIn("energy target", text)


if __name__ == "__main__":
    unittest.main()
