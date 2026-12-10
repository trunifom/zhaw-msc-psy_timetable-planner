"""
ZHAW MSc Psychology - Timetable Planner (absence and attendance)
Description: The student's absence rules (blocked weekdays, half days, a
holiday period, how many sessions may be missed) and everything derived from
them: which sessions collide with an absence, how much of a course's required
attendance remains attainable, and the tables/overlay built from that.

Split out of app.py (2026-12). Reads the rules from st.session_state; the
widgets that edit them live in guided_planning.py.
"""

from datetime import date
from typing import Any, List, Optional

import pandas as pd
import streamlit as st

from course_logic import (
    _module_group_title,
    _module_label,
    _module_legend_label,
    _weekday_key,
    _weekday_keys_in_order,
)
from scheduler import find_time_conflicts
from ui_labels import _conflict_date_label, _weekday_label
from ui_text import c, t


def _absence_settings() -> dict[str, Any]:
    """
    Read and normalize the guided-planning absence widgets' raw session-state
    values into one structured dict consumed by all the "_absence_*" helpers
    below (_absence_rules_summary, _absence_reasons_for_module, etc.).

    This app supports three independent, optionally-combined ways a student
    can declare "I am not available" (all set via widgets in
    render_guided_planning's step 1, see the "q_absence_period" /
    "q_absent_dates" / "q_blocked_days" radios):
      - period: a single contiguous absence date range (e.g. vacation),
        keys "period_enabled"/"period_start"/"period_end".
      - dates: an explicit set of individual absence dates (e.g. medical
        appointments), keys "dates_enabled"/"dates".
      - blocked_days: recurring weekly unavailability, e.g. "never on
        Wednesdays" or "never on Wednesday afternoons", keys
        "blocked_enabled"/"blocked_days"/"blocked_day_halfdays". Each
        blocked weekday has its OWN half-day choice (e.g. Monday all day,
        Wednesday afternoon only, Friday morning only, all active at once) -
        "blocked_day_halfdays" maps weekday key -> "Ganzer Tag"/"Vormittag"/
        "Nachmittag", not one shared value for every blocked day.
    Any subset of these can be active at once; each rule is evaluated
    independently in _absence_reasons_for_module() and their hits are unioned.

    The blocked-days normalization loop below is needed because the
    multiselect widget's stored values may be either canonical weekday keys
    ("montag") or already-translated labels (depending on widget history/
    language switches); we accept both and always normalize to canonical
    lowercase keys so downstream comparisons (_weekday_key()) are reliable
    regardless of the current UI language.
    """
    raw_blocked_days = st.session_state.get("absence_blocked_days_values", []) or []
    normalized_blocked_days: set[str] = set()
    for day in raw_blocked_days:
        token = str(day).strip().lower()
        if token in _weekday_keys_in_order():
            normalized_blocked_days.add(token)
            continue
        for key in _weekday_keys_in_order():
            if token == t(f"weekday.{key}").strip().lower():
                normalized_blocked_days.add(key)
                break

    return {
        "period_enabled": bool(st.session_state.get("absence_period_enabled", False)),
        "period_start": st.session_state.get("absence_period_start"),
        "period_end": st.session_state.get("absence_period_end"),
        "dates_enabled": bool(st.session_state.get("absence_dates_enabled", False)),
        "dates": set(st.session_state.get("absence_dates_values", []) or []),
        "blocked_enabled": bool(st.session_state.get("absence_blocked_enabled", False)),
        "blocked_days": normalized_blocked_days,
        "blocked_day_halfdays": dict(st.session_state.get("absence_blocked_day_halfdays", {}) or {}),
    }


