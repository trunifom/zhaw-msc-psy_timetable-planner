"""
ZHAW MSc Psychology - Timetable Planner (export tab)
Description: The Export tab: the recap of the selection, the three downloads
grouped by purpose (calendar / table / summary), the calendar import how-to and
the "Weiter zum Export" bridge button of the guided planning.

Each file format is built in isolation (_build_export_file): a failing PDF or
ICS shows one error message for that format and never affects the others.
Split out of app.py (2026-12).
"""

from datetime import date
from typing import Any, Callable, List, Optional

import pandas as pd
import streamlit as st

import app_settings as settings
from course_logic import (
    _module_group_display,
    _module_group_key,
    _plan_course_title,
    _semester_date_bounds,
    semester_label,
)
from export import (
    generate_excel_download,
    generate_ics_download,
    prepare_timetable_for_export,
)
from group_logic import _undecided_group_courses
from logging_setup import get_logger
from plan_document import build_plan_summary, format_period, generate_plan_pdf
from ui_labels import _plan_variant_label
from ui_text import t

logger = get_logger(__name__)


def build_plan_summary_for_selection(modules: List) -> Any:
    """
    The student's selection as a plan_document.PlanSummary, built with this
    app's own grouping knowledge (module keys/labels, group variants incl.
    the title-derived overrides, plain course titles). Shared by the Export
    tab's on-screen overview and the plan PDF so both always agree.
    """
    return build_plan_summary(
        modules,
        undecided_courses=_undecided_group_courses(modules, st.session_state.get("processed_modules") or []),
        module_key=_module_group_key,
        module_label=_module_group_display,
        variant_label=_plan_variant_label,
        title_of=_plan_course_title,
    )


def _render_export_counts(summary: Any) -> None:
    """One line: how much is in the plan."""
    st.caption(
        t(
            "export.overview_counts",
            modules=len(summary.modules),
            courses=len(summary.courses),
            sessions=len(summary.regular_sessions),
            exams=len(summary.exams),
        )
    )


def _render_export_details(summary: Any) -> None:
    """Per module one small table of its courses (collapsed by default: the downloads come first)."""
    with st.expander(t("export.details_heading"), expanded=False):
        for module in summary.modules:
            rows = []
            for course in module.courses:
                group = ", ".join(course.groups)
                if course.group_open:
                    group = (group + " " if group else "") + t("export.group_open")
                rows.append(
                    {
                        t("export.col_course"): course.code,
                        t("export.col_title"): course.title + (" 🎓" if course.zusatz else ""),
                        t("export.col_group"): group or "–",
                        t("export.col_sessions"): course.sessions,
                        t("export.col_exams"): course.exams,
                        t("export.col_period"): format_period(course.first_date, course.last_date) or "–",
                    }
                )
            st.markdown(f"**{module.label}**")
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")


def _render_calendar_howto() -> None:
    """How to import the ICS file; collapsed so it does not push the other downloads down."""
    with st.expander(t("export.howto_title"), expanded=False):
        steps = ["export.howto_outlook", "export.howto_google", "export.howto_apple"]
        st.markdown("\n".join(f"- {t(key)}" for key in steps))
        st.markdown(t("export.howto_new_calendar"))
        st.markdown(t("export.howto_colors"))
        st.markdown(t("export.howto_tentative"))
        st.markdown(t("export.howto_update"))


def _export_file_stem(first_date: Optional[date]) -> str:
    """Download file name without extension, e.g. "ZHAW_Stundenplan_FS27"."""
    label = semester_label(first_date)
    return f"ZHAW_Stundenplan_{label}" if label else "ZHAW_Stundenplan"


