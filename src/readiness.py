"""Daily readiness from per-source CSV files in a user-chosen folder (iCloud Drive, Dropbox, Drive or local).

Each source writes `readiness.<source>.csv` (for example `readiness.equilibrium.csv`, `readiness.shortcut.csv`):

    date,readiness,sleep_hours,trained_today,last_trained_date,sleep_start,wake_time
    2026-11-05,85,5.8,0,2026-11-04,22:40,05:43

Only `date` (YYYY-MM-DD) is required. `readiness` (0-100) is optional (blank when unrecorded).
`last_trained_date` (YYYY-MM-DD) and `trained_today` (1/0) describe workout recency.
`sleep_start` and `wake_time` (HH:MM 24-hour) are arbitrated as an atomic pair from a single
wearable source and only emitted for today's waking date. Extra columns are ignored.
Cadence reads the newest row dated today or yesterday. When several sources have a fresh row,
the highest one in the priority list (READINESS_SOURCE_ORDER, default `equilibrium,shortcut`,
then the rest alphabetically) wins.

Readiness reaches music selection only as a fixed-rule tier (high / normal / recovery) plus yes/no flags. Rules:
  * trend: with 3+ earlier rows, a quarter of (today - median of the last 7 rows), capped at +/-5, nudges the score;
  * short sleep: under 6 hours caps a high tier at normal (`low_sleep`);
  * rested: 3+ days since the last workout sets `rested_days`.
No raw biometric value is ever placed in an LLM prompt.
"""
import csv
import os
import tempfile
import time
from datetime import date, datetime, timedelta
from statistics import median
from typing import Dict, List, Optional, Tuple

import config

DEFAULT_ORDER = ("equilibrium", "shortcut")
HIGH_AT = 82
RECOVERY_BELOW = 68
HISTORY_DAYS = 14        # rows older than this are ignored
TREND_WINDOW = 7         # prior rows used for the baseline median
TREND_MIN_ROWS = 3       # no trend until this many prior rows exist
TREND_LABEL_DELTA = 8    # points above/below the median that count as rising/falling
TREND_NUDGE = 0.25       # fraction of the delta applied to the score, capped below
TREND_NUDGE_CAP = 5.0
LOW_SLEEP_HOURS = 6.0    # below this, energy is capped at "normal"
RESTED_DAYS = 3          # days since the last workout that count as "well rested"
FILE_PREFIX = "readiness."
FILE_SUFFIX = ".csv"
_TRUE = {"1", "true", "yes", "y"}


def default_folder() -> str:
    return os.path.join(os.path.expanduser("~"), "Library", "Mobile Documents", "com~apple~CloudDocs",
                        "Cadence", "Readiness")


def readiness_folder() -> str:
    configured = os.path.expanduser(str(config.get_config("READINESS_DIR", "") or "").strip())
    if configured:
        return configured
    if os.environ.get("CADENCE_ENV") == "test":  # tests never read the real iCloud folder
        return os.path.join(tempfile.gettempdir(), "cadence-test-no-readiness")
    return default_folder()


def tier_for_score(score: float) -> str:
    if score >= HIGH_AT:
        return "high"
    if score < RECOVERY_BELOW:
        return "recovery"
    return "normal"


def discover_sources(folder: str) -> Dict[str, str]:
    """Maps source name to file path for every `readiness.<source>.csv` in the folder."""
    found: Dict[str, str] = {}
    try:
        names = os.listdir(folder)
    except OSError:
        return found
    for fname in names:
        low = fname.lower()
        if low.startswith(FILE_PREFIX) and low.endswith(FILE_SUFFIX) and len(low) > len(FILE_PREFIX + FILE_SUFFIX):
            found[low[len(FILE_PREFIX):-len(FILE_SUFFIX)]] = os.path.join(folder, fname)
    return found


def ordered_sources(names, order: Optional[List[str]] = None) -> List[str]:
    """Priority list first (in its order), then any remaining sources alphabetically."""
    if order is None:
        raw = str(config.get_config("READINESS_SOURCE_ORDER", "") or "")
        order = [s.strip().lower() for s in raw.split(",") if s.strip()] or list(DEFAULT_ORDER)
    present = set(names)
    first = [s for s in order if s in present]
    return first + sorted(present - set(first))


