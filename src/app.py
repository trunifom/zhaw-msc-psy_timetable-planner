"""
ZHAW MSc Psychology - Timetable Planner (Presentation Layer)
Author: HealthData CodeArchitect
Description: Advanced Streamlit GUI focusing on state-of-the-art UI/UX,
robust error handling, and separation of concerns.

Architecture / role of this file:
    This module is the presentation layer only. It owns all Streamlit widgets,
    page layout, session-state handling and chart/table rendering, but it does
    NOT own business rules such as CSV/Excel parsing, data validation, or
    time-conflict detection - those live in the sibling modules it imports:
      - models.py       domain model (ZHAWModule) and its validation rules
      - data_loader.py  turns an uploaded dataframe into validated ZHAWModule objects
      - scheduler.py    provides find_time_conflicts() (pairwise overlap detection)
      - export.py       builds the Excel/ICS export payloads
      - plan_document.py / pdf_writer.py   the PDF summary (layout / file writer)
      - ui_theme.py     design tokens, chart palettes and the CSS
      - i18n.py         translation lookup used via the t()/c() helpers below
    Some analysis helpers below (e.g. the "_calculate_*"/"_absence_*" family)
    re-implement small pieces of overlap logic locally for UI-specific summaries
    (tables/charts); see the comments near those functions for how they relate
    to scheduler.find_time_conflicts().

How to run:
    This file uses flat, non-package imports (`from data_loader import ...`,
    not `from src.data_loader import ...`), so it must be launched with the
    `src/` directory as the working/import root:
        streamlit run src/app.py
    Running it as part of a package (e.g. `python -m src.app`) will break the
    imports above.
"""

import streamlit as st
import pandas as pd
import logging
import base64
import io
from functools import lru_cache
from html import escape
from typing import Any, Callable, List, Optional, Tuple
from datetime import date, timedelta
from contextlib import contextmanager
from urllib.parse import quote
import re
import plotly.express as px
import plotly.graph_objects as go
import qrcode
from i18n import get_text
from language_state import translate_choice_state
from course_logic import (
    semester_label,
    _CONFLICT_MARKER_COLOR,
    _assign_weekday_lanes,
    _blocking_weekday_keys,
    _calendar_weeks,
    _component_display_label,
    _count_modules,
    _course_identity,
    _default_absence_end,
    _family_variant_overrides,
    _is_exam_row,
    _is_pruefungseinsicht,
    _lecturer_names,
    _lessons_per_week,
    _mark_conflicted_sessions,
    _mark_exam_sessions,
    _minutes_overlap,
    _module_course_family_key,
    _module_group_display,
    _module_group_key,
    _module_group_title,
    _module_label,
    _module_legend_label,
    _module_short_code,
    _modules_in_week,
    _multi_slot_exam_courses,
    _plan_course_title,
    _selectable_group_names,
    _semester_date_bounds,
    _split_course_variant,
    _starts_without_components,
    _strip_code_prefix,
    _truncate_text,
    _variant_dimension,
    _weekday_key,
    _weekday_keys_in_order,
)
# Aliased on import (not "import app_settings" + rename every call site):
# every `settings.FOO` reference elsewhere in this file stays correct as-is.
# Must be named app_settings.py, NOT settings.py, despite every docstring/
# comment elsewhere in this file and in docs/SETTINGS-README.md still
# saying "settings.py" for readability - a plain `src/settings.py` module
# collides with the pre-existing top-level settings/ directory (see
# data_loader.py's ZUSATZMODULE_ALLOWLIST_PATH). Reproduced live on
# Streamlit Community Cloud: `import settings` there resolved to that
# directory as an empty implicit namespace package instead of this file,
# so every `settings.<FLAG>` access raised AttributeError - it happened to
# work locally only because this project's conda env / launch setup put
# src/ ahead of the repo root on sys.path, which Streamlit Cloud's own
# bootstrapping does not reliably do the same way.
import app_settings as settings