def render_export_section(modules: List) -> None:
    """
    Content of the "Export" tab: one line with what is in the plan, what
    still needs attention (or a "all set" line), then the downloads -
    calendar file (ICS, for Outlook and any other calendar app) first, Excel
    second; optionally (settings.SHOW_PLAN_DOCUMENT_EXPORT, off by default) a
    printable PDF overview. The per-course recap is collapsed below.

    There is deliberately NO confirmation checkbox in front of the downloads
    (an earlier "Planung abgeschlossen" gate was removed on user request):
    as soon as something is selected it can be exported, and re-exporting
    after a change is free.
    """
    st.subheader(t("export.subheader"))

    if not modules:
        # Nothing selected yet: say so instead of silently rendering an
        # empty card (callers must NOT substitute the full course catalog
        # here - exporting every offered course as "my plan" is wrong).
        st.info(t("export.no_selection"))
        return

    try:
        with st.spinner(t("export.spinner")):
            # 1. Business logic lives in export.py / plan_document.py. Each
            # format is built on its own: one that fails (e.g. an odd
            # character in the data) must not take the others down with it.
            undecided_courses = _undecided_group_courses(modules, st.session_state.get("processed_modules") or [])
            summary = build_plan_summary_for_selection(modules)
            semester_start, _semester_end = _semester_date_bounds(
                st.session_state.get("processed_modules") or modules
            )
            # The semester ("FS27") also goes into the calendar name and the document title, so
            # a second semester imported later is not mistaken for the first one.
            semester_suffix = f" {semester_label(semester_start)}" if semester_label(semester_start) else ""
            ics_bytes = _build_export_file(
                "ICS",
                lambda: generate_ics_download(
                    modules,
                    calendar_name=t("export.calendar_name") + semester_suffix,
                    fallback_date=semester_start,
                    undecided_courses=undecided_courses,
                ),
            )
            excel_bytes = _build_export_file(
                "Excel",
                lambda: generate_excel_download(
                    prepare_timetable_for_export(modules, undecided_courses=undecided_courses)
                ),
            )
            pdf_bytes = (
                _build_export_file("PDF", lambda: generate_plan_pdf(summary, title=t("export.pdf_title") + semester_suffix))
                if settings.SHOW_PLAN_DOCUMENT_EXPORT
                else None
            )

        _render_export_counts(summary)

        # Warnings first, THEN the downloads: a student who clicks straight
        # on the download button must already have seen them.
        modules_without_date = sum(1 for m in modules if getattr(m, "datum", None) is None)
        needs_attention = bool(undecided_courses or modules_without_date or summary.conflicts)
        if summary.conflicts:
            st.warning(t("export.conflicts_warning", count=len(summary.conflicts), tab=t("app.tab.conflicts")))
        if undecided_courses:
            st.warning(t("export.groups_undecided_warning", courses=", ".join(undecided_courses)))
        if modules_without_date:
            st.warning(t("export.ics_missing_dates", count=modules_without_date))
        if summary.slot_exam_courses:
            st.caption(t("export.exam_slots_note", courses=", ".join(summary.slot_exam_courses)))
        if not needs_attention:
            st.success(t("export.all_ready"))

        # 2. Downloads, one section per PURPOSE (what the student wants to do),
        # the file format only in brackets: the calendar first - it is what
        # most students want - then the table, then the printable summary.
        stem = _export_file_stem(semester_start)
        st.markdown(f"**{t('export.section_calendar')}**")
        if ics_bytes is not None:
            st.download_button(
                label=t("export.download_ics"),
                data=ics_bytes,
                file_name=f"{stem}.ics",
                mime="text/calendar",
                help=t("export.download_ics_help"),
                type="primary",
                key="download_ics",
            )
            st.caption(t("export.ics_summary", count=len(modules)))
            _render_calendar_howto()
        else:
            st.error(t("export.error_format", format="ICS"))

        st.markdown(f"**{t('export.section_table')}**")
        if excel_bytes is not None:
            st.download_button(
                label=t("export.download_excel"),
                data=excel_bytes,
                file_name=f"{stem}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                help=t("export.download_excel_help"),
                key="download_excel",
            )
            st.caption(t("export.downloads_note_excel"))
        else:
            st.error(t("export.error_format", format="Excel"))

        if settings.SHOW_PLAN_DOCUMENT_EXPORT:
            st.markdown(f"**{t('export.section_summary')}**")
            if pdf_bytes is not None:
                st.download_button(
                    label=t("export.download_pdf"),
                    data=pdf_bytes,
                    file_name=f"{stem}.pdf",
                    mime="application/pdf",
                    help=t("export.download_pdf_help"),
                    key="download_pdf",
                )
                st.caption(t("export.downloads_note_pdf"))
            else:
                st.error(t("export.error_format", format="PDF"))
        if st.session_state.get("ui_language", "de") != "de":
            st.caption(t("export.language_note"))

        _render_export_details(summary)
    except Exception:
        # Reaching here means even the recap could not be built - always
        # unexpected, so a full traceback is logged (not just the message).
        # The student only gets a generic message, never the exception text.
        logger.exception(f"Export failed for {len(modules)} selected module(s).")
        st.error(t("export.error"))


def _build_export_file(label: str, builder: Callable[[], bytes]) -> bytes | None:
    """Run one export builder; on failure log the traceback and return None (the caller shows the error)."""
    try:
        return builder()
    except Exception:
        logger.exception(f"Export file ({label}) could not be built.")
        return None


def _go_to_export_tab() -> None:
    """Button callback: open the Export tab (runs before the next rerun builds the tab strip)."""
    st.session_state["main_tabs"] = t("app.tab.export")


def _render_export_bridge(selected_modules: List[Any]) -> None:
    """
    End of the guided planning: a clear way on to the export. The export tab
    is the payoff of the whole flow but sits in the tab strip, where it is
    easily overlooked - so once something is selected a button leads there.
    Not shown when the export lives in the sidebar instead of its own tab.
    """
    if not selected_modules or settings.EXPORT_SECTION_PLACEMENT != "main":
        return
    st.caption(t("guided.next_to_export_hint"))
    st.button(t("guided.next_to_export"), key="goto_export", type="primary", on_click=_go_to_export_tab)
