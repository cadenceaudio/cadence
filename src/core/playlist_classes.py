"""Playlist title classes and their retention rules (single source of truth).

  continuous  "[Continuum] - Flow" (and legacy "[Cadence] - Continuous"/"[Cadence]"/"[Continuum]"):
              replaced in place by each Daily run. Exempt from rotation and max-limit pool.
  daily       dated "[Continuum] - Daily • <Day>" and legacy "[Pulse Daily]"/"[Cadence Daily]"/"[Cadence] - Daily":
              rotate by the daily window only.
  managed     everything else Continuum publishes: [Continuum Fit], [Continuum AI], legacy [Cadence*]/[Pulse*],
              and manual "[Continuum] - <name>" pushes: subject to max-limit (AI_PLAYLIST_RETENTION_LIMIT).
"""
import re
from datetime import datetime
from typing import Optional

EVERGREEN = "[Continuum]"
CONTINUOUS = "[Continuum] - Flow"
CONTINUOUS_SHIFTS = {
    "morning": "[Continuum] - Flow · Morning",
    "afternoon": "[Continuum] - Flow · Afternoon",
    "evening": "[Continuum] - Flow · Evening",
}
CONTINUOUS_SHIFT_TITLES = tuple(CONTINUOUS_SHIFTS.values())
LEGACY_EVERGREEN = ("[Cadence]",)
LEGACY_CONTINUOUS = ("[Cadence] - Continuous",)
LEGACY_CONTINUOUS_SHIFTS = {
    "morning": "[Cadence] - Continuous · Morning",
    "afternoon": "[Cadence] - Continuous · Afternoon",
    "evening": "[Cadence] - Continuous · Evening",
}
DAILY_PREFIX = "[Continuum] - Daily"
LEGACY_DAILY = ("[Pulse Daily]", "[Cadence Daily]", "[Cadence] - Daily")
PERSONAL_MIX_TITLES = (
    "[Continuum] - Rediscover",
    "[Continuum] - Daily Mix",
    "[Continuum] - On Repeat",
    "[Continuum] - Fresh Arrivals",
    "[Continuum] - Bass & Beats",
)
LEGACY_PERSONAL_MIX_TITLES = (
    "[Cadence] - Rediscover",
    "[Cadence] - Daily Mix",
    "[Cadence] - On Repeat",
    "[Cadence] - Fresh Arrivals",
    "[Cadence] - Bass & Beats",
)
MANAGED_PREFIXES = (
    "[Continuum AI]", "[Continuum Fit]", "[Continuum] - ",
    "[Cadence AI]", "[Cadence Fit]", "[Pulse AI]", "[Pulse Hevy]", "[Cadence Hevy]",
    "[Sonic Depth]", "[Song Path]", "[Cadence] - ",
)

LEAF_INNER_SEP = " \u00b7 "
NON_BREAKING_HYPHEN = "\u2011"
TWO_LEVEL_TAGS = ("[continuum fit]", "[cadence fit]", "[pulse hevy]", "[cadence hevy]", "[cadence workout]")

_TAGGED = re.compile(r"^(\[[^\[\]]+\])\s*(?:-\s*)?(\S.*)$")
_SPACED_DASH = re.compile(r"\s+[\-\u2013\u2014]\s+")
_PICKS_SUB = re.compile(r"^Picks\s*[\u00b7\u2022]\s*(.+)$", re.IGNORECASE)
_BULLET_SUB = re.compile(r"^(Daily|Dust Off)\s*\u2022\s*(.+)$", re.IGNORECASE)
_CANONICAL_SEPS = re.compile(r"[\s\-\u2011\u2013\u2014\u00b7\u2022]+")


def sanitize_segment(text: str) -> str:
    """Keep a leaf title readable without extra `-` folder splits: spaced dashes -> ` · `, inline hyphens -> `‑`."""
    s = re.sub(r"\s+", " ", (text or "").strip())
    if not s:
        return ""
    s = _SPACED_DASH.sub(LEAF_INNER_SEP, s)
    s = s.replace("-", NON_BREAKING_HYPHEN)
    return re.sub(r"\s+", " ", s).strip()


