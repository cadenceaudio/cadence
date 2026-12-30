#!/usr/bin/env python3
"""Unit tests for Phase 4: Ask My Library NL filter compiler & interactive staged refinement."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_TESTS_DIR)
_SRC_DIR = os.path.join(_REPO_ROOT, "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from dj import nl_library_search, staged_refine  # noqa: E402
from web import actions as web_actions  # noqa: E402


def _make_test_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.execute(
        """
        CREATE TABLE tracks (
            rating_key INTEGER PRIMARY KEY, title TEXT, artist TEXT, album TEXT,
            year INTEGER, original_year INTEGER, duration_ms INTEGER,
            bpm REAL, camelot_key TEXT, user_rating REAL, lra_lu REAL,
            last_viewed_at INTEGER, genres TEXT, styles TEXT, moods TEXT
        )
        """
    )
    conn.executemany(
        "INSERT INTO tracks VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            (1, "So What", "Miles Davis", "Kind of Blue", 1959, 1959, 540000, 136.0, "8A", 10.0, 14.0, 0, "Jazz", "Modal Jazz", "cool, laid-back/mellow"),
            (2, "Blue in Green", "Miles Davis", "Kind of Blue", 1959, 1959, 327000, 88.0, "5A", 9.0, 15.0, 0, "Jazz", "Cool Jazz", "chill, nocturnal"),
            (3, "No One Knows", "Queens of the Stone Age", "Songs for the Deaf", 2002, 2002, 278000, 171.0, "4A", 8.0, 5.0, 0, "Rock", "Stoner Rock", "energetic, aggressive"),
        ],
    )
    return conn


class Phase4LocalLLMTests(unittest.TestCase):
    def test_nl_search_disabled_when_local_llm_offline(self):
        with mock.patch("dj.local_llm_client.is_local_llm_configured", return_value=False):
            res = nl_library_search.search_library_nl("chill jazz")
        self.assertFalse(res["success"])
        self.assertTrue(res.get("disabled"))

        with mock.patch("dj.local_llm_client.is_local_llm_configured", return_value=True), \
             mock.patch("dj.local_llm_client.check_local_llm_health", return_value=(False, "offline")):
            res2 = nl_library_search.search_library_nl("chill jazz")
        self.assertFalse(res2["success"])
        self.assertTrue(res2.get("disabled"))

    def test_nl_filter_query_execution_parameterized(self):
        conn = _make_test_db()
        try:
            spec = nl_library_search.sanitize_filter_spec({
                "bpm_min": 80, "bpm_max": 95, "moods": ["chill"],
                "genres": ["jazz"], "exclude_genres": ["rock"],
                "era_start": 1950, "era_end": 1969, "min_rating": 8.0,
            })
            tracks = nl_library_search.query_tracks_by_filter(spec, limit=10, conn=conn)
            self.assertEqual([t["rating_key"] for t in tracks], [2])
        finally:
            conn.close()

    def test_staged_refine_zero_hallucination_and_undo(self):
        with tempfile.TemporaryDirectory() as tmp:
            pending_path = os.path.join(tmp, "pending_playlist.json")
            orig = {
                "title": "[Cadence AI] - Test Mix",
                "tracks": [
                    {"rating_key": 101, "artist": "Daft Punk", "title": "Giorgio", "duration_ms": 200000},
                    {"rating_key": 102, "artist": "Nick Drake", "title": "Pink Moon", "duration_ms": 180000},
                ],
                "track_count": 2,
            }
            with open(pending_path, "w", encoding="utf-8") as fh:
                json.dump(orig, fh)

            cands = [{"rating_key": 201, "artist": "Justice", "title": "Genesis", "duration_ms": 220000, "genres": "Electronic"}]
            llm_out = {"track_ids": ["101", "999999", "201"], "summary": "Replaced track 102 with Justice - Genesis."}

            with mock.patch("dj.staged_refine.config.PENDING_PLAYLIST_JSON", pending_path), \
                 mock.patch("dj.staged_refine.config.APP_SUPPORT_STATE_DIR", tmp), \
                 mock.patch("dj.nl_library_search.is_available", return_value=(True, "ok")), \
                 mock.patch("dj.staged_refine.library_db.query_candidate_pool", return_value=cands), \
                 mock.patch("dj.local_llm_client.call_local_llm_chat", return_value=(llm_out, "gemma-4")):
                res = staged_refine.refine_staged_playlist("swap out track 102", seam_index=0)

            self.assertTrue(res["success"])
            # Hallucinated 999999 was dropped; only 101 and 201 remain
            self.assertEqual([t["rating_key"] for t in res["tracks"]], [101, 201])
            self.assertEqual(res["diff"]["added"], ["201"])
            self.assertEqual(res["diff"]["removed"], ["102"])

            with mock.patch("dj.staged_refine.config.PENDING_PLAYLIST_JSON", pending_path), \
                 mock.patch("dj.staged_refine.config.APP_SUPPORT_STATE_DIR", tmp):
                undo_res = staged_refine.undo_last_refinement()
            self.assertTrue(undo_res["success"])
            with open(pending_path, "r", encoding="utf-8") as fh:
                restored = json.load(fh)
            self.assertEqual([t["rating_key"] for t in restored["tracks"]], [101, 102])

    def test_web_actions_registered(self):
        kind, argv, _ = web_actions.build("nl_search", {"query": "chill jazz", "limit": 25})
        self.assertEqual(kind, "write")
        self.assertEqual(argv, ["--nl-search=chill jazz", "--nl-limit=25"])

        kind2, argv2, _ = web_actions.build("refine_staged", {"instruction": "fix seam", "seam_index": 3})
        self.assertEqual(kind2, "write")
        self.assertEqual(argv2, ["--refine-staged=fix seam", "--refine-seam-index=3"])

        kind3, argv3, _ = web_actions.build("undo_refine_staged", {})
        self.assertEqual(kind3, "write")
        self.assertEqual(argv3, ["--undo-refine-staged"])


if __name__ == "__main__":
    unittest.main()
