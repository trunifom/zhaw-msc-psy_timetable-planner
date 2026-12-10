"""
ZHAW MSc Psychology - Timetable Planner (weekly plan tab)
Description: The weekly grid and the per-day details of the selection.

Split out of app.py (2026-12).
"""

from typing import Any, List

import pandas as pd
import streamlit as st

from absence import (
    _absence_reasons_for_module,
    _absence_settings,
    _timetable_day_entries,
)
from charts import _weekly_grid_figure, _weekly_timeline_slots
from conflict_summary import _render_undecided_groups_note
from course_logic import _calendar_weeks, _modules_in_week, _weekday_keys_in_order
from scheduler import find_time_conflicts
from table_styles import _style_absence_rows
from ui_components import card
from ui_labels import _weekday_label, _weekday_labels_in_order, _zusatzmodul_marker
from ui_text import c, t
from ui_theme import _chart_palettes


def _render_timetable_day_details(modules: List[Any]) -> None:
    """
    "Details pro Wochentag" in the Wochenplan tab. Pilot feedback: five
    expanders with a ten-column table each were "messy". Now: ONE day at a
    time, picked from a segmented row ("Mo (3) | Di (2) | ..." - days with
    nothing to show are left out), shown as compact entries; the full
    table (lecturer, type, source, ...) is one click further, collapsed.
    """
    absence_settings = _absence_settings()
    blocked_days = absence_settings.get("blocked_days", set()) if absence_settings.get("blocked_enabled") else set()
    day_labels = _weekday_labels_in_order()
    day_keys = _weekday_keys_in_order()

    mods_by_key: dict[str, list[Any]] = {}
    for day_label, day_key in zip(day_labels, day_keys):
        mods_by_key[day_key] = [m for m in modules if _weekday_label(m) == day_label]
    shown_keys = [k for k in day_keys if mods_by_key[k] or k in blocked_days]
    if not shown_keys:
        return

    # A stored choice that is no longer offered (e.g. another week was
    # picked) must be dropped BEFORE the widget is created, otherwise the
    # radio would error/reset unpredictably.
    if st.session_state.get("timetable_day") not in shown_keys:
        st.session_state.pop("timetable_day", None)
    label_by_key = dict(zip(day_keys, day_labels))
    selected_key = st.radio(
        t("timetable.day_pick_label"),
        options=shown_keys,
        format_func=lambda k: t("timetable.day_pick_option", day=label_by_key[k], count=len(mods_by_key[k])),
        horizontal=True,
        key="timetable_day",
    )

    day_modules = mods_by_key[selected_key]
    if selected_key in blocked_days:
        halfday = absence_settings.get("blocked_day_halfdays", {}).get(selected_key, t("guided.full_day"))
        st.warning(t("timetable.blocked_day_warning", halfday=halfday))
    if not day_modules:
        st.caption(t("timetable.day_empty"))
        return

    conflict_ids = {id(m) for pair in find_time_conflicts(modules) for m in pair}
    entries = _timetable_day_entries(day_modules, absence_settings, conflict_ids)
    show_date = len({e["date"] for e in entries}) > 1
    for entry in entries:
        when = f"**{entry['time']}**"
        if show_date and entry["date"]:
            when = f"{entry['date'].strftime('%d.%m.')} · " + when
        col_when, col_what = st.columns([2, 7])
        with col_when:
            st.markdown(when)
        with col_what:
            st.markdown(entry["title"] + (f" · {entry['room']}" if entry["room"] else ""))
            if entry["badges"]:
                st.caption(" · ".join(entry["badges"]))

    with st.expander(t("timetable.day_all_columns"), expanded=False):
        day_rows = [
            {
                c("date"): mod.datum,
                c("start"): mod.startzeit.strftime("%H:%M"),
                c("end"): mod.endzeit.strftime("%H:%M"),
                c("module"): mod.modulname,
                c("exam"): t("guided.yes") if getattr(mod, "ist_pruefung", False) else t("guided.no"),
                c("type"): mod.modultyp,
                c("room"): mod.raum,
                c("lecturers"): mod.dozierende,
                c("reason"): ", ".join(_absence_reasons_for_module(mod, absence_settings)),
                c("source"): _zusatzmodul_marker(mod),
            }
            for mod in sorted(day_modules, key=lambda x: x.startzeit)
        ]
        st.dataframe(
            _style_absence_rows(pd.DataFrame(day_rows), c("reason")),
            hide_index=True,
            width="stretch",
            column_config={
                c("date"): st.column_config.DateColumn(c("date"), format="DD.MM.YYYY", width="small"),
                c("start"): st.column_config.TimeColumn(c("start"), format="HH:mm", width="small"),
                c("end"): st.column_config.TimeColumn(c("end"), format="HH:mm", width="small"),
            },
        )


