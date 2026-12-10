"""
ZHAW MSc Psychology - Timetable Planner (guided-planning filters)
Description: Session-state keys, counters, reset logic and the removable
"chips" of the module/course filters of the guided-planning tab.

The text filter uses a versioned widget key so that "reset all filters" can
actually clear it (a widget cannot be written to after it was created in the
same run). Split out of app.py (2026-12).
"""

from typing import Any, List

import streamlit as st

from course_logic import _module_group_key, _split_course_variant
from ui_text import t

# Every Schritt-2 filter widget's own session_state key, in the order they
# appear on screen - the single source of truth for "what counts as an
# active filter" and "what does resetting all filters mean", used by both
# _active_filter_count() and _reset_all_filters() below so the two can never
# drift apart (e.g. a new filter widget added to one but not the other).
# `filter_zusatzmodule_mode` is a radio (not a multiselect/text_input like
# the rest) - handled separately in both functions since "active" for it
# means "not the first/default option", not "non-empty".
_MULTI_VALUE_FILTER_KEYS = (
    "filter_modul_nr",
    "filter_kurs_nr",
    "filter_base_search",
    "filter_module_types",
    "filter_weekdays",
    "filter_lecturers",
)


_TEXT_FILTER_KEY = "filter_search"


_RADIO_FILTER_KEY = "filter_zusatzmodule_mode"


# A counter suffixed onto the free-text search box's actual widget `key=`
# (see _text_filter_widget_key()) - everything else in this file keeps using
# the plain, stable `_TEXT_FILTER_KEY` string as its LOGICAL identifier
# (translation lookups, chip identity), so this counter only needs to be
# read at the two places that touch the widget's real session_state key:
# instantiating it and clearing it. See _text_filter_widget_key()'s
# docstring for why plain session_state.pop() alone isn't reliable for this
# one specific widget.
_TEXT_FILTER_VERSION_KEY = "filter_search_version"


def _text_filter_widget_key() -> str:
    """
    The free-text search box's ACTUAL `st.text_input(key=...)` for this
    render - `f"{_TEXT_FILTER_KEY}_{version}"` - instead of the bare,
    unversioned `_TEXT_FILTER_KEY` string every other filter widget in this
    file uses directly as its own stable key.

    Why this one widget needs it and the others don't: `_reset_all_filters()`
    and the per-chip "✕" handler (`_render_active_filter_chips()`) both
    reset a filter by popping its session_state entry and letting the widget
    re-render with no stored value - the standard, Streamlit-documented
    pattern, and it works fine for every `st.multiselect`/`st.radio` filter
    here, which commit their value to the backend immediately on every
    click. `st.text_input` does not: it only commits on blur/Enter, so the
    browser can be holding an "uncommitted" copy of the last-typed text that
    is independent of whatever Streamlit just told it to display. Confirmed
    live with Playwright: clicking "Alle Filter zurücksetzen" DID correctly
    clear the search text for that exact render (the match count/table
    updated correctly, matching every other filter) - but the NEXT,
    completely unrelated widget interaction anywhere on the page (observed
    with the "Prüfungstermine einschliessen" checkbox, nothing to do with
    search) silently resurrected the OLD search text right back into
    session_state, re-narrowing the table with no visible cause. Reported by
    a user as "der Filter wird nicht wirklich gelöscht" together with a
    course that then couldn't be selected - see _dataframe_row_selection()'s
    docstring for how a row set that silently changes between two reruns
    (exactly what this bug does) can discard an in-flight row-selection
    click as a side effect.

    Bumping this counter - instead of just popping session_state - changes
    the widget's own `key=` on the next render, which Streamlit/React treats
    as an entirely new component instance with no prior value to resubmit,
    rather than the same instance silently reasserting its last displayed
    text. The old, now-orphaned versioned key is also explicitly popped
    (see call sites) purely to avoid accumulating stale entries in
    session_state over a long-lived session - not required for correctness.
    """
    return f"{_TEXT_FILTER_KEY}_{st.session_state.get(_TEXT_FILTER_VERSION_KEY, 0)}"


def _active_filter_count() -> int:
    """
    How many Schritt-2 filters currently narrow the course list - shown in
    the filter section's expander label (e.g. "🔍 Filter (3 aktiv)") so a
    student can tell at a glance whether anything is filtering the table
    even while the section is collapsed, and used to decide whether to
    default that expander open or closed (see render_guided_planning()).

    Reads every filter widget's session_state value directly via its own
    `key=`, WITHOUT calling the widget itself - safe to call before those
    widgets are (re-)instantiated later in this same script run, since a
    keyed widget's session_state entry already holds this run's value from
    the very start (the frontend updates it before the script even starts
    running) - the same established pattern this file already uses for the
    sidebar's theme/language toggles (see those comments near the top of
    app.py for the original, more detailed explanation of why this is
    safe and not one rerun behind).
    """
    count = sum(1 for key in _MULTI_VALUE_FILTER_KEYS if st.session_state.get(key))
    if str(st.session_state.get(_text_filter_widget_key(), "")).strip():
        count += 1
    if st.session_state.get(_RADIO_FILTER_KEY, t("guided.filter.zusatzmodule_all")) != t("guided.filter.zusatzmodule_all"):
        count += 1
    return count


