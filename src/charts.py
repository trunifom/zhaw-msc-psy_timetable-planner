"""
ZHAW MSc Psychology - Timetable Planner (charts)
Description: The Plotly figures (semester heat map, semester grid, weekly
grid, weekday bars), their theme and the data preparation / headline texts
that go with them. Each builder returns a figure (or None) and draws nothing
itself; the tabs place them.

Split out of app.py (2026-12).
"""

from datetime import date, timedelta
from typing import Any, List

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import app_settings as settings
from absence import _absence_overlay_for_week, _absence_settings
from course_logic import (
    _CONFLICT_MARKER_COLOR,
    _assign_weekday_lanes,
    _is_pruefungseinsicht,
    _mark_conflicted_sessions,
    _mark_exam_sessions,
    _module_label,
    _module_legend_label,
    _module_short_code,
    _truncate_text,
)
from group_logic import _short_code_with_group
from scheduler import find_time_conflicts
from ui_labels import _weekday_label, _weekday_labels_in_order
from ui_text import c, t
from ui_theme import THEME_TOKENS, _chart_palettes


def _apply_chart_theme(fig):
    """
    Apply the app's current color theme to a Plotly figure and return it
    (for easy `return _apply_chart_theme(fig)` one-liners).

    Plotly Express figures default to an opaque *white* paper/plot
    background regardless of the surrounding page - every chart in this
    app used to render as a stark white rectangle punched into the
    dark-themed layout (or, after the light theme was added, into a
    mismatched off-white in light mode). Every `_..._figure()` builder and
    every inline px.* chart call in this file routes its figure through
    this function before handing it to st.plotly_chart(), so:
      - paper/plot background become fully transparent, letting the
        surrounding card's own background (see the card() helper) show
        through seamlessly instead of fighting it, and
      - axis/legend/hover text and gridlines switch to the active theme's
        colors, so they stay legible in both dark and light mode.
    This is intentionally applied globally (every chart, not just the
    Dashboard tab's) because a mismatched chart background is a base
    theming concern, not tab-specific content - leaving it unfixed on
    other tabs would undermine the one-consistent-look-across-the-app goal
    even though those tabs' charts aren't otherwise part of this pass.
    """
    theme = THEME_TOKENS.get(st.session_state.get("ui_theme", "light"), THEME_TOKENS["light"])
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font_color=theme["text"],
        font_family='"Source Sans", "Source Sans Pro", "Helvetica Neue", Helvetica, Arial, sans-serif',
        legend=dict(font_color=theme["text"]),
        xaxis=dict(gridcolor=theme["border"], zerolinecolor=theme["border"], linecolor=theme["border"]),
        yaxis=dict(gridcolor=theme["border"], zerolinecolor=theme["border"], linecolor=theme["border"]),
        # Hover tooltips are a separate Plotly styling layer that doesn't
        # inherit the top-level `font_color` above - without this, they'd
        # keep Plotly's own default tooltip colors regardless of this app's
        # theme (the docstring above already claimed hover text was themed;
        # this is what actually makes that true).
        hoverlabel=dict(bgcolor=theme["surface"], font_color=theme["text"], bordercolor=theme["border"]),
    )
    # Plotly's own title font does not inherit font_color when the title is
    # set via px's `title=` (dark-on-dark in the dark theme). Only touch it
    # when a title actually exists: setting title_font_* on a figure WITHOUT
    # a title makes Plotly.js render a literal "undefined" heading.
    if fig.layout.title.text:
        fig.update_layout(title_font_color=theme["text"])
    # Internal grouping columns (e.g. "_legend_label") must never surface as
    # a legend heading - Plotly Express uses the column name as legend title.
    legend_title = (fig.layout.legend.title.text or "") if fig.layout.legend.title else ""
    if legend_title.startswith("_"):
        fig.update_layout(legend_title_text=c("module"))
    return fig


