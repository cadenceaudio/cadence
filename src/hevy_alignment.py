"""
src/hevy_alignment.py
Computes workout recency and alignment context (completed today, last trained,
falling back across Hevy, Oura Ring, WHOOP Strap, and readiness CSV).
"""
from datetime import date, datetime, timedelta
import time
from typing import Any, Dict, Optional

from core import edition
try:
    import equilibrium_bridge
except ImportError:
    equilibrium_bridge = None  # type: ignore[assignment]
import hevy_bridge as hb
import oura_activity
import readiness
import whoop_telemetry


def _format_past_day_label(target_d: date, days_since: int) -> str:
    if days_since == 1:
        return "Yesterday"
    return target_d.strftime("%a") if days_since < 7 else target_d.strftime("%b %-d")


def _parse_iso_date(raw: Any) -> Optional[date]:
    text = str(raw or "").strip()[:10]
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def get_today_workout_alignment(dt: Optional[datetime] = None, readiness_ctx: Optional[dict] = None) -> Dict[str, Any]:
    """
    Determines the user's workout recency and alignment context:
    - Trained today: newest workout from today (green state, last_trained_at epoch, minutes_since_workout).
      Sources prioritized: Hevy routine today -> Oura exercise/workout today -> WHOOP workout/strain today -> readiness CSV trained today.
    - Last trained: newest workout prior to today ("Last trained: Yesterday, 6:15 PM").
    - None: no recent workouts logged across any source.
    """
    now = dt or datetime.now()
    now_date = now.date()

    # 1. Inspect recent Hevy workouts
    hevy_past_alignment = None
    workouts = hb.get_recent_hevy_workouts(limit=10)
    best_w = None
    best_start = None
    best_end = None
    for w in workouts:
        st_raw = str(w.get("start_time") or "").strip()
        if not st_raw:
            continue
        try:
            t_start = datetime.fromisoformat(st_raw.replace("Z", "+00:00"))
            if t_start.tzinfo is not None:
                t_start = t_start.astimezone().replace(tzinfo=None)
            t_end = None
            et_raw = str(w.get("end_time") or "").strip()
            if et_raw:
                t_end = datetime.fromisoformat(et_raw.replace("Z", "+00:00"))
                if t_end.tzinfo is not None:
                    t_end = t_end.astimezone().replace(tzinfo=None)
            if best_start is None or t_start > best_start:
                best_w = w
                best_start = t_start
                best_end = t_end or t_start
        except Exception:
            continue

    if best_w and best_start:
        w_date = best_start.date()
        days_since = (now_date - w_date).days
        w_title = (best_w.get("title") or "Workout").strip()
        dur = 45
        if best_end and best_start:
            dur = max(10, int((best_end - best_start).total_seconds() / 60))
        time_str = best_start.strftime("%-I:%M %p")
        last_epoch = int(best_end.timestamp() if best_end else best_start.timestamp())

        if days_since == 0:
            mins_ago = max(0, int((now - (best_end or best_start)).total_seconds() / 60))
            return {
                "status": "completed",
                "is_trained_today": True,
                "title": f"Trained today, {time_str}",
                "routine_title": w_title,
                "duration_minutes": dur,
                "subtitle": f"{w_title} • {dur}m",
                "icon": "checkmark.circle.fill",
                "tint": "green",
                "last_trained_at": last_epoch,
                "days_since_trained": 0,
                "minutes_since_workout": mins_ago,
                "source": "hevy",
            }
        elif days_since > 0:
            day_str = "Yesterday" if days_since == 1 else (best_start.strftime("%a") if days_since < 7 else best_start.strftime("%b %-d"))
            hevy_past_alignment = {
                "status": "last_trained",
                "is_trained_today": False,
                "title": f"Last trained: {day_str}, {time_str}",
                "routine_title": w_title,
                "duration_minutes": dur,
                "subtitle": w_title,
                "icon": "dumbbell.fill",
                "tint": "secondary",
                "last_trained_at": last_epoch,
                "days_since_trained": days_since,
                "minutes_since_workout": None,
                "source": "hevy",
            }

    # 1b. Inspect opt-in Equilibrium Bridge (arbitrated across Hevy, Peloton, Apple Health, Oura)
    eq_bridge_align = None
    try:
        if equilibrium_bridge is not None and not edition.is_public_edition() and equilibrium_bridge.is_enabled():
            eq_bridge_align = equilibrium_bridge.get_bridge_workout_alignment(dt=now)
            if eq_bridge_align and eq_bridge_align.get("is_trained_today") and eq_bridge_align.get("routine_title"):
                return eq_bridge_align
    except Exception:
        pass

    # 2. Inspect Oura telemetry (exercise minutes & workout sessions)
    try:
        oura_align = oura_activity.get_oura_workout_alignment(dt=now)
        if oura_align and oura_align.get("is_trained_today"):
            return oura_align
    except Exception:
        pass

    # 3. Inspect WHOOP telemetry (day strain >= 10.0 or workout sessions)
    try:
        whoop_align = whoop_telemetry.get_whoop_workout_alignment(dt=now)
        if whoop_align and whoop_align.get("is_trained_today"):
            return whoop_align
    except Exception:
        pass

    if eq_bridge_align and eq_bridge_align.get("is_trained_today"):
        return eq_bridge_align

    # 4. Inspect readiness context (CSV / Equilibrium)
    csv_past_alignment = None
    r_ctx = readiness_ctx
    has_training_keys = isinstance(r_ctx, dict) and any(
        k in r_ctx for k in ("trained_today", "days_since_trained", "last_trained_date")
    )
    if r_ctx is None or not has_training_keys:
        try:
            r_ctx = readiness.get_living_readiness()
        except Exception:
            r_ctx = None

    if r_ctx:
        source_lbl = r_ctx.get("source_label") or "Readiness log"
        trained_today = bool(r_ctx.get("trained_today"))
        days_since = r_ctx.get("days_since_trained")
        last_date = r_ctx.get("last_trained_date")

        if trained_today:
            return {
                "status": "completed",
                "is_trained_today": True,
                "title": "Trained today",
                "routine_title": None,
                "duration_minutes": 45,
                "subtitle": f"Via {source_lbl}",
                "icon": "checkmark.circle.fill",
                "tint": "green",
                "last_trained_at": int(time.time()),
                "days_since_trained": 0,
                "minutes_since_workout": None,
                "source": "readiness_csv",
            }
        if days_since is not None and days_since >= 0:
            target_d = _parse_iso_date(last_date) or (now_date - timedelta(days=int(days_since)))
            day_str = _format_past_day_label(target_d, int(days_since))
            sub = f"{last_date} • {source_lbl}" if last_date else f"Via {source_lbl}"
            csv_past_alignment = {
                "status": "last_trained",
                "is_trained_today": False,
                "title": f"Last trained: {day_str}",
                "routine_title": None,
                "duration_minutes": 0,
                "subtitle": sub,
                "icon": "dumbbell.fill",
                "tint": "secondary",
                "last_trained_at": None,
                "days_since_trained": days_since,
                "minutes_since_workout": None,
                "source": "readiness_csv",
            }

    # 5. Fall back to freshest prior workout across sources (Hevy, Equilibrium Bridge, Oura, WHOOP, CSV)
    oura_past_alignment = None
    try:
        oura_past_alignment = oura_activity.get_oura_past_workout_alignment(dt=now)
    except Exception:
        pass

    whoop_past_alignment = None
    try:
        whoop_past_alignment = whoop_telemetry.get_whoop_past_workout_alignment(dt=now)
    except Exception:
        pass

    eq_rich_past = eq_bridge_align if (eq_bridge_align and eq_bridge_align.get("routine_title")) else None
    eq_coarse_past = eq_bridge_align if (eq_bridge_align and not eq_bridge_align.get("routine_title")) else None
    candidates = [
        a for a in (hevy_past_alignment, eq_rich_past, oura_past_alignment, whoop_past_alignment, eq_coarse_past, csv_past_alignment)
        if a and a.get("days_since_trained") is not None
    ]
    if candidates:
        candidates.sort(key=lambda x: x["days_since_trained"])
        return candidates[0]

    # 6. No workout or readiness data
    return {
        "status": "none",
        "is_trained_today": False,
        "title": "Last trained: —",
        "routine_title": None,
        "duration_minutes": 0,
        "subtitle": "No recent workout logged",
        "icon": "dumbbell.fill",
        "tint": "secondary",
        "last_trained_at": None,
        "days_since_trained": None,
        "minutes_since_workout": None,
    }
