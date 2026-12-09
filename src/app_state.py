"""
ZHAW MSc Psychology - Timetable Planner (session state defaults)
Description: The default value of every key the app keeps in
st.session_state, plus the choice of the initial theme (light/dark/browser).

Split out of app.py (2026-12). app.py calls init_session_state() once at
import, before anything reads the state.
"""

from typing import Optional

import streamlit as st

import app_settings as settings


def _context_theme_type() -> Optional[str]:
    """
    `st.context.theme.type` (browser/OS theme) exists only in recent
    Streamlit versions; older ones raise AttributeError at import time.
    Returns None in that case, which _resolve_default_theme() maps to "light".
    """
    try:
        return st.context.theme.type
    except Exception:
        return None


def _resolve_default_theme(context_theme_type: Optional[str] = None) -> str:
    """
    Decide which theme ("light"/"dark") a brand-new session should
    bootstrap into, per settings.DEFAULT_THEME (see src/settings.py for the
    full rationale - this implements Zusatzempfehlung B of
    docs/UX-OPTIMIERUNGEN-README.md):
    - settings.DEFAULT_THEME == "light"/"dark": always that value, every
      visitor, ignoring `context_theme_type` entirely.
    - settings.DEFAULT_THEME == "auto": use `context_theme_type` when it is
      one of "light"/"dark"; anything else (notably `None`, which
      `st.context.theme.type` returns before Streamlit has a real
      background-color signal yet - typically the very first script run of
      a brand-new session) falls back to "light", matching this app's
      original fixed default.

    `context_theme_type` is accepted as a plain parameter (the caller passes
    `st.context.theme.type`) rather than this function reading `st.context`
    itself, purely so the decision logic is unit-testable without a real
    Streamlit session - see tests/test_app_helpers.py.
    """
    if settings.DEFAULT_THEME in ("light", "dark"):
        return settings.DEFAULT_THEME
    if context_theme_type in ("light", "dark"):
        return context_theme_type
    return "light"