def _semester_heatmap_figure(modules: List[Any], conflict_dates: set | None = None, color_scale: str = "Blues"):
    """
    Alternative "whole semester" view to _semester_timeline_figure(): a
    week x weekday calendar heatmap (one cell per calendar date, colored by
    how many sessions fall on it) instead of one scatter marker per session
    plotted on a true, continuously-compressed calendar-date axis (see
    docs/UX-OPTIMIERUNGEN-README.md Punkt 3). Over a ~4-month semester the
    scatter view compresses so much that spotting "which weeks are
    busiest" or "where are the exam weeks" takes real effort; a calendar-
    style heatmap puts that directly into cell color and the printed
    count, the convention used by GitHub's contribution graph and by van
    Wijk & van Selow, "Cluster and Calendar-based Visualization" (IEEE
    InfoVis 1999). Kept as a SEPARATE, independently selectable view (see
    the "view_mode" toolbar choice in render_dashboard) rather than
    replacing _semester_timeline_figure() outright - at the user's
    explicit request, so both can be compared side by side with colleagues
    before any decision to remove the old scatter view.

    Weeks are ordered by their actual Monday date, not the raw ISO week
    number - same year-boundary-wraparound reasoning documented on
    _semester_grid_figure() (the HS semester crosses a calendar-year
    boundary, where ISO week numbers wrap 52/53 -> 1).

    `conflict_dates`: an optional set of `date` values that contain a time
    conflict (see scheduler.find_time_conflicts) - rendered as a small
    warning glyph on top of the cell, on top of (never instead of) the
    count/color, so a conflict day is never communicated by color alone
    (this app's established accessibility principle, see the
    ux-clarity-patterns project memory). A day with zero sessions is left
    as a blank/transparent cell (Plotly's native NaN handling) rather than
    the lightest color on the scale, so "nothing scheduled" reads visibly
    different from "very few sessions" - the "keep empty cells distinct
    from zero" guidance for calendar heatmaps.
    """
    conflict_dates = conflict_dates or set()

    counts: dict[date, int] = {}
    weekday_labels: dict[date, str] = {}
    for module in modules:
        datum_value = getattr(module, "datum", None)
        if datum_value is None:
            continue
        counts[datum_value] = counts.get(datum_value, 0) + 1
        weekday_labels[datum_value] = _weekday_label(module)

    if not counts:
        return None

    rows = []
    for datum_value, count in counts.items():
        week_monday = datum_value - timedelta(days=datum_value.weekday())
        iso = datum_value.isocalendar()
        rows.append(
            {
                "_week_label": f"KW {iso.week} ({week_monday.strftime('%d.%m.')})",
                "_week_monday": week_monday,
                c("weekday"): weekday_labels[datum_value],
                "_count": count,
                "_is_conflict": datum_value in conflict_dates,
                "_date_display": datum_value.strftime("%d.%m.%Y"),
            }
        )

    df = pd.DataFrame(rows)
    ordered_weeks = (
        df[["_week_label", "_week_monday"]].drop_duplicates().sort_values("_week_monday")["_week_label"].tolist()
    )
    present_weekdays = [d for d in _weekday_labels_in_order() if d in set(df[c("weekday")])]

    count_pivot = df.pivot_table(index=c("weekday"), columns="_week_label", values="_count", aggfunc="sum")
    count_pivot = count_pivot.reindex(index=present_weekdays, columns=ordered_weeks)
    conflict_pivot = df.pivot_table(index=c("weekday"), columns="_week_label", values="_is_conflict", aggfunc="max")
    conflict_pivot = conflict_pivot.reindex(index=present_weekdays, columns=ordered_weeks)
    date_pivot = df.pivot_table(index=c("weekday"), columns="_week_label", values="_date_display", aggfunc="first")
    date_pivot = date_pivot.reindex(index=present_weekdays, columns=ordered_weeks)

    z = count_pivot.values
    text = [["" if pd.isna(value) else str(int(value)) for value in row] for row in z]
    # zmin pinned to 0 (rather than Plotly's default of the data's own
    # minimum, e.g. 1): a day with only a single session would otherwise
    # sit at the very bottom of the color scale - for most sequential
    # scales (including the "Blues" default) that's close to white, which
    # reads as an empty cell and is nearly invisible against a dark theme
    # background. Anchoring the scale at 0 instead means "1 session" is
    # always visibly tinted, while a true empty (NaN) cell stays fully
    # transparent regardless, so the two states remain distinguishable.
    max_count = count_pivot.stack().max() if not count_pivot.stack().empty else 1

    fig = go.Figure(
        data=go.Heatmap(
            z=z,
            x=ordered_weeks,
            y=present_weekdays,
            colorscale=color_scale,
            zmin=0,
            zmax=max(1, max_count),
            text=text,
            texttemplate="%{text}",
            textfont=dict(size=12),
            customdata=date_pivot.values,
            hovertemplate=f"<b>%{{y}}</b>, %{{customdata}}<br>{t('chart.yaxis_items')}: %{{z}}<extra></extra>",
            xgap=3,
            ygap=3,
            showscale=True,
            colorbar=dict(title=t("chart.yaxis_items")),
        )
    )

    for row_idx, weekday in enumerate(present_weekdays):
        for col_idx, week_label in enumerate(ordered_weeks):
            cell_is_conflict = conflict_pivot.iat[row_idx, col_idx]
            if cell_is_conflict is True or cell_is_conflict == 1.0:
                fig.add_annotation(
                    x=week_label,
                    y=weekday,
                    text="⚠",
                    showarrow=False,
                    font=dict(size=13, color=_CONFLICT_MARKER_COLOR),
                    xanchor="right",
                    yanchor="top",
                    xshift=-6,
                    yshift=14,
                )

    fig.update_yaxes(autorange="reversed")
    fig.update_xaxes(tickangle=-45)
    fig.update_layout(
        height=max(420, 60 * len(present_weekdays) + 160),
        margin=dict(l=10, r=10, t=20, b=90),
        xaxis_title=t("chart.xaxis_semester"),
        yaxis_title="",
    )
    return _apply_chart_theme(fig)