def _reset_all_filters() -> None:
    """
    Clear every Schritt-2 filter widget back to its default (empty/"show
    all") value - the "🧹 Alle Filter zurücksetzen" button's handler.

    Must be called BEFORE the filter widgets themselves are instantiated
    in the same script run (standard Streamlit "reset a widget" pattern: a
    widget reads its current value from session_state if its `key` already
    exists there, so removing the key here - before those widget calls run
    further down in this same pass - makes them come back empty
    immediately). Because of that ordering, the button that calls this
    does NOT also need `st.rerun()`: unlike _render_selected_items_removal
    (which runs AFTER the tables it affects and so needs an explicit extra
    rerun to show the change - see that function's docstring for the full
    story of why), this one runs BEFORE the widgets it affects, so the
    change is already visible by the time THIS SAME run finishes - the
    same "one-shot action consumed later in this run" pattern
    _select_all_controls() uses.

    The free-text search box is the one exception: a plain session_state
    pop isn't reliable for it (see _text_filter_widget_key()'s docstring for
    the live-confirmed bug this caused) - bumping its version counter so the
    NEXT render gives it a brand-new widget key, forcing a true remount
    instead of hoping the same widget instance "forgets" its last displayed
    text.
    """
    for key in _MULTI_VALUE_FILTER_KEYS:
        st.session_state.pop(key, None)
    st.session_state.pop(_text_filter_widget_key(), None)
    st.session_state[_TEXT_FILTER_VERSION_KEY] = st.session_state.get(_TEXT_FILTER_VERSION_KEY, 0) + 1
    st.session_state.pop(_RADIO_FILTER_KEY, None)


def _filter_field_label(key: str) -> str:
    """Human-readable label for one filter's session_state key, shared by
    the active-filter "chip" and anywhere else a filter needs to name
    itself generically - reuses each widget's own existing label text (see
    the chip-UX research note at _render_active_filter_chips()'s docstring
    about always naming the filter, not just showing its value, so two
    differently-labelled filters are never confused for each other)."""
    return {
        "filter_modul_nr": t("guided.search.modul_nr"),
        "filter_kurs_nr": t("guided.search.kurs_nr"),
        "filter_base_search": t("guided.search.base"),
        "filter_module_types": t("guided.filter.types"),
        "filter_weekdays": t("guided.filter.weekdays"),
        "filter_lecturers": t("guided.filter.lecturers"),
        _TEXT_FILTER_KEY: t("guided.search.text"),
        _RADIO_FILTER_KEY: t("guided.filter.zusatzmodule"),
    }[key]


def _active_filter_chips() -> list[tuple[str, str, str]]:
    """
    Build one "chip" per currently active filter FIELD (not per individual
    value inside a multiselect - Streamlit's own multiselect widgets
    already render each of their own selected values as a small removable
    chip, see the module-level comment at _render_active_filter_chips()),
    as `(state_key, field_label, display_value)` tuples: e.g.
    `("filter_weekdays", "Nach Wochentag filtern", "Montag, Dienstag")`.

    Every multi-value filter's several values are joined into one string
    for its one chip - showing one chip per VALUE instead (as e.g. an
    e-commerce filter sidebar might) would need Streamlit's own flex-
    wrapping layout, which `st.columns` doesn't provide; one chip per
    FIELD is both layout-friendly and still answers the two questions chip
    UX is meant to answer at a glance: "is this filter active" and "can I
    tell which one without reading its label closely" (yes - the field
    name is always shown, see `_filter_field_label()`, following the
    established UX guidance that a chip must show its filter's title, not
    just its value, so two similar-looking filters are never confused).
    """
    chips: list[tuple[str, str, str]] = []
    for key in _MULTI_VALUE_FILTER_KEYS:
        values = st.session_state.get(key) or []
        if values:
            chips.append((key, _filter_field_label(key), ", ".join(values)))

    search_value = str(st.session_state.get(_text_filter_widget_key(), "")).strip()
    if search_value:
        chips.append((_TEXT_FILTER_KEY, _filter_field_label(_TEXT_FILTER_KEY), search_value))

    zusatz_value = st.session_state.get(_RADIO_FILTER_KEY, t("guided.filter.zusatzmodule_all"))
    if zusatz_value != t("guided.filter.zusatzmodule_all"):
        chips.append((_RADIO_FILTER_KEY, _filter_field_label(_RADIO_FILTER_KEY), zusatz_value))

    return chips


