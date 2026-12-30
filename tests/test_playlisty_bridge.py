"""
tests/test_playlisty_bridge.py
Hermetic tests for the Playlisty Shortcut hand-off. The real `shortcuts` binary is never run.
"""
import io
import json
import os
import subprocess
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

from commands import cli_playlisty
from dj import playlisty_bridge as pb

TRACKS = [
    {"artist": "Rival Consoles", "title": "Overflow"},
    {"artist": "Freeform", "title": "Unknown Title"},
    {"artist": "", "title": "Orphan"},
    {"artist": "Massive  Attack", "title": "Trinity Dub\n(Three)"},
    "not-a-dict",
]


def _proc(rc=0, out="", err=""):
    return subprocess.CompletedProcess(args=[], returncode=rc, stdout=out, stderr=err)


class TestTracklistText(unittest.TestCase):
    def test_lines_and_skips(self):
        text, skipped = pb.generate_tracklist_text(TRACKS)
        self.assertEqual(text, "Rival Consoles - Overflow\nMassive Attack - Trinity Dub (Three)\n")
        self.assertEqual(skipped, 3)

    def test_empty(self):
        self.assertEqual(pb.generate_tracklist_text([]), ("", 0))


class TestSendToPlaylisty(unittest.TestCase):
    def test_missing_binary_is_not_configured(self):
        with patch.object(pb.os.path, "exists", return_value=False), patch.object(pb.subprocess, "run") as run:
            res = pb.send_to_playlisty("Mix", TRACKS)
        run.assert_not_called()
        self.assertFalse(res["success"])
        self.assertTrue(res["not_configured"])
        self.assertIn(pb.DEFAULT_SHORTCUT_NAME, res["error"])

    def test_missing_shortcut_is_not_configured(self):
        with patch.object(pb.os.path, "exists", return_value=True), \
                patch.object(pb.subprocess, "run", return_value=_proc(out="Other Shortcut\n")) as run:
            res = pb.send_to_playlisty("Mix", TRACKS)
        self.assertEqual(run.call_count, 1)
        self.assertTrue(res["not_configured"])

    def test_no_usable_tracks(self):
        with patch.object(pb.subprocess, "run") as run:
            res = pb.send_to_playlisty("Mix", [{"artist": "", "title": ""}])
        run.assert_not_called()
        self.assertFalse(res["success"])
        self.assertNotIn("not_configured", res)

    def test_success_passes_named_text_file(self):
        seen = {}

        def fake_run(cmd, **kwargs):
            if cmd[1] == "list":
                return _proc(out=f"Foo\n{pb.DEFAULT_SHORTCUT_NAME}\n")
            seen["cmd"] = cmd
            with open(cmd[-1], encoding="utf-8") as f:
                seen["text"] = f.read()
            return _proc()

        with patch.object(pb.os.path, "exists", return_value=True), patch.object(pb.subprocess, "run", side_effect=fake_run):
            res = pb.send_to_playlisty("[Cadence AI] - Deep/Focus", TRACKS)

        self.assertTrue(res["success"])
        self.assertEqual(res["track_count"], 2)
        self.assertEqual(res["skipped_count"], 3)
        self.assertEqual(seen["cmd"][:4], [pb.SHORTCUTS_BIN, "run", pb.DEFAULT_SHORTCUT_NAME, "--input-path"])
        self.assertEqual(os.path.basename(seen["cmd"][-1]), "[Cadence AI] - DeepFocus.txt")
        self.assertTrue(seen["text"].startswith("Rival Consoles - Overflow\n"))
        self.assertFalse(os.path.exists(os.path.dirname(seen["cmd"][-1])))

    def test_nonzero_exit_is_cli_fault(self):
        def fake_run(cmd, **kwargs):
            if cmd[1] == "list":
                return _proc(out=pb.DEFAULT_SHORTCUT_NAME + "\n")
            return _proc(rc=1, err="Error: The action could not be run")

        with patch.object(pb.os.path, "exists", return_value=True), patch.object(pb.subprocess, "run", side_effect=fake_run):
            res = pb.send_to_playlisty("Mix", TRACKS)
        self.assertFalse(res["success"])
        self.assertNotIn("not_configured", res)
        self.assertIn("Internal CLI Fault", res["error"])
        self.assertIn("could not be run", res["error"])

    def test_missing_action_is_not_configured(self):
        def fake_run(cmd, **kwargs):
            if cmd[1] == "list":
                return _proc(out=pb.DEFAULT_SHORTCUT_NAME + "\n")
            return _proc(rc=1, err="Error: The shortcut could not be run because an action could not be found.")

        with patch.object(pb.os.path, "exists", return_value=True), patch.object(pb.subprocess, "run", side_effect=fake_run):
            res = pb.send_to_playlisty("Mix", TRACKS)
        self.assertFalse(res["success"])
        self.assertTrue(res.get("not_configured"))
        self.assertIn("could not be found", res["error"])

    def test_timeout_is_cli_fault(self):
        def fake_run(cmd, **kwargs):
            if cmd[1] == "list":
                return _proc(out=pb.DEFAULT_SHORTCUT_NAME + "\n")
            raise subprocess.TimeoutExpired(cmd, 1)

        with patch.object(pb.os.path, "exists", return_value=True), patch.object(pb.subprocess, "run", side_effect=fake_run):
            res = pb.send_to_playlisty("Mix", TRACKS)
        self.assertIn("Internal CLI Fault", res["error"])