def sanitize_subfolder(text: str) -> str:
    """Sanitize a level-2 subfolder name (e.g. `Pin-Loaded` -> `Pin‑Loaded`) so it never splits further."""
    s = re.sub(r"\s+", " ", (text or "").strip())
    return s.replace("-", NON_BREAKING_HYPHEN).strip() if s else ""


def canonical_match_key(title: str) -> str:
    """Separator-agnostic key for matching legacy (`-`, `•`) and normalized (`‑`, `·`) playlist titles."""
    return _CANONICAL_SEPS.sub(" ", (title or "").strip().lower()).strip()


def normalize_title(title: str) -> str:
    """Every Cadence playlist is named `[Tag] - Name` (max 2 `-` levels for Fit, 1 otherwise).
    Fixes missing/extra spacing, turns inner leaf spaced dashes into ` · `, replaces inline leaf
    hyphens with `‑` (`U+2011`) so Navibeat does not over-split, and unifies `Picks · <Genre>`."""
    t = (title or "").strip()
    m = _TAGGED.match(t)
    if not m:
        return t
    tag = m.group(1).strip()
    rest = m.group(2).strip()

    if tag.lower() in ("[continuum]", "[cadence]"):
        m_picks = _PICKS_SUB.match(rest)
        if m_picks:
            return f"{tag} - Picks{LEAF_INNER_SEP}{sanitize_segment(m_picks.group(1))}"
        m_bullet = _BULLET_SUB.match(rest)
        if m_bullet:
            label = "Daily" if m_bullet.group(1).lower() == "daily" else "Dust Off"
            return f"{tag} - {label} \u2022 {sanitize_segment(m_bullet.group(2))}"

    if tag.lower() in TWO_LEVEL_TAGS and " - " in rest:
        sub, leaf = rest.split(" - ", 1)
        return f"{tag} - {sanitize_subfolder(sub)} - {sanitize_segment(leaf)}"

    return f"{tag} - {sanitize_segment(rest)}"


def normalize_continuous_phase(phase: Optional[str]) -> str:
    """Maps a circadian phase string to 'morning', 'afternoon', or 'evening'."""
    p = (phase or "").strip().lower()
    if p in CONTINUOUS_SHIFTS:
        return p
    if p == "night":
        return "evening"
    return "morning"


def continuous_title_for(lifecycle_model: str, phase: Optional[str] = None) -> str:
    """Target Evergreen playlist title for the configured lifecycle mode and circadian phase."""
    if (lifecycle_model or "").strip().lower() == "evergreen_shifts":
        return CONTINUOUS_SHIFTS[normalize_continuous_phase(phase)]
    return CONTINUOUS


def continuous_slot(title: str) -> Optional[str]:
    """Deduplication slot for Continuous/Flow playlists ('single', 'morning', 'afternoon', 'evening'), or None."""
    t = (title or "").strip()
    if t in (EVERGREEN, CONTINUOUS) or t in LEGACY_EVERGREEN or t in LEGACY_CONTINUOUS:
        return "single"
    for stage, shift_title in CONTINUOUS_SHIFTS.items():
        if t == shift_title:
            return stage
    for stage, shift_title in LEGACY_CONTINUOUS_SHIFTS.items():
        if t == shift_title:
            return stage
    return None


def active_daily_titles(lifecycle_model: str, day_name: str) -> list[str]:
    """Active Daily Cadence server playlist title(s) to preserve during cleanup."""
    lc = (lifecycle_model or "evergreen").strip().lower()
    if lc == "rolling":
        return [f"{DAILY_PREFIX} • {day_name}"]
    if lc == "evergreen_shifts":
        return list(CONTINUOUS_SHIFT_TITLES)
    return [CONTINUOUS]