def _absence_rules_summary(settings: dict[str, Any]) -> list[str]:
    """Human-readable summary of active absence constraints."""
    rules: list[str] = []

    if settings["period_enabled"] and settings["period_start"] and settings["period_end"]:
        rules.append(
            t(
                "dashboard.absence.period",
                start=settings["period_start"].strftime("%d.%m.%Y"),
                end=settings["period_end"].strftime("%d.%m.%Y"),
            )
        )

    if settings["dates_enabled"] and settings["dates"]:
        sorted_dates = sorted(settings["dates"])
        shown = ", ".join(d.strftime("%d.%m.%Y") for d in sorted_dates[:5])
        suffix = " ..." if len(sorted_dates) > 5 else ""
        rules.append(t("dashboard.absence.dates", dates=f"{shown}{suffix}"))

    if settings["blocked_enabled"] and settings["blocked_days"]:
        # Each blocked weekday carries its own half-day choice (see
        # _absence_settings()'s docstring) - the summary spells that choice
        # out per day rather than assuming one shared half-day for all of
        # them, e.g. "Montag (Ganzer Tag), Mittwoch (Nachmittag)".
        ordered_days = sorted(settings["blocked_days"], key=lambda d: _weekday_keys_in_order().index(d) if d in _weekday_keys_in_order() else 99)
        halfdays = settings.get("blocked_day_halfdays", {})
        days = ", ".join(
            f"{t(f'weekday.{d}')} ({halfdays.get(d, t('guided.full_day'))})" for d in ordered_days
        )
        rules.append(t("dashboard.absence.blocked_days", days=days))

    return rules


def _absence_reasons_for_module(module: Any, settings: dict[str, Any]) -> list[str]:
    """
    Return all matching absence reasons for a single module row, i.e. every
    active absence rule (from _absence_settings()) that this row violates.
    A row can match zero, one, or several reasons at once (e.g. it falls
    inside a blocked absence period AND on a recurring blocked weekday); an
    empty list means the row is unaffected by any absence rule. This is the
    single source of truth other helpers build on: _absence_conflict_dataframe
    calls it per-row to decide which rows to list, and
    _attendance_status_dataframe folds "has any reason" (unioned with time
    conflicts) into its per-row "at risk" flag.
    """
    reasons: list[str] = []
    datum_value = getattr(module, "datum", None)
    day_key = _weekday_key(module)

    if settings["period_enabled"] and settings["period_start"] and settings["period_end"] and datum_value is not None:
        if settings["period_start"] <= datum_value <= settings["period_end"]:
            reasons.append(t("absence.reason.period"))

    if settings["dates_enabled"] and datum_value in settings["dates"]:
        reasons.append(t("absence.reason.date"))

    if settings["blocked_enabled"] and day_key in settings["blocked_days"]:
        day_halfday = settings.get("blocked_day_halfdays", {}).get(day_key, t("guided.full_day"))
        if _matches_halfday(module, day_halfday):
            reasons.append(t("absence.reason.weekday_halfday", halfday=day_halfday))

    return reasons


def _absence_conflict_dataframe(modules: List[Any], settings: dict[str, Any]) -> pd.DataFrame:
    """Build a flat table (one row per affected module occurrence) listing
    every module that violates at least one active absence constraint, with
    a human-readable, comma-joined list of the matching reason(s). Rows with
    no matching reason are omitted entirely - this dataframe is meant to be
    read as "here's what you need to look at", not a full listing."""
    if not modules:
        return pd.DataFrame()

    rows = []
    for module in modules:
        reasons = _absence_reasons_for_module(module, settings)
        if not reasons:
            continue
        rows.append(
            {
                c("date"): _conflict_date_label(module),
                c("weekday"): _weekday_label(module),
                c("module"): _module_label(module),
                c("time"): f"{module.startzeit.strftime('%H:%M')} - {module.endzeit.strftime('%H:%M')}",
                c("reason"): ", ".join(reasons),
            }
        )

    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows).sort_values([c("date"), c("weekday"), c("time")], ascending=[True, True, True])


def _attendance_tier(attendable_pct: float, req_pct: Optional[float]) -> tuple[str, str]:
    """
    Map an "attendable %" figure to a (tone, i18n-status-key-suffix) pair,
    used by _attendance_status_dataframe()/_style_attendance_rows().

    Two modes, depending on whether the source data specifies this course's
    actual mandatory-attendance requirement (`anwesenheitspflicht_prozent`):
      - `req_pct` known: exact comparison - "critical" (red) if the
        realistically attendable share would fall short of the stated
        requirement, "ok" (green) otherwise. No middle tier here since we
        have precise data to compare against.
      - `req_pct` unknown (the common case today - see models.py's
        anwesenheitspflicht_prozent docstring, most real ZHAW exports don't
        carry this column yet): fall back to the generic ZHAW policy bands
        from the 2026-09 planning meeting - a course is only ever *required*
        to be attended at 50% minimum, so being attendable at or below that
        floor is treated as "critical" even without course-specific data;
        <=80% is "warning" (may still violate a stricter per-course
        requirement, e.g. 80% or 100%, that we simply don't know about);
        above 80% is "ok".
    """
    if req_pct is not None:
        return ("danger", "critical") if attendable_pct < req_pct else ("success", "ok")
    if attendable_pct <= 50:
        return ("danger", "critical")
    if attendable_pct <= 80:
        return ("warning", "warning")
    return ("success", "ok")