# ==========================================
# 0. LOGGING
# ==========================================
# Same self-contained per-module pattern as data_loader.py (a module-owned
# logger + handler, guarded so re-importing/rerunning this script - which
# Streamlit does on every single user interaction - never registers a
# second handler and duplicates every log line).
#
# IMPORTANT for anyone debugging this app: `st.error(...)`/`st.warning(...)`
# calls throughout this file are the *user-facing* half of error reporting
# only. Streamlit does not surface Python's `logging` output in the browser
# UI at all - every `logger.*(...)` call below only ever shows up in the
# terminal/console that `streamlit run src/app.py` is running in. If a user
# reports "I got an error message", the short message they saw is in the
# UI; the full exception/traceback for actually diagnosing it is in that
# terminal's log output (or wherever it's redirected in a deployment), not
# anywhere in the app itself. See README.md "Logging" for details.
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)
if not logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s'))
    logger.addHandler(_handler)

# Backend modules are imported defensively: if any of them fail to import
# (e.g. a missing dependency, or the app being started from the wrong working
# directory so the flat imports above don't resolve), we don't want a raw
# Python traceback - we want a friendly Streamlit error and a controlled
# st.stop() later in main(). MODULES_AVAILABLE is checked there.
try:
    from data_loader import (
        DataLoaderError,
        UploadRejectedError,
        ensure_row_limit,
        load_schedule_from_dataframe,
        read_csv_bytes,
        validate_upload,
    )
    from scheduler import find_time_conflicts, find_critical_first_session_conflicts, is_same_course  # noqa: F401 (availability check)
    from models import ZHAWModule  # noqa: F401 (availability check)
    from export import prepare_timetable_for_export, generate_excel_download, generate_ics_download, multi_slot_exam_keys
    from plan_document import build_plan_summary, generate_plan_pdf, format_period
    # BEGIN names moved out of this file (generated by the split; keep, `app.X` still resolves)
    from absence import (
        _absence_conflict_dataframe,  # noqa: F401
        _absence_reasons_for_module,  # noqa: F401
        _absence_rules_summary,  # noqa: F401
        _absence_settings,  # noqa: F401
        _attendance_status_dataframe,  # noqa: F401
        _timetable_day_entries,  # noqa: F401
    )
    from charts import (
        _apply_chart_theme,  # noqa: F401
        _chart_section_title,  # noqa: F401
        _semester_grid_figure,  # noqa: F401
        _semester_heatmap_figure,  # noqa: F401
        _semester_tile_hover,  # noqa: F401
        _semester_timeline_headline,  # noqa: F401
        _semester_week_groups,  # noqa: F401
        _weekday_bar_figure,  # noqa: F401
        _weekday_distribution_headline,  # noqa: F401
        _weekly_grid_figure,  # noqa: F401
        _weekly_timeline_slots,  # noqa: F401
    )
    from conflict_summary import (
        _conflict_pair_line,  # noqa: F401
        _conflict_pair_sentences,  # noqa: F401
        _group_conflict_overview,  # noqa: F401
        _render_group_conflict_overview,  # noqa: F401
        _render_undecided_groups_note,  # noqa: F401
    )
    from export_tab import (
        _export_file_stem,  # noqa: F401
        build_plan_summary_for_selection,  # noqa: F401
        render_export_section,  # noqa: F401
    )
    from filters import (
        _MULTI_VALUE_FILTER_KEYS,  # noqa: F401
        _RADIO_FILTER_KEY,  # noqa: F401
        _TEXT_FILTER_KEY,  # noqa: F401
        _TEXT_FILTER_VERSION_KEY,  # noqa: F401
        _active_filter_count,  # noqa: F401
        _hidden_selected_count,  # noqa: F401
        _reset_all_filters,  # noqa: F401
        _text_filter_widget_key,  # noqa: F401
    )
    from group_logic import (
        _component_group_dimensions,  # noqa: F401
        _component_selected_rows,  # noqa: F401
        _short_code_with_group,  # noqa: F401
        _undecided_group_courses,  # noqa: F401
    )
    from guided_planning import (
        _clamp_session_date,  # noqa: F401
        _has_undistinguished_parallel_offerings,  # noqa: F401
        render_guided_planning,  # noqa: F401
    )
    from guided_review import (
        _selection_summary,  # noqa: F401
    )
    from table_styles import (
        _ROW_TONE_COLORS,  # noqa: F401
        _attendance_column_config,  # noqa: F401
        _ects_column,  # noqa: F401
        _style_absence_rows,  # noqa: F401
        _style_attendance_rows,  # noqa: F401
        _style_sequential_red,  # noqa: F401
        _style_source_rows,  # noqa: F401
        _style_status_column,  # noqa: F401
    )
    from ui_components import (
        _help_popover,  # noqa: F401
        _qr_data_url,  # noqa: F401
        _render_feedback_widget,  # noqa: F401
        _render_survey_widget,  # noqa: F401
        badge,  # noqa: F401
        card,  # noqa: F401
    )
    from ui_labels import (
        _conflict_date_label,  # noqa: F401
        _conflict_origin_label,  # noqa: F401
        _plan_variant_label,  # noqa: F401
        _weekday_label,  # noqa: F401
        _weekday_labels_in_order,  # noqa: F401
        _zusatzmodul_marker,  # noqa: F401
    )
    from ui_text import (
        c,  # noqa: F401
        t,  # noqa: F401
    )
    from upload_section import (
        _recompute_combined_modules,  # noqa: F401
        _render_upload_section,  # noqa: F401
        handle_file_upload,  # noqa: F401
    )
    # END names moved out of this file
    MODULES_AVAILABLE = True
    # Streamlit re-executes this whole script on every user interaction, but
    # `logger` itself (fetched via logging.getLogger) is a singleton that
    # survives across those reruns within the same process - so a flag stored
    # on it (rather than a plain module-level variable, which would reset
    # every rerun) lets this fire exactly once per `streamlit run` process,
    # right after a successful start, instead of on every click.
    if not getattr(logger, "_startup_logged", False):
        logger.info("App gestartet - alle Backend-Module erfolgreich geladen, bereit fuer Nutzeraktionen.")
        logger._startup_logged = True
