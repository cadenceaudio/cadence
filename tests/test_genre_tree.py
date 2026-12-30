import unittest

import genre_tree as gt


class GenreTreeTests(unittest.TestCase):
    def test_alias_and_case(self):
        self.assertEqual(gt.normalize_tag("indie-rock"), ["Indie Rock"])
        self.assertEqual(gt.normalize_tag("SYNTH POP"), ["Synthpop"])
        self.assertEqual(gt.normalize_tag("hip hop"), ["Hip-Hop"])

    def test_and_variants_collapse(self):
        for t in ("R&B", "rnb", "R and B", "r'n'b"):
            self.assertEqual(gt.normalize_tag(t), ["R&B"], t)
        self.assertEqual(gt.normalize_tag("Drum & Bass"), ["Drum and Bass"])

    def test_split_and_noise(self):
        self.assertEqual(gt.normalize_tag("Rock; Indie, Other"), ["Rock", "Indie Rock"])
        self.assertEqual(gt.normalize_tag("Unknown"), [])
        self.assertEqual(gt.normalize_tag("  "), [])
        self.assertEqual(gt.normalize_tag(None), [])

    def test_whole_tag_known_not_split(self):
        self.assertEqual(gt.normalize_tag("Drum and Bass"), ["Drum and Bass"])
        self.assertEqual(gt.normalize_tag("Singer/Songwriter"), ["Singer-Songwriter"])

    def test_leading_words_dropped(self):
        self.assertEqual(gt.normalize_tag("Modern Indie Rock"), ["Indie Rock"])

    def test_unknown_becomes_own_genre(self):
        self.assertEqual(gt.normalize_tag("vaporwave pizza"), ["Vaporwave Pizza"])
        self.assertTrue(gt.is_top_level("Vaporwave Pizza") is False)  # not in tree

    def test_compound_dub_tags_do_not_become_reggae(self):
        for tag in ("Ambient Dub", "Experimental Dub", "Dub Techno"):
            self.assertNotIn("Reggae", gt.with_ancestors(gt.normalize_tag(tag)), tag)
        self.assertIn("Reggae", gt.with_ancestors(gt.normalize_tag("Dub")))

    def test_allmusic_tags_map(self):
        self.assertEqual(gt.normalize_tag("Club/Dance"), ["Electronic"])
        self.assertEqual(gt.normalize_tag("College Rock"), ["Indie Rock"])
        self.assertEqual(gt.normalize_tag("Alternative Singer/Songwriter"), ["Singer-Songwriter"])

    def test_new_wave_and_proto_punk_are_not_punk(self):
        for tag in ("Punk/New Wave", "New Wave", "Dance-Rock", "Proto-Punk"):
            self.assertNotIn("Punk", gt.with_ancestors(gt.normalize_tag(tag)), tag)
        self.assertEqual(gt.normalize_tag("Punk/New Wave"), ["New Wave"])
        self.assertIn("Punk", gt.normalize_tag("British Punk"))

    def test_slash_tags_are_compound_unless_families_differ(self):
        # same family: one compound genre that only rolls up, never a leaf like Punk
        self.assertEqual(gt.normalize_tag("Rock/Folk Punk"), ["Rock/Folk Punk"])
        self.assertEqual(gt.ancestors("Rock/Folk Punk"), ["Rock"])
        self.assertNotIn("Punk", gt.with_ancestors(gt.normalize_tag("Punk/Garage Zed")))
        # different families: a real combo, both count
        self.assertEqual(gt.normalize_tag("Jazz/Blues"), ["Jazz", "Blues"])
        self.assertEqual(gt.normalize_tag("Alternative Pop/Rock"), ["Pop", "Rock"])
        # explicit separators still split
        self.assertEqual(gt.normalize_tag("Jazz; Blues"), ["Jazz", "Blues"])

    def test_unknown_slash_piece_does_not_claim_the_known_leaf(self):
        out = gt.normalize_tag("Punk/Zorbo")
        self.assertEqual(out, ["Punk/Zorbo"])
        self.assertEqual(gt.ancestors("Punk/Zorbo"), ["Rock"])

    def test_ancestors(self):
        self.assertEqual(gt.ancestors("Shoegaze"), ["Rock"])
        self.assertEqual(gt.ancestors("Lo-Fi"), ["Indie Rock", "Rock"])
        self.assertEqual(gt.top_level("Lo-Fi"), "Rock")
        self.assertEqual(gt.ancestors("Rock"), [])
        self.assertTrue(gt.is_top_level("Jazz"))

    def test_with_ancestors_dedupes(self):
        out = gt.with_ancestors(["Indie Rock", "Shoegaze"])
        self.assertEqual(out, ["Indie Rock", "Rock", "Shoegaze"])

    def test_no_cycles_and_parents_exist(self):
        for g in gt.genres():
            p = gt.parent_of(g)
            self.assertTrue(p is None or p in gt.genres(), g)
            self.assertNotIn(g, gt.ancestors(g))


if __name__ == "__main__":
    unittest.main()
