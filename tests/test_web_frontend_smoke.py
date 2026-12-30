import os
import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = REPO_ROOT / "src" / "web" / "static"


class WebFrontendSmokeTests(unittest.TestCase):
    def test_essential_static_files_exist(self):
        expected_files = [
            "index.html",
            "css/tokens.css",
            "app.css",
            "app.js",
            "themes.json",
            "manifest.webmanifest",
        ]
        for f in expected_files:
            p = STATIC_DIR / f
            self.assertTrue(p.exists(), f"Missing static file: {f}")

    def test_all_ui_and_view_modules_exist(self):
        expected_ui = [
            "dom.js",
            "toast.js",
            "sheet.js",
            "skeleton.js",
            "icons.js",
            "charts.js",
            "art_client.js",
            "playlist_detail.js",
            "picks_helpers.js",
            "progress.js",
            "router.js",
        ]
        for f in expected_ui:
            p = STATIC_DIR / "ui" / f
            self.assertTrue(p.exists(), f"Missing ui module: {f}")

        expected_views = [
            "create.js",
            "staged.js",
            "preview.js",
            "provenance.js",
            "pulse.js",
            "playlists.js",
            "discover.js",
            "fitness.js",
            "shootout.js",
            "settings.js",
            "connections.js",
            "status.js",
        ]
        for f in expected_views:
            p = STATIC_DIR / "views" / f
            self.assertTrue(p.exists(), f"Missing view module: {f}")

    def test_index_html_rules(self):
        index_path = STATIC_DIR / "index.html"
        content = index_path.read_text(encoding="utf-8")

        # Must load app.js as module
        self.assertIn('<script type="module" src="/app.js"></script>', content)

        # Must NOT load obsolete views2.js
        self.assertNotIn("views2.js", content)

        # Must include skip-link for accessibility
        self.assertIn('class="skip-link"', content)

        # Must NOT load external CDN resources
        self.assertNotIn("http://", content)
        self.assertNotIn("https://cdn", content)
        self.assertNotIn("unpkg.com", content)
        self.assertNotIn("cdnjs.cloudflare.com", content)

    def test_no_external_urls_in_js_modules(self):
        js_files = list((STATIC_DIR / "ui").glob("*.js")) + list((STATIC_DIR / "views").rglob("*.js")) + [STATIC_DIR / "app.js"]
        for p in js_files:
            content = p.read_text(encoding="utf-8")
            # Should have zero external http/https script imports
            for line in content.splitlines():
                if "import " in line and ("http://" in line or "https://" in line):
                    self.fail(f"External import found in {p.name}: {line}")

    def test_file_size_ratchet_under_400_lines(self):
        js_files = (
            list((STATIC_DIR / "ui").glob("*.js"))
            + list((STATIC_DIR / "views").rglob("*.js"))
            + [STATIC_DIR / "app.js", STATIC_DIR / "app.css", STATIC_DIR / "css" / "tokens.css", STATIC_DIR / "css" / "settings.css"]
        )
        for p in js_files:
            lines = p.read_text(encoding="utf-8").splitlines()
            self.assertLessEqual(
                len(lines), 400,
                f"File {p.relative_to(REPO_ROOT)} has {len(lines)} lines; must be <= 400 lines."
            )

    def test_no_unsanitized_inner_html_with_variables(self):
        js_files = list((STATIC_DIR / "ui").glob("*.js")) + list((STATIC_DIR / "views").rglob("*.js")) + [STATIC_DIR / "app.js"]
        for p in js_files:
            content = p.read_text(encoding="utf-8")
            for line_no, line in enumerate(content.splitlines(), start=1):
                # innerHTML should only appear in icons.js for static SVGs
                if ".innerHTML" in line and p.name != "icons.js":
                    self.fail(f"Disallowed innerHTML in {p.name}:{line_no}: {line}")

    def test_all_import_bindings_resolve(self):
        exports = {}
        for js in STATIC_DIR.rglob("*.js"):
            text = js.read_text(encoding="utf-8")
            exp_set = set()
            for m in re.finditer(r"export\s+(?:async\s+)?(?:function|const|let|var)\s+([A-Za-z0-9_$]+)", text):
                exp_set.add(m.group(1))
            for m in re.finditer(r"export\s*\{([^}]+)\}", text):
                for name in m.group(1).split(","):
                    part = name.strip()
                    if " as " in part:
                        exp_set.add(part.split(" as ")[1].strip())
                    elif part:
                        exp_set.add(part)
            exports[js.resolve()] = exp_set

        for js in STATIC_DIR.rglob("*.js"):
            text = js.read_text(encoding="utf-8")
            for m in re.finditer(r"import\s*\{([^}]+)\}\s*from\s*[\'\"]([^\'\"]+)[\'\"]", text):
                imported_names = [n.strip().split(" as ")[0].strip() for n in m.group(1).split(",") if n.strip()]
                rel_path = m.group(2)
                target = (js.parent / rel_path).resolve()
                if not target.exists() and (js.parent / (rel_path + ".js")).exists():
                    target = (js.parent / (rel_path + ".js")).resolve()
                self.assertIn(target, exports, f"{js.name} imports from unknown file {rel_path}")
                for name in imported_names:
                    self.assertIn(name, exports[target], f"{js.name}: '{name}' is not exported by {target.name}")

    def test_playlists_archive_and_shootout_parity(self):
        detail_js = (STATIC_DIR / "ui" / "playlist_detail.js").read_text(encoding="utf-8")
        playlists_js = (STATIC_DIR / "views" / "playlists.js").read_text(encoding="utf-8")
        shootout_js = (STATIC_DIR / "views" / "shootout.js").read_text(encoding="utf-8")

        # Playlist icon + title block acts as an accessible expand/collapse trigger
        self.assertIn("playlist-expand-trigger", detail_js)
        self.assertIn("AI DJ RATIONALE & SOURCE PROMPT", detail_js)
        self.assertIn("GENERATION TRACKLIST", detail_js)
        self.assertIn("display_title", detail_js)
        self.assertIn("archive_id", detail_js)

        # Playlists view uses archiveIdOf, displayTitleOf, and pushed_at
        self.assertIn("archiveIdOf", playlists_js)
        self.assertIn("displayTitleOf", playlists_js)
        self.assertIn("pushed_at", playlists_js)

        # Shootout view resolves routine_title/prompt/archive instead of falling back to Untitled Shootout
        self.assertNotIn("Untitled Shootout", shootout_js)
        self.assertIn("routine_title", shootout_js)
        self.assertIn("comparison_summary", shootout_js)

    def test_discover_handles_capabilities_music_dict(self):
        discover_js = (STATIC_DIR / "views" / "discover.js").read_text(encoding="utf-8")
        # capabilities.music from --status is an object (not an array), so .some() must be guarded
        self.assertNotRegex(discover_js, r"capabilities\.music\.some\(")
        self.assertIn("enable_lastfm", discover_js)

    def test_fitness_routines_exercises_dropdown_renders_body(self):
        routines_js = (STATIC_DIR / "views" / "fitness_routines.js").read_text(encoding="utf-8")
        self.assertIn("fit-ex-list", routines_js)
        self.assertIn("buildExercisesBody", routines_js)
        self.assertIn("exercise_details", routines_js)

    def test_picks_and_mixes_show_server_dates(self):
        helpers_js = (STATIC_DIR / "ui" / "picks_helpers.js").read_text(encoding="utf-8")
        genres_js = (STATIC_DIR / "views" / "genres.js").read_text(encoding="utf-8")
        mixes_js = (STATIC_DIR / "views" / "personal_mixes.js").read_text(encoding="utf-8")
        for needle in ("shortDateLabel", "fullDateTooltip", "tileFooterText"):
            self.assertIn(needle, helpers_js)
        for text, status_action in ((genres_js, "picks_status"), (mixes_js, "personal_mix_status")):
            self.assertIn(status_action, text)
            self.assertIn("Updated ", text)
            self.assertIn("tileFooterText", text)
        self.assertIn("On server:", genres_js)

    def test_all_js_api_calls_match_action_methods(self):
        import sys
        src_dir = str(REPO_ROOT / "src")
        if src_dir not in sys.path:
            sys.path.insert(0, src_dir)
        from web import actions

        direct_routes = {"ping", "pair", "logout", "devices", "vibes", "access-log", "publish-audit", "alerts", "jobs"}

        def split_args(src, start):
            args, cur, depth, quote = [], [], 0, None
            i = start
            while i < len(src):
                ch = src[i]
                if quote:
                    cur.append(ch)
                    if ch == "\\" and i + 1 < len(src):
                        i += 1
                        cur.append(src[i])
                    elif ch == quote:
                        quote = None
                elif ch in ('"', "'", "`"):
                    quote = ch
                    cur.append(ch)
                elif ch in ("(", "[", "{"):
                    depth += 1
                    cur.append(ch)
                elif ch in (")", "]", "}"):
                    if depth == 0 and ch == ")":
                        args.append("".join(cur).strip())
                        return args
                    depth = max(0, depth - 1)
                    cur.append(ch)
                elif ch == "," and depth == 0:
                    args.append("".join(cur).strip())
                    cur = []
                else:
                    cur.append(ch)
                i += 1
            return args

        for js in list((STATIC_DIR / "ui").glob("*.js")) + list((STATIC_DIR / "views").rglob("*.js")) + [STATIC_DIR / "app.js"]:
            text = js.read_text(encoding="utf-8")
            for m in re.finditer(r"(?<![A-Za-z0-9_.])api\(", text):
                if js.name == "dom.js" and "export async function api(" in text[max(0, m.start() - 30):m.start() + 5]:
                    continue
                args = split_args(text, m.end())
                self.assertTrue(args, f"{js.name}: empty api() call")
                path_expr = args[0]
                m_str = re.match(r'^["\']([^"\']+)["\']', path_expr)
                if not m_str:
                    # Also handle template literal like `personal_mixes?offset=...`
                    m_tpl = re.match(r'^`([^`$]+)', path_expr)
                    if not m_tpl:
                        continue
                    route = m_tpl.group(1)
                else:
                    route = m_str.group(1)
                action_name = route.split("?", 1)[0].split("/", 1)[0]
                if action_name in direct_routes or action_name == "m3u":
                    continue
                self.assertIn(action_name, actions.ACTIONS, f"{js.name}: unknown API action {action_name!r}")
                kind = actions.ACTIONS[action_name][0]
                second = args[1] if len(args) > 1 else "undefined"
                if kind == "read":
                    self.assertEqual(second, "undefined", f"{js.name}: read action {action_name!r} called with POST body {second!r}")
                else:
                    self.assertNotEqual(second, "undefined", f"{js.name}: {kind} action {action_name!r} called with GET (body={second!r})")

    def test_discover_has_no_dangling_uIdx_references(self):
        text = (STATIC_DIR / "views" / "discover.js").read_text(encoding="utf-8")
        # uIdx is only declared inside uStyled.forEach; wishlist and dStyled must use their own index vars.
        self.assertIn("wishlist.forEach((a, wIdx)", text)
        self.assertIn("dStyled.forEach((a, dIdx)", text)
        self.assertEqual(len(re.findall(r"\buIdx\b", text)), 2, "uIdx should only appear in uStyled.forEach declaration and its own check")

    def test_app_route_render_avoids_unawaited_skeleton_view_transition(self):
        app_js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
        settings_js = (STATIC_DIR / "views" / "settings.js").read_text(encoding="utf-8")
        router_js = (STATIC_DIR / "ui" / "router.js").read_text(encoding="utf-8")
        self.assertIn("routeSeq", app_js)
        self.assertNotIn("document.startViewTransition(swapInitial)", app_js)
        self.assertIn("prefetchSettingsData", settings_js)
        self.assertIn('sub.dataset.built === "1"', router_js)

    def test_clear_alerts_permission_and_execution(self):
        from web import alerts
        server_py = (REPO_ROOT / "src" / "web" / "server.py").read_text(encoding="utf-8")
        self.assertIn('route == "alerts/clear"', server_py)
        self.assertIn("not self._can_edit", server_py)
        alerts.clear()
        alerts.add("job_failed", "boom", "generate", now=6000)
        self.assertEqual(len(alerts.read(0)), 1)
        alerts.clear()
        self.assertEqual(alerts.read(0), [])

    def test_permissions_helpers_are_imported_when_used(self):
        for js in sorted(STATIC_DIR.rglob("*.js")):
            if js.name == "permissions.js":
                continue
            text = js.read_text(encoding="utf-8")
            for sym in ("gateEditBtn", "canEdit"):
                if re.search(rf"\b{sym}\s*\(", text):
                    m = re.search(r'import\s*\{([^}]+)\}\s*from\s*["\'][^"\']*permissions\.js["\']', text)
                    self.assertIsNotNone(m, f"{js.relative_to(REPO_ROOT)} uses {sym}() without importing from permissions.js")
                    self.assertIn(sym, m.group(1), f"{js.relative_to(REPO_ROOT)} must import {sym} from permissions.js")
        ai_js = (STATIC_DIR / "views" / "settings" / "ai.js").read_text(encoding="utf-8")
        self.assertNotIn(".setting-grid", ai_js)
        self.assertNotIn(".setting-card-actions", ai_js)


if __name__ == "__main__":
    unittest.main()