except ImportError as e:
    MODULES_AVAILABLE = False
    # This is a setup/deployment problem (wrong working directory, missing
    # dependency, ...) rather than something a user caused - always worth a
    # server-side record even though the on-page message already explains
    # it, since whoever redeploys this app is the one who'll need the detail.
    logger.exception("Failed to import backend modules (data_loader/scheduler/models/export).")
    st.error(get_text("de", "system.backend_missing", error=e))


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


# ==========================================
# 1. PAGE CONFIGURATION & DESIGN SYSTEM
# ==========================================
st.set_page_config(
    page_title=get_text(st.session_state.get("ui_language", "de"), "app.page_title"),
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="auto"
)

# `ui_theme` must exist in session_state BEFORE the CSS below is generated
# (the CSS picks colors based on it), but the full init_session_state()
# function is defined further down and only called later in the script.
# This minimal, idempotent bootstrap breaks that chicken-and-egg problem
# without reordering the whole file; init_session_state() re-applies the
# same guarded assignment below for documentation completeness (harmless -
# `if key not in session_state` makes both calls safe together). The actual
# default ("light", "dark", or inferred from the browser/OS) is decided by
# _resolve_default_theme() per settings.DEFAULT_THEME; dark always stays one
# click away via the sidebar toggle regardless of this setting.
if "ui_theme" not in st.session_state:
    st.session_state.ui_theme = _resolve_default_theme(_context_theme_type())

# Keep ui_theme in sync with the sidebar toggle's own widget state BEFORE
# the CSS is generated below. Without this, toggling the theme would look
# like it does nothing for one extra rerun: the toggle's on-click handler
# (in render_sidebar(), which runs much later in the script) is what
# normally writes st.session_state.ui_theme, but this CSS block always
# runs first on every script execution - so on the very rerun the toggle
# is clicked, the CSS would still paint the *previous* theme, and only
# catch up on the *next* unrelated rerun. Streamlit already updates a
# widget's own session_state key (here "sidebar_theme_toggle") from the
# frontend before the script starts running, so reading it directly here -
# instead of waiting for render_sidebar() to translate it into ui_theme -
# makes the switch apply immediately, in the same rerun the user toggled it.
if settings.SHOW_THEME_SWITCHER and "sidebar_theme_toggle" in st.session_state:
    st.session_state.ui_theme = "dark" if st.session_state.sidebar_theme_toggle else "light"

