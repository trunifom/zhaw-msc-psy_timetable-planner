"""
ZHAW MSc Psychology - Timetable Planner (selection widgets)
Description: The reusable pieces of the selection steps: the "select all /
none" controls, the click-to-select dataframe wrapper and the row builder
for the session table.

Split out of app.py (2026-12).
"""

from typing import Any

import pandas as pd
import streamlit as st

from ui_labels import _weekday_label, _zusatzmodul_marker
from ui_text import c, t


def _module_to_row(module: Any, module_id: int) -> dict:
    """Build one localized dict/row for the row-level selection table in
    render_guided_planning's "row" selection mode (a natively row-
    selectable st.dataframe - see _dataframe_row_selection()). `module_id`
    is the row's position in the full all_modules list, used later to map
    selected rows back to module objects."""
    datum_value = getattr(module, "datum", None)
    # 🎓-Präfix statt echter Zeilenfarbe: st.dataframe unterstützt keine
    # pandas-Styler-Objekte (siehe Kommentar bei _style_source_rows) - siehe
    # das gleiche Muster in der "module"/"course" mode-Tabelle oben.
    module_label = module.modulname
    if getattr(module, "ist_zusatzmodul", False):
        module_label = f"🎓 {module_label}"
    return {
        c("id"): module_id,
        c("module_no"): getattr(module, "modul_nr", None) or "",
        c("course_no"): getattr(module, "kurs_nr", None) or "",
        c("module"): module_label,
        c("weekday"): _weekday_label(module),
        # None (not "") when there's no date, so st.column_config.DateColumn
        # at the call site can render it as a clean blank cell instead of
        # trying to parse an empty string as a date.
        c("date"): datum_value.strftime("%Y-%m-%d") if datum_value else None,
        c("start"): module.startzeit.strftime("%H:%M"),
        c("end"): module.endzeit.strftime("%H:%M"),
        c("exam"): t("guided.yes") if getattr(module, "ist_pruefung", False) else t("guided.no"),
        c("type"): module.modultyp,
        c("lecturers"): module.dozierende,
        c("ects"): module.ects,
        c("source"): _zusatzmodul_marker(module),
    }


def _select_all_controls(state_key: str, all_keys: list) -> tuple[int, list | None]:
    """
    Render "select all" / "deselect all" buttons for one of the three
    guided-planning selection tables (module/course/row mode) and return
    (version, forced_selection) for the caller to use when building that
    table's data.

    `st.data_editor` keeps its own edited state under its `key=` once
    rendered - simply changing the input dataframe's default checkbox
    values on a later rerun does NOT change what's displayed. This is the
    same reason the sidebar's Zusatzmodule file uploader has to bump a
    version counter to force a remount (see that comment in render_sidebar
    for the established precedent this reuses): a button click here bumps
    `st.session_state[f"{state_key}_version"]` (the caller interpolates it
    into the data_editor's `key=` to force a fresh widget instance) and
    stores a one-shot "pending" selection that's consumed exactly once,
    right below, in this same script run - a plain widget click already
    triggers Streamlit's normal rerun, and the pending value/new version
    number are both read further down in this very function call, so no
    *extra*, explicit `st.rerun()` is needed to make either one "visible".

    An earlier version of this function DID call `st.rerun()` here, right
    after setting session_state - reproduced live as the cause of two
    separate, hard-to-diagnose bugs: with a main *and* a Zusatzmodule file
    both loaded, clicking "Alle auswählen" silently wiped the entire
    session back to "please upload a file" (the sidebar's keyless main
    `st.file_uploader()` lost its value across that extra rerun), and even
    after giving that uploader an explicit key, the main tab strip's
    visible content froze on "Geführte Planung" for the rest of the
    session no matter which tab was clicked next (`st.tabs()` was keyless
    too). Both symptoms point at the same underlying cause: forcing an
    *additional* rerun mid-interaction, on top of the one Streamlit already
    runs for the button click itself, made other keyless widgets elsewhere
    in this large script lose their stable identity for that one extra
    pass. Removing the redundant `st.rerun()` calls avoids the whole
    problem at the source, rather than chasing every individual widget
    that happens to be keyless.

    Returns:
        version: interpolate into the data_editor's `key=` for this table.
        forced_selection: `None` if no button was just clicked (caller
            should fall back to its own previous-selection tracking); an
            empty list after "deselect all"; the full `all_keys` after
            "select all".
    """
    version_key = f"{state_key}_version"
    pending_key = f"{state_key}_pending"

    col_all, col_none = st.columns(2)
    with col_all:
        if st.button(t("guided.select_all"), key=f"{state_key}_select_all_btn", width="stretch"):
            st.session_state[pending_key] = list(all_keys)
            st.session_state[version_key] = st.session_state.get(version_key, 0) + 1
    with col_none:
        if st.button(t("guided.deselect_all"), key=f"{state_key}_deselect_all_btn", width="stretch"):
            st.session_state[pending_key] = []
            st.session_state[version_key] = st.session_state.get(version_key, 0) + 1

    forced_selection = st.session_state.pop(pending_key, None)
    return st.session_state.get(version_key, 0), forced_selection