class TestCli(unittest.TestCase):
    def _run(self, fn, args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertTrue(fn(args))
        return json.loads(buf.getvalue())

    def test_staged_archives_and_clears_only_on_success(self):
        staged = {"title": "Mix", "tracks": TRACKS, "rationale": "r", "model": "m"}
        args = SimpleNamespace(archive_and_clear=True)
        with patch.object(cli_playlisty, "load_staged_playlist_dict", return_value=staged), \
                patch.object(cli_playlisty, "trigger_playlisty_handoff", return_value={"success": False, "not_configured": True, "error": "x"}), \
                patch.object(cli_playlisty, "send_to_playlisty", return_value={"success": False, "not_configured": True, "error": "x"}), \
                patch.object(cli_playlisty, "archive_m3u_playlist") as arch, \
                patch.object(cli_playlisty, "clear_staged_playlist") as clear:
            res = self._run(cli_playlisty.run_send_playlisty_staged, args)
        arch.assert_not_called()
        clear.assert_not_called()
        self.assertTrue(res["not_configured"])

        with patch.object(cli_playlisty, "load_staged_playlist_dict", return_value=staged), \
                patch.object(cli_playlisty, "trigger_playlisty_handoff", return_value={"success": True, "track_count": 2}), \
                patch.object(cli_playlisty, "send_to_playlisty", return_value={"success": True, "track_count": 2}), \
                patch.object(cli_playlisty, "archive_m3u_playlist", return_value="m3u_x") as arch, \
                patch.object(cli_playlisty, "clear_staged_playlist") as clear:
            res = self._run(cli_playlisty.run_send_playlisty_staged, args)
        self.assertEqual(arch.call_args.kwargs["destinations"], ["apple_music"])
        clear.assert_called_once()
        self.assertEqual(res["archive_id"], "m3u_x")

    def test_staged_empty(self):
        with patch.object(cli_playlisty, "load_staged_playlist_dict", return_value=None):
            res = self._run(cli_playlisty.run_send_playlisty_staged, SimpleNamespace(archive_and_clear=False))
        self.assertFalse(res["success"])

    def test_archive_not_found(self):
        with patch.object(cli_playlisty, "get_archived_playlist", return_value=None):
            res = self._run(cli_playlisty.run_send_playlisty_archive, SimpleNamespace(send_playlisty_archive="nope"))
        self.assertFalse(res["success"])

    def test_process_icloud_inbox_moves_to_processed(self):
        import tempfile
        from dj.m3u_export import export_to_icloud_inbox
        tmp_dir = tempfile.mkdtemp()
        try:
            tracks = [{"title": "Overflow", "artist": "Rival Consoles", "album": "Overflow"}]
            exp = export_to_icloud_inbox("[Cadence] - Continuous", tracks, inbox_dir=tmp_dir)
            self.assertEqual(os.path.basename(exp["json_path"]), "[Cadence] - Continuous.playlisty.json")
            self.assertEqual(os.path.basename(exp["plif_path"]), "[Cadence] - Continuous.plif")
            self.assertEqual(os.path.basename(exp["m3u8_path"]), "[Cadence] - Continuous.m3u8")
            self.assertTrue(os.path.exists(exp["json_path"]))
            self.assertTrue(os.path.exists(exp["plif_path"]))

            with patch.object(pb, "send_to_playlisty", return_value={"success": True, "track_count": 1}) as mock_send:
                proc_res = pb.process_icloud_inbox(inbox_dir=tmp_dir, use_shortcut=True)

            self.assertTrue(proc_res["success"])
            self.assertEqual(proc_res["processed_count"], 1)
            mock_send.assert_called_once()
            self.assertFalse(os.path.exists(exp["json_path"]))
            self.assertFalse(os.path.exists(exp["plif_path"]))
            self.assertFalse(os.path.exists(exp["m3u8_path"]))
            proc_files = sorted(os.listdir(proc_res["processed_dir"]))
            self.assertEqual(len(proc_files), 3)
            self.assertTrue(all(f.endswith((".playlisty.json", ".plif", ".m3u8")) and "[Cadence] - Continuous" in f for f in proc_files))
        finally:
            import shutil
            shutil.rmtree(tmp_dir, ignore_errors=True)


    def test_shortcut_builder_binds_all_intent_parameters_without_prompts(self):
        from dj.playlisty_shortcut_builder import build_direct_shortcut_dict, build_inbox_sync_shortcut_dict

        for wf in (build_direct_shortcut_dict(), build_inbox_sync_shortcut_dict()):
            actions = wf["WFWorkflowActions"]
            ids = [a["WFWorkflowActionIdentifier"] for a in actions]
            self.assertIn("is.workflow.actions.properties.files", ids)
            self.assertIn("is.workflow.actions.detect.text", ids)
            self.assertIn("com.obdura.playlistimport.MakePlaylistFromURLIntent", ids)
            self.assertIn("com.obdura.playlistimport.AllImportsFinishedIntent", ids)

            intent_act = [a for a in actions if a["WFWorkflowActionIdentifier"].endswith("MakePlaylistFromURLIntent")][0]
            params = intent_act["WFWorkflowActionParameters"]
            # Must bind playlistUrlOrText, playlistName, and playlistDescription so SiriKit never prompts
            self.assertIn("playlistUrlOrText", params)
            self.assertEqual(params["playlistUrlOrText"]["WFSerializationType"], "WFTextTokenString")
            self.assertIn("playlistName", params)
            self.assertEqual(params["playlistName"]["WFSerializationType"], "WFTextTokenString")
            self.assertEqual(params["playlistDescription"], "Created by Cadence AI")
            self.assertFalse(params["ShowWhenRun"])
            self.assertTrue(params["autoSave"])
            self.assertFalse(params["replaceMode"])


if __name__ == "__main__":
    unittest.main()