# Same fix, same reason, for the language selector: _render_header_
# language_switcher() (which normally writes st.session_state.ui_language)
# runs much later in the script (as part of main()'s header row - moved
# there from the sidebar, see docs/UX-OPTIMIERUNGEN-README.md Hauptpunkt 5:
# a collapsed-by-default sidebar on mobile must never be the only place to
# find the language switch), so without this, every t()-translated string
# positioned before that point in the source - the sidebar header, the
# "Darstellung"/"Daten und Sprache" card titles, the "Dunkles Design"
# toggle label - would keep showing the *previous* language for one extra
# rerun after switching, while everything after it already shows the new
# one. This was originally reported as stray German/French labels stuck at
# the top of the sidebar right after switching to English (back when the
# switcher itself lived in the sidebar); the same fix still applies now
# that the widget moved to the header. The three option labels
# ("Deutsch"/"English"/"Français") are identical across all three language
# blocks in TEXTS - each language names itself and the others by their own
# endonym - so this reverse mapping doesn't depend on which language
# happens to be active yet.
_language_option_to_code = {
    get_text("de", "sidebar.language_option.de"): "de",
    get_text("de", "sidebar.language_option.en"): "en",
    get_text("de", "sidebar.language_option.fr"): "fr",
}
if settings.SHOW_LANGUAGE_SWITCHER and st.session_state.get("header_language_selector") in _language_option_to_code:
    st.session_state.ui_language = _language_option_to_code[st.session_state.header_language_selector]

# Choices stored as translated labels (Ja/Nein, selection mode, ...) must follow
# a language switch instead of silently resetting - see language_state.py.
def _follow_language_switch() -> None:
    """Translate stored widget labels once when the UI language has changed since the last run (idempotent)."""
    current = st.session_state.get("ui_language", "de")
    previous = st.session_state.get("_choice_state_language", current)
    if previous != current:
        translate_choice_state(st.session_state, previous, current)
    st.session_state["_choice_state_language"] = current


_follow_language_switch()

# Design tokens, chart palettes and the CSS live in ui_theme.py (they are pure
# presentation data); the names are re-exported here for existing callers.
from ui_theme import (  # noqa: E402,F401
    THEME_TOKENS,
    CHART_PALETTES_LIGHT,
    CHART_PALETTES_DARK,
    _chart_palettes,
    _inject_design_system_css,
)


_inject_design_system_css()

# ==========================================
# 2. SESSION STATE INITIALIZATION
# ==========================================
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

init_session_state()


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


# ==========================================
# 4. MAIN UI COMPONENTS
# ==========================================
# Im Abschnitt # 4. MAIN UI COMPONENTS die render_sidebar anpassen:

def _render_header_language_switcher() -> None:
    """
    Render the de/en/fr language selectbox in the main header row (top
    right, next to the title - see main()) instead of inside the
    collapsible sidebar it used to live in. Implements docs/UX-
    OPTIMIERUNGEN-README.md's Hauptpunkt 5: Streamlit's sidebar starts
    collapsed behind a small arrow on mobile (confirmed, documented
    Streamlit-forum behavior), but the language choice is the very first
    decision a new visitor makes - it must never be hidden behind that
    arrow. The light/dark theme toggle deliberately stays in the sidebar
    (lower priority per that same doc entry - NN/g: users treat theme as a
    system-wide setting, not an urgent one to hunt for).

    Reuses `_language_option_to_code` (built once near the top of this
    file for the early "apply the new language in THIS SAME rerun" fix -
    see that block's own comment) as the reverse lookup for this widget's
    options, rather than rebuilding an equivalent label->code dict here.
    """
    selected_language = st.selectbox(
        t("sidebar.language"),
        options=list(_language_option_to_code.keys()),
        index=["de", "en", "fr"].index(st.session_state.get("ui_language", "de")),
        key="header_language_selector",
        help=t("sidebar.language_help"),
        label_visibility="collapsed",
    )
    st.session_state.ui_language = _language_option_to_code[selected_language]


