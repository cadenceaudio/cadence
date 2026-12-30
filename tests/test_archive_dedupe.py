import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from dj.archive_dedupe import collapse_twins, expand_with_twins  # noqa: E402


def entry(archive_id, model="", title="[Cadence] - Continuous", at="2026-11-05T14:28:52.01+00:00", n=41, dur=100):
    return {"archive_id": archive_id, "model": model, "title": title, "pushed_at": at, "track_count": n, "duration_ms": dur}


class ArchiveDedupeTests(unittest.TestCase):
    def test_plex_and_navidrome_twins_collapse_preferring_model(self):
        out = collapse_twins([entry("nav22", ""), entry("64580", "gemini-3.5-flash"), entry("other", "x", title="Other")])
        self.assertEqual([e["archive_id"] for e in out], ["64580", "other"])
        self.assertEqual(out[0]["twin_ids"], ["nav22"])

    def test_different_minutes_or_sizes_stay_separate(self):
        out = collapse_twins([entry("a"), entry("b", at="2026-11-05T14:29:10+00:00"), entry("c", n=36)])
        self.assertEqual(len(out), 3)

    def test_delete_expands_to_twins(self):
        out = collapse_twins([entry("nav22", ""), entry("64580", "m")])
        self.assertEqual(expand_with_twins(out, {"64580"}), {"64580", "nav22"})


if __name__ == "__main__":
    unittest.main()
