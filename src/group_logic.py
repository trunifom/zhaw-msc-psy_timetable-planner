"""
ZHAW MSc Psychology - Timetable Planner (group / variant logic)
Description: Which group ("Halbklasse 1", "Gruppe A", ...) a session belongs
to, which groups of a course the student selected, and which courses still
have an undecided group. Pure functions of ZHAWModule objects (no Streamlit
widgets, no translated text), so they can be tested without a running app.

Split out of app.py (2026-12); the title parsing itself lives in course_logic.py.
"""

import re
from typing import Any, List

import streamlit as st

from course_logic import (
    _course_identity,
    _is_exam_row,
    _module_short_code,
    _split_course_variant,
    _variant_dimension,
)


def _variant_parts(module: Any) -> list[tuple[str, str]]:
    """The (dimension, value) choices a row belongs to: its variant parts
    without the exam marker and without "Ganzklasse" (= everybody, so no
    choice). A row without any part is common to all groups."""
    parts = [p.strip() for p in _module_variant(module).split(" | ") if p.strip()]
    return [(_variant_dimension(p), p) for p in parts if p.upper() not in ("PRUEFUNG", "GANZKLASSE")]


def _component_group_dimensions(rows: List[Any]) -> dict[str, list[str]]:
    """Per kind of choice, the values a student can pick between inside one
    course component - only kinds with at least two values (with one value
    there is nothing to choose)."""
    values: dict[str, set[str]] = {}
    for row in rows:
        for dim, value in _variant_parts(row):
            values.setdefault(dim, set()).add(value)
    return {dim: sorted(vals) for dim, vals in sorted(values.items()) if len(vals) >= 2}


def _module_variant(module: Any) -> str:
    """Variant label of one row ("" = none): the title marker of
    _split_course_variant(), or the family-level label of
    _family_variant_overrides() computed for the current upload."""
    _, variant, _ = _split_course_variant(module.modulname)
    if variant:
        return variant
    overrides = st.session_state.get("variant_overrides") or {}
    return overrides.get(
        (str(getattr(module, "modul_nr", "") or ""), str(getattr(module, "kurs_nr", "") or ""), module.modulname), ""
    )


def _module_variant_label(module: Any) -> str:
    """Return the normalized variant label used to decide, within one course
    family (see _module_course_family_key), whether rows are interchangeable
    alternatives. "STANDARD" is used as the label when a row has no
    recognizable variant at all (see render_guided_planning: a family with
    only one distinct variant label - including the "STANDARD" case - is
    treated as mandatory/auto-included, whereas 2+ distinct labels mean the
    student must actively choose one, e.g. Gruppe A vs. Gruppe B)."""
    return _module_variant(module) or "STANDARD"


def _component_selected_rows(rows: List[Any], included: bool, chosen_by_dim: dict[str, list[str]]) -> list[Any]:
    """
    Session rows one course component contributes to the selection (pure
    helper, unit-tested): nothing when the component is excluded; otherwise
    every row whose group choices are all among the chosen ones. A row
    without a group part (common session, "Ganzklasse") is always kept, and
    a kind of choice that was not offered (fewer than two values) never
    filters.
    """
    if not included:
        return []
    return [
        row
        for row in rows
        if all(value in chosen_by_dim.get(dim, [value]) for dim, value in _variant_parts(row))
    ]


def _partner_label(module: Any) -> str:
    """Short 'KURS-NR Gruppe A' label for the 'collides with' column."""
    kurs_nr = _course_identity(module)[1] or _split_course_variant(module.modulname)[0]
    variant = _module_variant(module)
    return f"{kurs_nr} {variant.title()}".strip() if variant else kurs_nr


def _selected_course_variants(
    selected_modules: List[Any], all_modules: List[Any]
) -> dict[tuple[str, str, bool], dict[str, list[Any]]]:
    """
    For every course (see _course_identity) that has at least one non-exam
    row in the selection: ALL its non-exam rows from `all_modules`, grouped
    by variant label (e.g. "GRUPPE A"). Courses without a Kurs-Nr are
    skipped (they cannot be told apart reliably).
    """

    def _is_candidate(module: Any) -> bool:
        return bool(_course_identity(module)[1]) and not _is_exam_row(module)

    selected_courses = {_course_identity(m) for m in selected_modules if _is_candidate(m)}
    groups: dict[tuple[str, str, bool], dict[str, list[Any]]] = {}
    for module in all_modules:
        if _is_candidate(module) and _course_identity(module) in selected_courses:
            groups.setdefault(_course_identity(module), {}).setdefault(_module_variant_label(module), []).append(module)
    return groups


def _undecided_group_courses(selected_modules: List[Any], all_modules: List[Any]) -> list[str]:
    """
    Kurs-Nr of every selected course that is offered in 2+ groups while the
    student has ALL groups of at least one kind of choice selected, i.e. has
    not (yet) narrowed down to their own group. Their sessions are all part of the selection,
    so weekly hours/busiest-day figures and the export include every group
    although only one is attended in reality.
    """
    selected_ids = {id(m) for m in selected_modules}
    result: list[str] = []
    for identity, variants in sorted(_selected_course_variants(selected_modules, all_modules).items()):
        rows = [m for items in variants.values() for m in items]
        dims = _component_group_dimensions(rows)
        if not dims:
            continue
        # Undecided as soon as ONE kind of choice (e.g. the Supervisionsgruppe)
        # still has every option selected - even if another one (the
        # Halbklasse) is already narrowed down: the export would silently
        # contain every group of the open one.
        if any(
            all(
                any(id(m) in selected_ids and (dim, value) in _variant_parts(m) for m in rows)
                for value in values
            )
            for dim, values in dims.items()
        ):
            result.append(identity[1])
    return result


# Variant part -> compact on-bar marker (see _short_code_with_group).
_COMPACT_GROUP_MARKERS = (
    (r"GRUPPE\s+(.+)", "{}"),
    (r"HALBKLASSE\s+(\d+)", "HK{}"),
    (r"TEILKLASSE\s+(\d+)", "TK{}"),
    (r"DURCHF\w*\s+(\d+)", "D{}"),
)


def _short_code_with_group(module: Any) -> str:
    """On-bar text: the short course code, plus a compact group marker
    ("DIG1-2 A" for "Gruppe A", "DIG1-2 HK2" for "Halbklasse 2") so that
    parallel groups of one course are distinguishable in the weekly chart.
    Stacked markers ("Halbklasse 1 | Gruppe A") are all kept ("DIG1-2 HK1 A")."""
    code = _module_short_code(module)
    markers = []
    for part in _module_variant(module).split(" | "):
        part = part.strip()
        for pattern, template in _COMPACT_GROUP_MARKERS:
            match = re.match(pattern, part)
            if match:
                markers.append(template.format(match.group(1)))
                break
    return " ".join([code, *markers])