def _sidebar_has_content() -> bool:
    """
    True if the sidebar has anything to show at all. Since the course-list
    uploads moved into the main area (see _render_upload_section()), the
    sidebar only still hosts the optional theme switcher and, when
    settings.EXPORT_SECTION_PLACEMENT == "sidebar", the export section.
    """
    return bool(settings.SHOW_THEME_SWITCHER or settings.EXPORT_SECTION_PLACEMENT == "sidebar")


def render_sidebar() -> None:
    """
    Renders the sidebar - but only if it has anything left to show (see
    _sidebar_has_content()); otherwise it is hidden entirely so visitors are
    not pointed at an empty panel. Pilot feedback moved the uploads out of
    here into the main area (see _render_upload_section() and docs/KONZEPT-
    pilot-feedback-ueberarbeitung.md, F1/F8).

    Remaining content, top to bottom: the appearance toggle (only with
    settings.SHOW_THEME_SWITCHER) and - only when settings.
    EXPORT_SECTION_PLACEMENT == "sidebar" (the default "main" renders the
    export as its own card in main()) - the export section.

    Side effects on st.session_state: ui_theme (from the appearance toggle).
    """
    if not _sidebar_has_content():
        st.markdown(
            """
            <style>
            [data-testid="stSidebar"],
            [data-testid="stSidebarCollapsedControl"],
            [data-testid="collapsedControl"] { display: none !important; }
            </style>
            """,
            unsafe_allow_html=True,
        )
        return

    with st.sidebar:
        st.header(t("sidebar.header"))

        if settings.SHOW_THEME_SWITCHER:
            with card("sidebar-appearance", t("sidebar.section.appearance")):
                dark_mode = st.toggle(
                    t("sidebar.theme_dark_toggle"),
                    value=st.session_state.get("ui_theme", "light") == "dark",
                    key="sidebar_theme_toggle",
                    help=t("sidebar.theme_help"),
                )
                st.session_state.ui_theme = "dark" if dark_mode else "light"

        # "main" (default) moves this whole section out of the sidebar
        # into its own visible card in the main area, right after the
        # result tabs - see main()'s "export-section" card and docs/UX-
        # OPTIMIERUNGEN-README.md Hauptpunkt 6. Only rendered here at all
        # when settings.EXPORT_SECTION_PLACEMENT == "sidebar" (the app's
        # original placement, kept for pilot comparison).
        if settings.EXPORT_SECTION_PLACEMENT == "sidebar" and st.session_state.processed_modules:
            st.divider()
            modules_for_export = st.session_state.get("selected_modules") or []
            render_export_section(modules_for_export)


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
            raw_df[col] = raw_df[col].astype(str)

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
                # other module-derived table in this file (Dashboard/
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

# ==========================================
# 5. MAIN APPLICATION CONTROLLER
# ==========================================
def _guided_flow_step_statuses(has_file: bool, has_selection: bool) -> list[tuple[str, str]]:
    """
    (translated label, status) pairs for the four conceptual stages of the
    whole upload-to-export flow - "1 Datei hochladen" -> "2 Module wählen"
    -> "3 Plan prüfen" -> "4 Exportieren" - where `status` is one of "done"/
    "current"/"upcoming". This is the data behind the compact step-progress
    indicator (see _render_step_progress_indicator(), settings.
    SHOW_STEP_PROGRESS_INDICATOR, and docs/UX-OPTIMIERUNGEN-README.md's
    Hauptpunkt 4).

    Takes the two flags as plain booleans rather than reading
    st.session_state directly - `has_selection` in particular can only be
    known once render_guided_planning() has returned THIS rerun (it lives
    inside a tab further down main()'s script), so computing it from
    session_state at this function's own call site would hit the exact
    same "derived value read before whatever updates it has run this
    rerun" staleness this file's ui_theme/ui_language early-bootstrap code
    already documents and works around elsewhere. Pure booleans sidestep it
    entirely (the caller simply passes the freshly-known value) and make
    this trivially unit-testable without a real Streamlit session - see
    tests/test_app_helpers.py.

    Export has no "done" state of its own (nothing records that a download
    was clicked) and is not locked behind a confirmation: as soon as
    something is selected, reviewing the plan and exporting it are both
    open ("current") at the same time.
    """
    labels = (
        t("app.step_progress.upload"),
        t("app.step_progress.select"),
        t("app.step_progress.review"),
        t("app.step_progress.export"),
    )
    if not has_file:
        statuses = ("current", "upcoming", "upcoming", "upcoming")
    elif not has_selection:
        statuses = ("done", "current", "upcoming", "upcoming")
    else:
        statuses = ("done", "done", "current", "current")
    return list(zip(labels, statuses))


