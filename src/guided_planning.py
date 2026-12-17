"""
ZHAW MSc Psychology - Timetable Planner (guided planning tab)
Description: The guided flow "Abwesenheit angeben -> Module wählen -> Plan
prüfen": render_guided_planning() and its step functions. It returns the
student's selection, which every other tab then works with.

Split out of app.py (2026-12). The step functions only draw widgets and write
the selection into st.session_state; the rules are in group_logic.py,
absence.py and course_logic.py.
"""

from datetime import date
from typing import Any, List, Optional, Tuple

import pandas as pd
import streamlit as st

from course_logic import (
    _blocking_weekday_keys,
    _component_display_label,
    _default_absence_end,
    _is_exam_row,
    _lecturer_names,
    _module_course_family_key,
    _module_group_display,
    _module_group_key,
    _multi_slot_exam_courses,
    _semester_date_bounds,
    _split_course_variant,
    _starts_without_components,
    _truncate_text,
)
from export_tab import _render_export_bridge
from filters import (
    _active_filter_count,
    _hidden_selected_count,
    _render_active_filter_chips,
    _reset_all_filters,
    _text_filter_widget_key,
)
from group_logic import _component_group_dimensions, _component_selected_rows
from guided_review import (
    _render_inline_conflict_card,
    _render_selected_items_removal,
    _render_selection_summary,
    _render_semester_preview_grid,
)
from scheduler import find_time_conflicts
from selection_widgets import (
    _dataframe_row_selection,
    _module_to_row,
    _select_all_controls,
)
from table_styles import _ects_column, _style_status_column
from ui_components import _help_popover, card
from ui_labels import (
    _variant_display_name,
    _weekday_label,
    _weekday_labels_in_order,
    _zusatzmodul_marker,
)
from ui_text import c, t


def _clamp_session_date(key: str, lower: Optional[date], upper: Optional[date]) -> None:
    """Pull the date stored under `key` back into [lower, upper] (a bound of None is open)."""
    value = st.session_state.get(key)
    if not isinstance(value, date):
        return
    if lower is not None and value < lower:
        st.session_state[key] = lower
    elif upper is not None and value > upper:
        st.session_state[key] = upper


def _component_status_badge(
    dims: dict[str, list[str]], chosen_by_dim: dict[str, list[str]], included: bool
) -> str:
    """
    One-line status badge (markdown) of a course component in the module
    card: icon + words, never colour alone. Excluded -> grey; some kind of
    choice still has ALL values (= "my group is not known yet", nothing was
    picked, everything stays in) -> orange; every kind narrowed down -> green
    with the chosen names.
    """
    if not included:
        return ":gray-badge[" + t("guided.status_excluded") + "]"
    if any(len(chosen_by_dim[dim]) == len(values) for dim, values in dims.items()):
        return ":orange-badge[" + t("guided.status_group_open") + "]"
    names = _truncate_text(
        ", ".join(_variant_display_name(v) for dim in dims for v in chosen_by_dim[dim]), 60
    )
    return ":green-badge[" + t("guided.status_group_set", groups=names) + "]"


def _has_undistinguished_parallel_offerings(items: List[Any]) -> bool:
    """
    True if `items` (rows already collapsed to a single _module_variant_label
    - i.e. auto-included as "mandatory" in render_guided_planning's "module"
    mode) actually contains 2+ rows at the exact same date/time/module/course
    that only differ by dozierende (lecturer).

    Real ZHAW exports sometimes offer several parallel half-class/group
    deliveries of the same session without encoding that as a "/Gruppe A"
    style suffix in the title at all - only the lecturer name differs (a
    live check against the real Bachelor catalog found this in ~47% of its
    same-slot multi-lecturer cases, vs. ~7% for the Master catalog). Because
    _split_course_variant() has nothing to parse in the title in that case,
    such rows all normalize to the same "STANDARD" variant and get silently
    bundled together as if they were one mandatory session, rather than the
    "choose one" UI a labeled variant would get.

    This does NOT attempt to resolve or deduplicate that ambiguity (the
    source data gives no reliable way to - the real export's own banner
    text says group assignment is only published later, e.g. via Eventoweb/
    myZHAW) - it only detects it, so the caller can surface a hint instead
    of silently going on as if nothing were ambiguous.

    `_weekday_label()` is included in the signature alongside `datum`
    (rather than relying on `datum` alone) so that two rows which both
    happen to lack a parsed date (e.g. both went through the "kept without
    a date" retry in data_loader.py) aren't mistaken for the same slot just
    because `None == None` - they still need to plausibly fall on the same
    day to count as "parallel", mirroring the same-occurrence rule
    `_same_occurrence_context()`/`scheduler._same_occurrence()` already use
    elsewhere in this app.
    """
    seen_signatures: set[tuple] = set()
    for item in items:
        signature = (
            getattr(item, "datum", None),
            _weekday_label(item),
            item.startzeit,
            item.endzeit,
            str(getattr(item, "modul_nr", "") or ""),
            str(getattr(item, "kurs_nr", "") or ""),
            str(getattr(item, "modulname", "") or ""),
        )
        if signature in seen_signatures:
            return True
        seen_signatures.add(signature)
    return False