def _render_active_filter_chips() -> None:
    """
    Render one small, individually removable "chip" per currently active
    Schritt-2 filter field (see _active_filter_chips()) - lets a student
    see, and clear, exactly which filters are narrowing the course list
    without opening the "🔍 Filter" expander at all. Common pattern in
    faceted-search UIs (filter chips/"applied filters" row) specifically
    recommended so filters stay visible and individually removable even
    once the filter controls themselves are collapsed/out of view - see
    the chat history's UX research round (Algolia/chip-pattern sources) for
    the full citation list this follows.

    Called from render_guided_planning() right after `guided_step2_card`
    has been cleanly exited (same safe spot `_render_selected_items_
    removal()` already uses) and DOES call `st.rerun()` after removing a
    chip - this one needed an actual live repro to get right, not just
    reasoning by analogy:

    A first version lived BEFORE the filter widgets (like the "🧹 Alle
    Filter zurücksetzen" button) specifically to avoid needing
    `st.rerun()`, on the theory that "runs before what it affects" would
    be enough, same as that reset button. It wasn't. Confirmed live with
    Playwright: clicking a chip's own "✕" DID correctly clear that
    filter - the match count and table below updated correctly in that
    same run - but the clicked chip's OWN button stayed on screen showing
    its stale pre-click label (e.g. "Suche Modul-Nr: ZAS1 ✕") until the
    next unrelated interaction. The reset button avoids this because the
    thing it affects (the expander's label) is a SEPARATE, later widget -
    but a chip's "✕" button needs to affect its OWN already-drawn label,
    and nothing can un-draw a button after Streamlit has already rendered
    it earlier in the very same script pass that discovers it was
    clicked. An explicit `st.rerun()` forces the clean second pass that
    actually drops the now-irrelevant chip. Calling it only AFTER the
    card has been exited (not from the chips' original, earlier position)
    is what makes that rerun safe - see _render_selected_items_removal()'s
    docstring for the full story of what goes wrong otherwise (an
    abandoned card container, not a keyless-widget issue).
    """
    chips = _active_filter_chips()
    if not chips:
        return

    st.caption(t("guided.filter.chips_caption"))
    chips_per_row = 3
    for row_start in range(0, len(chips), chips_per_row):
        row = chips[row_start : row_start + chips_per_row]
        columns = st.columns(len(row))
        for column, (state_key, field_label, display_value) in zip(columns, row):
            with column:
                if st.button(
                    f"{field_label}: {display_value}  ✕",
                    key=f"filter_chip_remove_{state_key}",
                    help=t("guided.filter.chip_remove_help"),
                    width="stretch",
                ):
                    if state_key == _TEXT_FILTER_KEY:
                        # Same remount-instead-of-pop fix as
                        # _reset_all_filters() - see
                        # _text_filter_widget_key()'s docstring for why a
                        # plain pop isn't reliable for this one widget.
                        st.session_state.pop(_text_filter_widget_key(), None)
                        st.session_state[_TEXT_FILTER_VERSION_KEY] = (
                            st.session_state.get(_TEXT_FILTER_VERSION_KEY, 0) + 1
                        )
                    else:
                        st.session_state.pop(state_key, None)
                    st.rerun()


def _hidden_selected_count(all_modules: List[Any], filtered: List[Any], selection_mode: str) -> int:
    """
    How many of the student's already-selected modules/courses/rows are
    currently "hidden" by the active filters - present in the persisted
    selection, but not part of `filtered` (the table as narrowed by this
    run's filters). Purely a transparency hint for the student (see the
    caption this feeds in render_guided_planning()): the selection-
    persistence fix in render_guided_planning() already guarantees these hidden
    selections are NOT lost, but without this hint a student narrowing a
    filter would have no on-screen sign that some selections simply
    scrolled out of view rather than disappearing - which is exactly the
    kind of ambiguity that caused the original "filter deletes my
    selection" bug report to be filed in the first place.

    `selection_mode` is read from the caller as `st.session_state.get(
    "selection_mode", ...)` rather than a function argument tied to that
    widget's return value - this hint is shown BEFORE the mode radio is
    instantiated further down in render_guided_planning(), so reading the
    widget's own session_state key directly (see _active_filter_count()'s
    docstring for why that's safe/up to date) is required, not just
    convenient.
    """
    if selection_mode == t("guided.mode.module"):
        visible_keys = {_module_group_key(m) for m in filtered}
        selected_keys = set(st.session_state.get("selected_module_keys", []))
        return len(selected_keys - visible_keys)

    if selection_mode == t("guided.mode.course"):
        visible_keys = {_split_course_variant(m.modulname)[0] for m in filtered}
        selected_keys = set(st.session_state.get("selected_course_bases", []))
        return len(selected_keys - visible_keys)

    # "row" mode: selected_row_ids holds POSITIONS in all_modules (see
    # modules_with_id further down), not object identity directly - map
    # through all_modules once rather than assuming `filtered` indices.
    visible_ids = {id(m) for m in filtered}
    selected_positions = set(st.session_state.get("selected_row_ids", []))
    return sum(
        1 for idx, module in enumerate(all_modules) if idx in selected_positions and id(module) not in visible_ids
    )