def render_timetable(modules: List) -> None:
    """
    Render the Timetable tab: a "typical week" Gantt chart
    (_weekly_timeline_figure, with any blocked-weekday absence overlay)
    followed by a day-by-day text breakdown of every selected module,
    ordered Monday-first.

    A day's expander is shown even when it has zero selected modules, as
    long as it's a currently blocked weekday (day_blocked) - the point is to
    surface "you have marked yourself unavailable on this day" even with no
    scheduled entries yet, not just to list existing rows. `expanded=
    day_blocked` additionally auto-opens (rather than collapses) any blocked
    day's expander by default, since that's the information most worth a
    student's immediate attention.
    """
    st.subheader(t("timetable.subheader"))

    if not modules:
        # Same actionable "use guided planning first" message the caller
        # used to show INSTEAD of calling this function at all (see main()'s
        # comment at this tab) - kept here, after the subheader, so the tab
        # always has a visible title regardless of whether a selection
        # exists yet.
        st.info(t("app.info.no_selection_guided"))
        return

    with card("timetable-chart", t("timetable.section.chart")):
        st.caption(t("timetable.caption"))

        # One view only: the classic weekday-columns grid. (The previous
        # palette/weekday-filter panel and the "stacked vs. lanes" choice
        # were removed - lanes is now simply how overlaps are drawn.)
        filtered_modules = modules
        weeks = _calendar_weeks(modules)
        if weeks:
            busiest_label = max(weeks, key=lambda week: week[2])[1]
            all_weeks_label = t("timetable.week_all")
            week_labels = [label for _, label, _ in weeks]
            chosen_week = st.selectbox(
                t("timetable.week_label"),
                options=[all_weeks_label] + week_labels,
                index=1 + week_labels.index(busiest_label),  # start with the busiest real week
                key="timetable_week",
            )
            if chosen_week != all_weeks_label and chosen_week in week_labels:
                filtered_modules = _modules_in_week(modules, weeks[week_labels.index(chosen_week)][0])

        # "At a glance" numbers from the same slot aggregation the grid uses.
        slots = _weekly_timeline_slots(filtered_modules)
        if slots:
            weekday_counts: dict[str, int] = {}
            total_minutes = 0
            for slot in slots:
                weekday_counts[slot["weekday"]] = weekday_counts.get(slot["weekday"], 0) + 1
                total_minutes += slot["duration_minutes"]
            busiest_day = max(weekday_counts, key=weekday_counts.get)

            stat_col1, stat_col2, stat_col3 = st.columns(3)
            with stat_col1:
                st.metric(t("timetable.summary.slots"), len(slots))
            with stat_col2:
                st.metric(t("timetable.summary.hours"), f"{total_minutes / 60:.1f} h")
            with stat_col3:
                st.metric(
                    t("timetable.summary.busiest_day"),
                    busiest_day,
                    help=t("timetable.summary.busiest_day_help", count=weekday_counts[busiest_day]),
                )
            _render_undecided_groups_note(filtered_modules)

        fig = _weekly_grid_figure(filtered_modules, color_sequence=_chart_palettes()["default"])
        if fig is not None:
            st.plotly_chart(
                fig,
                use_container_width=True,
                config={"toImageButtonOptions": {"format": "png", "filename": "stundenplan", "scale": 2}},
            )
            st.caption(t("timetable.save_hint"))
        else:
            st.info(t("dashboard.chart.no_data"))

    with card("timetable-daily", t("timetable.section.daily_details")):
        _render_timetable_day_details(filtered_modules)