def init_session_state() -> None:
    """
    Initializes default variables in Streamlit's session state.

    Streamlit re-runs this whole script on every widget interaction, so any
    value that needs to persist across reruns (uploaded data, user selections,
    UI language, ...) must live in st.session_state rather than a plain local
    variable. Each key below is only set once (guarded by `not in`), so
    existing values survive reruns; this function is safe to call on every
    script execution.

    Keys initialized here:
      - raw_data / raw_data_zusatz: the last main/supplementary upload's data
        as raw (untransformed) pandas DataFrames, kept around so
        render_raw_data() can show the student what was actually in their
        upload, and so the sidebar can cheaply detect "is this a new file"
        (see handle_file_upload).
      - processed_modules_main / processed_modules_zusatz: List[ZHAWModule]
        each - the validated rows from the main upload and, if present, the
        optional second "Zusatzmodule" upload for Passerelle students
        (ZHAW admits from other institutions who must additionally complete
        Bachelor-level modules in certain semesters - the original planning
        doc for this feature was deleted after implementation, per this
        project's policy of removing planning docs once their content has
        been built), kept separately so removing one upload doesn't require
        re-parsing the other.
      - processed_modules: List[ZHAWModule] - processed_modules_main +
        processed_modules_zusatz, recomputed by _recompute_combined_modules()
        whenever either source changes. Every downstream tab/chart/export
        reads only this combined list and the per-module `ist_zusatzmodul`
        flag - none of them need to know there are two separate uploads.
      - conflicts: cached output of scheduler.find_time_conflicts() over
        processed_modules (recomputed on each upload/removal change).
      - selected_modules: List[ZHAWModule] - the subset of processed_modules
        the student has chosen via the guided-planning tab; this is what
        drives the dashboard/timetable/conflicts/export views.
      - filters_initialized: reserved flag for one-time filter-widget setup
        (kept for forward compatibility with guided-planning filter state).
      - selected_module_keys: list of "module" selection-mode group keys
        (see _module_group_key - Modul-Nr, or "BASIS::<base>" as a
        fallback) the student checked in guided planning's "module" mode
        table, persisted so the checkboxes stay selected across reruns.
      - excluded_module_components: list of "<module key>::<family key>"
        strings - which single-variant ("mandatory") course components
        within an otherwise-selected module the student has opted OUT of
        via the per-component checkbox in "module" mode (e.g. a module
        listing several differently-named components where only some are
        actually required, not a "/Gruppe A"-style either/or choice - see
        render_guided_planning's "module" mode docstring). Everything is
        included by default (opt-out, not opt-in), so this list is normally
        empty and only grows when a student actively excludes something.
      - module_defaults_applied: list of module keys whose "start unchecked"
        default (modules with >= BIG_MODULE_MIN_COMPONENTS courses, e.g.
        FS27 A11) was already applied; created lazily by guided planning
        and pruned to the currently selected modules.
      - selected_course_bases: list of "course" selection-mode base-course
        titles (see _split_course_variant - the RAW, non-lowercased base
        title, a different key format from selected_module_keys above) the
        student checked in guided planning's "course" mode table. Kept as a
        SEPARATE key from selected_module_keys rather than one shared key
        for both modes - a real, reported bug fixed by this split: the two
        modes' keys are drawn from incompatible formats (Modul-Nr/"BASIS::
        ..." vs. raw base titles), so a module checked in "module" mode
        used to become silently invisible (not literally lost, just
        unmatched) the moment the student switched to "course" mode, and
        vice versa.
      - ui_language: current UI language code ("de"/"en"/"fr"), read by
        t()/c() below to resolve translations.
      - ui_theme: current UI color theme ("dark"/"light"), read by
        _inject_design_system_css() (see "1. PAGE CONFIGURATION & DESIGN
        SYSTEM" above) to pick the active THEME_TOKENS palette. Bootstrapped
        even earlier than this function runs (see the note above
        THEME_TOKENS) since the CSS needs it before init_session_state()
        is first called; re-declared here too so this function stays the
        single documented list of every session-state key the app uses.
    """
    if 'raw_data' not in st.session_state:
        st.session_state.raw_data = None
    if 'raw_data_file_id' not in st.session_state:
        # Streamlit's own UploadedFile.file_id (a stable per-upload
        # identifier), used to detect "is this actually a new file" - see
        # the guard in render_sidebar(). Deliberately NOT derived from
        # str(raw_data): stringifying the parsed dataframe's cell *values*
        # and substring-checking the filename against that almost never
        # matches (the filename isn't part of the data), so that older
        # heuristic silently never skipped reprocessing.
        st.session_state.raw_data_file_id = None
    if 'processed_modules_main' not in st.session_state:
        st.session_state.processed_modules_main = []
    if 'raw_data_zusatz' not in st.session_state:
        st.session_state.raw_data_zusatz = None
    if 'raw_data_zusatz_file_id' not in st.session_state:
        st.session_state.raw_data_zusatz_file_id = None
    if 'processed_modules_zusatz' not in st.session_state:
        st.session_state.processed_modules_zusatz = []
    if 'zusatz_uploader_version' not in st.session_state:
        # Bumped whenever the main upload is removed, to force the
        # Zusatzmodule st.file_uploader widget to remount under a fresh key
        # (Streamlit has no other way to programmatically clear an
        # already-attached file from a widget) - otherwise it would still
        # be holding its previously attached file on the very same rerun
        # and immediately reprocess/repopulate it, defeating the "remove
        # main file = full reset" behavior below.
        st.session_state.zusatz_uploader_version = 0
    if 'processed_modules' not in st.session_state:
        # Derived: processed_modules_main + processed_modules_zusatz, see
        # _recompute_combined_modules(). Kept as its own key (rather than
        # computed on every read) since it's what ~30 call sites across this
        # file already read directly as "the full uploaded dataset".
        st.session_state.processed_modules = []
    if 'conflicts' not in st.session_state:
        st.session_state.conflicts = []
    if 'selected_modules' not in st.session_state:
        st.session_state.selected_modules = []
    if 'filters_initialized' not in st.session_state:
        st.session_state.filters_initialized = False
    if 'selected_module_keys' not in st.session_state:
        st.session_state.selected_module_keys = []
    if 'excluded_module_components' not in st.session_state:
        st.session_state.excluded_module_components = []
    if 'selected_course_bases' not in st.session_state:
        st.session_state.selected_course_bases = []
    if 'selected_row_ids' not in st.session_state:
        st.session_state.selected_row_ids = []
    if 'ui_language' not in st.session_state:
        st.session_state.ui_language = "de"
    if 'ui_theme' not in st.session_state:
        st.session_state.ui_theme = _resolve_default_theme(_context_theme_type())
