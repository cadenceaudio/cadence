#!/usr/bin/env python3
"""Append today's readiness to a Cadence readiness CSV. Stdlib only.

Example:  python3 tools/write_readiness.py --source garmin --readiness 74 --sleep-hours 7.1
Writes:   <readiness folder>/readiness.garmin.csv  (header created on first run, today's row replaced if present)

The folder defaults to iCloud Drive/Cadence/Readiness; override with --folder or the READINESS_DIR setting.
"""
import argparse
import csv
import os
import re
import sys
import tempfile
from datetime import date

HEADER = ["date", "readiness", "sleep_hours", "trained_today", "last_trained_date", "sleep_start", "wake_time"]
_TRUE = {"1", "true", "yes", "y"}


def default_folder():
    return os.path.join(os.path.expanduser("~"), "Library", "Mobile Documents", "com~apple~CloudDocs",
                        "Cadence", "Readiness")


def _norm_hhmm(text):
    if not text:
        return ""
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", text.strip())
    if not m:
        return ""
    return f"{int(m.group(1)):02d}:{int(m.group(2)):02d}"


def write_row(folder, source, readiness=None, sleep_hours=None, trained_today=None,
              last_trained_date=None, sleep_start=None, wake_time=None, day=None):
    day = (day or date.today()).isoformat()
    path = os.path.join(folder, f"readiness.{source}.csv")
    os.makedirs(folder, exist_ok=True)
    rows = []
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8-sig", newline="") as fh:
            rows = [r for r in csv.DictReader(fh) if r.get("date") != day]

    if trained_today is None:
        tt_val = "1" if (last_trained_date and last_trained_date == day) else "0"
    else:
        tt_val = "1" if str(trained_today).strip().lower() in _TRUE else "0"

    readiness_str = ""
    if readiness is not None:
        readiness_str = f"{readiness:g}"

    sleep_str = ""
    if sleep_hours is not None:
        sleep_str = f"{round(float(sleep_hours), 1):g}"

    rows.append({
        "date": day,
        "readiness": readiness_str,
        "sleep_hours": sleep_str,
        "trained_today": tt_val,
        "last_trained_date": last_trained_date or "",
        "sleep_start": _norm_hhmm(sleep_start),
        "wake_time": _norm_hhmm(wake_time),
    })
    fd, tmp = tempfile.mkstemp(dir=folder, suffix=".tmp")  # atomic: write beside the target, then replace
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=HEADER, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows[-60:])
    os.replace(tmp, path)
    return path


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--source", required=True, help="letters, digits, _ or - (becomes readiness.<source>.csv)")
    ap.add_argument("--readiness", type=float, help="0-100 (blank when unrecorded)")
    ap.add_argument("--sleep-hours", type=float, help="Hours slept (rounded to 1 decimal place)")
    ap.add_argument("--trained-today", choices=["0", "1"], help="1 if workout logged on date, else 0")
    ap.add_argument("--last-trained-date", help="YYYY-MM-DD of your most recent workout")
    ap.add_argument("--sleep-start", help="HH:MM local bedtime (24-hour)")
    ap.add_argument("--wake-time", help="HH:MM local wake time (24-hour)")
    ap.add_argument("--folder", default=os.environ.get("READINESS_DIR") or default_folder())
    args = ap.parse_args(argv)
    if args.readiness is not None and not 0 <= args.readiness <= 100:
        ap.error("--readiness must be 0-100")
    if args.last_trained_date and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", args.last_trained_date):
        ap.error("--last-trained-date must be YYYY-MM-DD")
    if args.sleep_start and not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", args.sleep_start):
        ap.error("--sleep-start must be HH:MM (00:00-23:59)")
    if args.wake_time and not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", args.wake_time):
        ap.error("--wake-time must be HH:MM (00:00-23:59)")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.source):
        ap.error("source must be [A-Za-z0-9_-]+")
    print(write_row(os.path.expanduser(args.folder), args.source.lower(), args.readiness,
                    args.sleep_hours, args.trained_today, args.last_trained_date,
                    args.sleep_start, args.wake_time))


if __name__ == "__main__":
    sys.exit(main())
