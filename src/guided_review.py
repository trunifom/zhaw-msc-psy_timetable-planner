"""
ZHAW MSc Psychology - Timetable Planner (guided planning: review step)
Description: What the student sees once modules are chosen: the summary of the
selection, the inline conflict card, the semester preview grid and the list
with the remove buttons.

Split out of app.py (2026-12).
"""

from typing import Any, List

import streamlit as st

from charts import _semester_grid_figure
from conflict_summary import _conflict_pair_line, _conflict_pair_sentences
from course_logic import (
    _count_modules,
    _module_group_key,
    _module_label,
    _split_course_variant,
)
from scheduler import find_time_conflicts
from ui_components import _help_popover
from ui_text import t
from ui_theme import _chart_palettes


def _selection_summary(modules: List[Any]) -> dict[str, int]:
    """
    Plain-language numbers for the "what did I just pick?" confirmation
    (pilot feedback: after step 2 it felt unfinished - "hat es die Module
    jetzt übernommen?"): number of distinct modules, sessions ("Termine"),
    ECTS (counted once per module, from its first row that states them),
    exam sessions, and the number of colliding COURSE PAIRS (not session
    pairs, which would be a confusingly large number).
    """
    ects_by_module: dict[str, float] = {}
    for module in modules:
        key = _module_group_key(module)
        if key not in ects_by_module and getattr(module, "ects", None) is not None:
            ects_by_module[key] = float(module.ects)
    return {
        "modules": _count_modules(modules),
        "sessions": len(modules),
        "ects": sum(ects_by_module.values()),
        "exams": sum(1 for m in modules if getattr(m, "ist_pruefung", False)),
        "conflicts": len(_conflict_pair_sentences(find_time_conflicts(modules))) if modules else 0,
    }


def _render_selection_summary(selected_modules: List[Any]) -> None:
    """
    Visible confirmation under the Schritt-2b selection: a success box with
    the numbers from _selection_summary() (warning style when course pairs
    collide), a short toast whenever the set of selected modules changed,
    and a "Weiter zur Vorschau" link that merely scrolls to Schritt 3 -
    selection itself is live, there is deliberately no OK button holding it
    back (a second "committed" state would only diverge from the live one).
    """
    if not selected_modules:
        st.info(t("guided.summary_none"))
        st.session_state["_last_selection_sig"] = frozenset()
        return

    summary = _selection_summary(selected_modules)
    # The FS27 export has no ECTS column (loader fills 0): "0 ECTS" would be
    # a false statement, so the figure is left out when nothing is known.
    text = t(
        "guided.summary" if summary["ects"] else "guided.summary_no_ects",
        modules=summary["modules"],
        sessions=summary["sessions"],
        ects=f"{summary['ects']:g}",
        exams=summary["exams"],
    )
    if summary["conflicts"]:
        st.warning(text + " · " + t("guided.summary_conflicts", count=summary["conflicts"]))
    else:
        st.success(text)

    signature = frozenset(_module_group_key(m) for m in selected_modules)
    previous = st.session_state.get("_last_selection_sig")
    if previous is not None and previous != signature:
        st.toast(t("guided.toast_updated", modules=summary["modules"]), icon=":material/check_circle:")
    st.session_state["_last_selection_sig"] = signature

    st.markdown(
        f'<a class="zp-next-link" href="#zp-step3-preview">{t("guided.next_to_preview")}</a>',
        unsafe_allow_html=True,
    )


def _render_inline_conflict_card(selected_modules: List[Any]) -> None:
    """
    Conflict status right under the timetable preview (pilot feedback: the
    "Konfliktanalyse" tab was hard to find - "direkt unter dem Stundenplan"
    please). One status line, the three most affected course pairs in plain
    language (same sentences as the Konfliktanalyse tab), and a pointer to
    the tab for the full analysis.
    """
    if not selected_modules:
        return
    conflicts = find_time_conflicts(selected_modules)
    if not conflicts:
        st.success(t("guided.conflicts_inline.none"))
        return
    pairs = _conflict_pair_sentences(conflicts, selected_modules)
    st.error(t("guided.conflicts_inline.found", count=len(pairs)))
    for pair in pairs[:3]:
        st.markdown(_conflict_pair_line(pair))
    if len(pairs) > 3:
        st.caption(t("conflicts.plain_more", count=len(pairs) - 3))
    st.caption(t("guided.conflicts_inline.more"))


def _render_semester_preview_grid(all_modules: List[Any], selected_modules: List[Any]) -> None:
    """
    Render Schritt 3's "preview" section: the semester grid from
    _semester_grid_figure() plus the accompanying caption about rows that
    couldn't be placed (no date). Split out from render_guided_planning()
    only to keep that already-very-long function's final section short.
    """
    st.caption(t("guided.step3_preview_short"))
    _help_popover(t("guided.step3_preview_caption"))
    fig, excluded_undated, excluded_pruefungseinsicht = _semester_grid_figure(
        all_modules, selected_modules, color_sequence=_chart_palettes()["default"]
    )
    if fig is None:
        st.info(t("guided.step3_preview_no_dates"))
        return

    st.plotly_chart(fig, use_container_width=True)
    if excluded_undated:
        st.caption(t("guided.step3_preview_excluded_caption", count=excluded_undated))
    if excluded_pruefungseinsicht:
        st.caption(t("guided.step3_preview_excluded_pruefungseinsicht_caption", count=excluded_pruefungseinsicht))


