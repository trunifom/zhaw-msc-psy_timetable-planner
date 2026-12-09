"""
ZHAW MSc Psychology - Timetable Planner (dashboard tab)
Description: Key figures, absence and attendance risk, exam feasibility and the
semester overview for the current selection.

Split out of app.py (2026-12).
"""

from typing import Any, List

import pandas as pd
import streamlit as st

from absence import (
    _absence_conflict_dataframe,
    _absence_rules_summary,
    _absence_settings,
    _attendance_status_dataframe,
)
from charts import (
    _chart_section_title,
    _semester_heatmap_figure,
    _semester_timeline_headline,
    _semester_week_groups,
    _weekday_bar_figure,
    _weekday_distribution_headline,
)
from conflict_summary import _render_undecided_groups_note
from course_logic import (
    _lessons_per_week,
    _minutes_overlap,
    _module_course_family_key,
    _module_group_title,
    _module_label,
)
from scheduler import find_critical_first_session_conflicts, find_time_conflicts
from table_styles import (
    _attendance_column_config,
    _style_absence_rows,
    _style_attendance_rows,
    _style_status_column,
)
from ui_components import _help_popover, card
from ui_text import c, t
from ui_theme import _chart_palettes


def _render_semester_week_list(modules: List[Any], conflict_dates: set | None = None) -> None:
    """
    Render the "grouped by calendar week" drill-down alternative to the
    semester scatter/heatmap charts (see _semester_week_groups() for the
    underlying data and docs/UX-OPTIMIERUNGEN-README.md Punkt 3): one
    st.expander per week ("KW 38 (14.09. - 20.09.) - 3 Termine", or
    "... - 3 Termine, 1 Konflikt" when that week has one), auto-expanded
    only for a week that actually contains a conflict - "overview first,
    details on demand" (Shneiderman's information-seeking mantra), the
    same progressive-disclosure pattern this app already uses for the
    Wochenplan tab's per-weekday expanders.

    Reuses _style_absence_rows() (an existing, generic "tint this row red
    if this column's text is non-empty" styler - see that function's
    docstring) against the new c("conflict") column instead of writing a
    second, near-identical styling helper just for this table.
    """
    weeks = _semester_week_groups(modules, conflict_dates=conflict_dates)
    if not weeks:
        st.info(t("dashboard.chart.no_dated_rows"))
        return

    for week in weeks:
        if week["conflict_count"]:
            header = t(
                "dashboard.week_list.header_conflict",
                label=week["label"],
                count=week["session_count"],
                conflicts=week["conflict_count"],
            )
        else:
            header = t("dashboard.week_list.header", label=week["label"], count=week["session_count"])

        with st.expander(header, expanded=bool(week["conflict_count"])):
            df = pd.DataFrame(week["sessions"])
            st.dataframe(
                _style_absence_rows(df, c("conflict")),
                hide_index=True,
                width="stretch",
                column_config={
                    c("date"): st.column_config.DateColumn(c("date"), format="DD.MM.YYYY", width="small"),
                },
            )


def _calculate_exam_feasibility(modules: List[Any]) -> pd.DataFrame:
    """
    For every exam row (ist_pruefung=True) in the selection, check whether
    it is realistically attendable: does it overlap, on the same calendar
    date, with any non-exam module also in the selection (e.g. a regular
    lecture scheduled at the same time as the exam)? This only makes sense
    for dated exams - an exam with no fixed `datum` yet is reported as
    status "unknown" rather than "ok", since we simply cannot check it.
    Deliberately restricted to same-date comparisons (not the more general
    _same_occurrence_context() weekday fallback used elsewhere) because an
    exam is a one-off dated event by nature; comparing it to an undated
    weekly slot "on the same weekday" would produce false positives for
    every week that slot recurs, most of which aren't actually the exam
    date.
    """
    exam_rows = []
    exam_modules = [m for m in modules if getattr(m, "ist_pruefung", False)]
    normal_modules = [m for m in modules if not getattr(m, "ist_pruefung", False)]

    for exam in exam_modules:
        conflict_count = 0
        if getattr(exam, "datum", None) is not None:
            for other in normal_modules:
                if getattr(other, "datum", None) != exam.datum:
                    continue
                if _minutes_overlap(exam, other) > 0:
                    conflict_count += 1

        if getattr(exam, "datum", None) is None:
            status = t("exam.status_unknown")
        elif conflict_count == 0:
            status = t("exam.status_ok")
        else:
            status = t("exam.status_conflict")

        exam_rows.append(
            {
                c("exam_name"): _module_label(exam),
                c("module"): _module_group_title(exam),
                # None (not "") for a missing date - see _module_to_row for
                # why: lets st.column_config.DateColumn render a blank cell
                # instead of failing to parse an empty string.
                c("date"): exam.datum.strftime("%Y-%m-%d") if getattr(exam, "datum", None) else None,
                c("time"): f"{exam.startzeit.strftime('%H:%M')} - {exam.endzeit.strftime('%H:%M')}",
                c("conflicts"): conflict_count,
                c("status"): status,
            }
        )

    return pd.DataFrame(exam_rows)


