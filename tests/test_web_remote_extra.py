import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from web import actions, jobs, permissions, server, settings  # noqa: E402


class RotationTests(unittest.TestCase):
    def test_new_key_is_in_icloud_before_it_replaces_the_old_one(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"CADENCE_ICLOUD_DIR": d}):
            cfg = settings.load(); cfg["icloud_mirror"] = True; settings.save(cfg)
            old = settings.ensure_key()
            new, err = settings.rotate_key_safely()
            self.assertEqual(err, "")
            self.assertNotEqual(new, old)
            with open(os.path.join(d, "Remote", "remote.json")) as f:
                self.assertEqual(json.load(f)["key"], new)
            with open(os.path.join(d, "Remote", settings.host_file_name())) as f:
                self.assertEqual(json.load(f)["key"], new)
            self.assertEqual(settings.load()["key"], new)

    def test_rotation_refused_when_icloud_unwritable(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            blocker = os.path.join(d, "file")
            with open(blocker, "w") as f:
                f.write("x")  # a file where the directory should be
            with mock.patch.dict(os.environ, {"CADENCE_ICLOUD_DIR": os.path.join(blocker, "Cadence")}):
                cfg = settings.load(); cfg["icloud_mirror"] = True; settings.save(cfg)
                old = settings.ensure_key()
                new, err = settings.rotate_key_safely()
                self.assertIsNone(new)
                self.assertTrue(err)
                self.assertEqual(settings.load()["key"], old)  # unchanged: nobody gets locked out


class StagingQueueTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from state.repository import StateRepository
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = StateRepository(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def stage(self, origin, title):
        with open(self.repo.pending_playlist_path, "w") as f:
            json.dump({"origin": origin, "title": title, "tracks": [{"rating_key": 1}]}, f)

    def live_title(self):
        try:
            with open(self.repo.pending_playlist_path) as f:
                return json.load(f)["title"]
        except OSError:
            return None

    def test_park_activate_discard(self):
        from state import staging_queue as q
        self.stage("manual_dj", "Mine")
        qid = q.park(self.repo)
        self.assertIsNone(self.live_title())
        self.assertEqual([i["title"] for i in q.list_queue(self.repo)], ["Mine"])
        self.assertEqual(q.activate(None, self.repo), qid)
        self.assertEqual(self.live_title(), "Mine")
        self.stage("manual_dj", "Other")
        self.assertIsNone(q.activate(None, self.repo))  # auto-restore never displaces
        q.park(self.repo)
        self.stage("manual_dj", "Live")
        q.activate(qid=q.list_queue(self.repo)[0]["id"], repo=self.repo)
        self.assertEqual(self.live_title(), "Other")
        self.assertEqual([i["title"] for i in q.list_queue(self.repo)], ["Live"])
        self.assertTrue(q.discard(q.list_queue(self.repo)[0]["id"], self.repo))
        with self.assertRaises(ValueError):
            q.discard("../x", self.repo)

    def test_auto_run_isolated(self):
        from state import staging_queue as q
        self.stage("manual_dj", "Review me")
        seen = {}

        def auto_run():
            seen["slot_empty"] = self.live_title() is None   # not held up, nothing to push
            return "ok"
        with mock.patch.object(q, "StateRepository", return_value=self.repo):
            self.assertEqual(q.isolated_staging(auto_run)(), "ok")
        self.assertTrue(seen["slot_empty"])
        self.assertEqual(self.live_title(), "Review me")  # restored afterwards

    def test_auto_run_keeps_its_own_result_and_queues_review_item(self):
        from state import staging_queue as q
        self.stage("manual_dj", "Review me")

        def auto_run():
            self.stage("daily_pulse", "Pulse")  # run left something staged (e.g. offline push)
        with mock.patch.object(q, "StateRepository", return_value=self.repo):
            q.isolated_staging(auto_run)()
        self.assertEqual(self.live_title(), "Pulse")
        self.assertEqual([i["title"] for i in q.list_queue(self.repo)], ["Review me"])

    def test_killed_auto_run_item_comes_back_next_run(self):
        from state import staging_queue as q
        self.stage("manual_dj", "Review me")
        q.park(self.repo, auto=True)  # auto run parked it, then the process was killed
        self.assertIsNone(self.live_title())
        with mock.patch.object(q, "StateRepository", return_value=self.repo):
            q.isolated_staging(lambda: None)()
        self.assertEqual(self.live_title(), "Review me")
        self.stage("manual_dj", "Mine")
        q.park(self.repo)  # a user's own set-aside is never auto-restored
        self.assertIsNone(q.restore_orphaned(self.repo))

    def test_staged_daily_pulse_is_left_for_the_scheduler(self):
        from state import staging_queue as q
        self.stage("daily_pulse", "Pulse")
        with mock.patch.object(q, "StateRepository", return_value=self.repo):
            q.isolated_staging(lambda: None)()
        self.assertEqual(self.live_title(), "Pulse")
        self.assertEqual(q.list_queue(self.repo), [])


class StaleServerTests(unittest.TestCase):
    def test_only_own_recorded_server_is_stopped(self):
        import subprocess
        import tempfile
        import time
        fake = os.path.join(tempfile.mkdtemp(), "cli_actions.py")
        with open(fake, "w") as f:
            f.write("import time\ntime.sleep(60)\n")
        old = subprocess.Popen([sys.executable, fake, "--web-server"])
        bystander = subprocess.Popen([sys.executable, fake, "--web-server"])  # another app's server: never recorded here
        pidfile = server._pidfile()
        try:
            time.sleep(0.4)
            self.assertEqual(server.stale_servers(), [])  # nothing recorded yet
            with open(pidfile, "w") as f:
                f.write(json.dumps({"pid": old.pid, "port": 1}))
            self.assertEqual(server.stale_servers(), [old.pid])
            self.assertEqual(server.reap_stale(), [old.pid])
            self.assertIsNotNone(old.wait(timeout=5))
            self.assertIsNone(bystander.poll())
            with open(pidfile, "w") as f:
                f.write(json.dumps({"pid": os.getpid(), "port": 1}))
            self.assertEqual(server.stale_servers(), [])  # never targets itself
            with open(pidfile, "w") as f:
                f.write(json.dumps({"pid": 1, "port": 1}))
            self.assertEqual(server.stale_servers(), [])  # pid reused by something that is not a web server
        finally:
            for p in (old, bystander):
                if p.poll() is None:
                    p.kill()
                p.wait()
            if os.path.exists(pidfile):
                os.unlink(pidfile)


class V2ActionTests(unittest.TestCase):
    def test_song_path_and_depth_validation(self):
        _, argv, _ = actions.build("song_path", {"start_key": "12", "end_mood": "calm", "style": "shared_roots"})
        self.assertIn("--start-key=12", argv)
        with self.assertRaises(actions.ActionError):
            actions.build("song_path", {"end_key": "5"})  # no start
        with self.assertRaises(actions.ActionError):
            actions.build("sonic_depth", {"seed_key": "1", "mode": "evil"})
        with self.assertRaises(actions.ActionError):
            actions.build("sonic_depth", {"seed_key": "1", "spread": "9"})
        with self.assertRaises(actions.ActionError):
            actions.build("hevy_curate", {"routine_id": "a b;rm"})
        _, argv, _ = actions.build("wishlist_add", {"artist_name": "Soft Cell"})
        self.assertEqual(json.loads(argv[0].split("=", 1)[1]), {"artist_name": "Soft Cell"})

    def test_taste_profile_is_slimmed(self):
        big = {"success": True, "taste_profile": {"owned_artists_manifest": ["x"] * 1800, "owned_artists_tokens": {"a": "b"},
                                                  "top_missing_neighbors": list(range(35)), "total_library_artists": 5}}
        out = actions.slim("taste_profile", big)["taste_profile"]
        self.assertNotIn("owned_artists_manifest", out)
        self.assertEqual(len(out["top_missing_neighbors"]), 20)


class ScopeTests(unittest.TestCase):
    """The web client can only run the allowlisted app actions, never arbitrary flags or commands."""
    FORBIDDEN = ("vault", "set-library-source", "run-tests", "purge", "reset", "demote", "promote", "diagnostics", "plex-pin", "url", "web-", "lastfm", "listenbrainz", "test-", "token", "key", "password", "navidrome-",
                 "oura", "client-id", "exchange", "discover-servers", "switch-user", "pin")
    BENIGN = {"prompt": "chill", "id": "abc123", "query": "depeche", "rating_key": 5, "rating": 4, "slot": "A", "target": "plex",
              "state": "on", "artist_name": "Soft Cell", "routine_id": "f01f014a", "start_key": 1, "end_key": 2, "seed_key": 3,
              "start_mood": "calm", "style_lens": "Synth", "title": "T", "preset": "cadence_tempo"}

    def flags(self, argv):
        return {a.split("=", 1)[0] for a in argv if a.startswith("-")}

    def test_no_sensitive_flags_reachable(self):
        for name in actions.ACTIONS:
            try:
                _, argv, _ = actions.build(name, dict(self.BENIGN))
            except actions.ActionError:
                continue
            for f in self.flags(argv):
                self.assertFalse(any(f.startswith("--" + bad) for bad in self.FORBIDDEN), f"{name} exposes {f}")
        for name in ("vault_unlock", "set_library_source", "run_tests", "web_set", "test_plex", "app_settings_update"):
            with self.assertRaises(actions.ActionError):
                actions.build(name, {})

    def test_light_theme_block_never_inherits_dark_surface(self):
        from web import cli
        r = cli._resolve_theme_dict({"id": "n", "name": "N", "surface": "#141722", "cardBorder": "#25304a", "badgeFill": "#192238"}, "n", False)
        self.assertEqual(r["light"]["card"], "#ffffff")
        self.assertEqual(r["dark"]["card"], "#141722")

    def test_settings_and_fit_genre_actions_are_validated(self):
        _, argv, _ = actions.build("app_settings_update", {"values": {"CURATION_COHESION": "tight"}})
        self.assertEqual(argv[0], '--app-settings-set={"CURATION_COHESION": "tight"}')
        for bad in ({"values": "x"}, {"values": {}}):
            with self.assertRaises(actions.ActionError):
                actions.build("app_settings_update", bad)
        _, argv, _ = actions.build("hevy_curate", {"routine_id": "abc", "genre": "--vault-reset", "sonic_bridge_mode": "off"})
        self.assertIn("--genre=--vault-reset", argv)
        with self.assertRaises(actions.ActionError):
            actions.build("fit_genres_set", {"selected": ["a,b"]})
        with self.assertRaises(actions.ActionError):
            actions.build("fit_genres_set", {"cooldown": "yes"})
        _, clear_argv, _ = actions.build("fit_routine_clear", {"routine_id": "abc-123"})
        self.assertEqual(clear_argv, ["--clear-fit-routine-genre=abc-123"])
        self.assertIn("fit_routine_clear", permissions.EDIT_ACTIONS)

    def test_hostile_values_never_become_flags(self):
        hostile = ["--vault-reset", "--vault-unlock", "-h", "--prompt=x", "; rm -rf /", "$(id)", "`id`", "../../etc/passwd", "x\n--vault-reset"]
        for name in actions.ACTIONS:
            try:
                _, base, _ = actions.build(name, dict(self.BENIGN))
            except actions.ActionError:
                continue
            allowed = self.flags(base)
            for bad in hostile:
                params = {k: (bad if isinstance(v, str) else v) for k, v in self.BENIGN.items()}
                try:
                    _, argv, _ = actions.build(name, params)
                except actions.ActionError:
                    continue  # rejected outright
                for a in argv:
                    if a.startswith("-"):
                        self.assertIn(a.split("=", 1)[0], allowed, f"{name}: {bad!r} produced {a!r}")
                # a hostile value must stay glued to its own flag, never a standalone element
                for a in argv:
                    self.assertFalse(a == bad, f"{name}: {bad!r} passed as its own argument")

    def test_subprocess_uses_argv_list_not_shell(self):
        with open(jobs.__file__) as f:
            src = f.read()
        self.assertNotIn("shell=True", src)

    def test_logout_revokes_device_token(self):
        from web import devices
        devices.revoke_all()
        tok = devices.redeem(devices.create_code()["code"], "iPad")["token"]
        self.assertIsNotNone(devices.verify(tok))
        dev = devices.verify(tok)
        devices.revoke(dev["id"])
        self.assertIsNone(devices.verify(tok))

    def test_slim_status(self):
        sample = {
            "success": True,
            "navidrome_url": "http://navi.local:4533",
            "navidrome_user": "admin",
            "jellyfin_url": "http://jf.local:8096",
            "jellyfin_user": "chris",
            "server_url": "http://192.168.1.100:32400",
            "web_url": "https://app.plex.tv/desktop/#!/media/c98919bb",
            "machine_identifier": "c98919bb798cabf443aaae7bdf89a39610611bbf",
            "home_users": [{"id": 1, "title": "Chris"}],
            "oura_client_id": "CLIENT_12345",
            "vault": {
                "state": "unlocked",
                "path": "/Users/Share/Library/Application Support/Cadence/vault.enc",
                "configured_key_names": ["GEMINI_API_KEY", "OPENAI_API_KEY"],
                "has_backup": True,
            },
            "athlete_profile": {
                "athlete_name": "Chris Byrd",
                "user_location": "New York, NY",
                "baseline_wake_time": "06:30",
                "baseline_bedtime": "22:30",
            },
            "weather": {
                "city": "New York",
                "region": "NY",
                "country": "USA",
                "temp_f": 68,
                "condition": "Clear",
            },
            "enable_plex": True,
        }
        res = actions.slim("status", dict(sample))
        for forbidden_key in (
            "navidrome_user", "jellyfin_user",
            "web_url", "machine_identifier", "home_users", "oura_client_id"
        ):
            self.assertNotIn(forbidden_key, res)
        # Server base URLs are kept for paired LAN clients
        for kept in ("navidrome_url", "jellyfin_url", "server_url"):
            self.assertIn(kept, res)
        # Vault path and keys stripped, safe summary kept
        self.assertNotIn("path", res["vault"])
        self.assertNotIn("configured_key_names", res["vault"])
        self.assertTrue(res["vault"]["is_unlocked"])
        self.assertEqual(res["vault"]["configured_keys_count"], 2)
        # Athlete profile name/location stripped, safe baselines kept
        self.assertNotIn("athlete_name", res["athlete_profile"])
        self.assertNotIn("user_location", res["athlete_profile"])
        self.assertTrue(res["athlete_profile"]["configured"])
        self.assertEqual(res["athlete_profile"]["baseline_wake_time"], "06:30")
        # Weather place name kept alongside temperature/condition
        self.assertEqual(res["weather"]["city"], "New York")
        self.assertEqual(res["weather"]["temp_f"], 68)
        self.assertTrue(res.get("enable_plex"))

    def test_new_actions_build(self):
        # skip_next_shift
        kind, argv, _ = actions.build("skip_next_shift", {"dry_run": True})
        self.assertEqual(kind, "write")
        self.assertIn("--skip-next-shift", argv)
        self.assertIn("--dry-run", argv)

        # daily_pulse_check
        kind, argv, _ = actions.build("daily_pulse_check", {"force_retry": True})
        self.assertEqual(kind, "write")
        self.assertIn("--daily-pulse-check", argv)
        self.assertIn("--force-retry", argv)

        # delete_archived
        kind, argv, _ = actions.build("delete_archived", {"ids": ["p1", "p2"]})
        self.assertEqual(kind, "write")
        self.assertIn("--delete-archived-playlists=p1,p2", argv)

        # daily_pulse with duration/mode/provider
        kind, argv, _ = actions.build("daily_pulse", {"duration": 30, "mode": "adventurous", "provider": "openai"})
        self.assertEqual(kind, "job")
        self.assertIn("--duration=30", argv)
        self.assertIn("--mode=adventurous", argv)
        self.assertIn("--provider=openai", argv)

        # generate with routine_title and exclude_keys
        kind, argv, _ = actions.build("generate", {"prompt": "tempo", "routine_title": "Leg Day", "exclude_keys": [101, 102]})
        self.assertEqual(kind, "job")
        self.assertIn("--routine-title=Leg Day", argv)
        self.assertIn("--exclude-keys=101,102", argv)

        # bridge_compare & wishlist_export
        self.assertEqual(actions.build("bridge_compare", {})[0], "read")
        self.assertEqual(actions.build("wishlist_export", {})[0], "read")

        # sync jobs
        self.assertEqual(actions.build("jellyfin_sync", {})[0], "job")
        self.assertEqual(actions.build("oura_sync", {})[0], "job")
        self.assertEqual(actions.build("artist_graph_sync", {})[0], "job")

        # set_staged_bridges, clear_daily_pulse_history & theme_pref
        kind, argv, _ = actions.build("set_staged_bridges", {"state": "on", "slot": "A"})
        self.assertEqual(kind, "write")
        self.assertIn("--set-staged-bridges=on", argv)
        self.assertIn("--slot=A", argv)

        kind, argv, _ = actions.build("clear_daily_pulse_history", {})
        self.assertEqual(kind, "write")
        self.assertIn("--clear-daily-pulse-history", argv)

        kind, argv, _ = actions.build("theme_pref", {})
        self.assertEqual(kind, "read")
        self.assertIn("--theme-pref", argv)


class AppSettingsTests(unittest.TestCase):
    def setUp(self):
        from web import app_settings
        self.a = app_settings
        self.writes = []
        self.patches = [mock.patch.object(app_settings.config, "set_env_variable", side_effect=lambda k, v: self.writes.append((k, v))),
                        mock.patch.object(app_settings.config, "reload_config"),
                        mock.patch.object(app_settings.config, "get_config", side_effect=lambda k, d=None: d)]
        [p.start() for p in self.patches]

    def tearDown(self):
        [p.stop() for p in self.patches]

    def test_valid_changes_write_only_changed_keys(self):
        changed = self.a.apply({"DAILY_PULSE_TIME": "06:30", "ENABLE_DAILY_PULSE": True, "EXCLUDED_GENRES": ["Metal", "polka", "metal"]})
        self.assertEqual(sorted(changed), ["DAILY_PULSE_TIME", "EXCLUDED_GENRES"])  # ENABLE_DAILY_PULSE already true
        self.assertIn(("EXCLUDED_GENRES", "metal,polka"), self.writes)

    def test_rejects_bad_and_unlisted_keys_atomically(self):
        for bad in ({"DAILY_PULSE_TIME": "25:00"}, {"DAILY_PULSE_WINDOW": 99}, {"SONIC_BRIDGE_MODE": "x"}, {"ENABLE_DAILY_PULSE": "yes"},
                    {"EXCLUDED_GENRES": ["a,b"]}, {"GEMINI_API_KEY": "x"}, {"NAVIDROME_PASSWORD": "x"}, {"PLEX_TOKEN": "x"}, {"DAILY_PULSE_WINDOW": True}):
            with self.assertRaises(self.a.SettingError, msg=str(bad)):
                self.a.apply(bad)
        with self.assertRaises(self.a.SettingError):
            self.a.apply({"DAILY_PULSE_TIME": "06:00", "DAILY_PULSE_WINDOW": 99})
        self.assertEqual(self.writes, [])  # nothing written when any value is invalid

    def test_no_secret_keys_in_spec(self):
        for k in self.a.SPEC:
            self.assertFalse(any(w in k for w in ("KEY", "TOKEN", "PASSWORD", "SECRET", "URL")), k)
            if "USER" in k:
                self.assertEqual(k, "USER_LOCATION", f"Forbidden user credential key in SPEC: {k}")

    def test_spec_structure(self):
        spec = self.a.get_spec()
        self.assertTrue(len(spec) >= 30)
        for item in spec:
            self.assertIn("key", item)
            self.assertIn("type", item)
            self.assertIn("default", item)
            self.assertIn("category", item)
            self.assertIn("label", item)


class StagedEditTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from state.repository import StateRepository
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = StateRepository(self.tmp.name)
        trks = [{"rating_key": k, "title": f"T{k}", "artist": "A", "album": "", "duration_ms": 60000} for k in (1, 2, 3, 4)]
        with open(self.repo.pending_playlist_path, "w") as f:
            json.dump({"schema_version": 2, "origin": "manual_dj", "title": "P", "tracks": trks, "track_count": 4, "duration_minutes": 4.0,
                       "active_slot": "A", "candidate_a": {"playlist_title": "P", "tracks": trks, "track_count": 4, "duration_minutes": 4.0}}, f)

    def tearDown(self):
        self.tmp.cleanup()

    def keys(self):
        return [t.rating_key for t in self.repo.load_staged_playlist().candidate_a.tracks]

    def test_move_keeps_count_and_duration(self):
        from state import staged_edit
        staged_edit.move_track(4, 0, repo=self.repo)
        self.assertEqual(self.keys(), [4, 1, 2, 3])
        staged_edit.move_track(4, 99, repo=self.repo)
        self.assertEqual(self.keys(), [1, 2, 3, 4])
        env = self.repo.load_staged_playlist()
        self.assertEqual((env.candidate_a.track_count, env.candidate_a.duration_minutes), (4, 4.0))
        with self.assertRaises(staged_edit.EditError):
            staged_edit.move_track(77, 0, repo=self.repo)

    def test_add_validates_and_dedupes(self):
        from state import staged_edit
        look = lambda rk: {"title": "New", "artist": "B", "album": "", "duration_ms": 120000} if rk == 9 else None
        staged_edit.add_track(9, 1, repo=self.repo, lookup=look)
        self.assertEqual(self.keys(), [1, 9, 2, 3, 4])
        self.assertEqual(self.repo.load_staged_playlist().candidate_a.duration_minutes, 6.0)
        with self.assertRaises(staged_edit.EditError):
            staged_edit.add_track(9, repo=self.repo, lookup=look)  # duplicate
        with self.assertRaises(staged_edit.EditError):
            staged_edit.add_track(5, repo=self.repo, lookup=look)  # not in library


class AlertTests(unittest.TestCase):
    def setUp(self):
        from web import alerts
        self.a = alerts
        self.a.clear()
        cfg = settings.load(); cfg["muted_alerts"] = []; settings.save(cfg)

    def test_add_dedupe_mute_and_order(self):
        self.assertTrue(self.a.add("login_burst", "x", "1.2.3.4", now=1000))
        self.assertFalse(self.a.add("login_burst", "x", "1.2.3.4", now=1100))  # deduped
        self.assertTrue(self.a.add("login_burst", "x", "5.6.7.8", now=1101))   # other address
        self.assertTrue(self.a.add("job_failed", "boom", "generate", now=1200))
        self.assertFalse(self.a.add("not_a_kind", "x"))
        rows = self.a.read(0)
        self.assertEqual([r["kind"] for r in rows], ["job_failed", "login_burst", "login_burst"])  # newest first
        self.assertEqual(len(self.a.read(1150)), 1)
        cfg = settings.load(); cfg["muted_alerts"] = ["device_paired"]; settings.save(cfg)
        self.assertFalse(self.a.add("device_paired", "iPad", "9.9.9.9"))
        cfg["muted_alerts"] = []; settings.save(cfg)

    def test_throttle_lockout_returns_true_once(self):
        from web import auth
        t = auth.Throttle(limit=3, window=60, lockout=100)
        self.assertEqual([t.fail("1.1.1.1", now=10) for _ in range(3)], [False, False, True])

    def test_no_secrets_stored(self):
        self.a.add("login_burst", "Too many failed sign-ins from 1.1.1.1", "1.1.1.1", now=5000)
        with open(self.a._path()) as f:
            raw = f.read()
        self.assertNotIn("Bearer", raw)
        self.assertNotIn(settings.load()["key"] or "none-set", raw)


if __name__ == "__main__":
    unittest.main()