def is_continuous(title: str) -> bool:
    return continuous_slot(title) is not None


def is_dated_daily(title: str) -> bool:
    t = (title or "").strip()
    if is_personal_mix(t):
        return False
    return t.startswith(DAILY_PREFIX) or any(t.startswith(p) for p in LEGACY_DAILY)


def is_daily_pulse(title: str) -> bool:
    """Continuous or dated daily: the playlists the Daily Cadence scheduler owns."""
    return is_continuous(title) or is_dated_daily(title)


def is_personal_mix(title: str) -> bool:
    """Fixed-identity Personal Mixes updated in place; exempt from retention pruning."""
    t = (title or "").strip().lower()
    all_titles = PERSONAL_MIX_TITLES + LEGACY_PERSONAL_MIX_TITLES
    if any(t == p.lower() for p in all_titles):
        return True
    canon = canonical_match_key(title)
    return bool(canon) and any(canon == canonical_match_key(p) for p in all_titles)


def is_cadence_pick(title: str) -> bool:
    """Zero-LLM Continuum Picks playlist (`[Continuum] - Picks · <Genre>` or legacy `[Cadence]`)."""
    t = (title or "").strip().lower()
    return t.startswith(("[continuum] - picks", "[cadence] - picks"))


def is_non_ai_auto_playlist(title: str) -> bool:
    """Deterministic zero-LLM auto-published playlists (Cadence Picks and Personal Mixes)."""
    return is_cadence_pick(title) or is_personal_mix(title)


def is_before_schedule_time(now: datetime, time_str: Optional[str], default: tuple[int, int] = (7, 0)) -> bool:
    """True when `now` is earlier than the HH:MM morning schedule time (default 07:00)."""
    try:
        parts = str(time_str or "").strip().split(":")
        if len(parts) < 2:
            sched_h, sched_m = default
        else:
            sched_h = max(0, min(23, int(parts[0])))
            sched_m = max(0, min(59, int(parts[1])))
    except (TypeError, ValueError):
        sched_h, sched_m = default
    return (now.hour, now.minute) < (sched_h, sched_m)


def is_managed(title: str) -> bool:
    """Counts toward the max-limit pool (never daily, never continuous, never personal mixes)."""
    t = (title or "").strip()
    return not is_daily_pulse(t) and not is_personal_mix(t) and any(t.startswith(p) for p in MANAGED_PREFIXES)


def classify(title: str) -> Optional[str]:
    """continuous | daily | managed, or None for anything Cadence does not own (never auto-deleted)."""
    if is_continuous(title):
        return "continuous"
    if is_dated_daily(title):
        return "daily"
    return "managed" if is_managed(title) else None


def local_date(timestamp: str) -> Optional[str]:
    """YYYY-MM-DD in the Mac's local time for an ISO timestamp (a UTC evening is still the same local day)."""
    try:
        dt = datetime.fromisoformat(str(timestamp).replace("Z", "+00:00"))
        return (dt.astimezone() if dt.tzinfo else dt).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return None


def rotation_victims(items, kind_of, sort_key, window, slot_of=None):
    """Items to delete after a Daily push, oldest first by `sort_key`. `kind_of(item)` returns the item's kind.
    Continuous: extra copies within the same slot ('single', 'morning', 'afternoon', 'evening').
    Daily: those beyond `window`. Managed and unknown playlists are never returned here."""
    def _default_slot(item):
        title = item.get("title") or item.get("name") or item.get("Name") or ""
        return continuous_slot(title) or "single"

    resolve_slot = slot_of or _default_slot
    by_slot = {}
    for item in items:
        if kind_of(item) == "continuous":
            by_slot.setdefault(resolve_slot(item), []).append(item)
    victims = []
    for group in by_slot.values():
        group.sort(key=sort_key)
        victims.extend(group[:-1])
    dated = sorted((i for i in items if kind_of(i) == "daily"), key=sort_key)
    return victims + (dated[: len(dated) - window] if len(dated) > window else [])