def _render_guided_absence_step(all_modules: List[Any]) -> None:
    """Step 1 card of the guided planning: blocked weekdays, absence period and single absent dates."""
    semester_start, semester_end = _semester_date_bounds(all_modules)
    absence_period_valid = True

    with card("guided-step1", t("guided.step1").strip("*")):
        if semester_start and semester_end:
            st.caption(
                t(
                    "guided.semester_range",
                    start=semester_start.strftime("%d.%m.%Y"),
                    end=semester_end.strftime("%d.%m.%Y"),
                )
            )

        # Order matters here: blocked weekdays/half-days is asked FIRST
        # because it's the question most students actually have an answer
        # to (a recurring "never Wednesday afternoon" pattern), followed by
        # the less common absence period, and finally individual absent
        # dates last (the rarest case) - see guided.q.* help texts for
        # concrete examples of each.
        has_blocked_days = st.radio(
            t("guided.q.blocked_days"),
            options=[t("guided.no"), t("guided.yes")],
            horizontal=True,
            key="q_blocked_days",
            help=t("guided.q.blocked_days_help"),
        )

        blocked_days = []
        blocked_day_halfdays: dict[str, str] = {}
        if has_blocked_days == t("guided.yes"):
            blocked_days = st.multiselect(
                t("guided.blocked_days"),
                options=_blocking_weekday_keys(),
                format_func=lambda day_key: t(f"weekday.{day_key}"),
                key="blocked_days",
            )

            if blocked_days:
                # One independent half-day choice PER selected weekday (a
                # fictional example: Monday whole day, Wednesday afternoon
                # only, Friday morning only - all active at once), not one
                # shared choice applied to every selected weekday. A small
                # editable table (one row per weekday) with a per-row
                # dropdown is the natural fit for this - Streamlit's
                # SelectboxColumn already supports per-row option lists.
                ordered_selected_days = [d for d in _blocking_weekday_keys() if d in blocked_days]
                # The table's starting values ("seed") are fixed while the
                # same weekdays are blocked in the same language. Seeding it
                # from its own last result on every rerun (as before
                # 2026-12-17) changed the editor's data after each edit;
                # Streamlit then rebuilt the widget on the next rerun and
                # dropped an edit made in that moment - changing a half day
                # twice in a row (morning, then afternoon) kept the first
                # choice. The seed is rebuilt only when the weekday set or
                # the language changes (the editor gets a fresh key then
                # anyway, see below) and dropped whenever the table is hidden.
                editor_key = f"blocked_day_halfday_editor_{'_'.join(ordered_selected_days)}"
                seed_id = (tuple(ordered_selected_days), st.session_state.get("ui_language", "de"))
                seed = st.session_state.get("blocked_day_halfday_seed")
                prev_halfdays = st.session_state.get("absence_blocked_day_halfdays", {}) or {}
                pending_edits = (st.session_state.get(editor_key) or {}).get("edited_rows")
                # Also re-seed when the editor holds no edits but the stored
                # choice differs from the seed: the widget state is gone then
                # (e.g. hidden and shown again), and the stored choice wins.
                stale = bool(seed) and not pending_edits and any(
                    prev_halfdays.get(d, t("guided.full_day")) != v for d, v in seed["values"].items()
                )
                if not seed or seed.get("id") != seed_id or stale:
                    seed = {
                        "id": seed_id,
                        "values": {d: prev_halfdays.get(d, t("guided.full_day")) for d in ordered_selected_days},
                    }
                    st.session_state.blocked_day_halfday_seed = seed
                halfday_rows = [
                    {
                        c("weekday"): t(f"weekday.{day_key}"),
                        c("period"): seed["values"][day_key],
                    }
                    for day_key in ordered_selected_days
                ]
                edited_halfdays = st.data_editor(
                    pd.DataFrame(halfday_rows),
                    hide_index=True,
                    width="stretch",
                    disabled=[c("weekday")],
                    column_config={
                        c("period"): st.column_config.SelectboxColumn(
                            c("period"),
                            options=[t("guided.full_day"), t("guided.morning"), t("guided.afternoon")],
                        )
                    },
                    # Keyed by the actual set+order of blocked weekdays, not a
                    # fixed string - a `st.data_editor` with a CONSTANT key
                    # tracks edits by row POSITION, not by which weekday that
                    # row actually represents. Without this, adding/removing
                    # a blocked weekday (which changes `ordered_selected_
                    # days`'s length/order) would keep the editor's existing
                    # per-position edits attached to whatever weekday now
                    # happens to sit at that same position, rather than
                    # re-seeding a fresh table from `halfday_rows` - the same
                    # class of bug already fixed elsewhere in this file via a
                    # versioned key (see _text_filter_widget_key() and
                    # _select_all_controls()). The weekday keys themselves are
                    # a small, fixed, already-validated set (see
                    # _blocking_weekday_keys()), so joining them directly
                    # into the key string is safe.
                    key=editor_key,
                )
                # Row order is preserved by data_editor (no sorting/
                # reordering happens), so zipping back against
                # ordered_selected_days is safe.
                blocked_day_halfdays = dict(zip(ordered_selected_days, edited_halfdays[c("period")].tolist()))

        if not blocked_day_halfdays:  # table hidden: its widget state is gone, so is its seed
            st.session_state.pop("blocked_day_halfday_seed", None)

        st.session_state.absence_blocked_enabled = has_blocked_days == t("guided.yes")
        st.session_state.absence_blocked_days_values = blocked_days
        st.session_state.absence_blocked_day_halfdays = blocked_day_halfdays

        has_absence_period = st.radio(
            t("guided.q.absence_period"),
            options=[t("guided.no"), t("guided.yes")],
            horizontal=True,
            key="q_absence_period",
            help=t("guided.q.absence_period_help"),
        )

        absence_start = None
        absence_end = None
        if has_absence_period == t("guided.yes"):
            if "absence_start_prev" not in st.session_state:
                st.session_state.absence_start_prev = None

            if semester_start and "absence_start" not in st.session_state:
                st.session_state.absence_start = semester_start

            # The remembered dates may come from a previous file (another
            # semester): a date outside the CURRENT bounds would make the
            # date_input raise instead of rendering.
            _clamp_session_date("absence_start", semester_start, semester_end)

            current_start = st.session_state.get("absence_start") or semester_start or date.today()
            if "absence_end" not in st.session_state:
                st.session_state.absence_end = _default_absence_end(current_start, semester_end)

            col1, col2 = st.columns(2)
            with col1:
                absence_start = st.date_input(
                    t("guided.absence_from"),
                    key="absence_start",
                    min_value=semester_start,
                    max_value=semester_end,
                )

            # Auto-advance the "to" date whenever the student picks a new
            # "from" date that would otherwise leave an invalid/stale range
            # (end <= start). "absence_start_prev" tracks the previously
            # seen start date across reruns so this only re-defaults the end
            # date on an actual change of the start date, not on every
            # rerun - otherwise a manually chosen end date further in the
            # future would keep getting silently overwritten back to
            # start+1 day on each script rerun.
            previous_start = st.session_state.get("absence_start_prev")
            current_end = st.session_state.get("absence_end")
            if previous_start != absence_start and (current_end is None or current_end <= absence_start):
                st.session_state.absence_end = _default_absence_end(absence_start, semester_end)
            st.session_state.absence_start_prev = absence_start

            _clamp_session_date("absence_end", absence_start or semester_start, semester_end)

            with col2:
                absence_end = st.date_input(
                    t("guided.absence_to"),
                    key="absence_end",
                    min_value=absence_start or semester_start,
                    max_value=semester_end,
                )

            if absence_start and absence_end and absence_start > absence_end:
                st.error(t("guided.absence_invalid_order"))
                absence_period_valid = False

            if semester_start and semester_end and absence_start and absence_end:
                if absence_start < semester_start or absence_end > semester_end:
                    st.error(
                        t(
                            "guided.absence_out_of_range",
                            start=semester_start.strftime("%d.%m.%Y"),
                            end=semester_end.strftime("%d.%m.%Y"),
                        )
                    )
                    absence_period_valid = False

        st.session_state.absence_period_enabled = has_absence_period == t("guided.yes")
        # Only persist the period if it actually passed both checks above
        # (valid order, inside the semester bounds) - this used to compute
        # `absence_period_valid` and show an st.error() for an invalid
        # range, but then stored the bad `absence_start`/`absence_end`
        # values anyway, so every downstream consumer of these two keys
        # (the dashboard/conflicts absence-risk warnings, the timetable's
        # blocked-day overlay context - see _absence_settings()'s
        # docstring) would silently compute against a backwards or
        # out-of-semester date range instead of being told "no valid
        # period is currently set". Storing None here instead means those
        # consumers' existing `settings["period_start"] and settings[
        # "period_end"]` truthiness checks correctly treat an invalid,
        # not-yet-corrected range the same as "nothing entered yet".
        if absence_period_valid:
            st.session_state.absence_period_start = absence_start
            st.session_state.absence_period_end = absence_end
        else:
            st.session_state.absence_period_start = None
            st.session_state.absence_period_end = None

        has_absent_dates = st.radio(
            t("guided.q.absent_dates"),
            options=[t("guided.no"), t("guided.yes")],
            horizontal=True,
            key="q_absent_dates",
            help=t("guided.q.absent_dates_help"),
        )

        absent_dates = []
        if has_absent_dates == t("guided.yes"):
            available_dates = sorted(
                {m.datum for m in all_modules if getattr(m, "datum", None) is not None}
            )
            if available_dates:
                absent_dates = st.multiselect(
                    t("guided.absent_dates_select"),
                    options=available_dates,
                    format_func=lambda d: d.strftime("%d.%m.%Y"),
                    key="absent_dates",
                )
            else:
                st.caption(t("guided.no_dates_found"))

        st.session_state.absence_dates_enabled = has_absent_dates == t("guided.yes")
        st.session_state.absence_dates_values = absent_dates


