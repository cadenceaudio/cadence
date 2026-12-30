import json
import unittest
from unittest import mock

import artist_links as al


def _cfg(values):
    return lambda key, default="": values.get(key, default)


PLEX = {"PLEX_URL": "http://192.168.1.2:32400", "PLEX_TOKEN": "t", "PLEX_MUSIC_SECTION_ID": "2",
        "PLEX_MACHINE_IDENTIFIER": "abc123", "PLEX_USE_HOSTED_WEB": "true"}


class ArtistLinkTests(unittest.TestCase):
    def _search(self, items):
        body = json.dumps({"MediaContainer": {"Metadata": items}}).encode()
        return mock.patch("artist_links.pc._send_resilient_request", return_value=(body, "http://x"))

    def test_plex_exact_match_links_to_artist_page(self):
        with mock.patch("artist_links.config.get_config", side_effect=_cfg(PLEX)), \
                mock.patch("artist_links.pc.get_config", side_effect=_cfg(PLEX)), \
                self._search([{"title": "DJ Krush Tribute", "ratingKey": "1"}, {"title": "DJ Krush", "ratingKey": "63628"}]):
            url = al.plex_artist_url("dj krush")
        self.assertEqual(url, "https://app.plex.tv/desktop/#!/server/abc123/details?key=%2Flibrary%2Fmetadata%2F63628")

    def test_plex_unknown_artist_falls_back_to_library_home(self):
        with mock.patch("artist_links.config.get_config", side_effect=_cfg(PLEX)), \
                mock.patch("artist_links.pc.get_config", side_effect=_cfg(PLEX)), self._search([]):
            self.assertEqual(al.plex_artist_url("Nobody"), "https://app.plex.tv/desktop/#!/media/abc123")

    def test_plex_not_configured_is_none_and_navidrome_needs_enable(self):
        with mock.patch("artist_links.config.get_config", side_effect=_cfg({})):
            self.assertIsNone(al.plex_artist_url("X"))
            self.assertIsNone(al.navidrome_artist_url("X"))
        nav = {"NAVIDROME_URL": "http://n:4533/", "ENABLE_NAVIDROME": "true"}
        with mock.patch("artist_links.config.get_config", side_effect=_cfg(nav)), \
                mock.patch("artist_links.nc._send_subsonic_request", return_value=(False, {}, "x")):
            url = al.navidrome_artist_url("Massive Attack")
        self.assertTrue(url.startswith("http://n:4533/app/#/artist?"))
        self.assertIn("massive%20attack", url)

    def test_navidrome_direct_artist_page_when_found(self):
        nav = {"NAVIDROME_URL": "http://n:4533", "ENABLE_NAVIDROME": "true"}
        resp = {"searchResult3": {"artist": [{"id": "z", "name": "Massive Attack Tribute"}, {"id": "ab12", "name": "Massive Attack"}]}}
        with mock.patch("artist_links.config.get_config", side_effect=_cfg(nav)), \
                mock.patch("artist_links.nc._send_subsonic_request", return_value=(True, resp, None)):
            self.assertEqual(al.navidrome_artist_url("massive attack"), "http://n:4533/app/#/artist/ab12/show")


if __name__ == "__main__":
    unittest.main()