def _render_step_progress_indicator(slot: Any, has_file: bool, has_selection: bool) -> None:
    """
    Fill `slot` (an `st.empty()` placeholder, reserved near the top of the
    page, right under the Quickstart card - see main()) with the compact,
    named step-progress indicator ("1 Datei hochladen -> 2 Module wählen ->
    3 Plan prüfen -> 4 Exportieren") - lets a student see at a glance where
    they are in the overall upload-to-export flow, per NN/g "Progress
    Indicators" guidance (named steps, not a bare percentage) and
    docs/UX-OPTIMIERUNGEN-README.md's Hauptpunkt 4.

    Called from main() AFTER render_guided_planning() has returned (so
    `has_selection` reflects THIS rerun, not the previous one - see
    _guided_flow_step_statuses()'s docstring), but the placeholder's own
    position in the page stays wherever `st.empty()` originally reserved
    it, i.e. near the top - the standard Streamlit pattern for "show this
    early, fill it with data that's only known later in the same run".

    Deliberately ADDITIVE, not a restructuring of the existing guided-
    planning/tabs flow (see that doc entry's own status note on what
    remains open): a student can still freely jump between tabs exactly as
    before - nothing here gates navigation, this is purely an always-
    visible orientation aid. Reuses badge() for the done/current pills
    (same "never color alone" principle as elsewhere in this app - each
    pill's own text already says "✓"/"▶", color only reinforces it); an
    upcoming step is shown as plain muted text, no pill, so the single
    current step still stands out at a glance.
    """
    pieces = []
    for label, status in _guided_flow_step_statuses(has_file, has_selection):
        if status == "done":
            pieces.append(badge(f"✓ {label}", kind="success"))
        elif status == "current":
            pieces.append(badge(f"▶ {label}", kind="info"))
        else:
            pieces.append(f'<span style="color: var(--zp-text-muted);">{label}</span>')
    slot.markdown(" &nbsp;→&nbsp; ".join(pieces), unsafe_allow_html=True)


def _keep_main_tab() -> None:
    """
    on_change callback of the main tab strip. Its only job is to exist: with a
    callback Streamlit tracks the active tab in st.session_state["main_tabs"],
    which is what lets _go_to_export_tab() switch tabs from a button. All tab
    contents are still computed on every run.
    """


def _main_tab_specs() -> list[tuple[str, str]]:
    """
    (key, translated label) pairs for every currently-visible top-level tab,
    in display order - "raw" is included only when settings.
    SHOW_RAW_DATA_TAB is true (see that flag's docstring in src/settings.py).
    Split out from main() so this inclusion/exclusion logic is unit-testable
    without a real Streamlit session (see tests/test_app_helpers.py) - the
    keys themselves are internal, stable identifiers (not shown anywhere),
    used by main() to look back up the right st.tabs() context manager for
    each tab regardless of whether "raw" ended up in the list at all.
    """
    specs = [
        ("guided", t("app.tab.guided")),
        ("dashboard", t("app.tab.dashboard")),
        ("timetable", t("app.tab.timetable")),
        ("conflicts", t("app.tab.conflicts")),
    ]
    if settings.EXPORT_SECTION_PLACEMENT == "main":
        # Own tab right after the review tabs: the payoff of the whole flow
        # must be visible in the tab strip, not hidden below tab content.
        specs.append(("export", t("app.tab.export")))
    if settings.SHOW_RAW_DATA_TAB:
        specs.append(("raw", t("app.tab.raw")))
    return specs


