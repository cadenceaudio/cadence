#!/usr/bin/env python3
"""Readiness CSV sources: parsing, staleness, priority and fallback. Stdlib only, temp dirs only."""
import csv
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent.parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import readiness
import write_readiness

TODAY = date(2026, 11, 4)


class ReadinessCsvTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        self.addCleanup(self._tmp.cleanup)

    def write(self, source, text, newline="\n", bom=False):
        path = os.path.join(self.dir, f"readiness.{source}.csv")
        with open(path, "w", encoding="utf-8-sig" if bom else "utf-8", newline="") as fh:
            fh.write(text.replace("\n", newline))
        return path

    def resolve(self, **kw):
        return readiness.resolve(folder=self.dir, today=TODAY, **kw)

    def test_basic_row_and_tiers(self):
        self.write("shortcut", "date,readiness,sleep_hours,last_trained_date\n2026-11-04,72,7.2,2026-11-03\n")
        ctx = self.resolve()
        self.assertEqual((ctx["readiness"], ctx["readiness_score"], ctx["sleep_hours"]), ("normal", 72.0, 7.2))
        self.assertFalse(ctx["trained_today"])
        self.assertEqual(ctx["days_since_trained"], 1)
        self.assertEqual(readiness.tier_for_score(82), "high")
        self.assertEqual(readiness.tier_for_score(67.9), "recovery")

    def test_extra_columns_blank_cells_bom_and_crlf(self):
        self.write("shortcut", "Date,Readiness,hrv_ms,Sleep_Hours,trained_today\n2026-11-04,90,48,,YES\n",
                   newline="\r\n", bom=True)
        ctx = self.resolve()
        self.assertEqual(ctx["readiness"], "high")
        self.assertIsNone(ctx["sleep_hours"])
        self.assertTrue(ctx["trained_today"])
        self.assertIsNone(ctx["hrv_ms"])

    def test_last_trained_date_derivation(self):
        cases = {"2026-11-04": (True, 0), "2026-11-01": (False, 3), "2026-11-09": (False, None), "": (False, None),
                 "garbage": (False, None)}
        for last, expected in cases.items():
            self.write("a", f"date,readiness,last_trained_date\n2026-11-04,70,{last}\n")
            ctx = self.resolve()
            self.assertEqual((ctx["trained_today"], ctx["days_since_trained"]), expected, last)

    def test_yesterdays_row_uses_real_today(self):
        self.write("a", "date,readiness,last_trained_date\n2026-11-03,70,2026-11-03\n")
        self.assertFalse(self.resolve()["trained_today"])  # trained yesterday, not today

    def history(self, scores, today_score, sleep=""):
        rows = [f"2026-10-{28 + i:02d},{sc},," for i, sc in enumerate(scores)]  # 10-28 ... older than today
        rows.append(f"2026-11-04,{today_score},{sleep},")
        self.write("a", "date,readiness,sleep_hours,last_trained_date\n" + "\n".join(rows) + "\n")
        return self.resolve()

    def test_trend_nudges_the_tier_and_is_labelled(self):
        up = self.history([50, 52, 54, 56, 58, 60, 62], 78)          # median 56, delta +22 -> +5 nudge
        self.assertEqual((up["readiness_trend"], up["readiness"], up["readiness_adjusted"]), ("rising", "high", 83.0))
        down = self.history([90, 88, 92, 90, 91, 89, 90], 70)         # median 90, delta -20 -> -5 nudge
        self.assertEqual((down["readiness_trend"], down["readiness"]), ("falling", "recovery"))
        steady = self.history([70, 71, 69, 70, 72, 70, 71], 72)
        self.assertEqual((steady["readiness_trend"], steady["readiness"]), ("steady", "normal"))
        self.assertEqual(steady["readiness_score"], 72.0)             # raw score is never modified

    def test_no_trend_without_enough_history(self):
        ctx = self.history([50, 55], 78)
        self.assertIsNone(ctx["readiness_trend"])
        self.assertEqual((ctx["readiness"], ctx["readiness_adjusted"]), ("normal", 78.0))

    def test_short_sleep_caps_high_at_normal(self):
        self.write("a", "date,readiness,sleep_hours\n2026-11-04,90,5.5\n")
        ctx = self.resolve()
        self.assertEqual((ctx["readiness"], ctx["low_sleep"]), ("normal", True))
        self.write("a", "date,readiness,sleep_hours\n2026-11-04,90,7.5\n")
        self.assertEqual((self.resolve()["readiness"], self.resolve()["low_sleep"]), ("high", False))
        self.write("a", "date,readiness,sleep_hours\n2026-11-04,50,5.0\n")  # short sleep never raises a tier
        self.assertEqual(self.resolve()["readiness"], "recovery")
        self.write("a", "date,readiness,sleep_hours\n2026-11-04,90,\n")     # unknown sleep is not "short"
        self.assertFalse(self.resolve()["low_sleep"])

    def test_rested_flag_after_three_days_without_training(self):
        for last, rested in (("2026-11-04", False), ("2026-11-02", False), ("2026-11-01", True), ("", False)):
            self.write("a", f"date,readiness,last_trained_date\n2026-11-04,70,{last}\n")
            self.assertEqual(self.resolve()["rested_days"], rested, last)

    def test_newest_fresh_row_wins_and_stale_is_ignored(self):
        self.write("a", "date,readiness\n2026-11-03,50\n2026-11-04,60\n2026-11-02,99\n")
        self.assertEqual(self.resolve()["readiness_score"], 60.0)
        self.write("a", "date,readiness\n2026-11-02,99\n")
        self.assertIsNone(self.resolve())

    def test_yesterday_counts_and_is_labelled(self):
        self.write("shortcut", "date,readiness\n2026-11-03,70\n")
        ctx = self.resolve()
        self.assertEqual(ctx["source_age_days"], 1)
        self.assertEqual(readiness.describe(ctx), "Shortcut · yesterday")

    def test_invalid_rows_are_skipped(self):
        self.write("a", "date,readiness\nnot-a-date,70\n2026-11-04,abc\n2026-11-04,150\n2026-11-04,-5\n")
        self.assertIsNone(self.resolve())
        self.write("a", "date,readiness\n2026-11-04,150\n2026-11-04,55\n")
        self.assertEqual(self.resolve()["readiness_score"], 55.0)

    def test_missing_folder_empty_and_headerless_files(self):
        self.assertIsNone(readiness.resolve(folder=os.path.join(self.dir, "nope"), today=TODAY))
        self.write("a", "")
        self.assertIsNone(self.resolve())

    def test_priority_order_and_fallback(self):
        self.write("shortcut", "date,readiness\n2026-11-04,70\n")
        self.write("equilibrium", "date,readiness\n2026-11-04,85\n")
        top = self.resolve()
        self.assertEqual((top["source_name"], top["is_fallback"]), ("equilibrium", False))
        self.write("equilibrium", "date,readiness\n2026-10-30,85\n")  # stale
        fb = self.resolve()
        self.assertEqual((fb["source_name"], fb["is_fallback"]), ("shortcut", True))
        self.assertEqual(readiness.describe(fb), "Shortcut (fallback) · today")

    def test_custom_order_and_alphabetical_rest(self):
        self.assertEqual(readiness.ordered_sources({"zed", "shortcut", "garmin", "equilibrium"}, ["equilibrium", "shortcut"]),
                         ["equilibrium", "shortcut", "garmin", "zed"])
        self.write("shortcut", "date,readiness\n2026-11-04,70\n")
        self.write("equilibrium", "date,readiness\n2026-11-04,85\n")
        self.assertEqual(self.resolve(order=["shortcut"])["source_name"], "shortcut")

    def test_unrelated_files_ignored(self):
        for name in ("readiness.csv", "readiness..csv", "notes.csv", "readiness.shortcut.csv.bak"):
            Path(self.dir, name).write_text("date,readiness\n2026-11-04,70\n")
        self.assertEqual(readiness.discover_sources(self.dir), {})

    def test_equilibrium_seven_column_schema(self):
        # date,readiness,sleep_hours,trained_today,last_trained_date,sleep_start,wake_time
        self.write(
            "equilibrium",
            "date,readiness,sleep_hours,trained_today,last_trained_date,sleep_start,wake_time\n"
            "2026-11-04,85,5.8,0,2026-11-03,22:40,05:43\n",
        )
        ctx = self.resolve()
        self.assertIsNotNone(ctx)
        self.assertEqual(ctx["readiness"], "normal")  # 85 capped to normal by 5.8h sleep
        self.assertEqual(ctx["readiness_score"], 85.0)
        self.assertEqual(ctx["sleep_hours"], 5.8)
        self.assertFalse(ctx["trained_today"])
        self.assertEqual(ctx["last_trained_date"], "2026-11-03")
        self.assertEqual(ctx["days_since_trained"], 1)
        self.assertEqual(ctx["sleep_start"], "22:40")
        self.assertEqual(ctx["wake_time"], "05:43")
        self.assertTrue(ctx["low_sleep"])
        self.assertIn("short sleep <6h caps High", ctx["basis"])

    def test_blank_readiness_unrecorded(self):
        # Blank readiness score is allowed when other metrics exist
        self.write(
            "equilibrium",
            "date,readiness,sleep_hours,trained_today,last_trained_date,sleep_start,wake_time\n"
            "2026-11-04,,7.2,1,2026-11-04,23:00,06:30\n",
        )
        ctx = self.resolve()
        self.assertIsNotNone(ctx)
        self.assertIsNone(ctx["readiness_score"])
        self.assertIsNone(ctx["readiness_adjusted"])
        self.assertEqual(ctx["readiness"], "normal")
        self.assertEqual(ctx["sleep_hours"], 7.2)
        self.assertTrue(ctx["trained_today"])
        self.assertEqual(ctx["sleep_start"], "23:00")
        self.assertEqual(ctx["wake_time"], "06:30")
        self.assertIn("readiness unrecorded (Normal)", ctx["basis"])

    def test_blank_readiness_with_short_sleep(self):
        self.write(
            "equilibrium",
            "date,readiness,sleep_hours,trained_today,last_trained_date,sleep_start,wake_time\n"
            "2026-11-04,,5.4,0,2026-11-02,00:30,06:00\n",
        )
        ctx = self.resolve()
        self.assertIsNotNone(ctx)
        self.assertIsNone(ctx["readiness_score"])
        self.assertEqual(ctx["readiness"], "normal")
        self.assertTrue(ctx["low_sleep"])
        self.assertIn("short sleep <6h", ctx["basis"])

    def test_completely_blank_metrics_skipped(self):
        self.write(
            "equilibrium",
            "date,readiness,sleep_hours,trained_today,last_trained_date,sleep_start,wake_time\n"
            "2026-11-04,,,,,,,\n",
        )
        self.assertIsNone(self.resolve())

    def test_sleep_wake_atomic_pair_validation(self):
        # Malformed sleep_start rejects both atomically
        self.write(
            "equilibrium",
            "date,readiness,sleep_hours,trained_today,last_trained_date,sleep_start,wake_time\n"
            "2026-11-04,75,7.0,0,2026-11-02,invalid,06:00\n",
        )
        ctx = self.resolve()
        self.assertIsNone(ctx["sleep_start"])
        self.assertIsNone(ctx["wake_time"])

        # Malformed wake_time rejects both atomically
        self.write(
            "equilibrium",
            "date,readiness,sleep_hours,trained_today,last_trained_date,sleep_start,wake_time\n"
            "2026-11-04,75,7.0,0,2026-11-02,23:00,25:00\n",
        )
        ctx2 = self.resolve()
        self.assertIsNone(ctx2["sleep_start"])
        self.assertIsNone(ctx2["wake_time"])

    def test_sleep_window_dates_inferred_from_times(self):
        wake = date(2026, 11, 5)
        # evening start belongs to the previous day
        self.assertEqual(readiness.sleep_window_dates("22:40", "05:43", wake), ("2026-11-04", "2026-11-05"))
        # early-morning start (after midnight) is the same day
        self.assertEqual(readiness.sleep_window_dates("00:30", "07:15", wake), ("2026-11-05", "2026-11-05"))
        # missing half of the pair yields nothing
        self.assertEqual(readiness.sleep_window_dates(None, "07:15", wake), (None, None))

    def test_resolve_exposes_window_dates(self):
        self.write(
            "equilibrium",
            "date,readiness,sleep_hours,trained_today,last_trained_date,sleep_start,wake_time\n"
            f"{TODAY.isoformat()},85,5.8,0,2026-11-04,22:40,05:43\n",
        )
        ctx = self.resolve()
        self.assertEqual(ctx["wake_date"], TODAY.isoformat())
        self.assertEqual(ctx["sleep_start_date"], (TODAY - timedelta(days=1)).isoformat())

    def test_write_readiness_tool_seven_columns(self):
        path = write_readiness.write_row(
            folder=self.dir,
            source="tooltest",
            readiness=88,
            sleep_hours=7.4,
            trained_today=1,
            last_trained_date="2026-11-04",
            sleep_start="23:15",
            wake_time="06:45",
            day=TODAY,
        )
        with open(path, "r", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            self.assertEqual(
                reader.fieldnames,
                ["date", "readiness", "sleep_hours", "trained_today", "last_trained_date", "sleep_start", "wake_time"],
            )
            rows = list(reader)
            self.assertEqual(len(rows), 1)
            row = rows[0]
            self.assertEqual(row["readiness"], "88")
            self.assertEqual(row["sleep_hours"], "7.4")
            self.assertEqual(row["trained_today"], "1")
            self.assertEqual(row["last_trained_date"], "2026-11-04")
            self.assertEqual(row["sleep_start"], "23:15")
            self.assertEqual(row["wake_time"], "06:45")


if __name__ == "__main__":
    unittest.main()
