"""
ZHAW MSc Psychology - Timetable Planner (UI text helpers)
Description: `t()` and `c()`, the two entry points through which every visible
string of the Streamlit UI is looked up in the active language.

Split out of app.py (2026-12) because nearly every other UI module needs them:
a module that is imported by all the others must not depend on any of them.
It only needs i18n.get_text and the language stored in st.session_state.
"""

import streamlit as st

from i18n import get_text


def t(key: str, **kwargs: object) -> str:
    """
    Translate a UI label using the current session language, with a German
    (de) fallback baked into i18n.get_text().

    This is the general-purpose i18n entry point for all visible text: page
    titles, button labels, help texts, warnings, etc. `key` is a dotted i18n
    key (e.g. "guided.step1", "export.download_excel"); `**kwargs` are
    forwarded as named placeholders for string formatting (e.g. t("upload.
    dates_missing", count=3)). See docs/i18n-README.md for the full key
    naming/placeholder conventions and how to add a new language.
    """
    return get_text(st.session_state.get("ui_language", "de"), key, **kwargs)


def c(key: str) -> str:
    """
    Shortcut for dataframe/table column labels: translates "col.<key>" via
    t(). Used everywhere a pandas DataFrame column name is built (e.g.
    c("weekday") -> t("col.weekday")), so that column headers shown in
    st.dataframe()/st.data_editor() respect the selected UI language just
    like any other label. See docs/i18n-README.md ("col.*" namespace).
    """
    return t(f"col.{key}")
