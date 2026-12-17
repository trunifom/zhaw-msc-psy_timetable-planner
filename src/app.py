"""
ZHAW MSc Psychology - Timetable Planner (entry point)
Author: HealthData CodeArchitect
Description: Streamlit GUI focusing on UX, robust error handling and
separation of concerns.

Architecture / role of this file:
    This is the thin entry point of the presentation layer. It owns what must
    run once per script execution - page configuration, the theme/language
    bootstrap, the CSS injection, the sidebar, the header and main()'s tab
    layout - and delegates everything else to the modules below, which hold
    the Streamlit widgets and the (UI-specific) display logic. Business rules
    (parsing, validation, conflict detection) live in the backend modules.

    Backend (no Streamlit):
      - models.py       domain model (ZHAWModule) and its validation rules
      - data_loader.py  turns an uploaded dataframe into validated ZHAWModule objects
      - scheduler.py    find_time_conflicts() (pairwise overlap detection)
      - course_logic.py title parsing, grouping into courses/modules, week figures
      - export.py       Excel/ICS payloads;  plan_document.py / pdf_writer.py  the PDF summary

    UI building blocks (low to high):
      - ui_text.py (t()/c()), i18n.py, ui_theme.py (tokens, palettes, CSS),
        ui_components.py (card, badge, feedback widget), table_styles.py,
        ui_labels.py, group_logic.py, filters.py, selection_widgets.py,
        absence.py, charts.py, conflict_summary.py, app_state.py
    Sections / tabs:
      - upload_section.py, guided_planning.py (+ guided_review.py),
        tab_dashboard.py, tab_timetable.py, tab_conflicts.py,
        export_tab.py, tab_raw_data.py
    No module imports a module that sits above it (tests/test_module_layers.py
    checks this), so each one can be imported and tested on its own.

How to run:
    This file uses flat, non-package imports (`from data_loader import ...`,
    not `from src.data_loader import ...`), so it must be launched with the
    `src/` directory as the working/import root:
        streamlit run src/app.py
    Running it as part of a package (e.g. `python -m src.app`) will break the
    imports above.
"""

from typing import Any

import streamlit as st

from i18n import get_text
from language_state import translate_choice_state
from logging_setup import get_logger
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
# One module-owned logger via logging_setup.get_logger(): its handler is
# guarded, so re-running this script - which Streamlit does on every single
# user interaction - never registers a second handler and duplicates log lines.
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
logger = get_logger(__name__)

# Backend modules are imported defensively: if any of them fail to import
# (e.g. a missing dependency, or the app being started from the wrong working
# directory so the flat imports above don't resolve), we don't want a raw
# Python traceback - we want a friendly Streamlit error and a controlled
# st.stop() later in main(). MODULES_AVAILABLE is checked there.
try:
    # Importing the backend modules is what matters here (an ImportError is turned
    # into the friendly message below); the names themselves are used by the
    # ui modules that own them, not by this file.
    import data_loader  # noqa: F401
    import export  # noqa: F401
    import models  # noqa: F401
    import plan_document  # noqa: F401
    import scheduler  # noqa: F401
    from scheduler import find_time_conflicts
    from app_state import _context_theme_type, _resolve_default_theme, init_session_state
    from export_tab import render_export_section
    from guided_planning import render_guided_planning
    from tab_conflicts import render_conflict_analysis
    from tab_dashboard import render_dashboard
    from tab_raw_data import render_raw_data
    from tab_timetable import render_timetable
    from ui_components import (
        _help_popover,
        _render_feedback_widget,
        _render_survey_widget,
        badge,
        card,
    )
    from ui_text import t
    from ui_theme import _inject_design_system_css
    from upload_section import _render_upload_section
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
    st.stop()  # nothing below can work without the modules; main() keeps its own guard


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

# Design tokens, chart palettes and the CSS live in ui_theme.py (pure presentation data).
_inject_design_system_css()

init_session_state()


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

def _run_with_crash_hint() -> None:
    """
    Run main(); if it crashes, tell the student in plain words what to do
    before Streamlit shows its own (on Community Cloud: redacted) error box.
    The exception is re-raised unchanged, so it still reaches the server log
    and AppTest. st.stop()/st.rerun() raise BaseException subclasses and are
    not caught here.
    """
    try:
        main()
    except Exception:
        logger.exception("Unhandled error while rendering the app.")
        if settings.SHOW_FEEDBACK_WIDGET:
            st.error(t("app.crash_hint"))
        else:
            st.error(t("app.crash_hint_email", email=settings.FEEDBACK_EMAIL))
        raise


# ==========================================
# ENTRY POINT
# ==========================================
if __name__ == "__main__":
    _run_with_crash_hint()