def _semester_week_groups(modules: List[Any], conflict_dates: set | None = None) -> list[dict[str, Any]]:
    """
    Group dated modules by calendar week (Monday-first), the data behind
    the third "whole semester" view alternative to _semester_timeline_
    figure()/_semester_heatmap_figure(): a drill-down list the student
    expands week by week instead of reading a chart (see
    docs/UX-OPTIMIERUNGEN-README.md Punkt 3's second, originally-still-open
    sub-point). Pure data-shaping, no Streamlit calls, so - unlike the
    rendering half in _render_semester_week_list() - this is unit-testable
    the same way _semester_grid_figure() already is in this project.

    Weeks are ordered chronologically by their actual Monday date, not the
    raw ISO week number - the same year-boundary-wraparound reasoning
    documented on _semester_grid_figure() (the HS semester crosses a
    calendar-year boundary, where ISO week numbers wrap 52/53 -> 1).
    Undated rows (no `datum`) are skipped - there is no single calendar
    week to place them in (this app's core domain premise, see
    models.py's module docstring).

    Each returned dict has: "week_monday" (date, for stable sorting by the
    caller), "label" (e.g. "KW 38 (14.09. - 20.09.)"), "sessions" (list of
    per-session dicts, sorted by date then start time, each already using
    c()-translated column-style keys so a caller can build a DataFrame
    directly), "session_count", and "conflict_count" (number of distinct
    dates within the week that are in `conflict_dates`, not number of
    conflicting sessions - two sessions conflicting on the same date count
    as one conflict day here, matching how the heatmap counts/marks days).
    """
    conflict_dates = conflict_dates or set()
    weeks: dict[date, dict[str, Any]] = {}
    for module in modules:
        datum_value = getattr(module, "datum", None)
        if datum_value is None:
            continue
        week_monday = datum_value - timedelta(days=datum_value.weekday())
        iso = datum_value.isocalendar()
        is_conflict = datum_value in conflict_dates
        week = weeks.setdefault(
            week_monday,
            {
                "week_monday": week_monday,
                "label": f"KW {iso.week} ({week_monday.strftime('%d.%m.')} - {(week_monday + timedelta(days=6)).strftime('%d.%m.')})",
                "sessions": [],
                "_conflict_dates": set(),
            },
        )
        week["sessions"].append(
            {
                c("date"): datum_value,
                c("weekday"): _weekday_label(module),
                c("start"): module.startzeit.strftime("%H:%M"),
                c("end"): module.endzeit.strftime("%H:%M"),
                c("module"): _module_label(module),
                c("room"): module.raum,
                c("exam"): t("guided.yes") if getattr(module, "ist_pruefung", False) else t("guided.no"),
                c("conflict"): t("dashboard.week_list.conflict_marker") if is_conflict else "",
            }
        )
        if is_conflict:
            week["_conflict_dates"].add(datum_value)

    ordered = sorted(weeks.values(), key=lambda w: w["week_monday"])
    for week in ordered:
        week["sessions"].sort(key=lambda row: (row[c("date")], row[c("start")]))
        week["session_count"] = len(week["sessions"])
        week["conflict_count"] = len(week.pop("_conflict_dates"))
    return ordered


# Sentinel color-group label for grid tiles that are NOT part of the
# student's current selection - deliberately not translated via c()/t() as
# a *column value* (only ever compared against itself / used as a
# color_discrete_map key), but the on-screen legend text still needs to be
# readable, so the actual label is looked up via t() where this is used.
_SEMESTER_GRID_UNSELECTED_KEY = "__unselected__"