def _attendance_status_dataframe(modules: List[Any], settings: dict[str, Any]) -> pd.DataFrame:
    """
    Summarize, per base course (grouped by _module_group_title, i.e.
    Modul-Nr where available), how much of that course's sessions the
    student can realistically attend given their current selection - and
    flag a traffic-light status against it. This is the data behind the
    "Anwesenheits-Ampel" (dashboard + Konflikte-Tab).

    A session counts as "at risk" (not realistically attendable) when
    EITHER it collides in time with another session in `modules`
    (find_time_conflicts - the student can only physically be in one place)
    OR it matches an active absence rule (_absence_reasons_for_module - the
    student has declared themselves unavailable then). These two sources
    are unioned per row, not summed, so a session hit by both only counts
    once. `attendable_pct` = 100 - (at-risk rows / total rows for that
    course) * 100.

    See _attendance_tier() for how `attendable_pct` (plus the course's own
    `anwesenheitspflicht_prozent`, when the source data has it) becomes the
    red/orange/green status shown in `c("attendance_status")`.
    """
    if not modules:
        return pd.DataFrame()

    conflict_pairs = find_time_conflicts(modules)
    conflicted_ids: set[int] = set()
    for left, right in conflict_pairs:
        conflicted_ids.add(id(left))
        conflicted_ids.add(id(right))

    totals: dict[str, dict[str, Any]] = {}
    for module in modules:
        key = _module_group_title(module)
        if key not in totals:
            totals[key] = {
                c("base_course"): key,
                c("rows"): 0,
                "_at_risk_rows": 0,
                c("attendance_req_pct"): None,
            }

        totals[key][c("rows")] += 1
        if id(module) in conflicted_ids or _absence_reasons_for_module(module, settings):
            totals[key]["_at_risk_rows"] += 1

        raw_req = getattr(module, "anwesenheitspflicht_prozent", None)
        if raw_req is not None and totals[key][c("attendance_req_pct")] is None:
            try:
                totals[key][c("attendance_req_pct")] = float(raw_req)
            except (TypeError, ValueError):
                pass  # not a number: the requirement simply stays unknown

    rows = []
    for row in totals.values():
        total = max(1, int(row[c("rows")]))
        at_risk = row.pop("_at_risk_rows")
        attendable_pct = round(100.0 - (at_risk / total) * 100.0, 1)
        row[c("attendable_pct")] = attendable_pct

        req = row[c("attendance_req_pct")]
        _, status_key = _attendance_tier(attendable_pct, req)
        row[c("attendance_status")] = t(f"attendance.status.{status_key}")
        # Display as a formatted string, not a bare float/None: st.dataframe
        # renders a missing (NaN/None) cell in an otherwise-numeric column as
        # the literal word "None" (a Streamlit grid quirk, not a pandas
        # formatting choice) - which would show up constantly here, since
        # most source exports don't carry anwesenheitspflicht_prozent yet
        # (see that field's docstring in models.py). An empty string avoids
        # the placeholder entirely.
        row[c("attendance_req_pct")] = "" if req is None else f"{req:g}"

        rows.append(row)

    df = pd.DataFrame(rows)
    if df.empty:
        return df
    return df.sort_values([c("attendable_pct"), c("base_course")], ascending=[True, True])


