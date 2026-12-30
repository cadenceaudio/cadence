import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from unittest.mock import patch

import navidrome_client
from core import ratings


class RatingsContractTests(unittest.TestCase):
    def test_whole_stars_round_half_up_not_bankers(self):
        # 5.0 -> 2.5 stars -> 3 (banker's rounding gave 2); 7.0 -> 3.5 -> 4
        table = {0: 0, 1: 1, 2: 1, 3: 2, 4: 2, 5: 3, 6: 3, 7: 4, 8: 4, 9: 5, 10: 5}
        for r10, stars in table.items():
            self.assertEqual(ratings.whole_stars(r10), stars, r10)

    def test_clamp_and_garbage(self):
        self.assertEqual(ratings.clamp(-3), 0.0)
        self.assertEqual(ratings.clamp(99), 10.0)
        self.assertEqual(ratings.clamp(None), 0.0)
        self.assertEqual(ratings.clamp("x"), 0.0)

    def test_to_server(self):
        self.assertEqual(ratings.to_server("plex", 7), 7.0)
        self.assertEqual(ratings.to_server("navidrome", 7), 4.0)
        self.assertIsNone(ratings.to_server("jellyfin", 7))

    def test_whole_star_round_trip_is_exact(self):
        for stars in range(0, 6):
            r10 = ratings.from_stars(stars)
            self.assertEqual(ratings.whole_stars(r10), stars)
            self.assertTrue(ratings.is_exact("navidrome", r10, stars))

    def test_half_star_is_approx_not_exact_on_navidrome(self):
        r10 = 7.0  # 3.5 stars in Plex
        self.assertFalse(ratings.is_exact("navidrome", r10, 4))
        self.assertTrue(ratings.is_approx_equal("navidrome", r10, 4))
        self.assertTrue(ratings.is_approx_equal("navidrome", r10, 3))  # older builds rounded 3.5 down to 3
        self.assertFalse(ratings.is_approx_equal("navidrome", r10, 2))
        self.assertFalse(ratings.is_approx_equal("navidrome", 8.0, 3))

    def test_half_star_support(self):
        self.assertTrue(ratings.supports_half_stars("plex"))
        self.assertFalse(ratings.supports_half_stars("navidrome"))
        self.assertFalse(ratings.supports_half_stars("jellyfin"))

    def test_navidrome_write_uses_half_up_stars(self):
        for r10, stars in ((5.0, 3), (7.0, 4), (3.0, 2), (0.0, 0)):
            with patch("navidrome_client._send_subsonic_request", return_value=(True, {}, None)) as send:
                res = navidrome_client.set_navidrome_track_rating(song_id="s1", rating_10=r10)
            self.assertEqual(send.call_args.kwargs["params"]["rating"], stars, r10)
            self.assertEqual(res["rating_stars"], stars)


if __name__ == "__main__":
    unittest.main()
