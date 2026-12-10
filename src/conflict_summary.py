"""
ZHAW MSc Psychology - Timetable Planner (conflict wording and group overview)
Description: Turns time conflicts into sentences a student understands, builds
the "which group avoids which clash" overview and renders the note about
courses whose group is still undecided.

Split out of app.py (2026-12). The conflict search itself is scheduler.py.
"""

from typing import Any, List, Tuple

import pandas as pd
import streamlit as st

from course_logic import (
    _course_identity,
    _module_legend_label,
    _selectable_group_names,
    _split_course_variant,
    _strip_code_prefix,
)
from export import multi_slot_exam_keys
from group_logic import (
    _module_variant,
    _partner_label,
    _selected_course_variants,
    _undecided_group_courses,
)
from scheduler import find_time_conflicts
from table_styles import _style_status_column
from ui_components import _help_popover, card
from ui_labels import _conflict_date_label, _variant_display_name
from ui_text import c, t


def _group_conflict_overview(selected_modules: List[Any], all_modules: List[Any]) -> pd.DataFrame:
    """
    One row per GROUP (e.g. "GRUPPE A") of every selected course that is
    offered in two or more groups, answering: "if I were in this group,
    which other courses of my selection would it collide with?"

    Conflicts are only ever evaluated against OTHER courses of the selection
    (groups of the same course never collide with each other, see
    scheduler.is_same_course) - so a group that shows "Frei" really is
    conflict-free, and a student can see e.g. that DIG1-2 Gruppe A clashes
    with AKP10 while Gruppe B does not. Groups come from `all_modules` (not
    only from what is currently ticked), so a group the student already
    unticked is still shown - exactly the "what if" information useful when
    deciding. Exam rows are ignored (they are no group offering).
    Returns an empty DataFrame when no selected course has 2+ groups.
    """

    selected_ids = {id(m) for m in selected_modules}
    groups = _selected_course_variants(selected_modules, all_modules)

    rows: list[dict[str, Any]] = []
    for identity, variants in sorted(groups.items()):
        if len(variants) < 2 or set(variants) == {"STANDARD"}:
            continue
        others = [m for m in selected_modules if _course_identity(m) != identity]
        first = next(iter(variants.values()))[0]
        course_label = f"{identity[1]} - {_strip_code_prefix(_split_course_variant(first.modulname)[0], identity[1])}"
        group_names = _selectable_group_names(sorted(variants))
        # Sessions without a group suffix next to real groups are common to
        # all groups: they are part of every group's schedule.
        common_rows = [m for name, items in variants.items() if name not in group_names for m in items]
        for variant_name in group_names:
            group_rows = variants[variant_name] + common_rows
            group_ids = {id(m) for m in group_rows}
            collisions: dict[str, int] = {}
            conflict_sessions = 0
            for left, right in find_time_conflicts(group_rows + others):
                if id(left) in group_ids and id(right) not in group_ids:
                    partner = right
                elif id(right) in group_ids and id(left) not in group_ids:
                    partner = left
                else:
                    continue
                conflict_sessions += 1
                label = _partner_label(partner)
                collisions[label] = collisions.get(label, 0) + 1
            collides_with = ", ".join(
                f"{name} ({count}x)" for name, count in sorted(collisions.items(), key=lambda kv: -kv[1])[:4]
            )
            rows.append(
                {
                    c("course"): course_label,
                    c("group"): variant_name.title(),
                    # Only the group's own sessions: the common ones belong to every group.
                    c("group_selected"): "✓" if any(id(m) in selected_ids for m in variants[variant_name]) else "–",
                    c("group_sessions"): len(group_rows),
                    c("group_conflicts"): conflict_sessions,
                    c("group_collides_with"): collides_with or "-",
                    c("status"): t("conflicts.groups_status_conflict") if conflict_sessions else t("conflicts.groups_status_free"),
                }
            )
    return pd.DataFrame(rows)


def _render_undecided_groups_note(selected_modules: List[Any]) -> None:
    """Caption warning that weekly figures include every group of not-yet-decided courses."""
    courses = _undecided_group_courses(selected_modules, st.session_state.get("processed_modules") or [])
    if courses:
        st.caption(t("conflicts.groups_undecided_note", courses=", ".join(courses)))