def _absence_overlay_for_week(settings: dict[str, Any]) -> pd.DataFrame:
    """Build synthetic "blocked" bar rows (not real modules) to overlay onto
    the weekly Gantt chart (_weekly_timeline_figure), so recurring blocked
    weekdays/half-days are visible directly on the timetable rather than
    only in a separate text summary. Returns an empty dataframe when the
    blocked-days rule is inactive or empty - nothing to overlay."""
    if not settings.get("blocked_enabled") or not settings.get("blocked_days"):
        return pd.DataFrame()

    # Map each blocked day's OWN half-day option (settings["blocked_day_
    # halfdays"], see _absence_settings()'s docstring) to a wall-clock time
    # range for that day's overlay bar; "full day" spans midnight-to-midnight
    # (23:59 as a practical end-of-day stand-in). Every blocked day gets its
    # own range here, not one shared range for all of them.
    halfdays = settings.get("blocked_day_halfdays", {})

    def _halfday_range(halfday: str) -> tuple[str, str]:
        if halfday == t("guided.morning"):
            return "00:00:00", "12:00:00"
        if halfday == t("guided.afternoon"):
            return "12:00:00", "23:59:00"
        return "00:00:00", "23:59:00"

    rows = []
    for day_key in sorted(settings.get("blocked_days", []), key=lambda d: _weekday_keys_in_order().index(d) if d in _weekday_keys_in_order() else 99):
        start, end = _halfday_range(halfdays.get(day_key, t("guided.full_day")))
        rows.append(
            {
                c("weekday"): t(f"weekday.{day_key}"),
                c("module"): t("timetable.absence_overlay_label"),
                # 1970-01-01 dummy date: Plotly's px.timeline() (a Gantt chart)
                # requires real datetimes for x_start/x_end, but this chart
                # only cares about time-of-day, not a calendar date. Anchoring
                # every bar to the same arbitrary date makes all rows land on
                # a shared, comparable time-of-day x-axis. Must match the
                # dummy date used for real module rows in
                # _weekly_timeline_figure() so the overlay aligns correctly
                # when concatenated with them.
                c("start"): pd.to_datetime(f"1970-01-01 {start}"),
                c("end"): pd.to_datetime(f"1970-01-01 {end}"),
                c("type"): t("timetable.absence_overlay_type"),
            }
        )
    return pd.DataFrame(rows)


def _matches_halfday(module: Any, halfday: str) -> bool:
    """Check whether a module's start time falls within the given half-day
    window ("full day" always matches; "morning" is before 12:00, "afternoon"
    is 12:00 or later). Used by the blocked-weekday absence rule to decide
    whether a specific occurrence is actually blocked."""
    start_hour = module.startzeit.hour
    if halfday == t("guided.full_day"):
        return True
    if halfday == t("guided.morning"):
        return start_hour < 12
    if halfday == t("guided.afternoon"):
        return start_hour >= 12
    return False


def _timetable_day_entries(day_modules: List[Any], absence_settings: dict[str, Any], conflict_ids: set[int]) -> list[dict[str, Any]]:
    """
    One compact entry per session of a single weekday (pure helper,
    unit-tested): when/what/where plus short badges, so the day view reads
    "08:15-12:00 - AS1-1 Klinische Gerontopsychologie - Raum" instead of a
    ten-column table. Details (lecturer, type, source) stay available in the
    full table below. `date` is only filled so the caller can show it when a
    day spans several weeks.
    """
    entries = []
    for mod in sorted(day_modules, key=lambda m: ((getattr(m, "datum", None) is None), getattr(m, "datum", None) or date.max, m.startzeit)):
        badges = []
        if getattr(mod, "ist_pruefung", False):
            badges.append(t("col.exam"))
        if id(mod) in conflict_ids:
            badges.append("⚠ " + t("timetable.badge_conflict"))
        reasons = _absence_reasons_for_module(mod, absence_settings)
        if reasons:
            badges.append("✕ " + ", ".join(reasons))
        if getattr(mod, "ist_zusatzmodul", False):
            badges.append("🎓 " + t("col.source.bsc"))
        room = str(getattr(mod, "raum", "") or "").strip()
        entries.append(
            {
                "date": getattr(mod, "datum", None),
                "time": f"{mod.startzeit.strftime('%H:%M')}\u2013{mod.endzeit.strftime('%H:%M')}",
                "title": _module_legend_label(mod, 60),
                "room": "" if room.upper() == "N/A" else room,
                "badges": badges,
            }
        )
    return entries