def _render_module_selection(
    all_modules: List[Any],
    filtered_with_ids: List[Tuple[int, Any]],
    include_exams: bool,
    guided_step2_card: Any,
) -> List[Any]:
    """Selection mode "module": module table plus per-module component choices. Returns the selected rows.

    `guided_step2_card` is exited here before `st.rerun()` from the remove button (see below).
    """
    # "module" mode, part A: build one row per module-group (see
    # _module_group_key - prefers Modul-Nr, falls back to base title) in
    # a checkbox table, so the student first picks *which modules*
    # they're taking before drilling into per-component variant choices
    # further below.
    #
    # Two groupings are built here on purpose: `grouped_modules` (table
    # rows, filtered subset only - what the student currently sees and
    # can click) and `grouped_modules_all` (every module, unfiltered -
    # used below to resolve the FULL set of rows for an already-selected
    # module even while a filter currently hides it). Without the
    # second one, narrowing a filter (typing a search term, ticking a
    # weekday) would silently drop any previously selected module that
    # the new filter no longer shows, because the selection used to be
    # rebuilt purely from the filtered table every rerun - a real,
    # reported bug ("Filterwahl führt zur Löschung").
    grouped_modules: dict[str, list[Any]] = {}
    for _, module in filtered_with_ids:
        key = _module_group_key(module)
        grouped_modules.setdefault(key, []).append(module)

    grouped_modules_all: dict[str, list[Any]] = {}
    for module in all_modules:
        key = _module_group_key(module)
        grouped_modules_all.setdefault(key, []).append(module)

    module_version, module_forced_selection = _select_all_controls("module_selector", sorted(grouped_modules.keys()))

    module_rows = []
    module_row_keys: list[str] = []
    for key, items in sorted(grouped_modules.items(), key=lambda pair: _module_group_display(pair[0], pair[1]).lower()):
        courses = sorted({str(getattr(m, "kurs_nr", "") or "") for m in items if getattr(m, "kurs_nr", None)})
        exam_count = sum(1 for m in items if getattr(m, "ist_pruefung", False))
        dates = sorted({m.datum for m in items if getattr(m, "datum", None) is not None})
        first_date = dates[0].strftime("%Y-%m-%d") if dates else ""
        last_date = dates[-1].strftime("%Y-%m-%d") if dates else ""
        date_range = f"{first_date} - {last_date}" if first_date and last_date else ""
        label = _module_group_display(key, items)
        # No 🎓 prefix here anymore (used to be the data_editor-compatible
        # substitute for row coloring, see _style_source_rows) - the
        # "Quelle" column below is now always filled with an unambiguous
        # "BSc"/"MSc" value, so a second marker on this column was
        # reported as confusing/redundant rather than helpful.
        module_rows.append(
            {
                c("module_group"): label,
                c("module_key"): key,
                c("courses"): len(courses),
                # Codes of ALL courses of the module: a module row used to
                # look like it IS its first course ("A11 - A11-1 ..."), so
                # testers believed A11-2 ... A11-7 were missing.
                c("course_list"): ", ".join(courses) or "–",
                c("rows"): len(items),
                c("exam_dates"): exam_count,
                c("period"): date_range,
                # A module group is expected to come from exactly one
                # source list (main vs. Zusatzmodule) - real ZHAW
                # Bachelor/Master Modul-Nr namespaces were verified to
                # not collide (zero overlap across the full real BSc/MSc
                # catalogs) - so the first row's flag represents the
                # whole group.
                c("source"): _zusatzmodul_marker(items[0]),
            }
        )
        module_row_keys.append(key)

    st.caption(t("guided.module_table_hint"))
    module_df = pd.DataFrame(module_rows)
    module_desired_keys = (
        set(module_forced_selection)
        if module_forced_selection is not None
        else set(st.session_state.get("selected_module_keys", []))
    )
    show_source_column = bool(st.session_state.get("processed_modules_zusatz"))
    checked_now = _dataframe_row_selection(
        module_df,
        module_row_keys,
        module_desired_keys,
        df_key=f"module_group_selector_df_{module_version}",
        hide_index=True,
        width="stretch",
        # "Modul-Key" is an internal identifier (e.g. "BASIS::einfül...")
        # and "Quelle" is always "MSc" without a Zusatz upload - both
        # only add noise for a student.
        column_order=[
            column
            for column in module_df.columns
            if column != c("module_key") and (show_source_column or column != c("source"))
        ],
    )

    # Merge rather than overwrite: a key that isn't currently visible in
    # this table (filtered out) keeps whatever selection state it had
    # before - only the keys actually shown just now are authoritative
    # from `checked_now`. See the comment at `grouped_modules_all`
    # above for why this matters.
    selected_keys_prev_all = set(st.session_state.get("selected_module_keys", []))
    selected_keys = (selected_keys_prev_all - set(grouped_modules.keys())) | checked_now
    st.session_state.selected_module_keys = sorted(selected_keys)

    selected_modules = []
    selected_by_module_key: dict[str, list[Any]] = {}
    module_status_rows = []

    st.markdown(t("guided.module_components_heading"))

    # "module" mode, part B: for every module the student checked above,
    # resolve its internal structure into "mandatory" vs. "choice"
    # course components:
    #   - Exams are pulled out separately (exam_items) and only added
    #     back in if the "include_exams" checkbox is on - they're never
    #     part of the mandatory/choice resolution below.
    #   - The remaining (non-exam) rows are grouped into "families" by
    #     _module_course_family_key() - roughly "one lecture", "one
    #     seminar", etc. within the module.
    #   - Within each family, rows are further grouped by
    #     _module_variant_label() (the "/Gruppe A" style suffix parsed
    #     by _split_course_variant). If a family has exactly ONE
    #     distinct variant label, there is nothing to choose - it's
    #     auto-included as "mandatory" (this also covers the common case
    #     of a component with no group/run suffix at all, which
    #     normalizes to the single label "STANDARD"). If a family has
    #     TWO OR MORE distinct variant labels (e.g. "GRUPPE A" vs.
    #     "GRUPPE B"), that's genuinely a choice the student must make -
    #     these are mutually exclusive alternative deliveries of the
    #     same component, not separate things to attend simultaneously -
    #     so a selectbox is rendered and nothing is added until the
    #     student actively picks one ("not selected" leaves it as an
    #     open_choices count, surfaced in the step-5 status table below).
    # Resolved from `grouped_modules_all` (every module, not the
    # currently filtered/visible subset) so a module that's selected but
    # momentarily hidden by a filter still gets its full set of rows
    # resolved into `selected_modules` below - see the comment at
    # `grouped_modules_all`'s definition above.
    #
    # excluded_components tracks which single-variant ("mandatory")
    # family components the student has opted OUT of (see the checkbox
    # inside the loop below) - initialized once here from session_state
    # and mutated in place across every module this loop iterates over,
    # then written back once after the loop so one module's checkbox
    # click can't accidentally clobber another module's exclusions
    # within the same rerun.
    excluded_components = set(st.session_state.get("excluded_module_components", []))
    # Modules whose "start unchecked" default was already applied. Only
    # modules that are still selected are remembered, so deselecting and
    # re-selecting a module starts from the default again.
    defaults_applied = set(st.session_state.get("module_defaults_applied", [])) & selected_keys
    for key, items in sorted(grouped_modules_all.items(), key=lambda pair: _module_group_display(pair[0], pair[1]).lower()):
        if key not in selected_keys:
            continue

        label = _module_group_display(key, items)
        non_exam_items = [m for m in items if not _is_exam_row(m)]
        exam_items = [m for m in items if _is_exam_row(m)]

        families: dict[str, list[Any]] = {}
        for module in non_exam_items:
            fam_key = _module_course_family_key(module)
            families.setdefault(fam_key, []).append(module)

        starts_empty = _starts_without_components(len(families))
        if key not in defaults_applied:
            defaults_applied.add(key)
            if starts_empty:
                excluded_components.update(f"{key}::{fam_key}" for fam_key in families)

        module_selected = []
        open_choices = 0
        ambiguous_parallel_components: list[str] = []
        undecided_group_components: list[str] = []

        # Remove-this-module button sits right next to its own expander
        # (not in a separate, unrelated "Deine aktuelle Auswahl" list
        # further down, as an earlier version did) - reported as
        # confusing precisely because it was disconnected from the
        # module it would remove. Clicking it must take effect
        # immediately without the module's own now-stale expander
        # content rendering below it in the same pass, which needs
        # `guided_step2_card` cleanly exited before `st.rerun()` - see
        # _render_selected_items_removal()'s docstring for the full
        # story of why an `st.rerun()` from inside a still-open,
        # manually-managed card() corrupts the next render (the exact
        # bug this reuses the fix for, just triggered from a different,
        # deeper call site this time).
        expander_col, remove_col = st.columns([8, 1])
        with remove_col:
            st.write("")  # vertical spacer so the button aligns with the expander header, not its own top
            if st.button(
                "✕",
                key=f"remove_module_{key}",
                help=t("guided.remove_selection_help"),
            ):
                remaining = set(st.session_state.get("selected_module_keys", [])) - {key}
                st.session_state.selected_module_keys = sorted(remaining)
                # Also drop any per-component exclusions recorded for
                # THIS module (keys are namespaced "<module key>::
                # <family key>", see excluded_components above) - they'd
                # otherwise sit around unused until the exact same
                # module/family-key combination is selected again, which
                # is harmless but needless clutter.
                remaining_exclusions = {
                    k for k in st.session_state.get("excluded_module_components", [])
                    if not k.startswith(f"{key}::")
                }
                st.session_state.excluded_module_components = sorted(remaining_exclusions)
                guided_step2_card.__exit__(None, None, None)
                st.rerun()

        with expander_col, st.expander(t("guided.module_components_expander", module=label), expanded=starts_empty):
            # One uniform pattern for EVERY component (pilot feedback:
            # A11-1/-2 showed a group multiselect while A11-3/-4 showed a
            # checkbox - same concept, two different widgets, chosen only
            # by how the source data happens to be structured): each
            # component gets the same "include" checkbox; if it ALSO has
            # several groups, the group choice appears underneath as a
            # refinement, not as a replacement.
            st.caption(
                t("guided.components_intro_pick" if starts_empty else "guided.components_intro", count=len(families))
            )
            fam_state: dict[str, tuple[bool, dict[str, list[str]]]] = {}
            fam_dims = {fk: _component_group_dimensions(fi) for fk, fi in families.items()}
            # Components that need a decision first, then the mandatory
            # ones: the student works through a short "to decide" list
            # instead of scanning every component for a group field.
            ordered_families = sorted(families.items(), key=lambda pair: (not fam_dims[pair[0]], pair[0]))
            n_choice = sum(1 for d in fam_dims.values() if d)
            last_section = None
            for fam_key, fam_items in ordered_families:
                exclusion_key = f"{key}::{fam_key}"
                dims = fam_dims[fam_key]
                section = "choice" if dims else "mandatory"
                if section != last_section and n_choice and n_choice < len(families):
                    st.markdown(
                        t("guided.components_choose_heading", count=n_choice)
                        if dims
                        else t(
                            "guided.components_plain_heading" if starts_empty else "guided.components_mandatory_heading",
                            count=len(families) - n_choice,
                        )
                    )
                last_section = section
                # Default is included (opt-out, not opt-in): the common
                # case of a module with one lecture/seminar component
                # keeps working with zero extra clicks. Exclusions are
                # tracked per (module key, family key) in
                # excluded_module_components so they persist across
                # reruns and don't collide across modules.
                is_included = st.checkbox(
                    t("guided.include_component_checkbox_named", family=_component_display_label(fam_key, fam_items)),
                    value=exclusion_key not in excluded_components,
                    key=f"include_component_{exclusion_key}",
                    help=t("guided.include_component_help"),
                )
                if is_included:
                    excluded_components.discard(exclusion_key)
                else:
                    excluded_components.add(exclusion_key)

                # One selector per KIND of choice (Gruppe, Halbklasse,
                # Durchführung ...): A11-4 has Halbklasse AND a
                # Supervisionsgruppe, EF12-1 a Durchführung AND a Gruppe
                # inside it - merging them into one list made no sense.
                # Rows without a group part (and "Ganzklasse") are common
                # to everybody and never filtered.
                chosen_by_dim: dict[str, list[str]] = {}
                if dims:
                    # Status badge sits above the choice but is only known
                    # after the widgets ran: placeholder filled below.
                    status_slot = st.empty()
                    # 2+ values: the student may or may not know their
                    # group yet - so ALL start selected and the student
                    # narrows down once they know theirs. Sessions of
                    # the same course never count as conflicts with each
                    # other (see scheduler.find_time_conflicts), only
                    # against OTHER courses. Rendered (disabled) even
                    # while the component is excluded: a widget that is
                    # not rendered loses its stored value, which would
                    # silently reset a group choice the moment the
                    # student re-includes it.
                    _indent, group_col = st.columns([1, 14])
                    with group_col:
                        for dim, dim_values in dims.items():
                            dim_label_key = {
                                "HALBKLASSE": "guided.variant_select_label_halbklasse",
                                "TEILKLASSE": "guided.variant_select_label_teilklasse",
                                "DURCHFÜHRUNG": "guided.variant_select_label_durchfuehrung",
                            }.get(dim, "guided.variant_select_label")
                            # Pills instead of a multiselect: all options
                            # visible at once, one tap each, no chip
                            # overflow with 8 groups. Nothing tapped =
                            # "group not known yet" = ALL groups stay in
                            # (same state as the former "all preselected"),
                            # so tapping ONE pill is all it takes to choose.
                            picked = list(
                                st.pills(
                                    t(dim_label_key),
                                    options=dim_values,
                                    selection_mode="multi",
                                    default=None,
                                    format_func=_variant_display_name,
                                    # single kind: key unchanged from before
                                    key=f"variant_multi::{key}::{fam_key}" + ("" if len(dims) == 1 else f"::{dim}"),
                                    help=t(
                                        {
                                            "HALBKLASSE": "guided.variant_help_halbklasse",
                                            "TEILKLASSE": "guided.variant_help_teilklasse",
                                            "DURCHFÜHRUNG": "guided.variant_help_durchfuehrung",
                                        }.get(dim, "guided.variant_select_help")
                                    ),
                                    disabled=not is_included,
                                )
                                or []
                            )
                            chosen_by_dim[dim] = picked or list(dim_values)
                    status_slot.markdown(_component_status_badge(dims, chosen_by_dim, is_included))
                fam_state[fam_key] = (is_included, chosen_by_dim)

                component_rows = _component_selected_rows(fam_items, is_included, chosen_by_dim)
                module_selected.extend(component_rows)

                if is_included and not dims and _has_undistinguished_parallel_offerings(fam_items):
                    # Several genuinely parallel offerings (e.g. half-
                    # classes) that the source data only tells apart by
                    # lecturer, not by a "/Gruppe A" title suffix - we
                    # can't know which one the student is in, so this is
                    # only flagged, not changed.
                    ambiguous_parallel_components.append(fam_key)
                if is_included and dims:
                    if any(not chosen_by_dim[dim] for dim in dims):
                        open_choices += 1
                    elif any(len(chosen_by_dim[dim]) == len(values) for dim, values in dims.items()):
                        undecided_group_components.append(fam_key)
                elif not is_included and not dims:
                    st.markdown(_component_status_badge({}, {}, False))

            selected_exam_rows: list[Any] = []
            if include_exams:
                # An exam follows its course: dropped when the course is
                # excluded or the exam belongs to a group the student did
                # not pick (FS27 EF11-1: "Durchführung 1 / Prüfung").
                for exam_row in exam_items:
                    included, chosen_for_exam = fam_state.get(_module_course_family_key(exam_row), (True, {}))
                    if _component_selected_rows([exam_row], included, chosen_for_exam):
                        module_selected.append(exam_row)
                        selected_exam_rows.append(exam_row)

            if not any(included for included, _ in fam_state.values()):
                # Nothing attended yet: say so right where the decision is
                # made, and keep the module "open" in the status table.
                open_choices += 1
                st.warning(t("guided.no_component_selected"))

            st.caption(
                t(
                    "guided.module_caption",
                    exams=len(selected_exam_rows) if include_exams else len(exam_items),
                    open=len(set(undecided_group_components)),
                )
            )
            multi_slot_exams = _multi_slot_exam_courses(selected_exam_rows)
            if include_exams and multi_slot_exams:
                st.caption(t("guided.exam_slots_hint", courses=", ".join(multi_slot_exams)))
            if undecided_group_components:
                st.caption(
                    t(
                        "guided.groups_undecided_hint",
                        components=", ".join(sorted(set(undecided_group_components))),
                    )
                )
            if ambiguous_parallel_components:
                st.caption(
                    "⚠ " + t(
                        "guided.parallel_groups_hint",
                        components=", ".join(sorted(set(ambiguous_parallel_components))),
                    )
                )

        selected_by_module_key[key] = module_selected
        selected_modules.extend(module_selected)
        module_status_rows.append(
            {
                c("module_group"): label,
                c("open_choice_components"): open_choices,
                c("selected_rows"): len(module_selected),
                c("status"): t("guided.status.incomplete") if open_choices > 0 else t("guided.status.complete"),
            }
        )

    # Persist every include/exclude checkbox click from the loop above in
    # one write, after the loop - see the comment where excluded_
    # components was initialized for why this is done once here rather
    # than inside the loop.
    st.session_state.excluded_module_components = sorted(excluded_components)
    st.session_state.module_defaults_applied = sorted(defaults_applied)

    # Deduplicate selected modules by object identity. A single row can
    # end up added to `selected_modules` more than once here because the
    # per-module loop above extends it once per module-group iteration -
    # if the same underlying row object were ever reachable from two
    # different module groups (e.g. an edge case in the grouping), this
    # collapses it back to one entry. seen_ids uses id() rather than
    # value equality for the same reason as elsewhere in this function
    # (see the "modules_with_id" comment above): value-equal-but-
    # distinct rows must NOT be collapsed into each other.
    unique_selected = []
    seen_ids = set()
    for module in selected_modules:
        mid = id(module)
        if mid in seen_ids:
            continue
        seen_ids.add(mid)
        unique_selected.append(module)
    selected_modules = unique_selected

    # Enrich module status with conflict information: run the real
    # scheduler.find_time_conflicts() over the final selection (not the
    # local _calculate_* overlap helpers - this reuses the same
    # conflict definition the Conflicts tab uses) and back-annotate each
    # module's status row with how many of ITS OWN selected rows
    # participate in at least one conflict. matching_key re-derives
    # which grouped_modules_all key a status row belongs to by comparing
    # display labels (module_status_rows only stored the display label,
    # not the key itself, when it was built above) so we can look up
    # that module's selected rows in selected_by_module_key. Uses
    # `grouped_modules_all`, not the filtered `grouped_modules`, since a
    # selected-but-currently-filtered-out module still has a status row
    # here (see the comment at `grouped_modules_all`'s definition).
    selected_conflicts = find_time_conflicts(selected_modules)
    conflict_module_ids = {id(left) for left, _ in selected_conflicts} | {id(right) for _, right in selected_conflicts}
    for row in module_status_rows:
        matching_key = None
        for key, items in grouped_modules_all.items():
            if _module_group_display(key, items) == row[c("module_group")]:
                matching_key = key
                break
        module_conflicts = 0
        if matching_key is not None:
            module_conflicts = sum(1 for m in selected_by_module_key.get(matching_key, []) if id(m) in conflict_module_ids)

        row[c("conflict_rows")] = module_conflicts
        if module_conflicts > 0 and row[c("status")] == t("guided.status.complete"):
            row[c("status")] = t("guided.status.complete_conflicts")
        elif module_conflicts > 0 and row[c("status")] == t("guided.status.incomplete"):
            row[c("status")] = t("guided.status.incomplete_conflicts")

    if module_status_rows:
        st.markdown(t("guided.module_status_heading"))
        # "Vollständig"/"Unvollständig" is about open EITHER/OR choices
        # only (see the open_choices logic above) - completely
        # independent of how many rows ended up selected. Without this
        # caption, a module showing "0" selected rows next to
        # "Vollständig" reads as contradictory (a real user report) even
        # though it's working as designed - e.g. an exam-only module
        # with "Prüfungen einschliessen" unchecked has nothing left to
        # choose (hence complete) and legitimately contributes zero rows.
        _help_popover(t("guided.module_status_caption"))
        status_tones = {
            t("guided.status.complete"): "success",
            t("guided.status.incomplete"): "warning",
            t("guided.status.complete_conflicts"): "warning",
            t("guided.status.incomplete_conflicts"): "danger",
        }
        st.dataframe(
            _style_status_column(pd.DataFrame(module_status_rows), c("status"), status_tones),
            hide_index=True,
            width="stretch",
            column_config={
                c("open_choice_components"): st.column_config.NumberColumn(
                    c("open_choice_components"), help=t("guided.module_status.open_choice_help")
                ),
                c("selected_rows"): st.column_config.NumberColumn(
                    c("selected_rows"), help=t("guided.module_status.selected_rows_help")
                ),
            },
        )
    return selected_modules