def _render_group_conflict_overview(selected_modules: List[Any], all_modules: List[Any]) -> None:
    """Card "Gruppen im Detail" in the conflict tab; renders nothing when no selected course has groups."""
    overview = _group_conflict_overview(selected_modules, all_modules)
    if overview.empty:
        return
    free_label = t("conflicts.groups_status_free")
    with card("conflicts-groups", t("conflicts.groups_title")):
        st.caption(t("conflicts.groups_short"))
        _help_popover(t("conflicts.groups_caption"))
        st.dataframe(
            _style_status_column(
                overview,
                c("status"),
                {free_label: "success", t("conflicts.groups_status_conflict"): "warning"},
            ),
            hide_index=True,
            width="stretch",
        )
        for course_label, course_rows in overview.groupby(c("course"), sort=False):
            free_groups = course_rows.loc[course_rows[c("status")] == free_label, c("group")].tolist()
            if free_groups and len(free_groups) < len(course_rows):
                st.caption(t("conflicts.groups_free_hint", course=course_label, groups=", ".join(free_groups)))


def _conflict_pair_sentences(
    conflicts: List[Tuple[Any, Any]], selected_modules: List[Any] | None = None
) -> list[dict[str, Any]]:
    """
    One entry per unordered pair of courses that collide, for the plain-
    language list in the conflict tab: short labels (course code + short
    title, group suffix kept so "Gruppe A" vs "Gruppe B" stay distinct),
    number of colliding dates and up to 4 example dates. Sorted by number
    of colliding dates, most affected pair first.

    `tentative` is True when one side is an exam that exists with several
    dates under the same title (see export.multi_slot_exam_keys): the student
    probably has only ONE of those slots, so the clash is only possible, not
    certain. `selected_modules` supplies the rows that decide this; without
    it only the conflicting rows themselves are looked at.
    """

    def _short(module: Any) -> str:
        label = _module_legend_label(module)
        variant = _module_variant(module)
        if variant and label.endswith("…"):
            # the shortened title cut the group marker off: add it back so parallel groups stay apart
            label = f"{label} ({_variant_display_name(variant)})"
        return f"🎓 {label}" if getattr(module, "ist_zusatzmodul", False) else label

    slot_keys = multi_slot_exam_keys(selected_modules if selected_modules is not None else [m for p in conflicts for m in p])

    def _is_open_slot(module: Any) -> bool:
        if not getattr(module, "ist_pruefung", False):
            return False
        course = str(getattr(module, "kurs_nr", "") or getattr(module, "modul_nr", "") or "").strip()
        return (course, str(module.modulname).strip().lower()) in slot_keys

    pairs: dict[tuple[str, str], dict[str, Any]] = {}
    for left, right in conflicts:
        names = sorted([_short(left), _short(right)])
        entry = pairs.setdefault(
            (names[0], names[1]), {"a": names[0], "b": names[1], "dates": set(), "tentative": False}
        )
        entry["dates"].add(_conflict_date_label(left))
        entry["tentative"] = entry["tentative"] or _is_open_slot(left) or _is_open_slot(right)
    result = []
    for entry in pairs.values():
        dates = sorted(entry["dates"])
        result.append(
            {
                "a": entry["a"],
                "b": entry["b"],
                "count": len(dates),
                "dates": ", ".join(dates[:4]),
                "tentative": entry["tentative"],
            }
        )
    return sorted(result, key=lambda e: (-e["count"], e["a"]))


def _conflict_pair_line(pair: dict[str, Any]) -> str:
    """Markdown bullet for one conflicting course pair; adds a 'might not apply' note for open exam slots."""
    line = t(
        "conflicts.plain_line_one" if pair["count"] == 1 else "conflicts.plain_line",
        a=pair["a"],
        b=pair["b"],
        count=pair["count"],
        dates=pair["dates"],
    )
    if pair.get("tentative"):
        line += " " + t("conflicts.maybe_note")
    return "- " + line