def _semester_tile_hover(label: str, day: str, time_range: str, room: Any, partners: list[str]) -> str:
    """
    Tooltip of one tile in the semester preview grid (pilot feedback: too
    much information at once): bold course name, one line "<weekday date> ·
    <time>" with the room if there is one, and - only for tiles that
    actually collide - one extra line naming the colliding course(s).
    """
    parts = [f"<b>{label}</b>", f"{day} · {time_range}"]
    room_text = str(room or "").strip()
    if room_text and room_text.upper() != "N/A":
        parts.append(room_text)
    if partners:
        parts.append(f"⚠ {t('col.conflict_partners')}: {', '.join(partners)}")
    return "<br>".join(parts)


def _semester_grid_figure(all_modules: List[Any], selected_modules: List[Any], color_sequence: list[str] | None = None):
    """
    Build a Plotly grid preview spanning the whole semester: one row per
    calendar week that actually contains a dated session, one column per
    weekday, one marker per session. Selected modules (guided planning's
    current selection) are colored per course (same palette convention as
    _semester_timeline_figure/_weekly_timeline_figure); everything else is
    a flat light grey, so a student can see at a glance which weeks/days
    are "theirs" versus what else was on offer.

    Only dated rows (`datum` set) can be placed on a specific week - see
    this app's core domain premise (models.py module docstring) that each
    source row is one concrete, dated session, not a recurring weekly
    pattern. Weeks are grouped/ordered by the ACTUAL MONDAY DATE of their
    ISO calendar week, not the raw ISO week number - the autumn semester
    (HS) runs across a calendar-year boundary, where ISO week numbers wrap
    52/53 -> 1, which would sort incorrectly if used directly. Weeks are
    shown top-to-bottom in ascending chronological order (earliest/current
    week at the top, running down towards the semester's end) - Plotly's
    default category-axis order already places the first `category_orders`
    entry at the top for a non-reversed y-axis, so no `autorange="reversed"`
    is applied here (empirically verified: reversing it put the LATEST week
    at the top instead, which is what prompted this fix).

    Conflicting selected sessions (overlapping time, see
    scheduler.find_time_conflicts) would otherwise silently overplot each
    other at the exact same grid position with no visual sign that there
    are actually two different courses there, not one - they get a
    distinct black dashed outline (`_mark_conflicted_sessions`) instead of
    the default white one, on top of (not instead of) the red exam
    outline, so a double-booked exam is still identifiable as both.

    Returns (figure_or_None, excluded_undated_count, excluded_pruefungseinsicht_count).
    """
    selected_ids = {id(m) for m in selected_modules}
    conflict_pairs = find_time_conflicts(selected_modules)
    conflicted_ids = {id(m) for pair in conflict_pairs for m in pair}
    # Which OTHER selected course(s) does each conflicted module collide
    # with, by name - shown in the tile's hover text (see "_conflict_
    # partners" below) so a student doesn't have to already know which two
    # of their N selected courses are the ones sharing this exact tile. The
    # black outline alone (see _mark_conflicted_sessions below) signals
    # "something collides here" but not WITH WHAT - a real gap reported
    # after a live walkthrough of this chart.
    conflict_partner_names: dict[int, list[str]] = {}
    for left, right in conflict_pairs:
        conflict_partner_names.setdefault(id(left), []).append(_module_label(right))
        conflict_partner_names.setdefault(id(right), []).append(_module_label(left))
    weekday_order = _weekday_labels_in_order()

    rows = []
    excluded_undated = 0
    excluded_pruefungseinsicht = 0
    for module in all_modules:
        if _is_pruefungseinsicht(module):
            # Exam-review ("Pruefungseinsicht") sessions are often published
            # as isolated outlier dates far outside the regular semester
            # cadence (e.g. before teaching even starts) and are irrelevant
            # for planning a semester's course load - they clutter this
            # specific preview without adding planning value, so they are
            # excluded here only (not from selection, exports, or any other
            # tab/view).
            excluded_pruefungseinsicht += 1
            continue
        datum_value = getattr(module, "datum", None)
        if datum_value is None:
            excluded_undated += 1
            continue

        week_monday = datum_value - timedelta(days=datum_value.weekday())
        iso = datum_value.isocalendar()
        is_selected = id(module) in selected_ids
        rows.append(
            {
                c("week"): f"KW {iso.week} ({week_monday.strftime('%d.%m.')})",
                "_week_monday": week_monday,
                c("weekday"): _weekday_label(module),
                c("module"): _module_label(module),
                # Only SELECTED tiles get their short code drawn on top - an
                # unselected (grey) tile showing a white text label on top
                # was reported as illegible clutter, and the code isn't
                # actionable information for a session the student hasn't
                # chosen anyway; hovering still shows the full module name
                # for any tile, selected or not.
                "_short_code": _module_short_code(module) if is_selected else "",
                "_color_key": _module_legend_label(module) if is_selected else _SEMESTER_GRID_UNSELECTED_KEY,
                c("date"): datum_value.strftime("%d.%m.%Y"),
                c("time"): f"{module.startzeit.strftime('%H:%M')} - {module.endzeit.strftime('%H:%M')}",
                c("room"): module.raum,
                "_is_exam": bool(getattr(module, "ist_pruefung", False)),
                "_is_conflict": id(module) in conflicted_ids,
                "_is_selected": is_selected,
                c("conflict_partners"): ", ".join(conflict_partner_names.get(id(module), [])),
                "_hover": _semester_tile_hover(
                    _module_label(module),
                    f"{_weekday_label(module)} {datum_value.strftime('%d.%m.%Y')}",
                    f"{module.startzeit.strftime('%H:%M')} - {module.endzeit.strftime('%H:%M')}",
                    getattr(module, "raum", None),
                    conflict_partner_names.get(id(module), []),
                ),
            }
        )

    if not rows:
        return None, excluded_undated, excluded_pruefungseinsicht

    df = pd.DataFrame(rows)
    ordered_weeks = (
        df[[c("week"), "_week_monday"]]
        .drop_duplicates()
        .sort_values("_week_monday")[c("week")]
        .tolist()
    )
    present_weekdays = [d for d in weekday_order if d in set(df[c("weekday")])]

    unselected_label = t("guided.step3_preview_unselected_legend")
    df["_color_key"] = df["_color_key"].replace(_SEMESTER_GRID_UNSELECTED_KEY, unselected_label)

    fig = px.scatter(
        df,
        x=c("weekday"),
        y=c("week"),
        color="_color_key",
        color_discrete_sequence=color_sequence,
        color_discrete_map={unselected_label: "#b5bac6"},
        text="_short_code",
        hover_name=c("module"),
        # Index 0-2 are read by _mark_exam_sessions()/_mark_conflicted_sessions();
        # 3 = conflict partners, 4 = the finished tooltip text (see
        # _semester_tile_hover(): a short 2-3 line tooltip, conflict line only
        # on tiles that actually collide - no more empty "Kollidiert mit").
        custom_data=["_is_exam", "_is_conflict", "_is_selected", c("conflict_partners"), "_hover"],
        category_orders={c("weekday"): present_weekdays, c("week"): ordered_weeks},
    )
    # Draw order = trace order. px.scatter orders traces by first appearance
    # in the data, so an unselected (grey) trace that happens to come first
    # in `all_modules`; a grey trace that comes later is drawn ON TOP of the
    # selected sessions sharing the same week/weekday cell - hiding most of the student's own selection behind grey dots (seen
    # live with real data: 52 selected sessions, ~3 visible). Force grey to
    # the bottom, and keep it last in the legend via legendrank.
    fig.data = tuple(sorted(fig.data, key=lambda trace: trace.name != unselected_label))
    for trace in fig.data:
        if trace.name == unselected_label:
            trace.legendrank = 2000
    fig.update_traces(
        marker=dict(size=34, opacity=0.9, line=dict(width=1, color="rgba(255,255,255,0.6)")),
        textposition="middle center",
        textfont=dict(size=10, color="white"),
        hovertemplate="%{customdata[4]}<extra></extra>",
    )
    # index 2 = "_is_selected" in custom_data above - an exam ring is only
    # the loud red color when it's part of the student's OWN selection (see
    # _mark_exam_sessions()'s docstring); an unselected exam still gets a
    # visually distinct (but muted) ring rather than none at all.
    _mark_exam_sessions(fig, selected_index=2)
    _mark_conflicted_sessions(fig)
    fig.update_layout(
        height=max(420, 42 * len(ordered_weeks) + 120),
        margin=dict(l=10, r=10, t=30, b=10),
        xaxis_title="",
        yaxis_title="",
        legend_title_text="",
    )
    return _apply_chart_theme(fig), excluded_undated, excluded_pruefungseinsicht