def _render_course_selection(
    filtered_with_ids: List[Tuple[int, Any]],
    modules_with_id: List[Tuple[int, Any]],
    include_exams: bool,
) -> List[Any]:
    """Selection mode "course": one table row per course (all its groups). Returns the selected rows."""
    # "course" mode: coarser-grained than "module" mode - groups purely
    # by the base course title from _split_course_variant() (ignoring
    # Modul-Nr/Kurs-Nr structure entirely) and selects/deselects ALL
    # rows of a base course at once, including every group/run variant.
    # There is no mandatory-vs-choice component resolution here - that
    # nuance only exists in "module" mode; this mode is meant for
    # students who just want "give me everything under this course
    # name" without picking between parallel group offerings.
    # Same "two groupings" split as "module" mode above: `grouped` is the
    # filtered/visible subset shown in the table, `grouped_all` is every
    # module, used below to resolve the full row set for an
    # already-selected base course even while a filter currently hides
    # it - see the comment at "module" mode's `grouped_modules_all`.
    grouped: dict[str, list[tuple[int, Any, str, bool]]] = {}
    for module_id, module in filtered_with_ids:
        base, variant, _ = _split_course_variant(module.modulname)
        is_exam = _is_exam_row(module)
        grouped.setdefault(base, []).append((module_id, module, variant, is_exam))

    grouped_all: dict[str, list[tuple[int, Any, str, bool]]] = {}
    for module_id, module in modules_with_id:
        base, variant, _ = _split_course_variant(module.modulname)
        is_exam = _is_exam_row(module)
        grouped_all.setdefault(base, []).append((module_id, module, variant, is_exam))

    course_version, course_forced_selection = _select_all_controls("course_selector", sorted(grouped.keys()))

    group_rows = []
    group_row_keys: list[str] = []
    for base, items in sorted(grouped.items(), key=lambda item: item[0].lower()):
        dates = sorted({it[1].datum for it in items if getattr(it[1], "datum", None) is not None})
        variants = sorted({it[2] for it in items if it[2]})
        exam_count = sum(1 for it in items if it[3])
        first_date = dates[0].strftime("%Y-%m-%d") if dates else ""
        last_date = dates[-1].strftime("%Y-%m-%d") if dates else ""
        date_range = f"{first_date} - {last_date}" if first_date and last_date else ""

        group_rows.append(
            {
                c("base_course"): base,
                c("rows"): len(items),
                c("variants_count"): len(variants),
                c("exam_dates"): exam_count,
                c("period"): date_range,
                c("source"): _zusatzmodul_marker(items[0][1]),
            }
        )
        group_row_keys.append(base)

    df_groups = pd.DataFrame(group_rows)
    # See the identical comment at the "module" mode table above - same
    # underlying cause (native row selection instead of a
    # data_editor/CheckboxColumn), same reasoning.
    course_desired_keys = (
        set(course_forced_selection)
        if course_forced_selection is not None
        else set(st.session_state.get("selected_course_bases", []))
    )
    checked_now = _dataframe_row_selection(
        df_groups,
        group_row_keys,
        course_desired_keys,
        df_key=f"course_group_selector_df_{course_version}",
        hide_index=True,
        width="stretch",
        column_order=[
            column
            for column in df_groups.columns
            if bool(st.session_state.get("processed_modules_zusatz")) or column != c("source")
        ],
    )

    # Merge rather than overwrite (see "module" mode's identical fix):
    # a base course not currently visible in this table keeps whatever
    # selection state it had before.
    selected_bases_prev_all = set(st.session_state.get("selected_course_bases", []))
    selected_bases = (selected_bases_prev_all - set(grouped.keys())) | checked_now
    st.session_state.selected_course_bases = sorted(selected_bases)

    selected_modules = []
    for base, items in grouped_all.items():
        if base not in selected_bases:
            continue
        for _, module, _, is_exam in items:
            if (not include_exams) and is_exam:
                continue
            selected_modules.append(module)

    with st.expander(t("guided.course_details_expander")):
        for base, items in sorted(grouped.items(), key=lambda item: item[0].lower()):
            variant_labels = sorted({it[2] if it[2] else "STANDARD" for it in items})
            exam_count = sum(1 for it in items if it[3])
            st.markdown(f"**{base}**")
            st.caption(t("guided.course_details_caption", variants=", ".join(variant_labels), exams=exam_count))
    return selected_modules