def main() -> None:
    """
    Main application loop - Streamlit calls this (via the __main__ guard
    below) once per script rerun, i.e. on every user interaction. Assembles
    the whole page: sidebar, title, and the main tabs (see
    _main_tab_specs() - "Rohdaten" is optional, toggled by
    settings.SHOW_RAW_DATA_TAB), wiring the guided-planning tab's returned
    selection into the other tabs so they all stay consistent within a
    single rerun.

    Tab order/dependency: render_guided_planning() must run first (inside
    tab_guided) because its return value - the student's current selection -
    is what the dashboard/timetable/conflicts tabs render; `selected_modules`
    is assigned from that call's return value before any other tab reads it.
    Dashboard and conflicts additionally receive st.session_state.
    processed_modules (the full unfiltered dataset) so they can show
    "impact across everything on offer" alongside "impact on your
    selection" (see render_dashboard/render_conflict_analysis docstrings).
    """
    _follow_language_switch()  # no-op unless the language changed (top-level call is skipped under AppTest)
    # Ensure backend modules are loaded before rendering the app
    if not MODULES_AVAILABLE:
        st.stop()

    # Fixed, always-visible feedback tab (see docstring) - rendered once
    # here rather than per-tab so it stays on screen regardless of which of
    # the five st.tabs() below is active.
    if settings.SHOW_SURVEY_WIDGET:
        _render_survey_widget()
    if settings.SHOW_FEEDBACK_WIDGET:
        _render_feedback_widget()

    # Render Sidebar (hidden entirely when it has nothing left to show)
    render_sidebar()

    # Language switch sits top-right next to the title, not in the sidebar
    # (see _render_header_language_switcher()'s docstring and docs/UX-
    # OPTIMIERUNGEN-README.md Hauptpunkt 5) - always visible regardless of
    # the sidebar's collapsed/expanded state. `vertical_alignment="center"`
    # keeps the (visually short, label-collapsed) selectbox centered next
    # to the much taller title/subtitle column instead of stuck to its top.
    if settings.SHOW_LANGUAGE_SWITCHER:
        header_col_title, header_col_lang = st.columns([5, 1], vertical_alignment="center")
    else:
        header_col_title = st.container()
    with header_col_title:
        st.title(t("app.title"))
        st.markdown(t("app.subtitle"))
    if settings.SHOW_LANGUAGE_SWITCHER:
        with header_col_lang:
            _render_header_language_switcher()

    # "Schritt 1: Kursliste hochladen" - a prominent card right under the
    # title (pilot feedback: the uploader used to hide in the sidebar). Runs
    # BEFORE the quickstart expander below, which reads processed_modules to
    # decide whether to start collapsed.
    _render_upload_section()

    # An st.expander (not card()) specifically so every visitor can collapse
    # this themselves once they've read it, instead of it permanently taking
    # up space - "Ein-/Ausblenden" requested directly, not just a settings.py
    # toggle. settings.QUICKSTART_DEFAULT_EXPANDED only picks the state a
    # brand-new session starts in (see that flag's docstring); st.expander is
    # already themed for both light/dark (see _inject_design_system_css()).
    # Expanded for a brand-new visitor, but folds itself away once a file is
    # loaded - from then on it is only in the way. Visitors can still open
    # it any time; settings.QUICKSTART_DEFAULT_EXPANDED only decides the
    # state before the first upload.
    quickstart_open = settings.QUICKSTART_DEFAULT_EXPANDED and not st.session_state.get("processed_modules")
    with st.expander(t('app.quickstart_title'), expanded=quickstart_open):
        st.markdown(t("app.purpose_short"))
        st.markdown(t("app.quickstart_text"))
        if settings.SHOW_EXTENDED_QUICKSTART:
            st.caption(t("app.quickstart_meta"))
            st.caption(t("app.quickstart_disclaimer"))
        _help_popover(t("app.purpose_text") + "\n\n" + t("app.quickstart_requirements"))

    # Reserved here (near the top, right under the Quickstart card) but
    # only FILLED further down, once render_guided_planning() has run and
    # `selected_modules` reflects this rerun - see _render_step_progress_
    # indicator()'s docstring for why st.empty() (not a direct render call
    # here) is required to avoid a one-rerun-stale "Module wählen" status.
    step_progress_slot = st.empty() if settings.SHOW_STEP_PROGRESS_INDICATOR else None

    # Create UI Tabs for a cleaner application state.
    # Explicit `key=` for the same reason as the sidebar file uploaders'
    # (see the comment there): without it, this widget's auto-generated
    # identity isn't guaranteed stable once ANOTHER widget elsewhere in the
    # same rerun uses a dynamically changing key. Reproduced live: clicking
    # "Alle auswählen" in guided planning (which bumps its data_editor's key
    # and calls st.rerun(), see _select_all_controls()) left the tab strip's
    # own aria-selected state working correctly on every later click, but
    # the actual visible panel silently froze on "Geführte Planung" no
    # matter which tab was clicked afterwards - an explicit key fixes this
    # the same way it fixed the uploader.
    #
    # The number of tabs is not fixed - settings.SHOW_RAW_DATA_TAB can drop
    # "Rohdaten" entirely (see _main_tab_specs()) - so tabs are looked up by
    # key from a dict rather than unpacked positionally into named variables.
    tab_specs = _main_tab_specs()
    tabs = st.tabs([label for _, label in tab_specs], key="main_tabs", on_change=_keep_main_tab)
    tabs_by_key = dict(zip((key for key, _ in tab_specs), tabs))

    with tabs_by_key["guided"]:
        # This call also writes its result to st.session_state.selected_modules
        # (see render_guided_planning's docstring); the local variable here is
        # what feeds the remaining tabs within this same script run.
        selected_modules = render_guided_planning(st.session_state.processed_modules)

    if step_progress_slot is not None:
        _render_step_progress_indicator(
            step_progress_slot,
            has_file=bool(st.session_state.processed_modules),
            has_selection=bool(selected_modules),
        )

    # Render Content in Tabs
    with tabs_by_key["dashboard"]:
        render_dashboard(selected_modules)

    # Always call render_timetable() itself (rather than branching around it
    # like the dashboard/conflicts tabs don't), so its st.subheader() at the
    # top of the function always renders - see render_timetable()'s own
    # early-return docstring note. A prior version special-cased the "no
    # selection yet" state here with a bare st.info() call BEFORE ever
    # reaching render_timetable(), which skipped that subheader entirely -
    # a real, reported bug ("Wochenplan" was the only one of the four main
    # tabs with no visible title when nothing was selected yet).
    with tabs_by_key["timetable"]:
        render_timetable(selected_modules)

    with tabs_by_key["conflicts"]:
        if selected_modules:
            # Recompute conflicts here (rather than reusing
            # st.session_state.conflicts, which was computed against the full
            # upload in handle_file_upload) since this needs conflicts
            # specifically within the student's current selection.
            selected_conflicts = find_time_conflicts(selected_modules)
            render_conflict_analysis(selected_conflicts, selected_modules, st.session_state.processed_modules)
        else:
            render_conflict_analysis([], selected_modules, st.session_state.processed_modules)

    # Export tab (settings.EXPORT_SECTION_PLACEMENT == "main"): recap of the
    # selection + downloads. With "sidebar" the same section lives in the
    # sidebar instead (render_sidebar()) and no tab exists.
    if "export" in tabs_by_key:
        with tabs_by_key["export"]:
            if st.session_state.processed_modules:
                render_export_section(selected_modules)
            else:
                st.subheader(t("export.subheader"))
                st.info(t("export.no_file"))

    if "raw" in tabs_by_key:
        with tabs_by_key["raw"]:
            render_raw_data()

# ==========================================
# ENTRY POINT
# ==========================================
if __name__ == "__main__":
    main()