def _weekly_timeline_slots(modules: List[Any]) -> list[dict]:
    """
    Collapse `modules` into one entry per unique (weekday, start, end,
    course) slot, counting how many actual calendar occurrences share that
    slot and tracking their date range - the aggregation step shared by
    _weekly_timeline_figure() and the "at a glance" weekly summary above it.

    A recurring course (e.g. every Monday 08:00-10:00 for 14 weeks) used to
    produce 14 fully overlapping bars stacked exactly on top of each other
    in the Gantt chart - visually indistinguishable from a single bar, but
    hover would arbitrarily reflect whichever one Plotly drew last. Merging
    same-slot occurrences into one row fixes that and, as a side effect,
    is exactly the data a "N Termine diese Woche" summary needs.

    `short_label` is the on-bar text _weekly_timeline_figure() prints
    directly on each Gantt bar (`_module_short_code()` - the same Modul-/
    Kurs-Nr-based short code used for the Schritt-3 preview grid's tiles,
    e.g. "AKP10-1") - NOT the raw course title despite an earlier version
    of this function using exactly that (`module.modulname`, routinely
    60+ characters for real ZHAW titles) under this same key, which made
    every bar's printed text as unreadable as the long names this whole
    short-label mechanism exists to avoid. Reported live by a user
    ("Wochenübersicht"-Balkendiagramme unlesbar, zu lange Kursnamen). The
    full name remains available via `label`/the `hover_name=` the chart
    sets from it - only the permanently-visible on-bar text changed.
    """
    slots: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for module in modules:
        weekday = _weekday_label(module)
        start_key = module.startzeit.strftime("%H:%M:%S")
        end_key = module.endzeit.strftime("%H:%M:%S")
        label = _module_label(module)
        key = (weekday, start_key, end_key, label)
        slot = slots.setdefault(
            key,
            {
                "weekday": weekday,
                "label": label,
                "short_label": _short_code_with_group(module),
                "start": start_key,
                "end": end_key,
                "duration_minutes": max(
                    0,
                    (module.endzeit.hour * 60 + module.endzeit.minute)
                    - (module.startzeit.hour * 60 + module.startzeit.minute),
                ),
                "type": module.modultyp,
                "exam": False,
                "dates": [],
            },
        )
        slot["exam"] = slot["exam"] or bool(getattr(module, "ist_pruefung", False))
        datum = getattr(module, "datum", None)
        if datum is not None:
            slot["dates"].append(datum)
    return list(slots.values())