def _to_date(text) -> Optional[date]:
    try:
        return datetime.strptime(str(text or "").strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


def _to_hhmm(text) -> Optional[str]:
    raw = str(text or "").strip()
    if not raw:
        return None
    try:
        parts = raw.split(":")
        if len(parts) == 2:
            h, m = int(parts[0]), int(parts[1])
            if 0 <= h <= 23 and 0 <= m <= 59:
                return f"{h:02d}:{m:02d}"
    except (ValueError, TypeError):
        pass
    return None


def _sleep_wake(row: dict, age_days: int) -> Tuple[Optional[str], Optional[str]]:
    """Arbitrates sleep_start and wake_time as an atomic pair for today's waking date only."""
    if age_days != 0:
        return None, None
    raw_start = str(row.get("sleep_start") or "").strip()
    raw_wake = str(row.get("wake_time") or "").strip()
    if not raw_start and not raw_wake:
        return None, None
    start = _to_hhmm(raw_start) if raw_start else None
    wake = _to_hhmm(raw_wake) if raw_wake else None
    # If either non-blank value was malformed, reject the pair atomically
    if (raw_start and not start) or (raw_wake and not wake):
        return None, None
    return start, wake


def sleep_window_dates(sleep_start: Optional[str], wake_time: Optional[str],
                       wake_date: date) -> Tuple[Optional[str], Optional[str]]:
    """ISO dates for a sleep window. The wake time falls on `wake_date`; a start time later
    in the day than the wake time (22:40 vs 05:43) is the evening before."""
    if not sleep_start or not wake_time:
        return None, None
    start_date = wake_date - timedelta(days=1) if sleep_start > wake_time else wake_date
    return start_date.isoformat(), wake_date.isoformat()


def _training(row: dict, row_date: date, today: date) -> Tuple[bool, Optional[int]]:
    """(trained_today, days_since_trained) from last_trained_date, falling back to trained_today."""
    last = _to_date(row.get("last_trained_date"))
    if last is not None and last <= today:
        days = (today - last).days
        return days == 0, days
    is_trained = str(row.get("trained_today") or "").strip().lower() in _TRUE
    if is_trained:
        days = (today - row_date).days
        return days == 0, days
    return False, None


def _to_float(text) -> Optional[float]:
    try:
        return float(str(text).strip())
    except (TypeError, ValueError):
        return None


def _load_rows(path: str, today: date) -> List[Tuple[date, Optional[float], dict]]:
    """Valid rows from the last HISTORY_DAYS days up to today, in file order. Empty on any read problem."""
    rows: List[Tuple[date, Optional[float], dict]] = []
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            if not reader.fieldnames:
                return rows
            reader.fieldnames = [(h or "").strip().lower() for h in reader.fieldnames]
            for row in reader:
                row_date = _to_date(row.get("date"))
                if row_date is None:
                    continue
                raw_score = str(row.get("readiness") or "").strip()
                score: Optional[float] = None
                if raw_score:
                    score = _to_float(raw_score)
                    if score is None or not 0 <= score <= 100:
                        continue  # non-blank invalid score skips the row
                else:
                    # blank readiness: only accept if row has at least one other metric
                    has_metric = any(
                        str(row.get(k) or "").strip()
                        for k in ("sleep_hours", "trained_today", "last_trained_date", "sleep_start", "wake_time")
                    )
                    if not has_metric:
                        continue
                if today - timedelta(days=HISTORY_DAYS) <= row_date <= today:
                    rows.append((row_date, score, row))
    except (OSError, csv.Error, UnicodeDecodeError):
        return []
    return rows


def latest_fresh(rows: List[Tuple[date, Optional[float], dict]], today: date) -> Optional[Tuple[date, Optional[float], dict]]:
    """Newest row dated today or yesterday (the later row wins a tie)."""
    best = None
    for item in rows:
        if item[0] >= today - timedelta(days=1) and (best is None or item[0] >= best[0]):
            best = item
    return best


def trend_delta(rows: List[Tuple[date, Optional[float], dict]], row_date: date, score: Optional[float]) -> Optional[float]:
    """Today's score minus the median of up to TREND_WINDOW earlier rows, or None with too little history."""
    if score is None:
        return None
    prior = [sc for d, sc, _ in sorted(rows, key=lambda r: r[0]) if d < row_date and sc is not None][-TREND_WINDOW:]
    if len(prior) < TREND_MIN_ROWS:
        return None
    return score - median(prior)


def apply_rules(score: Optional[float], sleep: Optional[float], delta: Optional[float]) -> Tuple[Optional[float], str, bool]:
    """Fixed rules: (adjusted score, tier, low_sleep). A trend nudges the score; short sleep caps high at normal."""
    low_sleep = sleep is not None and sleep < LOW_SLEEP_HOURS
    if score is None:
        return None, "normal", low_sleep
    nudge = 0.0 if delta is None else max(-TREND_NUDGE_CAP, min(TREND_NUDGE_CAP, TREND_NUDGE * delta))
    adjusted = max(0.0, min(100.0, score + nudge))
    tier = tier_for_score(adjusted)
    if low_sleep and tier == "high":
        tier = "normal"
    return adjusted, tier, low_sleep


def resolve(folder: Optional[str] = None, today: Optional[date] = None,
            order: Optional[List[str]] = None) -> Optional[dict]:
    """Readiness context from the highest-priority source with a fresh row, or None when no source has one."""
    folder = folder or readiness_folder()
    today = today or date.today()
    sources = discover_sources(folder)
    ranked = ordered_sources(sources, order)
    for rank, name in enumerate(ranked):
        rows = _load_rows(sources[name], today)
        hit = latest_fresh(rows, today)
        if not hit:
            continue
        row_date, score, row = hit
        sleep = _to_float(row.get("sleep_hours"))
        delta = trend_delta(rows, row_date, score)
        adjusted, tier, low_sleep = apply_rules(score, sleep, delta)
        trained_today, days_since = _training(row, row_date, today)
        age_days = (today - row_date).days
        sleep_start, wake_time = _sleep_wake(row, age_days)
        raw_last_trained = row.get("last_trained_date")
        valid_last_trained = str(raw_last_trained).strip() if _to_date(raw_last_trained) else None
        try:
            mtime = int(os.path.getmtime(sources[name]))
        except OSError:
            mtime = int(time.time())
        res = {
            "available": True,
            "source": "readiness_csv",
            "source_name": name,
            "source_label": name.replace("_", " ").title(),
            "source_file": sources[name],
            "source_age_days": age_days,
            "source_mtime_epoch": mtime,
            "source_tier": "Readiness folder",
            "source_age_hours": round(max(0.0, time.time() - mtime) / 3600, 1),
            "is_fallback": rank > 0,
            "sources_found": ranked,
            "contributors": [name.replace("_", " ").title()],
            "readiness": tier,
            "readiness_score": score,
            "readiness_adjusted": round(adjusted, 1) if adjusted is not None else None,
            "readiness_trend": None if delta is None else (
                "rising" if delta >= TREND_LABEL_DELTA else "falling" if delta <= -TREND_LABEL_DELTA else "steady"),
            "low_sleep": low_sleep,
            "rested_days": days_since is not None and days_since >= RESTED_DAYS,
            "readiness_is_synthetic": False,
            "sleep_hours": sleep,
            "wake_time": wake_time,
            "sleep_start": sleep_start,
            "sleep_start_date": sleep_window_dates(sleep_start, wake_time, row_date)[0],
            "wake_date": sleep_window_dates(sleep_start, wake_time, row_date)[1],
            "trained_today": trained_today,
            "last_trained_date": valid_last_trained,
            "days_since_trained": days_since,
            "hrv_ms": None,
            "rhr_bpm": None,
            "summary": f"{tier.upper()} readiness",
        }
        res["basis"] = explain(res)
        return res
    return None


def explain(ctx: Optional[dict]) -> str:
    """Returns a one-line human-readable string explaining how readiness was derived."""
    if not ctx:
        return "No fresh readiness data available."
    source_label = ctx.get("source_label") or "Readiness"
    score = ctx.get("readiness_score")
    tier = str(ctx.get("readiness") or "").lower()
    sleep = ctx.get("sleep_hours")
    sleep_str = f" Sleep {sleep:g}h." if sleep is not None else ""
    
    # Check if short-sleep capped High -> Normal
    low_sleep = bool(ctx.get("low_sleep"))
    adj_score = ctx.get("readiness_adjusted")
    nudge_note = ""
    if score is not None and adj_score is not None and abs(adj_score - score) >= 0.5:
        diff = adj_score - score
        sign = "+" if diff > 0 else ""
        nudge_note = f" (trend {sign}{diff:.1f} → {adj_score:g})"

    if score is not None:
        if low_sleep and score >= HIGH_AT:
            return f"{source_label} readiness {score:g}{nudge_note} → Normal (short sleep <{LOW_SLEEP_HOURS:g}h caps High).{sleep_str}"
        if tier == "high":
            return f"{source_label} readiness {score:g}{nudge_note} (High: {HIGH_AT}+).{sleep_str}"
        if tier == "recovery":
            return f"{source_label} readiness {score:g}{nudge_note} (Recovery: <{RECOVERY_BELOW}).{sleep_str}"
        return f"{source_label} readiness {score:g}{nudge_note} (Normal: {RECOVERY_BELOW}–{HIGH_AT - 1}).{sleep_str}"
    
    # When score is unrecorded (None)
    if low_sleep:
        return f"{source_label} readiness unrecorded → Normal (short sleep <{LOW_SLEEP_HOURS:g}h).{sleep_str}"
    if tier:
        return f"{source_label} readiness unrecorded ({tier.title()}).{sleep_str}"
    
    # Fallback when score is not explicitly available
    summary = ctx.get("summary") or f"{tier.upper()} readiness"
    return f"{source_label}: {summary}.{sleep_str}"


def describe(ctx: Optional[dict]) -> str:
    """One line for Settings, e.g. 'Equilibrium · today' or 'Shortcut (fallback) · yesterday'."""
    if not ctx:
        return "No fresh readiness file"
    age = "today" if ctx.get("source_age_days", 0) == 0 else "yesterday"
    fallback = " (fallback)" if ctx.get("is_fallback") else ""
    return f"{ctx['source_label']}{fallback} · {age}"


def has_apple_health_data() -> bool:
    """True when an Apple Health (Shortcuts) CSV source exists in the readiness folder."""
    return "shortcut" in discover_sources(readiness_folder())


def get_living_readiness() -> Optional[dict]:
    """Readiness context from the CSV sources, or None when no source has a fresh row."""
    return resolve()
