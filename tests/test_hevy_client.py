import os
import tempfile
import unittest
from unittest.mock import patch

import hevy_bridge
import hevy_client


class TestHevyClientKey(unittest.TestCase):
    def test_config_key_wins_over_environment(self):
        with patch("hevy_client.get_config", return_value=" cfg-key "), \
             patch.dict(os.environ, {"HEVY_API_KEY": "env-key"}):
            info = hevy_client.get_hevy_api_key_info()
        self.assertEqual(info, {"key": "cfg-key", "source": "cadence_config", "configured": True})

    def test_environment_key_when_no_config(self):
        with patch("hevy_client.get_config", return_value=""), \
             patch.dict(os.environ, {"HEVY_API_KEY": "env-key"}):
            info = hevy_client.get_hevy_api_key_info()
        self.assertEqual(info["source"], "environment")
        self.assertEqual(info["key"], "env-key")

    def test_does_not_read_equilibrium_credentials(self):
        """Own key only: an Equilibrium credentials.env must never be consulted."""
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "credentials.env"), "w", encoding="utf-8") as f:
                f.write("HEVY_API_KEY=equilibrium-key\n")
            env = {k: v for k, v in os.environ.items() if k != "HEVY_API_KEY"}
            with patch("hevy_client.get_config", return_value=""), \
                 patch.dict(os.environ, env, clear=True), \
                 patch("config.EQUILIBRIUM_APP_SUPPORT", td), \
                 patch("config.EQUILIBRIUM_ICLOUD", td):
                info = hevy_client.get_hevy_api_key_info()
        self.assertEqual(info, {"key": "", "source": "none", "configured": False})

    def test_bridge_reexports_client_api(self):
        for name in ("HEVY_API_BASE", "get_hevy_api_key", "get_hevy_api_key_info",
                     "set_hevy_api_key", "test_hevy_connection"):
            self.assertIs(getattr(hevy_bridge, name), getattr(hevy_client, name))

    def test_connection_requires_key(self):
        with patch("hevy_client.get_config", return_value=""), \
             patch.dict(os.environ, {"HEVY_API_KEY": ""}):
            res = hevy_client.test_hevy_connection()
        self.assertFalse(res["success"])


if __name__ == "__main__":
    unittest.main()
