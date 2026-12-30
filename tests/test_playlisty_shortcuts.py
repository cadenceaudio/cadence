"""
tests/test_playlisty_shortcuts.py
Unit tests for Playlisty Apple .shortcut builder.
"""
import os
import plistlib
import tempfile
import unittest

from dj.playlisty_shortcut_builder import (
    BUNDLE_ID,
    build_and_save_shortcut,
    build_direct_shortcut_dict,
    build_inbox_sync_shortcut_dict,
)


class TestPlaylistyShortcuts(unittest.TestCase):
    def test_build_direct_shortcut_dict(self):
        d = build_direct_shortcut_dict()
        self.assertEqual(d["WFWorkflowMinimumClientVersion"], 900)
        action_ids = [a["WFWorkflowActionIdentifier"] for a in d["WFWorkflowActions"]]
        self.assertIn(f"{BUNDLE_ID}.MakePlaylistFromURLIntent", action_ids)
        self.assertIn(f"{BUNDLE_ID}.AllImportsFinishedIntent", action_ids)
        # SiriKit INIntent actions must NOT contain AppIntentDescriptor (which breaks Shortcuts)
        for a in d["WFWorkflowActions"]:
            params = a.get("WFWorkflowActionParameters", {})
            self.assertNotIn("AppIntentDescriptor", params)
            if a["WFWorkflowActionIdentifier"].startswith(BUNDLE_ID):
                self.assertFalse(params.get("ShowWhenRun"))

    def test_build_inbox_sync_shortcut_dict(self):
        d = build_inbox_sync_shortcut_dict()
        action_ids = [a["WFWorkflowActionIdentifier"] for a in d["WFWorkflowActions"]]
        self.assertIn(f"{BUNDLE_ID}.MakePlaylistFromURLIntent", action_ids)
        self.assertIn(f"{BUNDLE_ID}.AllImportsFinishedIntent", action_ids)
        for a in d["WFWorkflowActions"]:
            params = a.get("WFWorkflowActionParameters", {})
            self.assertNotIn("AppIntentDescriptor", params)
            if a["WFWorkflowActionIdentifier"].startswith(BUNDLE_ID):
                self.assertFalse(params.get("ShowWhenRun"))

    def test_build_and_save_shortcut(self):
        with tempfile.TemporaryDirectory() as td:
            d = build_direct_shortcut_dict()
            res = build_and_save_shortcut(d, "Test_Shortcut", td)
            self.assertEqual(res["name"], "Test_Shortcut")
            self.assertTrue(os.path.exists(res["path"]))
            # Unsigned or signed must be valid plist or binary file
            self.assertGreater(os.path.getsize(res["path"]), 500)


if __name__ == "__main__":
    unittest.main()
