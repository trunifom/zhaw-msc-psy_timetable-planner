"""
ZHAW MSc Psychology - Timetable Planner (conflict analysis tab)
Description: Plain-language conflict list, group overview, absence and
attendance conflicts for the selection (and the effect across the whole
course list).

Split out of app.py (2026-12).
"""

from typing import Any, List, Tuple

import pandas as pd
import streamlit as st

from absence import (
    _absence_conflict_dataframe,
    _absence_settings,
    _attendance_status_dataframe,
)
from conflict_summary import (
    _conflict_pair_line,
    _conflict_pair_sentences,
    _render_group_conflict_overview,
)
from course_logic import (
    _minutes_overlap,
    _module_course_family_key,
    _module_label,
    _module_legend_label,
)
from scheduler import find_critical_first_session_conflicts
from table_styles import (
    _ROW_TONE_COLORS,
    _attendance_column_config,
    _style_absence_rows,
    _style_attendance_rows,
    _style_sequential_red,
)
from ui_components import card
from ui_labels import _conflict_date_label, _conflict_origin_label, _weekday_label
from ui_text import c, t


def render_conflict_analysis(conflicts: List[Tuple], selected_modules: List[Any], all_modules: List[Any]) -> None:
    """
    Render the Conflicts tab: time-overlap conflicts within the student's
    selection, plus absence-rule impact both for the selection and across
    the full dataset.

    Args:
        conflicts: pre-computed scheduler.find_time_conflicts() pairs for
            `selected_modules` (computed once by the caller in main() so it
            isn't recomputed here).
        selected_modules: the student's current selection.
        all_modules: the full uploaded dataset, used only for the "all
            data" absence-conflict table at the bottom (see
            render_dashboard for the same all_modules vs. modules split).

    When conflicts exist, renders a course-pair summary table
    (_summarize_conflicts), a per-conflict detail table, and three charts:
    top conflicting pairs (bar), overlap-by-weekday (pie), overlap-by-date
    (bar). Always renders the absence-impact section afterwards regardless
    of whether time conflicts were found, since absence rules are an
    orthogonal concern to time overlaps.
    """
    st.subheader(t("conflicts.subheader"))

    absence_settings = _absence_settings()
    absence_selected_df = _absence_conflict_dataframe(selected_modules, absence_settings)
    absence_all_df = _absence_conflict_dataframe(all_modules, absence_settings)
    absence_course_df = _attendance_status_dataframe(selected_modules, absence_settings)

    if not selected_modules and not conflicts and absence_all_df.empty:
        st.info(t("conflicts.empty_hint"))
        return

    if conflicts:
        st.error(t("conflicts.found", count=len(conflicts)))
    else:
        if absence_selected_df.empty:
            st.success(t("conflicts.none"))
        else:
            st.warning(t("conflicts.none_time_but_absence"))

    if conflicts:
        conflict_rows = []
        for left, right in conflicts:
            overlap = _minutes_overlap(left, right)
            left_duration = max(1, left.duration_minutes)
            right_duration = max(1, right.duration_minutes)
            # Prefixed onto the label rather than a separate "Quelle" column
            # (as used elsewhere, e.g. _module_to_ui_row): this table is
            # already wide (9 columns) and module_1/module_2 are shown
            # side-by-side, so a prefix keeps a Zusatzmodul conflict
            # identifiable without adding two more columns.
            module_1_label = _module_label(left)
            if getattr(left, "ist_zusatzmodul", False):
                module_1_label = f"🎓 {module_1_label}"
            module_2_label = _module_label(right)
            if getattr(right, "ist_zusatzmodul", False):
                module_2_label = f"🎓 {module_2_label}"
            # Separate, always-short columns just for the "Top Konflikte"
            # bar chart below (`_module_1_chart_label`/`_2`) - `c("module_1")`/
            # `c("module_2")` themselves stay full-length since this same
            # dataframe also drives the plain conflict table further down,
            # where the full name is still useful. Reuses
            # _module_legend_label() (the same truncation already applied
            # to every OTHER chart's legend/axis labels in this file) for
            # consistency, with the same 🎓 prefix convention as above.
            module_1_chart_label = _module_legend_label(left)
            if getattr(left, "ist_zusatzmodul", False):
                module_1_chart_label = f"🎓 {module_1_chart_label}"
            module_2_chart_label = _module_legend_label(right)
            if getattr(right, "ist_zusatzmodul", False):
                module_2_chart_label = f"🎓 {module_2_chart_label}"
            conflict_rows.append(
                {
                    c("date"): _conflict_date_label(left),
                    c("weekday"): _weekday_label(left),
                    c("module_1"): module_1_label,
                    c("module_2"): module_2_label,
                    "_module_1_chart_label": module_1_chart_label,
                    "_module_2_chart_label": module_2_chart_label,
                    c("time_1"): f"{left.startzeit.strftime('%H:%M')} - {left.endzeit.strftime('%H:%M')}",
                    c("time_2"): f"{right.startzeit.strftime('%H:%M')} - {right.endzeit.strftime('%H:%M')}",
                    c("overlap_min"): overlap,
                    c("overlap_pct_module_1"): round((overlap / left_duration) * 100, 1),
                    c("overlap_pct_module_2"): round((overlap / right_duration) * 100, 1),
                    c("conflict_type"): _conflict_origin_label(left, right),
                }
            )

        conflict_df = pd.DataFrame(conflict_rows).sort_values([c("date"), c("overlap_min"), c("weekday")], ascending=[True, False, True])

        # Only worth calling out when Zusatzmodule are actually part of the
        # picture at all (progressive disclosure, same rationale as the
        # sidebar upload card and the guided-planning Zusatzmodule filter) -
        # a student with no Passerelle upload would otherwise see a "0 of N
        # are Bachelor<->Master" caption that tells them nothing useful.
        bachelor_master_count = sum(
            1 for row in conflict_rows if row[c("conflict_type")] == t("conflicts.origin.bachelor_master")
        )
        if any(getattr(m, "ist_zusatzmodul", False) for m in selected_modules):
            st.caption(
                t(
                    "conflicts.origin_breakdown_caption",
                    bachelor_master=bachelor_master_count,
                    total=len(conflict_rows),
                )
            )

        # One plain sentence per course pair first - what a student actually
        # needs ("which two can't I both attend, and when?") - instead of a
        # wide technical table plus three charts (bar/pie/by-date) whose
        # minute totals didn't answer any decision.
        with card("conflicts-plain", t("conflicts.plain_title")):
            st.caption(t("conflicts.plain_caption"))
            pair_sentences = _conflict_pair_sentences(conflicts, selected_modules)
            shown_pairs = 10
            for pair in pair_sentences[:shown_pairs]:
                st.markdown(_conflict_pair_line(pair))
            if len(pair_sentences) > shown_pairs:
                st.caption(t("conflicts.plain_more", count=len(pair_sentences) - shown_pairs))

        # Full per-session table, collapsed by default. The two percentage
        # columns (overlap as % of each module's duration) are dropped: they
        # explained little to students and doubled the table's width.
        with st.expander(t("conflicts.details_expander", count=len(conflict_df)), expanded=False):
            conflict_table_df = conflict_df.drop(
                columns=[
                    "_module_1_chart_label",
                    "_module_2_chart_label",
                    c("overlap_pct_module_1"),
                    c("overlap_pct_module_2"),
                ],
                errors="ignore",
            )
            st.dataframe(
                _style_sequential_red(conflict_table_df, c("overlap_min")),
                hide_index=True,
                width="stretch",
                column_config={
                    c("overlap_min"): st.column_config.NumberColumn(c("overlap_min"), format="%d min"),
                },
            )

    _render_group_conflict_overview(selected_modules, all_modules)

    # Passerelle-specific detail table - only shown when a Zusatzmodule
    # (Bachelor) upload exists at all. Computed independently of `conflicts`
    # above (find_critical_first_session_conflicts() runs its own
    # find_time_conflicts() internally over `selected_modules`), so this
    # card doesn't need to sit inside the `if conflicts:` block.
    if bool(st.session_state.get("processed_modules_zusatz")):
        critical_first_sessions = find_critical_first_session_conflicts(selected_modules, _module_course_family_key)
        with card("conflicts-passerelle-critical", t("conflicts.passerelle_critical_title").strip("*")):
            st.caption(t("conflicts.passerelle_critical_caption"))
            if not critical_first_sessions:
                st.success(t("conflicts.passerelle_critical_none"))
            else:
                critical_rows = []
                for entry in critical_first_sessions:
                    left, right = entry["left"], entry["right"]
                    module_1_label = _module_label(left)
                    if getattr(left, "ist_zusatzmodul", False):
                        module_1_label = f"🎓 {module_1_label}"
                    module_2_label = _module_label(right)
                    if getattr(right, "ist_zusatzmodul", False):
                        module_2_label = f"🎓 {module_2_label}"

                    session_notes = []
                    if entry["left_session_position"] is not None:
                        session_notes.append(
                            t(
                                "conflicts.passerelle_critical.session_note",
                                position=entry["left_session_position"],
                                module=_module_label(left),
                            )
                        )
                    if entry["right_session_position"] is not None:
                        session_notes.append(
                            t(
                                "conflicts.passerelle_critical.session_note",
                                position=entry["right_session_position"],
                                module=_module_label(right),
                            )
                        )

                    critical_rows.append(
                        {
                            c("date"): _conflict_date_label(left),
                            c("weekday"): _weekday_label(left),
                            c("module_1"): module_1_label,
                            c("time_1"): f"{left.startzeit.strftime('%H:%M')} - {left.endzeit.strftime('%H:%M')}",
                            c("module_2"): module_2_label,
                            c("time_2"): f"{right.startzeit.strftime('%H:%M')} - {right.endzeit.strftime('%H:%M')}",
                            # "; " rather than " / " to join multiple notes -
                            # _module_label() itself already renders as
                            # "<Modul-Nr> / <Kurs-Nr> - <Titel>", so a " / "
                            # separator here would visually blend into that
                            # and make it look like one run-on label instead
                            # of two distinct notes when both sides are
                            # protected.
                            c("affected_early_session"): "; ".join(session_notes),
                        }
                    )

                critical_df = pd.DataFrame(critical_rows).sort_values([c("date"), c("weekday")], ascending=[True, True])
                # Every row here is "critical" by definition (that's what
                # find_critical_first_session_conflicts() already filtered
                # for) - a flat danger tint, no per-row tone logic needed
                # (unlike _style_attendance_rows/_style_risk_rows elsewhere).
                st.dataframe(
                    critical_df.style.apply(lambda row: [f"background-color: {_ROW_TONE_COLORS['danger']}"] * len(row), axis=1),
                    hide_index=True,
                    width="stretch",
                )

            # Shown regardless of whether a conflict was actually found (0
            # critical conflicts today doesn't mean the topic stops being
            # relevant for a Passerelle student's later course choices) -
            # same shared passerelle_critical.* text as the Dashboard's
            # expander above, single source of truth.
            with st.expander(t("passerelle_critical.why_expander_title"), expanded=False):
                st.markdown(t("passerelle_critical.why_body"))
                st.markdown(t("passerelle_critical.tips_body"))

    with card("conflicts-absence", t("conflicts.absence_title").strip("*")):
        # Attendance status is driven by time conflicts AND absence rules
        # (see _attendance_status_dataframe), so it must render on its own
        # emptiness check - NOT nested under the absence-rule-only
        # `absence_all_df.empty` gate below, which would otherwise hide it
        # whenever no absence rule happens to be configured (a normal case:
        # a student who only cares about time conflicts).
        st.markdown(t("conflicts.absence_course_title"))
        if absence_course_df.empty:
            st.info(t("conflicts.absence_course_none"))
        else:
            st.dataframe(
                _style_attendance_rows(absence_course_df),
                hide_index=True,
                width="stretch",
                column_config=_attendance_column_config(),
            )

        if absence_all_df.empty:
            st.info(t("conflicts.absence_none"))
        else:
            if absence_selected_df.empty:
                st.success(t("conflicts.absence_selected_none"))
            else:
                st.warning(t("conflicts.absence_selected_found", count=len(absence_selected_df)))
                st.dataframe(_style_absence_rows(absence_selected_df, c("reason")), hide_index=True, width="stretch")

            st.caption(t("conflicts.absence_all_caption", count=len(absence_all_df)))
            st.dataframe(_style_absence_rows(absence_all_df.head(80), c("reason")), hide_index=True, width="stretch")