def render_dashboard(modules: List) -> None:
    """
    Render the Dashboard tab: headline metrics, absence-rule impact, and
    analysis charts/tables for the student's current selection.

    Args:
        modules: the student's currently selected modules - drives every
            metric/chart/table on this tab. The full uploaded dataset
            (all offered courses, not just the selection) is intentionally
            not passed in here - that full-dataset absence breakdown lives
            only in the Konfliktanalyse tab now (see the dash-absence card
            below) to avoid rendering the same deep-dive table in two tabs.

    Renders (in order): a KPI metrics row, a condensed absence-rule status
    for the current selection, weekday/overlap/semester-timeline/daily-load
    charts, and finally a KPI/exam-status/overlap-rate tables section. Pure
    rendering - does not mutate st.session_state.
    """
    st.subheader(t("dashboard.subheader"))

    if not modules:
        st.info(t("dashboard.no_modules"))
        return

    st.caption(t("dashboard.caption"))

    total_modules = len(modules)
    total_pruefungen = sum(1 for m in modules if getattr(m, "ist_pruefung", False))
    conflict_pairs = find_time_conflicts(modules)
    selected_base_count = len({_module_group_title(m) for m in modules})
    lessons_per_week, hours_per_week, observed_weeks = _lessons_per_week(modules)
    absence_settings = _absence_settings()
    absence_rules = _absence_rules_summary(absence_settings)
    absence_selected_df = _absence_conflict_dataframe(modules, absence_settings)

    zusatz_uploaded = bool(st.session_state.get("processed_modules_zusatz"))
    attendance_df = _attendance_status_dataframe(modules, absence_settings)
    exam_df = _calculate_exam_feasibility(modules)

    # --- 1) At a glance: the four numbers + one statement about conflicts.
    # (The old tab showed ~9 tiles, absence-rule counters, three more
    # KPI tables and four charts; most answered no decision a student has to
    # make. No ECTS tile on purpose: the source ECTS values aren't reliable,
    # see data_loader.py.)
    with card("dash-metrics", t("dashboard.section.glance")):
        metric_cols = st.columns(5 if zusatz_uploaded else 4)
        metric_cols[0].metric(t("dashboard.metric.base_courses"), selected_base_count)
        metric_cols[1].metric(t("dashboard.metric.rows"), total_modules)
        metric_cols[2].metric(t("dashboard.metric.exams"), total_pruefungen)
        metric_cols[3].metric(t("dashboard.metric.conflict_pairs"), len(conflict_pairs))
        if zusatz_uploaded:
            metric_cols[4].metric(
                t("dashboard.metric.zusatzmodule"), sum(1 for m in modules if getattr(m, "ist_zusatzmodul", False))
            )
        st.caption(t("dashboard.glance.workload", hours=hours_per_week, lessons=lessons_per_week, weeks=observed_weeks))
        _render_undecided_groups_note(modules)
        if conflict_pairs:
            st.warning(t("dashboard.glance.conflicts", count=len(conflict_pairs)))
        else:
            st.success(t("conflicts.none"))

    # --- 2) Absence: only when rules are actually active (no card full of
    # "none" otherwise). The full breakdown lives in the conflict tab.
    if absence_rules:
        with card("dash-absence", t("dashboard.section.absence")):
            st.caption(t("dashboard.absence.active"))
            for rule in absence_rules:
                st.markdown(f"- {rule}")
            if absence_selected_df.empty:
                st.success(t("dashboard.absence.current_selection_none"))
            else:
                st.warning(t("dashboard.absence.current_selection_conflicts", count=len(absence_selected_df)))
                st.dataframe(_style_absence_rows(absence_selected_df, c("reason")), hide_index=True, width="stretch")
            st.caption(t("dashboard.absence.see_conflicts_tab"))

    # --- 3) Attendance traffic light (see _attendance_status_dataframe).
    with card("dash-attendance", t("dashboard.section.attendance")):
        st.caption(t("dashboard.attendance.short"))
        _help_popover(t("dashboard.attendance.caption"))
        if attendance_df.empty:
            st.info(t("dashboard.attendance.none"))
        else:
            st.dataframe(
                _style_attendance_rows(attendance_df),
                hide_index=True,
                width="stretch",
                column_config=_attendance_column_config(),
            )

    # --- 4) Passerelle-specific hint (short; details in the conflict tab).
    if zusatz_uploaded:
        critical_first_sessions = find_critical_first_session_conflicts(modules, _module_course_family_key)
        with card("dash-passerelle-critical", t("dashboard.section.passerelle_critical")):
            st.caption(t("dashboard.passerelle_critical.caption"))
            if not critical_first_sessions:
                st.success(t("dashboard.passerelle_critical.none"))
            else:
                st.error(t("dashboard.passerelle_critical.found", count=len(critical_first_sessions)))
                st.caption(t("dashboard.passerelle_critical.see_conflicts_tab"))
            with st.expander(t("passerelle_critical.why_expander_title"), expanded=False):
                st.markdown(t("passerelle_critical.why_body"))
                st.markdown(t("passerelle_critical.tips_body"))

    # --- 5) Exams (own small card instead of a table buried under KPIs).
    if not exam_df.empty:
        with card("dash-exams", t("dashboard.section.exams")):
            exam_status_tones = {
                t("exam.status_ok"): "success",
                t("exam.status_conflict"): "danger",
                t("exam.status_unknown"): "warning",
            }
            st.dataframe(
                _style_status_column(exam_df, c("status"), exam_status_tones),
                hide_index=True,
                width="stretch",
                column_config={c("date"): st.column_config.DateColumn(c("date"), format="DD.MM.YYYY")},
            )

    # --- 6) Two charts only: busiest weekday (one colour) and the semester
    # at week level. Removed: overlap-minutes bar, scatter timeline (same
    # information as the guided-planning step-3 grid), daily-load bars and
    # the per-chart palette/filter panels.
    with card("dash-visuals", t("dashboard.section.visuals")):
        st.markdown(_chart_section_title("dashboard.chart.weekday_title", _weekday_distribution_headline(modules)))
        st.caption(t("dashboard.chart.weekday_caption"))
        fig = _weekday_bar_figure(modules, color_sequence=_chart_palettes()["default"])
        if fig is not None:
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info(t("dashboard.chart.no_data"))

        st.divider()
        st.markdown(_chart_section_title("dashboard.section.semester_timeline", _semester_timeline_headline(modules)))
        st.caption(t("dashboard.chart.semester_caption"))
        view_options = {t("chart.view_mode_heatmap"): "heatmap", t("chart.view_mode_list"): "list"}
        chosen_view = st.radio(
            t("dashboard.semester_view_label"),
            options=list(view_options),
            horizontal=True,
            key="dash_semester_view",
        )
        conflict_dates = {
            m.datum for pair in conflict_pairs for m in pair if getattr(m, "datum", None) is not None
        }
        if view_options[chosen_view] == "list":
            _render_semester_week_list(modules, conflict_dates=conflict_dates)
        else:
            semester_timeline = _semester_heatmap_figure(modules, conflict_dates=conflict_dates)
            if semester_timeline is not None:
                st.plotly_chart(semester_timeline, use_container_width=True)
            else:
                st.info(t("dashboard.chart.no_dated_rows"))