# Weekly-grid legend strip: each entry is a fixed-width cell, and the strip is
# sized for at least this many cells per row (a ~850 px wide chart). Wider
# charts simply fit more per row and leave a little spare room.
_WEEKLY_LEGEND_ENTRY_PX = 170
_WEEKLY_LEGEND_MIN_PER_ROW = 5
_WEEKLY_LEGEND_ROW_PX = 34
_WEEKLY_LEGEND_TITLE_PX = 26


def _weekly_legend_strip_height(entries: int) -> int:
    """Pixels reserved below the weekly grid for `entries` legend cells."""
    if entries <= 0:
        return 0
    rows = -(-entries // _WEEKLY_LEGEND_MIN_PER_ROW)  # ceiling division
    return _WEEKLY_LEGEND_TITLE_PX + rows * _WEEKLY_LEGEND_ROW_PX


def _weekly_grid_figure(modules: List[Any], color_sequence: list[str] | None = None):
    """
    The classic timetable grid students know from printed Stundenplaene:
    one COLUMN per weekday (Mon-Fri always, Sat/Sun only when something
    takes place), time of day running DOWN the page, one block per
    (weekday, time, course) slot of the typical week. Overlapping blocks on
    the same day sit side by side in equal-width lanes (same lane packing as
    the calendar convention in _assign_weekday_lanes) instead of covering
    each other. Exams are hatched; blocked half-days from the absence rules
    are drawn as grey areas. Built with go.Bar (numeric x positions) so the
    lane offsets can be computed by hand.
    """
    if not modules:
        return None

    day_labels = _weekday_labels_in_order()
    slots_by_day: dict[str, list[dict]] = {day: [] for day in day_labels}
    for slot in _weekly_timeline_slots(modules):
        if slot["weekday"] in slots_by_day:
            slots_by_day[slot["weekday"]].append(dict(slot))

    overlay_df = _absence_overlay_for_week(_absence_settings())
    if not overlay_df.empty:
        for _, overlay_row in overlay_df.iterrows():
            day = overlay_row[c("weekday")]
            if day in slots_by_day:
                slots_by_day[day].append(
                    {
                        "weekday": day,
                        "label": overlay_row[c("module")],
                        "short_label": overlay_row[c("module")],
                        "start": overlay_row[c("start")].strftime("%H:%M:%S"),
                        "end": overlay_row[c("end")].strftime("%H:%M:%S"),
                        "exam": False,
                        "_overlay": True,
                        c("occurrences"): 1,
                        c("period"): "",
                    }
                )

    shown_days = [day for index, day in enumerate(day_labels) if index < 5 or slots_by_day[day]]
    if not any(slots_by_day[day] for day in shown_days):
        return None

    def _minutes(hhmmss: str) -> int:
        hours, minutes, _seconds = (int(part) for part in hhmmss.split(":"))
        return hours * 60 + minutes

    theme = THEME_TOKENS.get(st.session_state.get("ui_theme", "light"), THEME_TOKENS["light"])
    palette = color_sequence or _chart_palettes()["default"]
    palette_lookup: dict[str, str] = {}
    fig = go.Figure()
    seen_legend: set[str] = set()
    earliest, latest = 24 * 60, 0

    for day_index, day in enumerate(shown_days):
        day_slots = slots_by_day[day]
        lanes = _assign_weekday_lanes(day_slots) if day_slots else 1
        lane_width = 0.92 / lanes
        for slot in day_slots:
            start_min, end_min = _minutes(slot["start"]), _minutes(slot["end"])
            earliest, latest = min(earliest, start_min), max(latest, end_min)
            is_overlay = bool(slot.get("_overlay"))
            if is_overlay:
                color_key = slot["label"]
                color = "rgba(128,128,128,0.35)"
            else:
                color_key = _truncate_text(slot["label"])
                if color_key not in palette_lookup:
                    palette_lookup[color_key] = palette[len(palette_lookup) % len(palette)]
                color = palette_lookup[color_key]
            show_legend = color_key not in seen_legend
            seen_legend.add(color_key)
            center_x = day_index - 0.46 + (slot.get("lane", 0) + 0.5) * lane_width
            hover = [
                f"<b>{slot['label']}</b>",
                f"{day}, {slot['start'][:5]}-{slot['end'][:5]}",
            ]
            if not is_overlay:
                hover.append(f"{c('occurrences')}: {slot.get(c('occurrences'), len(slot.get('dates', [])) or 1)}")
            fig.add_trace(
                go.Bar(
                    x=[center_x],
                    y=[end_min - start_min],
                    base=[start_min],
                    width=[lane_width * 0.96],
                    marker=dict(
                        color=color,
                        line=dict(color=theme["surface"], width=1),
                        pattern=dict(shape="/" if slot["exam"] else ""),
                    ),
                    name=color_key,
                    legendgroup=color_key,
                    showlegend=show_legend,
                    text=slot["short_label"],
                    textposition="inside",
                    insidetextanchor="start",
                    textangle=0,
                    textfont=dict(size=11, color="white" if not is_overlay else theme["text"]),
                    hovertemplate="<br>".join(hover) + "<extra></extra>",
                )
            )

    first_hour = (earliest // 60) * 60
    last_hour = ((latest + 59) // 60) * 60
    hour_ticks = list(range(first_hour, last_hour + 1, 60))
    fig.update_xaxes(
        tickmode="array",
        tickvals=list(range(len(shown_days))),
        ticktext=shown_days,
        range=[-0.5, len(shown_days) - 0.5],
        side="top",
        showgrid=False,
        tickfont=dict(size=13),
    )
    fig.update_yaxes(
        tickmode="array",
        tickvals=hour_ticks,
        ticktext=[f"{minute // 60:02d}:00" for minute in hour_ticks],
        range=[last_hour + 15, first_hour - 15],  # reversed: earliest on top
    )
    # The legend gets its own strip below the grid. Anchoring it to the plot
    # area (paper y=-0.02) let Plotly squeeze the grid or even draw the legend
    # over the last hours once there were many entries, so the strip height is
    # reserved here from the entry count and the legend is pinned to the
    # container instead (it can then never overlap the grid).
    legend_entries = sum(1 for trace in fig.data if trace.showlegend)
    legend_px = _weekly_legend_strip_height(legend_entries)
    grid_height = max(520, int((last_hour - first_hour) / 60 * 62) + 120)
    total_height = grid_height + legend_px
    fig.update_layout(
        barmode="overlay",
        height=total_height,
        margin=dict(l=10, r=10, t=40, b=10 + legend_px),
        legend=dict(
            orientation="h",
            yref="container",
            y=(legend_px + 4) / total_height,
            yanchor="top",
            xanchor="left",
            x=0,
            entrywidth=_WEEKLY_LEGEND_ENTRY_PX,
            entrywidthmode="pixels",
        ),
        legend_title_text=t("chart.legend_modules"),
    )
    return _apply_chart_theme(fig)


def _weekday_bar_figure(modules: List[Any], color_sequence: list[str] | None = None):
    """Simple histogram of row counts per weekday (relying on px.bar's
    implicit count-of-occurrences when no y is given), in Monday-first
    order - a quick "which days are busiest" overview for the dashboard.

    Colored per-weekday (rather than one flat color) using `color_sequence`
    (see CHART_PALETTES) so the user-chosen palette is visible even on a
    single-series chart like this one; the legend is hidden since the
    x-axis labels already identify each bar, so a legend would be pure
    redundancy (removing it also frees up chart width for the bars)."""
    if not modules:
        return None
    order = _weekday_labels_in_order()
    # Aggregate first: px.bar's implicit count stacks one segment per row,
    # which draws horizontal stripes inside every bar.
    counts = pd.Series([_weekday_label(m) for m in modules]).value_counts()
    # Mon-Fri always; Saturday/Sunday only if something actually takes place then.
    order = [day for index, day in enumerate(order) if index < 5 or counts.get(day, 0) > 0]
    df = pd.DataFrame({c("weekday"): order, "_count": [int(counts.get(day, 0)) for day in order]})
    fig = px.bar(
        df,
        x=c("weekday"),
        y="_count",
        color_discrete_sequence=color_sequence,  # one series -> the palette's first colour for every bar
        title=t("chart.weekday_title"),
        category_orders={c("weekday"): order},
        labels={"_count": t("chart.yaxis_items")},
    )
    fig.update_layout(height=420, margin=dict(l=10, r=10, t=40, b=10), yaxis_title=t("chart.yaxis_items"), showlegend=False)
    return _apply_chart_theme(fig)


def _busiest_weekday(modules: List[Any]) -> tuple[str | None, int]:
    """
    The weekday with the most rows in `modules`, and its row count - the
    one-line "headline" surfaced under the weekday-distribution chart (see
    render_dashboard) so the chart's main takeaway is stated directly
    instead of making the student read bar heights themselves. Ties break
    on weekday order (Monday first), matching the chart's own x-axis order.
    Returns (None, 0) for an empty list.
    """
    if not modules:
        return None, 0
    counts: dict[str, int] = {}
    for module in modules:
        day = _weekday_label(module)
        counts[day] = counts.get(day, 0) + 1
    order = _weekday_labels_in_order()
    busiest = max(counts, key=lambda day: (counts[day], -order.index(day) if day in order else 0))
    return busiest, counts[busiest]


def _chart_section_title(label_key: str, headline: str | None) -> str:
    """
    Resolve one of the Dashboard's chart/section headings per settings.
    CHART_TITLE_STYLE ("label" or "headline" - see src/settings.py for the
    full rationale; implements docs/UX-OPTIMIERUNGEN-README.md's
    Zusatzempfehlung C): the original, static, translated label (`t(
    label_key)`) in "label" mode, or - in "headline" mode - a data-driven
    one-line takeaway computed for the CURRENT data instead (e.g. "Grösste
    Überlappung: AS1 (45 Min.)"), following "Storytelling with Data"/
    Evergreen's "active title" practice. Always falls back to the static
    label when `headline` is None (nothing to summarize yet, e.g. no dated
    rows) or empty, so a heading never goes blank.
    """
    if settings.CHART_TITLE_STYLE == "headline" and headline:
        return headline
    return t(label_key)


def _weekday_distribution_headline(modules: List[Any]) -> str | None:
    """Headline variant of the weekday-distribution chart's section title
    (see _chart_section_title()) - reuses _busiest_weekday() rather than
    recomputing the same count a second time. Returns None when `modules`
    is empty (nothing to summarize)."""
    busiest_day, busiest_count = _busiest_weekday(modules)
    if not busiest_day:
        return None
    return t("dashboard.chart.weekday_headline", day=busiest_day, count=busiest_count)


def _semester_timeline_headline(modules: List[Any]) -> str | None:
    """Headline variant of the semester-overview section title (see
    _chart_section_title()) - the single busiest calendar week, reusing
    _semester_week_groups() (shared with the "list (by week)" view) rather
    than grouping by week a third time. Returns None when no row has a
    date at all."""
    weeks = _semester_week_groups(modules)
    if not weeks:
        return None
    busiest = max(weeks, key=lambda week: week["session_count"])
    return t("dashboard.chart.semester_headline", label=busiest["label"], count=busiest["session_count"])