def _render_selected_items_removal(all_modules: List[Any], selection_mode: str) -> None:
    """
    Render the student's current selection as a removable list (one entry
    per selected module/base-course/session, depending on the active
    `selection_mode`) with a small "✕" button per item, so deselecting one
    thing doesn't require scrolling back up into the big selection table to
    find and uncheck the right row - previously the only feedback below the
    table was a plain count ("Aktuell ausgewählt: N Termine..."), with no
    way to remove a single item short of re-finding it above or using
    "Alle abwählen" (which clears everything).

    Called from render_guided_planning() right AFTER guided_step2_card has
    been cleanly exited (`guided_step2_card.__exit__(None, None, None)`),
    deliberately not from inside it, and deliberately DOES call
    `st.rerun()` after a removal - both on purpose, the second one learned
    the hard way:

    - An earlier version placed this function's call INSIDE the still-open
      guided_step2_card (a `card()` whose `.__enter__()`/`.__exit__()` are
      called manually in this function, not via `with` - see card()'s own
      docstring for why) and called `st.rerun()` from the "✕" button
      handler. `st.rerun()` raises an exception to abort the script early;
      raising it while that manually-managed card was still entered but
      not yet exited meant `.__exit__()` - and the `st.container()` it
      wraps - never ran, abandoning that container mid-`with`. Confirmed
      live with Playwright: this reproduced a historical, already-fixed-
      once bug almost exactly - the main tab strip's own active-tab
      indicator kept updating correctly on every click, but the visible
      panel content silently froze on "Geführte Planung" no matter which
      tab was clicked afterwards. Explicit `key=` on both the tabs and the
      file uploader (the fix applied the first time this bug appeared) did
      NOT prevent it this time, since the actual cause this time was the
      abandoned card container, not a keyless widget.
    - The fix: call this function only after the card housing the
      selection tables has been fully, cleanly exited, so a `st.rerun()`
      from inside its own `with st.expander(...)` block (a REAL `with`
      statement, whose `__exit__` Python guarantees runs even when an
      exception/rerun propagates through it) cannot abandon anything.
      `st.rerun()` is needed here (unlike _select_all_controls()'s buttons)
      because this function renders AFTER the mode-specific tables that
      compute/consume the selection for this run - nothing later in the
      script would otherwise re-read a removal made here, so without an
      explicit rerun the removal wouldn't visibly take effect until the
      student's next unrelated interaction.

    Operates on `all_modules` (not the currently filtered subset) and reads
    the same persisted selection keys ("selected_course_bases" for course
    mode, "selected_row_ids" for row mode - "module" mode uses its own
    separate "selected_module_keys" key, but never reaches this function at
    all, see below) the mode-specific code below reads - so this list, and
    what it removes, stays correct regardless of whatever filter is
    currently narrowing the table.

    Skips "module" mode entirely (see the `if selection_mode ==
    t("guided.mode.module"): return` below) - reported as confusing on its
    own: a standalone "📋 Deine aktuelle Auswahl" list with no visible
    connection to the big selection table above it, so a student had no
    way to tell WHY a given module ended up removable from here. "Module"
    mode already has its own, better home for this - a "✕" button right
    next to EACH module's own "Bestandteile"-expander (see
    render_guided_planning()'s per-module loop), so removal is always
    contextual to the exact module it affects. "Course" and "row" mode
    have no equivalent per-item breakdown section to attach a button to
    (course mode's "Kursdetails" expander lists ALL currently filtered
    base courses as a reference, selected or not - not a "your selection"
    view - so a removal button there would be attached to items that
    might not even be selected), so they keep using this standalone list.
    """
    if selection_mode == t("guided.mode.module"):
        return

    if selection_mode == t("guided.mode.course"):
        state_key = "selected_course_bases"
        groups = {}
        for module in all_modules:
            base, _, _ = _split_course_variant(module.modulname)
            groups.setdefault(base, []).append(module)
        label_for = lambda key: key  # noqa: E731
        valid_keys = [k for k in st.session_state.get(state_key, []) if k in groups]
    else:
        state_key = "selected_row_ids"
        by_id = dict(enumerate(all_modules))
        label_for = lambda key: _module_label(by_id[key]) if key in by_id else str(key)  # noqa: E731
        valid_keys = [idx for idx in st.session_state.get(state_key, []) if idx in by_id]

    if not valid_keys:
        return

    with st.expander(t("guided.selected_list_expander", count=len(valid_keys)), expanded=False):
        for key in sorted(valid_keys, key=lambda k: label_for(k).lower()):
            col_label, col_remove = st.columns([6, 1])
            col_label.markdown(f"- {label_for(key)}")
            if col_remove.button(
                "✕",
                key=f"remove_selected_{state_key}_{key}",
                help=t("guided.remove_selection_help"),
            ):
                remaining = set(st.session_state.get(state_key, [])) - {key}
                st.session_state[state_key] = sorted(remaining)
                st.rerun()
