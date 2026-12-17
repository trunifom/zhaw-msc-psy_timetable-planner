"""
ZHAW MSc Psychology - Timetable Planner (raw data tab)
Description: The uploaded course list as imported, and the selected rows.
Optional tab (settings.SHOW_RAW_DATA_TAB).

Split out of app.py (2026-12).
"""

from typing import Any

import pandas as pd
import streamlit as st

from table_styles import _ects_column, _style_source_rows
from ui_components import card
from ui_labels import _weekday_label, _zusatzmodul_marker
from ui_text import c, t


def _module_to_ui_row(module: Any) -> dict:
    """Localized row representation for selected module tables."""
    datum_value = getattr(module, "datum", None)
    return {
        c("module_no"): getattr(module, "modul_nr", None) or "",
        c("course_no"): getattr(module, "kurs_nr", None) or "",
        c("module"): module.modulname,
        c("weekday"): _weekday_label(module),
        c("date"): datum_value,
        c("time"): f"{module.startzeit.strftime('%H:%M')} - {module.endzeit.strftime('%H:%M')}",
        c("duration_min"): module.duration_minutes,
        c("ects"): module.ects,
        c("exam"): t("guided.yes") if getattr(module, "ist_pruefung", False) else t("guided.no"),
        c("lecturers"): module.dozierende,
        c("room"): module.raum,
        c("type"): module.modultyp,
        c("source"): _zusatzmodul_marker(module),
    }


def render_raw_data() -> None:
    """
    Render the "Raw Data" tab: the originally uploaded data exactly as
    st.session_state.raw_data holds it (post header-detection, pre
    validation - see handle_file_upload/data_loader.load_schedule_from_
    dataframe), next to the currently selected modules in their cleaned,
    localized form. Lets a student cross-check "what did I actually upload"
    against "what did the app understand from it".
    """
    st.subheader(t("raw.subheader"))
    if st.session_state.raw_data is None:
        st.info(t("raw.no_data"))
        return

    raw_df = st.session_state.raw_data.copy()
    # Columns can be non-string labels here (raw_data may still have its
    # original header row promoted with mixed types, e.g. datetime/int
    # column names from an Excel sheet read with header=None before
    # data_loader's header-detection ran) - stringify both column labels and
    # any "object" dtype cell values so st.dataframe() never chokes on
    # unhashable/unrenderable raw types from the original upload.
    raw_df.columns = [str(col) for col in raw_df.columns]
    for col in raw_df.columns:
        if raw_df[col].dtype == "object":
            # map(str), not astype(str): pandas 3 keeps missing cells as NaN
            # in astype(str), so the column would not be all text.
            raw_df[col] = raw_df[col].map(str)

    col1, col2 = st.columns([1.1, 0.9])
    with col1:
        with card("raw-original", t("raw.original").strip("*")):
            # Unlike the truncated tables elsewhere in the app (e.g. the
            # absence "all data" tables), raw_df is shown in full - no
            # .head() cap here. The row count is still worth stating
            # explicitly though, so a student importing a large export can
            # confirm "yes, all my rows made it in" at a glance instead of
            # having to scroll and count.
            st.caption(t("raw.row_count", count=len(raw_df)))
            st.dataframe(raw_df, width="stretch", hide_index=True)

    with col2:
        with card("raw-help", t("raw.help_title").strip("*")):
            st.write(t("raw.help_text"))

        if st.session_state.get("selected_modules"):
            with card("raw-selected", t("raw.selected").strip("*")):
                sel_df = pd.DataFrame([_module_to_ui_row(m) for m in st.session_state.selected_modules])
                # column_config here matches the convention used for every
                # other module-derived table in the tab modules (Dashboard/
                # Wochenplan/Konfliktanalyse all format their date/time/
                # number columns) - this used to be the one exception,
                # showing a plain ISO date string and unformatted numbers
                # instead. _module_to_ui_row() now returns a real `date`
                # object for c("date") (not a pre-formatted string) so
                # DateColumn can actually parse and reformat it.
                st.dataframe(
                    _style_source_rows(sel_df, c("source")),
                    width="stretch",
                    hide_index=True,
                    column_config={
                        c("date"): st.column_config.DateColumn(c("date"), format="DD.MM.YYYY", width="small"),
                        c("duration_min"): st.column_config.NumberColumn(c("duration_min"), format="%d min"),
                        c("ects"): _ects_column(sel_df),
                    },
                )