def _render_row_selection(
    filtered_with_ids: List[Tuple[int, Any]],
    modules_with_id: List[Tuple[int, Any]],
    include_exams: bool,
) -> List[Any]:
    """Selection mode "row": every single schedule row is selectable. Returns the selected rows."""
    # "row" mode: the finest-grained option - every individual filtered
    # schedule row is natively selectable (see _dataframe_row_selection),
    # no grouping/variant logic at all. `module_id` (the row's position
    # in the master all_modules list, from filtered_with_ids) is stashed
    # in the table itself (c("id") column) purely so the selection can
    # be mapped back to module objects below via `selected_ids`/
    # `modules_with_id`.
    included_ids = [
        module_id
        for module_id, module in filtered_with_ids
        if include_exams or not _is_exam_row(module)
    ]
    row_version, row_forced_selection = _select_all_controls("row_selector", included_ids)

    # Persisted across reruns/filter changes under its own key (position-
    # based `module_id`, stable for the lifetime of `all_modules` - see
    # "module"/"course" mode's identical `grouped_modules_all`/`grouped_all`
    # comments above for why a filtered-out selection must not be lost).
    selected_row_ids_prev_all = set(st.session_state.get("selected_row_ids", []))

    rows = []
    row_ids_in_order: list[int] = []
    excluded_exam_rows = 0
    for module_id, module in filtered_with_ids:
        if (not include_exams) and _is_exam_row(module):
            excluded_exam_rows += 1
            continue
        rows.append(_module_to_row(module, module_id))
        row_ids_in_order.append(module_id)

    if excluded_exam_rows:
        st.caption(t("guided.exams_hidden_caption", count=excluded_exam_rows))

    df_choice = pd.DataFrame(rows)
    row_desired_ids = set(row_forced_selection) if row_forced_selection is not None else selected_row_ids_prev_all
    checked_now = _dataframe_row_selection(
        df_choice,
        row_ids_in_order,
        row_desired_ids,
        df_key=f"course_selector_df_{row_version}",
        hide_index=True,
        width="stretch",
        column_config={
            # Explicit typed columns instead of leaving these as plain
            # text: consistent locale-aware formatting, right-alignment
            # for the numeric column, and a narrower default width than
            # a free-text column would get (this table gets wide fast
            # with 12+ columns, so every column that doesn't need full
            # text width helps keep it scannable without horizontal
            # scrolling).
            c("date"): st.column_config.DateColumn(c("date"), format="DD.MM.YYYY", width="small"),
            c("start"): st.column_config.TimeColumn(c("start"), format="HH:mm", width="small"),
            c("end"): st.column_config.TimeColumn(c("end"), format="HH:mm", width="small"),
            c("ects"): _ects_column(df_choice),
        },
    )

    # Merge rather than overwrite (see "module"/"course" mode's identical
    # fix above): a row not currently visible in this table keeps
    # whatever selection state it had before.
    visible_ids = set(idx for idx, _ in filtered_with_ids)
    selected_ids = (selected_row_ids_prev_all - visible_ids) | checked_now
    st.session_state.selected_row_ids = sorted(selected_ids)
    selected_modules = [m for idx, m in modules_with_id if idx in selected_ids]
    return selected_modules