def _dataframe_row_selection(
    df: pd.DataFrame,
    row_keys_in_order: list,
    desired_keys: set,
    df_key: str,
    **dataframe_kwargs,
) -> set:
    """
    Render `df` as a natively, reliably clickable multi-row-selectable
    table (`st.dataframe(..., on_select="rerun", selection_mode=
    "multi-row")`, added in Streamlit 1.35) and return the set of KEYS
    (from `row_keys_in_order`, one entry per row of `df`, same order) that
    end up selected after this call. Used by all three guided-planning
    selection tables ("module"/"course"/"row" mode).

    Replaces this project's previous `st.data_editor` + `CheckboxColumn`
    approach, which was confirmed (via a live, hands-on Playwright
    reproduction, documented in docs/TESTING-README.md) to be genuinely
    unreliable for plain mouse clicks: a single click only selected/
    focused the checkbox cell without toggling it (only click+Space
    reliably toggled it), and clicking a different row before the previous
    click's rerun had finished reloading the table could silently lose
    that earlier selection to an in-flight race. This was a real frontend
    defect in that specific widget (glide-data-grid), not something an
    app-level session_state/rerun fix could address - the most this file
    could do about it before was an in-UI "please wait between clicks"
    hint. Native row selection doesn't use that grid component, so none of
    this applies to it.

    `desired_keys`: the semantically "correct" selection for THIS render -
    e.g. the persisted cross-filter selection from session_state, or an
    "Alle auswählen"/"Alle abwählen" override - used to (re-)seed the
    widget's OWN selection state whenever that's necessary (see below), so
    the student always sees a result consistent with what they should see,
    not just whatever row POSITIONS happened to be selected before.

    Why only "sometimes" reseed, not every rerun: `st.dataframe`'s row
    selection is tracked by POSITION in the `df` passed to THIS call, not
    by any stable per-row identity, AND is entirely opaque to whatever the
    caller's own "semantic truth" (e.g. `selected_module_keys`/`selected_
    course_bases`) says - it
    does not auto-reconcile against that the way `st.data_editor` used to
    appear to (that widget actually diffs its displayed VALUES against
    user edits, which is why the old `c("select")`-column approach picked
    up e.g. a Schritt-2 "✕" removal-list click for free; this one needs
    to be told explicitly). Two different things can make the widget's own
    retained selection wrong and in need of an explicit reseed:
      1. The previous render's `df` had a different row count/order (e.g.
         the student just narrowed or widened a Schritt-2 filter) - the
         widget's remembered POSITIONS would now silently point at the
         WRONG rows.
      2. `desired_keys` itself changed for a reason that has nothing to do
         with this exact table - e.g. the "✕" button in
         _render_selected_items_removal() or a filter chip's "✕" changed
         `selected_module_keys`/`selected_course_bases`/`selected_row_ids`
         directly and forced a fresh rerun; from this function's point of
         view the row set may
         be identical, but what OUGHT to be selected has changed under it.
    A companion session_state key records `(row_keys_in_order, desired_
    keys)` as it stood the last time `df_key` was rendered; if EITHER part
    differs this time (or `df_key` has never been used before - e.g.
    right after a version bump from "Alle auswählen"/"Alle abwählen",
    which always mints a fresh key), this function explicitly pre-seeds
    `st.session_state[df_key]` from `desired_keys`, mapped to this
    render's row positions, BEFORE instantiating the widget (the standard,
    Streamlit-documented pattern for setting a keyed stateful widget's
    value). When NEITHER part changed since last time, this function does
    NOT touch session_state at all - letting the widget's own already-
    updated state (e.g. a click the student just made THIS rerun) flow
    through untouched.

    Important subtlety that caused a real, live-reproduced bug during
    development: the signature's second half is recorded from what this
    call actually ACHIEVES (`checked_now`, returned to the caller), NOT
    from the `desired_keys` it was given going in. `desired_keys` is
    computed by the caller from `selected_module_keys`/`selected_course_
    bases`/`selected_row_ids` (whichever key the current selection mode
    uses) BEFORE this call - and the caller only writes the updated value back
    AFTER this call returns - so on every subsequent render, `desired_keys`
    reflects the PREVIOUS click's result, one step behind what was just
    recorded as the signature if the signature were taken from
    `desired_keys` instead. An earlier version did exactly that, and the
    result (confirmed live: clicking two different rows in the same table
    in succession) was that the SECOND click's own selection got silently
    reseeded back to just the first click's result - every click but the
    first was being discarded. Recording the signature from `checked_now`
    instead means a click in THIS table naturally keeps the signature in
    sync one render later (once the caller's write-back lands in
    `desired_keys`), so consecutive clicks no longer fight each other,
    while an EXTERNAL change (a filter chip's "✕", the selected-items
    removal list, "Alle auswählen"/"Alle abwählen") still shows up as a
    genuine mismatch between `desired_keys` and the last-achieved
    `checked_now` and correctly triggers a reseed.
    """
    signature_key = f"{df_key}__rowset_sig"
    row_keys_tuple = tuple(row_keys_in_order)
    stored_signature = st.session_state.get(signature_key)
    if df_key not in st.session_state or stored_signature is None or stored_signature != (row_keys_tuple, frozenset(desired_keys)):
        desired_positions = [i for i, key in enumerate(row_keys_in_order) if key in desired_keys]
        st.session_state[df_key] = {"selection": {"rows": desired_positions}}

    event = st.dataframe(
        df,
        key=df_key,
        on_select="rerun",
        selection_mode="multi-row",
        **dataframe_kwargs,
    )
    selected_positions = event.selection.rows
    checked_now = {row_keys_in_order[i] for i in selected_positions if i < len(row_keys_in_order)}
    st.session_state[signature_key] = (row_keys_tuple, frozenset(checked_now))
    return checked_now
