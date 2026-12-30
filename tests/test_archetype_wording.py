"""Archetype text sent to the LLM names moods and textures, not folk; the selection note stays out of the pool search."""
import unittest

from dj import pool_plan
from pulse.context import SELECTION_NOTE
from pulse.vibe_archetypes import VIBE_ARCHETYPES


class TestArchetypeWording(unittest.TestCase):
    def test_no_archetype_text_names_folk(self):
        for a in VIBE_ARCHETYPES:
            for text in (a.prompt_modifier, a.pacing_texture):
                self.assertNotIn("folk", text.lower(), f"{a.name}: {text}")

    def test_selection_note_is_not_parsed_by_the_pool_search(self):
        prompt = ("Daily Soundtrack for Sunday (Nov 08, 2026). Atmosphere: Autumn melodic journey. "
                  f"Vibe Archetype: Quiet Sanctuary — soulful vocals. Day Mood: Reflective. {SELECTION_NOTE} "
                  "Energy target: balanced — progressive listening arc.")
        text = pool_plan.search_text(prompt).lower()
        self.assertNotIn("selection note", text)
        self.assertNotIn("genre list", text)
        self.assertNotIn("candidate pool", text)
        self.assertIn("energy target", text)


if __name__ == "__main__":
    unittest.main()