def render_guided_planning(all_modules: List[Any]) -> List[Any]:
    """
    Guided, German-first course planning assistant with dynamic questions.
    This is the main interactive tab where a student narrows the full
    uploaded schedule (`all_modules`) down to their actual course selection.
    Returns the final selected module list, which the caller also stores in
    st.session_state.selected_modules (this function has that side effect
    itself, right before returning) so it drives the other tabs (dashboard,
    timetable, conflicts, export) on subsequent reruns.

    Overall flow (rendered top-to-bottom; only Schritt 1/2/3 are numbered
    in the UI - see the "guided.step*" i18n keys - the selection-mode
    widgets and the module component/status sections in between are
    unnumbered subsections of Schritt 2, not separate numbered steps):
      Schritt 1 - Absence rules: three yes/no questions (period / individual
        dates / recurring blocked weekdays) that populate the
        st.session_state.absence_* keys read by _absence_settings()
        elsewhere. These rules don't filter what's selectable here; they
        drive the absence-risk warnings shown in the dashboard/conflicts
        tabs and the blocked-day overlay in the timetable chart.
      Schritt 2 - Search/filter widgets: free-text and structured filters
        (Modul-Nr, Kurs-Nr, keyword, module type, weekday, lecturer) that
        narrow `all_modules` down to a working set `filtered` before any
        selection UI is shown - this keeps large catalogs manageable.
        Immediately below the filters, the student picks one of three
        granularities for making their selection (radio "selection_mode"):
          - "module" mode: select whole modules (grouped by Modul-Nr /
            base title via _module_group_key), then, per selected module,
            resolve mandatory vs. choice course components (see the
            variant-family logic below - this is the most complex path).
            A single-variant ("mandatory") component additionally gets its
            own include/exclude checkbox, so a module listing several
            differently-named, individually optional components (e.g.
            "A11-1 Sucht"/"A11-4 Onlineberatung", where only some are
            actually required - not a "/Gruppe A"-style either/or choice)
            can have the unneeded ones excluded without deselecting the
            whole module (see excluded_module_components). Two unnumbered
            subsections follow only in this mode: a
            per-module component breakdown expander
            ("module_components_heading"), then a status table
            summarizing completeness (any open mandatory choices?) and
            conflicts per module ("module_status_heading").
          - "course" mode: select whole base courses (grouped by
            _split_course_variant's base title), including all their
            variants at once - coarser-grained than "module" mode.
          - "row" mode: select individual schedule rows directly via a
            checkbox data_editor - the finest-grained, most manual option.
      Schritt 3 - Timetable preview: a read-only weekly/semester overview
        (_render_semester_preview_grid()) showing the student's current
        selection in color against every other offered course in light
        grey, so they can sanity-check the shape of their plan before
        moving on to the dashboard/conflicts/export tabs.

    Because Streamlit reruns this whole function on every widget
    interaction, all cross-rerun choices (selected keys, filter values) are
    read from / written back to st.session_state via widget `key=` bindings
    or explicit session_state assignments, so the UI stays consistent across
    reruns rather than resetting.
    """
    st.subheader(t("guided.subheader"))

    if not all_modules:
        st.info(t("guided.no_data"))
        return []

    st.markdown(t("guided.intro"))

    _render_guided_absence_step(all_modules)

    # Schritt 2 (search/filter) and the former Schritt 3 (make a selection)
    # are one merged card/section now - a student searches for courses and
    # picks them in the same place, instead of two separate numbered steps
    # that used to feel disconnected. Manual __enter__()/__exit__() (the
    # same trick this function already used for the old, now-merged step3
    # card) rather than `with card(...):`, since this now spans the filter
    # widgets, the "no matches" early
    # return, AND the large three-way selection-mode branch further down -
    # reindenting all of that under one `with` would be pure, risky
    # mechanical churn for no behavioral benefit. The card's title is
    # static (no longer embeds the match count - that count is only known
    # after the filters below have run, i.e. after the header would
    # already have been drawn) and is shown as a caption instead, right
    # after the filters.
    guided_step2_card = card("guided-step2", t("guided.step2_title").strip("*"))
    guided_step2_card.__enter__()

    # The filter widgets live inside a collapsible expander (not directly in
    # the card) for two reasons: (1) eight filter widgets shown permanently,
    # unconditionally, was reported as overwhelming for a non-technical
    # first-time user who just wants to browse the full course list: (2) an
    # expander whose label already shows HOW MANY filters are active, and
    # whose `expanded=` default is driven by that same count, means a
    # student arriving with no filters set sees a clean, collapsed section
    # ("🔍 Filter" ... nothing more), while a student who actually has
    # filters set (e.g. returning after a rerun triggered by something else
    # entirely, like checking a course box) always finds it already open -
    # never surprised by filters silently collapsing out of view. See
    # _active_filter_count()'s docstring for why reading each widget's
    # session_state directly here (before the widgets below are
    # instantiated this same run) is safe and not one rerun behind.
    active_filter_count = _active_filter_count()
    if active_filter_count:
        # Deliberately rendered BEFORE (not inside) the expander below, and
        # BEFORE `expander_label`/`expanded=` are computed from
        # `active_filter_count` - a first version of this button lived
        # INSIDE the expander and reset the filters correctly, but the
        # expander's own label/open-state had already been computed (and
        # handed to `st.expander(...)`) earlier in that same script run, so
        # clicking "reset" left the label stuck on "(1 aktiv)" for one
        # extra rerun, caught live with Playwright. Resetting the count
        # variable itself right after calling _reset_all_filters() (not
        # just the underlying session_state) is what makes the label/
        # `expanded=` below correct in THIS SAME run - the same "runs
        # before what it affects, so no `st.rerun()` needed" reasoning as
        # _reset_all_filters()'s own docstring, just one step earlier.
        if st.button(t("guided.filter.reset_all"), key="reset_all_filters_btn"):
            _reset_all_filters()
            active_filter_count = 0

    expander_label = (
        t("guided.filter.expander_label_active", count=active_filter_count)
        if active_filter_count
        else t("guided.filter.expander_label")
    )
    with st.expander(expander_label, expanded=active_filter_count > 0):
        # Modul-Nr/Kurs-Nr/Basiskurs used to be free-text search boxes
        # matched by substring - a single typo (e.g. "APK10" instead of
        # "AKP-10") silently produced zero results with no feedback on why,
        # since the filter has no way to tell "typo" apart from "genuinely
        # no match". Converted to st.multiselect, populated only with
        # values that actually exist in the uploaded data: typing still
        # narrows the dropdown (Streamlit's built-in autocomplete), but the
        # student can only ever pick a real value, so a typo is caught
        # immediately (nothing to select) instead of silently returning an
        # empty table later.
        modul_nr_options = sorted({str(getattr(m, "modul_nr", "") or "") for m in all_modules if getattr(m, "modul_nr", None)})
        selected_modul_nrs = st.multiselect(
            t("guided.search.modul_nr"),
            options=modul_nr_options,
            key="filter_modul_nr",
            placeholder=t("guided.search.modul_nr_placeholder"),
            help=t("guided.search.modul_nr_help"),
        )

        kurs_nr_options = sorted({str(getattr(m, "kurs_nr", "") or "") for m in all_modules if getattr(m, "kurs_nr", None)})
        selected_kurs_nrs = st.multiselect(
            t("guided.search.kurs_nr"),
            options=kurs_nr_options,
            key="filter_kurs_nr",
            placeholder=t("guided.search.kurs_nr_placeholder"),
            help=t("guided.search.kurs_nr_help"),
        )

        search_text = st.text_input(
            t("guided.search.text"),
            placeholder=t("guided.search.text_placeholder"),
            key=_text_filter_widget_key(),
            help=t("guided.search.text_help"),
        ).strip().lower()

        base_name_options = sorted({_split_course_variant(m.modulname)[0] for m in all_modules if m.modulname})
        selected_base_names = st.multiselect(
            t("guided.search.base"),
            options=base_name_options,
            key="filter_base_search",
            placeholder=t("guided.search.base_placeholder"),
            help=t("guided.search.base_help"),
        )

        module_types = sorted({str(getattr(m, "modultyp", t("common.na"))) for m in all_modules if getattr(m, "modultyp", None)})
        selected_types = st.multiselect(
            t("guided.filter.types"),
            options=module_types,
            key="filter_module_types",
        )

        weekdays_present = sorted({_weekday_label(m) for m in all_modules})
        selected_weekdays = st.multiselect(
            t("guided.filter.weekdays"),
            options=weekdays_present,
            key="filter_weekdays",
        )

        # One entry per PERSON: rows often list several ("A & B", "A; B; C"),
        # which made the filter offer unmatchable combinations.
        lecturers = sorted({name for m in all_modules for name in _lecturer_names(m)})
        selected_lecturers = st.multiselect(
            t("guided.filter.lecturers"),
            options=lecturers,
            key="filter_lecturers",
        )

        # Only shown when a Zusatzmodule upload actually contributed rows
        # to all_modules (see docs/planung/KONZEPT-passerelle-
        # zusatzmodule.md section 4.3) - progressive disclosure, so the
        # large majority of students without a Passerelle background never
        # see this filter at all.
        zusatz_filter_mode = t("guided.filter.zusatzmodule_all")
        if any(getattr(m, "ist_zusatzmodul", False) for m in all_modules):
            zusatz_filter_mode = st.radio(
                t("guided.filter.zusatzmodule"),
                options=[
                    t("guided.filter.zusatzmodule_all"),
                    t("guided.filter.zusatzmodule_only"),
                    t("guided.filter.zusatzmodule_hide"),
                ],
                key="filter_zusatzmodule_mode",
                horizontal=True,
            )

    # Sorting is a display preference, not a filter - deliberately kept
    # OUTSIDE the collapsible filter expander above (and out of its active-
    # filter count/reset), since it's a single harmless control that's
    # useful to keep always visible rather than hidden behind a click.
    sort_mode = st.selectbox(
        t("guided.sort"),
        options=[t("guided.sort.date"), t("guided.sort.weekday"), t("guided.sort.name")],
        key="filter_sort_mode",
    )

    filtered: List[Any] = []
    for module in all_modules:
        day_label = _weekday_label(module)
        modul_nr_value = str(getattr(module, "modul_nr", "") or "")
        kurs_nr_value = str(getattr(module, "kurs_nr", "") or "")

        if selected_modul_nrs and modul_nr_value not in selected_modul_nrs:
            continue

        if selected_kurs_nrs and kurs_nr_value not in selected_kurs_nrs:
            continue

        if selected_types and str(module.modultyp) not in selected_types:
            continue

        if selected_weekdays and day_label not in selected_weekdays:
            continue

        if selected_lecturers and not set(_lecturer_names(module)) & set(selected_lecturers):
            continue

        is_zusatzmodul = getattr(module, "ist_zusatzmodul", False)
        if zusatz_filter_mode == t("guided.filter.zusatzmodule_only") and not is_zusatzmodul:
            continue
        if zusatz_filter_mode == t("guided.filter.zusatzmodule_hide") and is_zusatzmodul:
            continue

        if selected_base_names:
            base_name, _, _ = _split_course_variant(module.modulname)
            if base_name not in selected_base_names:
                continue

        if search_text:
            haystack = " ".join([
                str(module.modulname),
                str(module.dozierende),
                str(module.modultyp),
            ]).lower()
            if search_text not in haystack:
                continue

        filtered.append(module)

    if sort_mode == t("guided.sort.date"):
        filtered.sort(key=lambda m: ((getattr(m, "datum", None) is None), getattr(m, "datum", date.max), m.startzeit))
    elif sort_mode == t("guided.sort.weekday"):
        day_order = {day: idx for idx, day in enumerate(_weekday_labels_in_order())}
        filtered.sort(key=lambda m: (day_order.get(_weekday_label(m), 99), m.startzeit))
    else:
        filtered.sort(key=lambda m: str(m.modulname).lower())

    st.caption(t("guided.step2_match_count", count=len(filtered)))

    # Transparency hint: a selection made before narrowing a filter doesn't
    # disappear (see the selection-persistence fix elsewhere in this file),
    # but without this hint a student would have no visible sign of THAT -
    # a selected course simply not showing up in a filtered table looks
    # identical to one that got lost. `st.session_state.get("selection_mode",
    # ...)` reads the mode radio's own key before that widget is
    # instantiated further down this same run - safe, see
    # _active_filter_count()'s docstring for why.
    current_selection_mode = st.session_state.get("selection_mode", t("guided.mode.module"))
    hidden_selected_count = _hidden_selected_count(all_modules, filtered, current_selection_mode)
    if hidden_selected_count:
        st.info(t("guided.filters_hide_selection_hint", count=hidden_selected_count))

    if not filtered:
        st.warning(t("guided.no_matches"))
        st.session_state.selected_modules = []
        guided_step2_card.__exit__(None, None, None)
        # Especially useful in this exact state: zero matches almost always
        # means one of these chips is the culprit - showing them here (with
        # their own "✕") right next to the warning lets the student fix it
        # in one click instead of having to open the expander and scan
        # eight widgets. See _render_active_filter_chips()'s docstring for
        # why this card-exited position (not earlier) is required.
        _render_active_filter_chips()
        return []

    selection_mode = st.radio(
        t("guided.selection_mode"),
        options=[t("guided.mode.module"), t("guided.mode.course"), t("guided.mode.row")],
        horizontal=True,
        key="selection_mode",
        help=t("guided.selection_mode_help"),
    )

    # Default True: exam dates should not be forgotten just because a
    # student didn't think to tick this box - they must actively opt OUT
    # of exams, not opt in.
    include_exams = st.checkbox(
        t("guided.include_exams"),
        value=True,
        key="include_exams",
    )

    # Object identity (id()) rather than value equality is used throughout
    # this function to track "is this specific row selected/filtered",
    # because ZHAWModule is a Pydantic model with value-based equality - two
    # distinct rows that happen to share identical field values (e.g. two
    # genuinely identical-looking timetable entries) would otherwise be
    # indistinguishable from each other. `modules_with_id` pairs each row
    # with its position in the master `all_modules` list purely so the
    # "row" selection mode below can round-trip a data_editor's checked rows
    # back to module objects via that positional id.
    modules_with_id = list(enumerate(all_modules))
    filtered_ids = set(id(m) for m in filtered)

    filtered_with_ids = [(idx, m) for idx, m in modules_with_id if id(m) in filtered_ids]

    if selection_mode == t("guided.mode.module"):
        selected_modules = _render_module_selection(all_modules, filtered_with_ids, include_exams, guided_step2_card)
    elif selection_mode == t("guided.mode.course"):
        selected_modules = _render_course_selection(filtered_with_ids, modules_with_id, include_exams)
    else:
        selected_modules = _render_row_selection(filtered_with_ids, modules_with_id, include_exams)

    # Known, investigated residual limitation of the native st.dataframe row-
    # selection used by all three tables above (replaced the old data_editor/
    # CheckboxColumn approach specifically BECAUSE that one had a confirmed,
    # unfixable frontend click-registration race - see docs/TESTING-README.md
    # and README.md's note that the former "please wait a moment" hint
    # "entfällt" with the new widget). Live-reproduced with Playwright that
    # the NEW widget has its own, rarer version of essentially the same
    # problem: clicking a row - especially the single remaining row right
    # after a Schritt-2 filter was just narrowed - visually ticks the
    # checkbox, but `st.dataframe`'s `on_select="rerun"` event occasionally
    # (~1 in 5 clicks in one reproduction run) reports a STALE selection for
    # that exact rerun; this file's own selection-persistence/reseed logic
    # (_dataframe_row_selection()'s docstring) then locks that stale result
    # in as the new "achieved" baseline, and the click is permanently lost,
    # not just delayed - confirmed by clearing the filter afterward and
    # finding the clicked module still unselected. This is a genuine
    # Streamlit-level timing defect (not reproducible as a logic bug in this
    # file's own merge/reseed code - see the investigation notes in this
    # commit's message), so - consistent with how the EARLIER CheckboxColumn
    # race was handled in this project - the mitigation is an explicit,
    # actionable hint rather than a speculative code "fix" that cannot
    # actually guarantee correctness against a frontend-side race condition.
    st.caption(t("guided.selection_click_hint"))
    _render_selection_summary(selected_modules)
    st.session_state.selected_modules = selected_modules
    guided_step2_card.__exit__(None, None, None)

    # Rendered right after the card exits - see _render_active_filter_
    # chips()'s own docstring for why its "✕" buttons need that (an earlier,
    # pre-card-exit position looked fine in code review but left a just-
    # removed chip's own stale label stuck on screen for one extra
    # interaction, confirmed live).
    _render_active_filter_chips()

    # Called AFTER guided_step2_card.__exit__(), not before - see
    # _render_selected_items_removal()'s own docstring for why: this
    # function's "✕" button needs `st.rerun()` for the removal to show up
    # immediately, and raising a rerun from INSIDE a manually-entered-but-
    # not-yet-exited card() (as an earlier version of this code did) left
    # that card's underlying st.container() context abandoned mid-`yield`,
    # which reproduced a historical "tab strip's own active-tab indicator
    # updates, but the visible panel content freezes" bug. Calling it here,
    # after the card has already been cleanly exited, avoids that.
    _render_selected_items_removal(all_modules, selection_mode)

    # Scroll target of the "Weiter zur Vorschau" link (see _render_selection_summary()).
    st.markdown('<div id="zp-step3-preview"></div>', unsafe_allow_html=True)
    with card("guided-step3-preview", t("guided.step3_preview_title").strip("*")):
        _render_semester_preview_grid(all_modules, selected_modules)
        _render_inline_conflict_card(selected_modules)

    _render_export_bridge(selected_modules)
    return selected_modules
