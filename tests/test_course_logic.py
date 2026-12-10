"""
Direct tests for src/course_logic.py (pure, Streamlit-free course/module logic).

tests/test_app_helpers.py already covers the headline behaviour of many of these
helpers through the real ZHAWModule model. This file adds the edge cases:
None / empty / whitespace / unicode input, boundaries, ordering, no mutation of
the inputs and a few property-style checks with a fixed random seed.

Rows that cannot be built through ZHAWModule (missing attributes, blank
identifiers, odd weekday values) are built with types.SimpleNamespace: every
helper in course_logic reads rows through getattr(), so duck-typed rows are a
legitimate input.
"""

import copy
import random
from datetime import date, time
from types import SimpleNamespace

import plotly.graph_objects as go
import pytest

import course_logic
from course_logic import (
    BIG_MODULE_MIN_COMPONENTS,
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
    _is_regular_module_row,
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
    semester_label,
)

from .test_app_helpers import make_module


def ns(**fields):
    """Duck-typed row: only the attributes a test cares about exist."""
    return SimpleNamespace(**fields)


def times(start, end):
    return dict(startzeit=time(*start), endzeit=time(*end))


# =============================================================================
# _split_course_variant
# =============================================================================


@pytest.mark.parametrize(
    "title, expected",
    [
        ("Statistik II", ("Statistik II", "", False)),
        ("Statistik II/Gruppe A", ("Statistik II", "GRUPPE A", False)),
        ("Statistik II/Gruppe A/Prüfung", ("Statistik II", "GRUPPE A | PRUEFUNG", True)),
        ("Praktikum/TK1 Gruppe A & Gruppe B", ("Praktikum", "TK1 GRUPPE A & GRUPPE B", False)),
        ("Seminar/Durchführung 2", ("Seminar", "DURCHFÜHRUNG 2", False)),
        ("Seminar/Durchfuehrung 3", ("Seminar", "DURCHFUEHRUNG 3", False)),
        ("Seminar/Durchführung3", ("Seminar", "DURCHFÜHRUNG3", False)),
        ("Kurs/TK1 Gruppe A/Durchführung 2", ("Kurs", "TK1 GRUPPE A | DURCHFÜHRUNG 2", False)),
        ("Kurs/Halbklasse 1/Gruppe A", ("Kurs", "HALBKLASSE 1 | GRUPPE A", False)),
        ("Kurs/Durchführung 1/Gruppe B/Prüfung", ("Kurs", "DURCHFÜHRUNG 1 | GRUPPE B | PRUEFUNG", True)),
        ("Kurs - Halbklasse 1", ("Kurs", "HALBKLASSE 1", False)),
        ("Kurs - Halbklasse 2", ("Kurs", "HALBKLASSE 2", False)),
        ("Kurs - Teilklasse 3", ("Kurs", "TEILKLASSE 3", False)),
        ("Kurs/Ganzklasse", ("Kurs", "GANZKLASSE", False)),
        ("Kurs ganzklasse", ("Kurs", "GANZKLASSE", False)),
        ("Suchtberatung: GANZKLASSE", ("Suchtberatung", "GANZKLASSE", False)),
        ("Erwachsene _ Gruppe D", ("Erwachsene", "GRUPPE D", False)),
        ("Foo/Gruppe A+B", ("Foo", "GRUPPE A+B", False)),
        ("Foo/Gruppe A & B", ("Foo", "GRUPPE A & B", False)),
        ("Foo/Gruppe  A", ("Foo", "GRUPPE A", False)),
    ],
)
def test_split_course_variant_known_shapes(title, expected):
    assert _split_course_variant(title) == expected


@pytest.mark.parametrize(
    "title",
    ["Kurs Gr. A", "Kurs GR.B", "Kurs gr.a", "Kurs/Gr. A", "Supervision Gr. A"],
)
def test_split_course_variant_gr_abbreviation_is_normalised_to_gruppe(title):
    base, variant, is_exam = _split_course_variant(title)
    assert variant.startswith("GRUPPE ")
    assert variant[len("GRUPPE "):] in {"A", "B"}
    assert base in {"Kurs", "Supervision"}
    assert is_exam is False


def test_split_course_variant_gruppen_plural_with_single_label_is_a_group():
    assert _split_course_variant("Kurs/Durchführung 1 / Gruppen C") == ("Kurs", "DURCHFÜHRUNG 1 | GRUPPE C", False)


@pytest.mark.parametrize(
    "title",
    [
        "Kurs / Gruppen und Teams",  # plural + words: no group label
        "Gruppe der Primaten",  # the word "Gruppe" inside an ordinary title
        "Kurs Gruppe 123",  # space-separated labels are 1 letter or at most 2 digits
        "Kolloquium (ohne Nachweis)",  # parenthesis after a non-group stays in the title
        "Prüfungseinsicht Statistik",  # "Prüfung" at the start is not an exam suffix
        "Foo/Prüfungen",  # plural is not the exam suffix
        "Gruppe A",  # nothing left of the title: the group word is the title
        "Halbklasse 1",
    ],
)
def test_split_course_variant_leaves_non_variants_untouched(title):
    assert _split_course_variant(title) == (title, "", False)


@pytest.mark.parametrize(
    "title, base",
    [
        ("Kurs Gruppe 12", "Kurs"),
        ("Kurs Gruppe 1", "Kurs"),
        ("Kurs Gruppe A (AAI)", "Kurs"),
        ("Kurs - Gruppe A (AAI)", "Kurs"),
        ("Kurs Halbklasse 1 (Präsentation Nachweise)", "Kurs"),
    ],
)
def test_split_course_variant_looks_through_a_trailing_annotation(title, base):
    result_base, variant, is_exam = _split_course_variant(title)
    assert result_base == base
    assert variant != ""
    assert is_exam is False


@pytest.mark.parametrize(
    "title",
    [
        "Foo/Prüfung",
        "Foo/Pruefung",
        "Foo/Prufung",
        "Foo/Pruefung",
        "Foo - Prüfung",
        "Foo -Prüfung",
        "Foo / PRÜFUNG",
        "Foo/prüfung",
        "Foo/Nachweis",
        "Foo - Leistungsnachweis",
        "Foo/leistungsnachweis",
        "Foo/Prüfung   ",
    ],
)
def test_split_course_variant_exam_suffix_spellings(title):
    assert _split_course_variant(title) == ("Foo", "PRUEFUNG", True)


def test_split_course_variant_exam_only_counts_at_the_end():
    base, variant, is_exam = _split_course_variant("Foo/Pruefung/Gruppe A")
    assert is_exam is False
    assert variant == "GRUPPE A"
    assert base == "Foo/Pruefung"


def test_split_course_variant_title_that_is_only_an_exam_suffix_falls_back_to_raw():
    # Stripping would leave nothing: the raw title is kept instead of an empty base.
    assert _split_course_variant("/Prüfung") == ("/Prüfung", "PRUEFUNG", True)


@pytest.mark.parametrize("value", [None, "", "   ", chr(9), chr(10)])
def test_split_course_variant_blank_input_gives_placeholder(value):
    assert _split_course_variant(value) == ("Unbekannter Kurs", "", False)


def test_split_course_variant_non_string_is_stringified():
    assert _split_course_variant(12345) == ("12345", "", False)


def test_split_course_variant_surrounding_whitespace_is_ignored():
    assert _split_course_variant("   Statistik II/Gruppe A   ") == ("Statistik II", "GRUPPE A", False)


@pytest.mark.parametrize("variant_text", ["Gruppe A", "GRUPPE A", "gruppe a", "GrUpPe A"])
def test_split_course_variant_is_case_insensitive_and_upper_cases_the_label(variant_text):
    assert _split_course_variant("Kurs/" + variant_text) == ("Kurs", "GRUPPE A", False)


def test_split_course_variant_keeps_unicode_in_the_base():
    assert _split_course_variant("Übung zur Entwicklungspsychologie – Grundlagen/Gruppe B") == (
        "Übung zur Entwicklungspsychologie – Grundlagen",
        "GRUPPE B",
        False,
    )


def test_split_course_variant_base_has_no_dangling_separators():
    base, _, _ = _split_course_variant("Statistik II - / Gruppe A")
    assert base == "Statistik II"


def test_split_course_variant_is_idempotent_on_the_base_title():
    titles = ["Statistik II/Gruppe A/Prüfung", "Kurs/TK1 Gruppe A/Durchführung 2", "Plain", "Kurs - Halbklasse 2"]
    for title in titles:
        base = _split_course_variant(title)[0]
        assert _split_course_variant(base) == (base, "", False)


def test_split_course_variant_is_deterministic():
    title = "Kurs/Halbklasse 1/Gruppe A/Prüfung"
    assert _split_course_variant(title) == _split_course_variant(title)


def test_split_course_variant_generated_titles_round_trip():
    """Property: base + separator + suffixes always parses back to the same parts."""
    rng = random.Random(20270301)
    bases = ["Statistik", "Entwicklungspsychologie", "Methoden der Forschung", "Übung Kognition", "Klinische Praxis"]
    suffixes = [
        ("Gruppe A", "GRUPPE A"),
        ("Gruppe 2", "GRUPPE 2"),
        ("Halbklasse 1", "HALBKLASSE 1"),
        ("Teilklasse 2", "TEILKLASSE 2"),
        ("Durchführung 3", "DURCHFÜHRUNG 3"),
        ("Ganzklasse", "GANZKLASSE"),
        ("TK1 Gruppe A", "TK1 GRUPPE A"),
    ]
    separators = ["/", " / ", " - ", ": ", " _ ", "-"]
    exam_separators = ["/", " / ", " - ", "-"]  # an exam suffix needs "/" or "-" (not ":" or "_")
    for _ in range(80):
        base = rng.choice(bases)
        chosen = rng.sample(suffixes, rng.choice([1, 2]))
        # a Ganzklasse next to a group is not a real combination; keep the stack unambiguous
        title = base
        expected_parts = []
        for position, (text, label) in enumerate(chosen):
            # a "-" after a group label would be read as part of that label ("Gruppe A - Gruppe 2"),
            # so stacked suffixes are joined with a slash
            title += rng.choice(separators if position == 0 else ["/", " / "]) + text
            expected_parts.append(label)
        with_exam = rng.random() < 0.3
        if with_exam:
            title += rng.choice(exam_separators) + rng.choice(["Prüfung", "Pruefung", "Nachweis"])
            expected_parts.append("PRUEFUNG")
        assert _split_course_variant(title) == (base, " | ".join(expected_parts), with_exam), title


# =============================================================================
# _is_exam_row / _is_pruefungseinsicht
# =============================================================================


@pytest.mark.parametrize(
    "fields, expected",
    [
        (dict(modulname="Statistik", ist_pruefung=True), True),
        (dict(modulname="Statistik", ist_pruefung=False), False),
        (dict(modulname="Statistik / Prüfung", ist_pruefung=False), True),
        (dict(modulname="Statistik/Gruppe A/Pruefung", ist_pruefung=False), True),
        (dict(modulname="Statistik / Nachweis", ist_pruefung=False), True),
        (dict(modulname="Kolloquium (ohne Nachweis)", ist_pruefung=False), False),
        (dict(modulname="Prüfungseinsicht Statistik", ist_pruefung=False), False),
        (dict(modulname="Statistik"), False),  # no ist_pruefung attribute at all
        (dict(modulname="Statistik", ist_pruefung=None), False),
        (dict(modulname="Statistik", ist_pruefung=True), True),
    ],
)
def test_is_exam_row_combines_flag_and_title(fields, expected):
    assert _is_exam_row(ns(**fields)) is expected


def test_is_exam_row_returns_a_real_bool():
    assert _is_exam_row(ns(modulname="X", ist_pruefung=1)) is True
    assert _is_exam_row(ns(modulname="X", ist_pruefung=0)) is False


def test_is_exam_row_on_real_module_with_exam_title():
    assert _is_exam_row(make_module(modulname="Methoden / Prüfung")) is True
    assert _is_exam_row(make_module(modulname="Methoden")) is False


@pytest.mark.parametrize(
    "title, expected",
    [
        ("Prüfungseinsicht Statistik", True),
        ("Pruefungseinsicht Statistik", True),
        ("Prufungseinsicht", True),
        ("PRÜFUNGSEINSICHT", True),
        ("Statistik - pruefungseinsicht", True),
        ("Einsicht in die Prüfung", False),
        ("Prüfung Statistik", False),
        ("Prüfungen", False),
        ("", False),
    ],
)
def test_is_pruefungseinsicht_title_patterns(title, expected):
    assert _is_pruefungseinsicht(ns(modulname=title)) is expected


def test_is_pruefungseinsicht_without_title_attribute_or_none_title():
    assert _is_pruefungseinsicht(ns()) is False
    assert _is_pruefungseinsicht(ns(modulname=None)) is False


# =============================================================================
# identifiers: _course_identity, _is_regular_module_row, group/family keys
# =============================================================================


def test_course_identity_strips_and_defaults():
    row = ns(modul_nr="  A11 ", kurs_nr=" A11-1", ist_zusatzmodul=True)
    assert _course_identity(row) == ("A11", "A11-1", True)


@pytest.mark.parametrize("empty", [None, "", "   "])
def test_course_identity_blank_identifiers_become_empty_strings(empty):
    assert _course_identity(ns(modul_nr=empty, kurs_nr=empty)) == ("", "", False)


def test_course_identity_missing_attributes_and_real_module():
    assert _course_identity(ns()) == ("", "", False)
    mod = make_module(modul_nr="B1", kurs_nr="B1-2", ist_zusatzmodul=True)
    assert _course_identity(mod) == ("B1", "B1-2", True)
    assert _course_identity(make_module()) == ("", "", False)


def test_course_identity_distinguishes_zusatzmodul_from_regular_row():
    a = make_module(modul_nr="B1", kurs_nr="B1-2")
    b = make_module(modul_nr="B1", kurs_nr="B1-2", ist_zusatzmodul=True)
    assert _course_identity(a) != _course_identity(b)


@pytest.mark.parametrize(
    "modul_nr, expected",
    [("A11", True), (" A11 ", True), ("", False), ("   ", False), (None, False), (0, False), ("0", True)],
)
def test_is_regular_module_row(modul_nr, expected):
    assert _is_regular_module_row(ns(modul_nr=modul_nr)) is expected


def test_is_regular_module_row_without_attribute():
    assert _is_regular_module_row(ns()) is False


def test_module_group_key_prefers_modul_nr_and_strips_it():
    assert _module_group_key(ns(modul_nr="  KP10-1 ", modulname="Statistik/Gruppe A")) == "KP10-1"


def test_module_group_key_falls_back_to_lowercased_base_title():
    assert _module_group_key(ns(modul_nr=None, modulname="Statistik II/Gruppe A")) == "BASIS::statistik ii"
    assert _module_group_key(ns(modul_nr="   ", modulname="Statistik II")) == "BASIS::statistik ii"


def test_module_group_key_variants_of_one_course_share_a_key():
    keys = {
        _module_group_key(ns(modul_nr=None, modulname=title))
        for title in ["Statistik II", "Statistik II/Gruppe A", "STATISTIK II/Gruppe B", "Statistik II/Prüfung"]
    }
    assert keys == {"BASIS::statistik ii"}


def test_module_group_key_empty_title_uses_placeholder():
    assert _module_group_key(ns(modul_nr=None, modulname="")) == "BASIS::unbekannter kurs"


def test_module_course_family_key_prefers_kurs_nr():
    assert _module_course_family_key(ns(kurs_nr=" A11-1 ", modulname="Sucht/Gruppe A")) == "A11-1"


def test_module_course_family_key_fallback_keeps_the_case_of_the_title():
    # Not lowercased (unlike _module_group_key): the key is only used for internal lookups.
    assert _module_course_family_key(ns(kurs_nr=None, modulname="Sucht Beratung/Gruppe A")) == "BASIS::Sucht Beratung"
    assert _module_course_family_key(ns(kurs_nr="", modulname="Sucht")) == "BASIS::Sucht"
    assert _module_course_family_key(ns(modulname="Sucht")) == "BASIS::Sucht"


def test_module_course_family_key_groups_variants_without_kurs_nr():
    keys = {
        _module_course_family_key(ns(kurs_nr=None, modulname=t)) for t in ["Sucht/Gruppe A", "Sucht/Gruppe B", "Sucht"]
    }
    assert keys == {"BASIS::Sucht"}


def test_module_group_title_prefers_modul_nr():
    assert _module_group_title(ns(modul_nr=" AF6 ", modulname="Wissenschaftstheorien")) == "AF6"


def test_module_group_title_falls_back_to_base_title_without_variant():
    assert _module_group_title(ns(modul_nr=None, modulname="Statistik II/Gruppe A")) == "Statistik II"
    assert _module_group_title(ns(modul_nr="", modulname="Statistik II/Prüfung")) == "Statistik II"


# =============================================================================
# _count_modules
# =============================================================================


def test_count_modules_empty_list_is_zero():
    assert _count_modules([]) == 0


def test_count_modules_counts_distinct_modul_nr():
    rows = [make_module(modul_nr="A1"), make_module(modul_nr="A1"), make_module(modul_nr="B2")]
    assert _count_modules(rows) == 2


def test_count_modules_events_without_modul_nr_do_not_count_when_modules_exist():
    rows = [make_module(modul_nr="A1"), make_module(modulname="Diplomfeier"), make_module(modulname="Kongress")]
    assert _count_modules(rows) == 1


def test_count_modules_only_events_are_counted_by_title():
    rows = [
        make_module(modulname="Diplomfeier Master"),
        make_module(modulname="Diplomfeier Master"),
        make_module(modulname="Kongress"),
    ]
    assert _count_modules(rows) == 2


def test_count_modules_variants_of_untitled_module_are_one_module():
    rows = [ns(modul_nr=None, modulname="Statistik/Gruppe A"), ns(modul_nr=None, modulname="Statistik/Gruppe B")]
    assert _count_modules(rows) == 1


def test_count_modules_does_not_modify_the_list():
    rows = [make_module(modul_nr="A1"), make_module(modul_nr="B2")]
    snapshot = list(rows)
    _count_modules(rows)
    assert rows == snapshot


# =============================================================================
# _semester_date_bounds
# =============================================================================


def test_semester_date_bounds_no_dates_gives_none_pair():
    assert _semester_date_bounds([]) == (None, None)
    assert _semester_date_bounds([make_module(modul_nr="A1"), make_module(modul_nr="A2")]) == (None, None)


def test_semester_date_bounds_single_date_is_both_bounds():
    only = make_module(modul_nr="A1", datum=date(2027, 3, 1))
    assert _semester_date_bounds([only]) == (date(2027, 3, 1), date(2027, 3, 1))


def test_semester_date_bounds_unsorted_with_duplicates_and_undated_rows():
    rows = [
        make_module(modul_nr="A1", datum=date(2027, 5, 20)),
        make_module(modul_nr="A1"),
        make_module(modul_nr="A2", datum=date(2027, 2, 22)),
        make_module(modul_nr="A2", datum=date(2027, 5, 20)),
        make_module(modul_nr="A3", datum=date(2027, 6, 11)),
    ]
    assert _semester_date_bounds(rows) == (date(2027, 2, 22), date(2027, 6, 11))


def test_semester_date_bounds_across_year_end():
    rows = [make_module(modul_nr="A1", datum=date(2026, 9, 14)), make_module(modul_nr="A1", datum=date(2027, 1, 22))]
    assert _semester_date_bounds(rows) == (date(2026, 9, 14), date(2027, 1, 22))


def test_semester_date_bounds_ignores_dated_events_when_regular_rows_have_dates():
    rows = [
        make_module(modul_nr="A1", datum=date(2027, 3, 1)),
        make_module(modulname="Diplomfeier", datum=date(2027, 9, 22)),
        make_module(modulname="Kongress", datum=date(2027, 1, 5)),
    ]
    assert _semester_date_bounds(rows) == (date(2027, 3, 1), date(2027, 3, 1))


def test_semester_date_bounds_undated_regular_rows_fall_back_to_all_rows():
    rows = [make_module(modul_nr="A1"), make_module(modulname="Diplomfeier", datum=date(2027, 9, 22))]
    assert _semester_date_bounds(rows) == (date(2027, 9, 22), date(2027, 9, 22))


def test_semester_date_bounds_rows_without_datum_attribute():
    assert _semester_date_bounds([ns(modul_nr="A1"), ns(modul_nr="A2", datum=date(2027, 4, 1))]) == (
        date(2027, 4, 1),
        date(2027, 4, 1),
    )


# =============================================================================
# _default_absence_end
# =============================================================================


@pytest.mark.parametrize(
    "start, maximum, expected",
    [
        (date(2027, 3, 1), None, date(2027, 3, 2)),
        (date(2027, 3, 1), date(2027, 6, 30), date(2027, 3, 2)),
        (date(2027, 6, 29), date(2027, 6, 30), date(2027, 6, 30)),  # candidate == max: allowed
        (date(2027, 6, 30), date(2027, 6, 30), date(2027, 6, 30)),  # capped at the semester end
        (date(2027, 12, 31), None, date(2028, 1, 1)),  # year rollover
        (date(2028, 2, 28), None, date(2028, 2, 29)),  # leap year
        (date(2027, 2, 28), None, date(2027, 3, 1)),
        (date(2027, 1, 31), date(2027, 1, 31), date(2027, 1, 31)),
    ],
)
def test_default_absence_end(start, maximum, expected):
    assert _default_absence_end(start, maximum) == expected


# =============================================================================
# _lessons_per_week
# =============================================================================


def test_lessons_per_week_empty():
    assert _lessons_per_week([]) == (0.0, 0.0, 0)


def test_lessons_per_week_only_recurring_rows_add_up():
    rows = [
        make_module(startzeit="08:00", endzeit="09:30"),  # 90
        make_module(startzeit="10:00", endzeit="11:30"),  # 90
    ]
    assert _lessons_per_week(rows) == (4.0, 3.0, 0)


def test_lessons_per_week_single_lesson_is_one_unit_of_45_minutes():
    assert _lessons_per_week([make_module(startzeit="08:00", endzeit="08:45")]) == (1.0, 0.8, 0)


def test_lessons_per_week_dated_rows_are_averaged_per_iso_week():
    rows = [
        make_module(datum=date(2027, 3, 1), startzeit="08:00", endzeit="10:00"),  # week 9: 120
        make_module(datum=date(2027, 3, 3), startzeit="08:00", endzeit="09:00"),  # week 9: +60 = 180
        make_module(datum=date(2027, 3, 8), startzeit="08:00", endzeit="09:00"),  # week 10: 60
    ]
    # average of 180 and 60 = 120 minutes -> 2.7 lessons, 2.0 hours, 2 observed weeks
    assert _lessons_per_week(rows) == (2.7, 2.0, 2)


def test_lessons_per_week_recurring_and_dated_rows_are_combined():
    rows = [
        make_module(startzeit="08:00", endzeit="09:30"),  # recurring 90
        make_module(datum=date(2027, 3, 1), startzeit="08:00", endzeit="09:30"),  # 90
        make_module(datum=date(2027, 3, 8), startzeit="08:00", endzeit="09:30"),  # 90
    ]
    # 90 recurring + average dated week 90 = 180 minutes
    assert _lessons_per_week(rows) == (4.0, 3.0, 2)


def test_lessons_per_week_groups_by_iso_week_across_the_year_end():
    # 2026-12-31 and 2027-01-01 are in the same ISO week (53 of 2026).
    rows = [
        make_module(datum=date(2026, 12, 31), startzeit="08:00", endzeit="09:00"),
        make_module(datum=date(2027, 1, 1), startzeit="08:00", endzeit="09:00"),
    ]
    assert _lessons_per_week(rows) == (2.7, 2.0, 1)


def test_lessons_per_week_sunday_and_next_monday_are_different_weeks():
    rows = [
        make_module(datum=date(2027, 3, 7), startzeit="08:00", endzeit="09:00"),  # Sunday
        make_module(datum=date(2027, 3, 8), startzeit="08:00", endzeit="09:00"),  # Monday
    ]
    assert _lessons_per_week(rows)[2] == 2


def test_lessons_per_week_same_week_different_years_stay_separate():
    # ISO week 9 in 2027 and 2028 must not be merged.
    rows = [
        make_module(datum=date(2027, 3, 1), startzeit="08:00", endzeit="09:00"),
        make_module(datum=date(2028, 2, 28), startzeit="08:00", endzeit="09:00"),
    ]
    assert _lessons_per_week(rows)[2] == 2


def test_lessons_per_week_rounds_to_one_decimal():
    lessons, hours, weeks = _lessons_per_week([make_module(startzeit="08:00", endzeit="09:00")])
    assert (lessons, hours, weeks) == (1.3, 1.0, 0)


# =============================================================================
# _lecturer_names
# =============================================================================


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("Zirkler Michael & Vetter Ariane", ["Zirkler Michael", "Vetter Ariane"]),
        ("A; B; C", ["A", "B", "C"]),
        ("A;B&C", ["A", "B", "C"]),
        ("  Muster Max  ", ["Muster Max"]),
        ("A;;B", ["A", "B"]),
        ("A & ", ["A"]),
        ("& ; ", []),
        ("N/A", []),
        ("n/a", []),
        ("", []),
        ("   ", []),
        (None, []),
        ("Müller Jürg & Dubois Hélène", ["Müller Jürg", "Dubois Hélène"]),
    ],
)
def test_lecturer_names(raw, expected):
    assert _lecturer_names(ns(dozierende=raw)) == expected


def test_lecturer_names_missing_attribute():
    assert _lecturer_names(ns()) == []


# =============================================================================
# _plan_course_title / _strip_code_prefix
# =============================================================================


@pytest.mark.parametrize(
    "title, code, expected",
    [
        ("A11-1 Beratung", "A11-1", "Beratung"),
        ("A11-1: Beratung", "A11-1", "Beratung"),
        ("A11-1 - Beratung", "A11-1", "Beratung"),
        ("a11-1 beratung", "A11-1", "beratung"),
        ("AS 2-1 Foo", "AS2-1", "Foo"),
        ("AS-2-1 – Foo", "AS2-1", "Foo"),
        ("  A11-1 Beratung", "A11-1", "Beratung"),
        ("A11-1", "A11-1", "A11-1"),  # nothing would be left: keep the title
        ("Beratung", "A11-1", "Beratung"),
        ("Beratung", "", "Beratung"),
        ("Beratung", None, "Beratung"),
        ("Beratung", "  - ", "Beratung"),  # a code of only separators is no code
        ("EF11-1 Erziehung", "EF11-2", "Erziehung"),  # foreign code in the title is dropped too
        ("Statistik", "A.B", "Statistik"),  # regex metacharacters in the code are escaped
        ("A11-10 Beratung", "A11-1", "0 Beratung"),  # prefix match is textual, not word-wise
    ],
)
def test_strip_code_prefix(title, code, expected):
    assert _strip_code_prefix(title, code) == expected


def test_strip_code_prefix_only_removes_a_leading_code():
    assert _strip_code_prefix("Beratung A11-1 Sucht", "A11-1") == "Beratung A11-1 Sucht"


def test_strip_code_prefix_removes_the_code_once():
    assert _strip_code_prefix("A11-1 A11-1 Beratung", "A11-1") == "Beratung"


def test_strip_code_prefix_keeps_umlauts():
    assert _strip_code_prefix("PS1-1 Übung für Fortgeschrittene", "PS1-1") == "Übung für Fortgeschrittene"


def test_plan_course_title_drops_code_group_and_exam_suffix():
    row = make_module(modulname="A11-1 Beratung/Gruppe A/Prüfung", kurs_nr="A11-1")
    assert _plan_course_title(row) == "Beratung"


def test_plan_course_title_without_kurs_nr_keeps_the_title():
    assert _plan_course_title(ns(modulname="Sucht - Halbklasse 2")) == "Sucht"
    assert _plan_course_title(ns(modulname="Sucht", kurs_nr=None)) == "Sucht"


# =============================================================================
# _module_group_display
# =============================================================================


def test_module_group_display_name_derived_key_shows_only_the_base_title():
    rows = [make_module(modulname="Statistik II/Gruppe A"), make_module(modulname="Statistik II/Gruppe B")]
    assert _module_group_display("BASIS::statistik ii", rows) == "Statistik II"


def test_module_group_display_prefixes_the_modul_nr():
    rows = [make_module(modulname="AF6-1 Wissenschaftstheorien", modul_nr="AF6", kurs_nr="AF6-1")]
    assert _module_group_display("AF6", rows) == "AF6 - Wissenschaftstheorien"


def test_module_group_display_without_rows_shows_only_the_key():
    assert _module_group_display("AF6", []) == "AF6"


def test_module_group_display_orders_courses_by_kurs_nr_and_deduplicates_titles():
    rows = [
        make_module(modulname="F13-2 Qualitative Methoden", modul_nr="F13", kurs_nr="F13-2"),
        make_module(modulname="F13-1 Quantitative Methoden", modul_nr="F13", kurs_nr="F13-1"),
        make_module(modulname="F13-1 Quantitative Methoden", modul_nr="F13", kurs_nr="F13-1", wochentag="dienstag"),
    ]
    assert _module_group_display("F13", rows) == "F13 - Quantitative Methoden · Qualitative Methoden"


def test_module_group_display_same_title_in_two_courses_is_listed_once():
    rows = [
        make_module(modulname="Kolloquium", modul_nr="K1", kurs_nr="K1-1"),
        make_module(modulname="Kolloquium", modul_nr="K1", kurs_nr="K1-2"),
    ]
    assert _module_group_display("K1", rows) == "K1 - Kolloquium"


def test_module_group_display_parallel_offerings_use_their_shared_title_start():
    rows = [
        make_module(modulname="K1-1 Kolloquium Institut Allgemein", modul_nr="K1", kurs_nr="K1-1"),
        make_module(modulname="K1-1 Kolloquium Institut Mental Health", modul_nr="K1", kurs_nr="K1-1"),
    ]
    assert _module_group_display("K1", rows) == "K1 - Kolloquium Institut"


def test_module_group_display_one_shared_word_is_not_enough_to_merge_titles():
    # Only a single common token: falls back to the shortest title instead.
    rows = [
        make_module(modulname="Kolloquium Allgemein", modul_nr="K1", kurs_nr="K1-1"),
        make_module(modulname="Kolloquium Institut fuer Mental Health", modul_nr="K1", kurs_nr="K1-1"),
    ]
    assert _module_group_display("K1", rows) == "K1 - Kolloquium Allgemein"


def test_module_group_display_truncates_a_very_long_label():
    long_title = "Ein sehr langer Kurstitel " * 6
    rows = [make_module(modulname=long_title, modul_nr="L1", kurs_nr="L1-1")]
    result = _module_group_display("L1", rows)
    assert result.startswith("L1 - Ein sehr langer")
    assert result.endswith("…")
    assert len(result) == len("L1 - ") + 80


def test_module_group_display_does_not_modify_rows():
    rows = [make_module(modulname="AF6-1 Wissenschaftstheorien", modul_nr="AF6", kurs_nr="AF6-1")]
    before = [r.model_dump() for r in rows]
    _module_group_display("AF6", rows)
    assert [r.model_dump() for r in rows] == before


# =============================================================================
# _selectable_group_names / _variant_dimension / _starts_without_components
# =============================================================================


@pytest.mark.parametrize(
    "variants, expected",
    [
        ([], []),
        (["STANDARD"], []),
        (["GANZKLASSE"], []),
        (["STANDARD", "GANZKLASSE"], []),
        (["GRUPPE A"], ["GRUPPE A"]),
        (["GRUPPE A", "GRUPPE B"], ["GRUPPE A", "GRUPPE B"]),
        (["STANDARD", "GRUPPE A"], ["STANDARD", "GRUPPE A"]),  # one real group: nothing dropped
        (["STANDARD", "GRUPPE A", "GRUPPE B"], ["GRUPPE A", "GRUPPE B"]),
        (["GANZKLASSE", "GRUPPE A", "GRUPPE B", "GRUPPE C"], ["GRUPPE A", "GRUPPE B", "GRUPPE C"]),
        (["STANDARD", "GANZKLASSE", "HALBKLASSE 1", "HALBKLASSE 2"], ["HALBKLASSE 1", "HALBKLASSE 2"]),
    ],
)
def test_selectable_group_names(variants, expected):
    assert _selectable_group_names(variants) == expected


def test_selectable_group_names_returns_a_new_list_and_keeps_input():
    variants = ["GRUPPE A", "GRUPPE B"]
    result = _selectable_group_names(variants)
    assert result == variants and result is not variants
    result.append("X")
    assert variants == ["GRUPPE A", "GRUPPE B"]


@pytest.mark.parametrize(
    "part, expected",
    [
        ("HALBKLASSE 1", "HALBKLASSE"),
        ("Halbklasse 2", "HALBKLASSE"),
        ("TEILKLASSE 3", "TEILKLASSE"),
        ("DURCHFÜHRUNG 2", "DURCHFÜHRUNG"),
        ("DURCHFUEHRUNG 2", "DURCHFÜHRUNG"),
        ("durchführung 1", "DURCHFÜHRUNG"),
        ("GRUPPE A", "GRUPPE"),
        ("TK1 GRUPPE A", "GRUPPE"),
        ("STANDARD", "GRUPPE"),
        ("", "GRUPPE"),
    ],
)
def test_variant_dimension(part, expected):
    assert _variant_dimension(part) == expected


@pytest.mark.parametrize(
    "count, expected", [(0, False), (1, False), (4, False), (5, True), (6, True), (7, True), (100, True)]
)
def test_starts_without_components_threshold(count, expected):
    assert _starts_without_components(count) is expected


def test_big_module_threshold_constant_matches_the_helper():
    assert BIG_MODULE_MIN_COMPONENTS == 5
    assert _starts_without_components(BIG_MODULE_MIN_COMPONENTS - 1) is False
    assert _starts_without_components(BIG_MODULE_MIN_COMPONENTS) is True


# =============================================================================
# _family_variant_overrides
# =============================================================================


def _mk(title, **kw):
    kw.setdefault("modul_nr", "M1")
    kw.setdefault("kurs_nr", "M1-1")
    return make_module(modulname=title, **kw)


def _key(row):
    return (str(row.modul_nr or ""), str(row.kurs_nr or ""), row.modulname)


def test_family_variant_overrides_empty_input():
    assert _family_variant_overrides([]) == {}


def test_family_variant_overrides_names_parallel_offerings_by_what_follows_the_common_title():
    rows = [_mk("Forschungsplanung - Qualitativ (Mugier)"), _mk("Forschungsplanung - Quantitativ (Ulrich)")]
    assert _family_variant_overrides(rows) == {
        ("M1", "M1-1", "Forschungsplanung - Qualitativ (Mugier)"): "Qualitativ (Mugier)",
        ("M1", "M1-1", "Forschungsplanung - Quantitativ (Ulrich)"): "Quantitativ (Ulrich)",
    }


def test_family_variant_overrides_unwraps_a_label_that_is_only_a_parenthesis():
    rows = [
        _mk("Grundkurs Theorie Praxis"),
        _mk("Grundkurs Theorie Praxis (Maike)"),
        _mk("Grundkurs Theorie Praxis (Tom)"),
    ]
    overrides = _family_variant_overrides(rows)
    assert overrides == {
        _key(rows[1]): "Maike",
        _key(rows[2]): "Tom",
    }
    # the plain title is the common block: it gets no label
    assert _key(rows[0]) not in overrides


def test_family_variant_overrides_a_single_extra_title_is_not_a_group_choice():
    rows = [_mk("Beratung Methoden"), _mk("Beratung Methoden Fragestunde")]
    assert _family_variant_overrides(rows) == {}


def test_family_variant_overrides_needs_a_row_without_a_recognised_marker():
    rows = [_mk("Beratung Methoden Gruppe A"), _mk("Beratung Methoden Gruppe B")]
    assert _family_variant_overrides(rows) == {}


def test_family_variant_overrides_rows_with_a_recognised_marker_are_left_alone():
    rows = [
        _mk("Foo bar baz Extra"),
        _mk("Foo bar baz Other"),
        _mk("Foo bar baz Gruppe A"),
    ]
    overrides = _family_variant_overrides(rows)
    assert overrides == {_key(rows[0]): "Extra", _key(rows[1]): "Other"}


def test_family_variant_overrides_ignores_exam_rows():
    rows = [_mk("Foo bar"), _mk("Foo bar (Maike)"), _mk("Foo bar (Tom) / Prüfung")]
    # without the exam only one extra label remains: no group choice
    assert _family_variant_overrides(rows) == {}


def test_family_variant_overrides_exam_flagged_rows_are_ignored_too():
    rows = [_mk("Foo bar"), _mk("Foo bar (Maike)"), _mk("Foo bar (Tom)", ist_pruefung=True)]
    assert _family_variant_overrides(rows) == {}


def test_family_variant_overrides_rows_without_kurs_nr_are_ignored():
    rows = [
        _mk("Foo bar baz Alpha", kurs_nr=None),
        _mk("Foo bar baz Beta", kurs_nr=None),
        _mk("Foo bar baz", kurs_nr=None),
    ]
    assert _family_variant_overrides(rows) == {}


def test_family_variant_overrides_are_computed_per_course():
    rows = [
        _mk("Foo bar baz Alpha", kurs_nr="M1-1"),
        _mk("Foo bar baz Beta", kurs_nr="M1-1"),
        _mk("Zeta eta theta Solo", kurs_nr="M1-2"),
        _mk("Zeta eta theta", kurs_nr="M1-2"),
    ]
    overrides = _family_variant_overrides(rows)
    assert overrides == {_key(rows[0]): "Alpha", _key(rows[1]): "Beta"}


def test_family_variant_overrides_zusatzmodul_rows_are_a_separate_course():
    base = [_mk("Foo bar baz Alpha"), _mk("Foo bar baz Beta")]
    zusatz = [_mk("Foo bar baz Gamma", ist_zusatzmodul=True)]
    # two labels in the regular course, only one (a single extra title) in the Zusatzmodul one
    assert _family_variant_overrides(base + zusatz) == {_key(base[0]): "Alpha", _key(base[1]): "Beta"}


def test_family_variant_overrides_require_two_common_words():
    rows = [_mk("Foo Bar"), _mk("Foo Baz Qux Quux Quuz")]
    assert _family_variant_overrides(rows) == {}


def test_family_variant_overrides_require_a_substantial_common_prefix():
    # common prefix "Ab Cd" is only 5 chars of a 60+ character title: not the same course
    long_tail_a = "Ab Cd " + "x" * 60
    long_tail_b = "Ab Cd " + "y" * 60
    assert _family_variant_overrides([_mk(long_tail_a), _mk(long_tail_b)]) == {}


def test_family_variant_overrides_reject_labels_longer_than_60_characters():
    rows = [_mk("Foo bar " + "x" * 70), _mk("Foo bar " + "y" * 70)]
    assert _family_variant_overrides(rows) == {}


def test_family_variant_overrides_a_shared_trailing_annotation_is_not_part_of_the_label():
    rows = [_mk("Seminar Forschung Alpha (ohne Nachweis)"), _mk("Seminar Forschung Beta (ohne Nachweis)")]
    assert sorted(_family_variant_overrides(rows).values()) == ["Alpha", "Beta"]


def test_family_variant_overrides_different_annotations_stay_in_the_label():
    rows = [_mk("Seminar Forschung Alpha (Mugier)"), _mk("Seminar Forschung Beta (Ulrich)")]
    assert sorted(_family_variant_overrides(rows).values()) == ["Alpha (Mugier)", "Beta (Ulrich)"]


def test_family_variant_overrides_same_title_rows_share_one_label():
    rows = [
        _mk("Seminar Forschung Alpha"),
        _mk("Seminar Forschung Alpha", wochentag="dienstag"),
        _mk("Seminar Forschung Beta"),
    ]
    overrides = _family_variant_overrides(rows)
    assert overrides == {
        ("M1", "M1-1", "Seminar Forschung Alpha"): "Alpha",
        ("M1", "M1-1", "Seminar Forschung Beta"): "Beta",
    }


def test_family_variant_overrides_does_not_modify_the_rows():
    rows = [_mk("Foo bar baz Alpha"), _mk("Foo bar baz Beta")]
    before = [r.model_dump() for r in rows]
    _family_variant_overrides(rows)
    assert [r.model_dump() for r in rows] == before


def test_family_variant_overrides_are_deterministic_and_order_independent():
    rows = [_mk("Foo bar baz Alpha"), _mk("Foo bar baz Beta"), _mk("Foo bar baz Gamma")]
    first = _family_variant_overrides(rows)
    assert _family_variant_overrides(list(reversed(rows))) == first
    assert first == {_key(rows[0]): "Alpha", _key(rows[1]): "Beta", _key(rows[2]): "Gamma"}


# =============================================================================
# _component_display_label
# =============================================================================


def test_component_display_label_uses_shortest_title_without_the_code():
    rows = [
        make_module(modulname="A11-3 Digitale Beratung/Gruppe A", kurs_nr="A11-3"),
        make_module(modulname="A11-3 Digitale Beratung Supervision/Gruppe B", kurs_nr="A11-3"),
    ]
    assert _component_display_label("A11-3", rows) == "A11-3 · Digitale Beratung"


def test_component_display_label_name_derived_key_has_no_code_part():
    rows = [make_module(modulname="Sucht/Gruppe A"), make_module(modulname="Sucht/Gruppe B")]
    assert _component_display_label("BASIS::Sucht", rows) == "Sucht"


def test_component_display_label_truncates_the_title_part_only():
    rows = [make_module(modulname="A11-3 " + "Lang" * 30, kurs_nr="A11-3")]
    label = _component_display_label("A11-3", rows, max_len=20)
    assert label.startswith("A11-3 · ")
    assert label.endswith("…")
    assert len(label) == len("A11-3 · ") + 20


def test_component_display_label_name_derived_key_is_truncated_too():
    rows = [make_module(modulname="Wissenschaftstheoretische Grundlagen")]
    label = _component_display_label("BASIS::x", rows, max_len=12)
    assert len(label) == 12 and label.endswith("…")


def test_component_display_label_no_rows_falls_back_to_the_key():
    assert _component_display_label("A11-3", []) == "A11-3"
    assert _component_display_label("BASIS::Sucht", []) == "Sucht"


def test_component_display_label_title_equal_to_code_keeps_the_code_as_title():
    rows = [make_module(modulname="A11-3", kurs_nr="A11-3")]
    assert _component_display_label("A11-3", rows) == "A11-3 · A11-3"


# =============================================================================
# _multi_slot_exam_courses
# =============================================================================


def _exam(title="OEB11-1 Führung / Prüfung", kurs="OEB11-1", day=16):
    return make_module(modulname=title, modul_nr="OEB11", kurs_nr=kurs, datum=date(2027, 6, day))


def test_multi_slot_exam_courses_empty():
    assert _multi_slot_exam_courses([]) == []


def test_multi_slot_exam_courses_three_slots_listed_once():
    assert _multi_slot_exam_courses([_exam(day=d) for d in (16, 17, 18)]) == ["OEB11-1"]


def test_multi_slot_exam_courses_different_titles_are_not_slots():
    rows = [_exam(title="OEB11-1 Führung / Prüfung A"), _exam(title="OEB11-1 Führung / Prüfung B")]
    assert _multi_slot_exam_courses(rows) == []


def test_multi_slot_exam_courses_same_title_in_different_courses_is_not_a_slot_pair():
    rows = [_exam(kurs="A-1"), _exam(kurs="B-1")]
    assert _multi_slot_exam_courses(rows) == []


def test_multi_slot_exam_courses_sorted_and_deduplicated_over_several_courses():
    rows = [
        _exam(kurs="Z9-1"),
        _exam(kurs="Z9-1", day=17),
        _exam(kurs="A1-1"),
        _exam(kurs="A1-1", day=17),
        _exam(kurs="A1-1", day=18),
        _exam(kurs="M5-1"),
    ]
    assert _multi_slot_exam_courses(rows) == ["A1-1", "Z9-1"]


def test_multi_slot_exam_courses_name_derived_keys_lose_their_prefix():
    rows = [ns(kurs_nr=None, modulname="Statistik/Prüfung"), ns(kurs_nr=None, modulname="Statistik/Prüfung")]
    assert _multi_slot_exam_courses(rows) == ["Statistik"]


# =============================================================================
# _module_label / _module_legend_label / _module_short_code / _truncate_text
# =============================================================================


@pytest.mark.parametrize(
    "modul, kurs, title, expected",
    [
        ("A11", "A11-1", "Beratung", "A11 / A11-1 - Beratung"),
        ("A11", None, "Beratung", "A11 - Beratung"),
        (None, "A11-1", "Beratung", "A11-1 - Beratung"),
        (None, None, "Beratung", "Beratung"),
        ("", "", "Beratung", "Beratung"),
        ("  A11 ", " A11-1 ", "Beratung", "A11 / A11-1 - Beratung"),
        ("A11", "A11-1", "A11-1 Beratung", "A11 / A11-1 - Beratung"),
        ("A11", None, "A11 Beratung", "A11 - Beratung"),
        (None, "K1", "K1: Kolloquium", "K1 - Kolloquium"),
        ("A11", "A11", "Beratung", "A11 / A11 - Beratung"),
    ],
)
def test_module_label(modul, kurs, title, expected):
    assert _module_label(ns(modul_nr=modul, kurs_nr=kurs, modulname=title)) == expected


def test_module_label_strips_the_title_and_survives_missing_attributes():
    assert _module_label(ns(modulname="   Beratung  ")) == "Beratung"
    assert _module_label(ns(modulname=None)) == ""


def test_module_label_keeps_unicode_and_group_suffix():
    assert _module_label(ns(modul_nr="PS3", kurs_nr="PS3-1", modulname="Übung Kognition/Gruppe A")) == (
        "PS3 / PS3-1 - Übung Kognition/Gruppe A"
    )


@pytest.mark.parametrize(
    "modul, kurs, title, max_len, expected",
    [
        ("A11", "A11-1", "Beratung", 28, "A11-1 - Beratung"),
        ("A11", "A11", "Beratung", 28, "A11 - Beratung"),  # Kurs-Nr equals Modul-Nr: shown once
        ("A11", None, "Beratung", 28, "A11 - Beratung"),
        (None, "K1", "Beratung", 28, "K1 - Beratung"),
        (None, None, "Beratung", 28, "Beratung"),
        ("A11", "A11-1", "A11-1 Beratung", 28, "A11-1 - Beratung"),
        ("A11", "A11-1", "Wissenschaftstheorien und Methoden", 12, "A11-1 - Wissenschaf…"),
        (None, None, "Wissenschaftstheorien", 5, "Wiss…"),
    ],
)
def test_module_legend_label(modul, kurs, title, max_len, expected):
    assert _module_legend_label(ns(modul_nr=modul, kurs_nr=kurs, modulname=title), max_len) == expected


def test_module_legend_label_default_length_is_28():
    row = ns(modul_nr=None, kurs_nr=None, modulname="x" * 50)
    assert _module_legend_label(row) == "x" * 27 + "…"


def test_module_legend_label_missing_title():
    assert _module_legend_label(ns(modul_nr="A1")) == "A1 - "
    assert _module_legend_label(ns()) == ""


@pytest.mark.parametrize(
    "modul, kurs, title, expected",
    [
        ("AKP10", "AKP10-1", "Whatever", "AKP10-1"),
        ("AS1", "AS1", "Whatever", "AS1"),
        ("AS1", None, "Whatever", "AS1"),
        ("AS1", "", "Whatever", "AS1"),
        (None, "K1-2", "Whatever", "K1-2"),
        (None, None, "Statistik/Gruppe A", "Statistik"),  # base title without the group suffix
        (None, None, "Kurz", "Kurz"),
        ("  AS1 ", "  AS1", "Whatever", "AS1"),
        (None, None, "Entwicklungspsychologie", "Entwicklun"),  # first 10 characters
        (None, None, "", "Unbekannte"),
    ],
)
def test_module_short_code(modul, kurs, title, expected):
    assert _module_short_code(ns(modul_nr=modul, kurs_nr=kurs, modulname=title)) == expected


@pytest.mark.parametrize(
    "text, max_len, expected",
    [
        ("Statistik", 28, "Statistik"),
        ("Statistik", 9, "Statistik"),
        ("Statistik", 8, "Statist…"),
        ("abcdefghij", 5, "abcd…"),
        ("abcdefghij", 1, "…"),
        ("abc def ghi", 5, "abc…"),  # the cut-off space before the ellipsis is dropped
        ("  padded  ", 28, "padded"),
        (None, 5, ""),
        ("", 5, ""),
        (123456, 4, "123…"),
        ("Äpfel und Öl", 6, "Äpfel…"),
    ],
)
def test_truncate_text(text, max_len, expected):
    assert _truncate_text(text, max_len) == expected


def test_truncate_text_never_exceeds_the_limit():
    rng = random.Random(7)
    alphabet = "abc äöü-/ "
    for _ in range(200):
        text = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 60)))
        limit = rng.randint(1, 40)
        result = _truncate_text(text, limit)
        assert len(result) <= limit
        if len(text.strip()) <= limit:
            assert result == text.strip()
        else:
            assert result.endswith("…") and text.strip().startswith(result[:-1])


# =============================================================================
# _weekday_key / _weekday_keys_in_order / _blocking_weekday_keys
# =============================================================================


def test_weekday_keys_are_monday_first_and_complete():
    assert _weekday_keys_in_order() == ["montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag"]


def test_weekday_keys_in_order_returns_a_fresh_list():
    first = _weekday_keys_in_order()
    first.append("x")
    assert len(_weekday_keys_in_order()) == 7


def test_blocking_weekday_keys_are_the_five_working_days():
    keys = _blocking_weekday_keys()
    assert keys == ["montag", "dienstag", "mittwoch", "donnerstag", "freitag"]
    assert "samstag" not in keys and "sonntag" not in keys
    assert keys == _weekday_keys_in_order()[:5]


def test_blocking_weekday_keys_returns_a_fresh_list():
    keys = _blocking_weekday_keys()
    keys.clear()
    assert len(_blocking_weekday_keys()) == 5


@pytest.mark.parametrize(
    "value, expected",
    [("Montag", "montag"), (" DIENSTAG ", "dienstag"), ("mittwoch", "mittwoch")],
)
def test_weekday_key_normalises_plain_strings(value, expected):
    assert _weekday_key(ns(wochentag=value)) == expected


def test_weekday_key_reads_the_enum_value():
    assert _weekday_key(make_module(wochentag="Do")) == "donnerstag"
    assert _weekday_key(make_module(wochentag="sunday")) == "sonntag"


@pytest.mark.parametrize("name", ["montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag"])
def test_weekday_key_of_every_model_weekday_is_a_known_key(name):
    assert _weekday_key(make_module(wochentag=name)) in _weekday_keys_in_order()


# =============================================================================
# _minutes_overlap
# =============================================================================


def _slot(start, end):
    return ns(startzeit=time(*start), endzeit=time(*end))


@pytest.mark.parametrize(
    "left, right, expected",
    [
        (((8, 0), (10, 0)), ((9, 0), (11, 0)), 60),
        (((8, 0), (10, 0)), ((10, 0), (12, 0)), 0),  # touching: no overlap
        (((8, 0), (10, 0)), ((11, 0), (12, 0)), 0),  # disjoint: clamped to 0, not negative
        (((8, 0), (12, 0)), ((9, 30), (10, 15)), 45),  # contained
        (((8, 15), (10, 0)), ((8, 15), (10, 0)), 105),  # identical
        (((8, 0), (9, 0)), ((8, 59), (9, 30)), 1),  # one minute
        (((0, 0), (23, 59)), ((12, 0), (13, 0)), 60),
        (((8, 0), (9, 0)), ((7, 0), (8, 0)), 0),
    ],
)
def test_minutes_overlap_cases_are_symmetric(left, right, expected):
    a, b = _slot(*left), _slot(*right)
    assert _minutes_overlap(a, b) == expected
    assert _minutes_overlap(b, a) == expected


def test_minutes_overlap_ignores_seconds_and_works_on_real_modules():
    a = make_module(startzeit="08:15", endzeit="10:00")
    b = make_module(startzeit="09:00", endzeit="10:45")
    assert _minutes_overlap(a, b) == 60


def test_minutes_overlap_matches_a_brute_force_minute_count():
    rng = random.Random(42)
    for _ in range(300):
        s1 = rng.randint(0, 22 * 60)
        e1 = rng.randint(s1 + 1, 23 * 60 + 59)
        s2 = rng.randint(0, 22 * 60)
        e2 = rng.randint(s2 + 1, 23 * 60 + 59)
        a = _slot(divmod(s1, 60), divmod(e1, 60))
        b = _slot(divmod(s2, 60), divmod(e2, 60))
        expected = len(set(range(s1, e1)) & set(range(s2, e2)))
        assert _minutes_overlap(a, b) == expected, (s1, e1, s2, e2)


# =============================================================================
# _calendar_weeks / _modules_in_week
# =============================================================================


def test_calendar_weeks_empty_and_undated_rows():
    assert _calendar_weeks([]) == []
    assert _calendar_weeks([make_module(), make_module()]) == []


def test_calendar_weeks_counts_sessions_per_monday_and_labels_them():
    rows = [
        make_module(datum=date(2026, 9, 28)),  # Monday, KW 40
        make_module(datum=date(2026, 9, 30)),
        make_module(datum=date(2026, 10, 4)),  # Sunday of the same week
    ]
    assert _calendar_weeks(rows) == [(date(2026, 9, 28), "KW 40 (28.09.)", 3)]


def test_calendar_weeks_monday_and_next_sunday_split_correctly():
    rows = [make_module(datum=date(2027, 3, 7)), make_module(datum=date(2027, 3, 8))]
    assert [(w[0], w[2]) for w in _calendar_weeks(rows)] == [(date(2027, 3, 1), 1), (date(2027, 3, 8), 1)]


def test_calendar_weeks_are_ordered_by_real_date_over_the_year_end():
    rows = [
        make_module(datum=date(2027, 1, 12)),
        make_module(datum=date(2026, 12, 28)),
        make_module(datum=date(2026, 12, 7)),
    ]
    weeks = _calendar_weeks(rows)
    assert [w[0] for w in weeks] == [date(2026, 12, 7), date(2026, 12, 28), date(2027, 1, 11)]
    assert [w[1] for w in weeks] == ["KW 50 (07.12.)", "KW 53 (28.12.)", "KW 2 (11.01.)"]


def test_calendar_weeks_ignores_undated_rows_in_the_count():
    rows = [make_module(datum=date(2027, 3, 1)), make_module()]
    assert _calendar_weeks(rows) == [(date(2027, 3, 1), "KW 9 (01.03.)", 1)]


def test_calendar_weeks_total_equals_number_of_dated_rows():
    rng = random.Random(3)
    base = date(2027, 2, 22)
    rows = [make_module(datum=date.fromordinal(base.toordinal() + rng.randint(0, 130))) for _ in range(60)]
    weeks = _calendar_weeks(rows)
    assert sum(w[2] for w in weeks) == 60
    assert all(w[0].weekday() == 0 for w in weeks)
    assert [w[0] for w in weeks] == sorted(w[0] for w in weeks)


def test_modules_in_week_includes_monday_and_sunday_but_not_the_neighbours():
    monday = date(2027, 3, 1)
    rows = [
        make_module(modulname="Vorwoche", datum=date(2027, 2, 28)),
        make_module(modulname="Montag", datum=date(2027, 3, 1)),
        make_module(modulname="Mitte", datum=date(2027, 3, 4)),
        make_module(modulname="Sonntag", datum=date(2027, 3, 7)),
        make_module(modulname="Folgewoche", datum=date(2027, 3, 8)),
    ]
    assert [m.modulname for m in _modules_in_week(rows, monday)] == ["Montag", "Mitte", "Sonntag"]


def test_modules_in_week_keeps_undated_rows_and_input_order():
    rows = [
        make_module(modulname="Datiert", datum=date(2027, 3, 2)),
        make_module(modulname="Wiederkehrend"),
        make_module(modulname="Anderswo", datum=date(2027, 4, 2)),
    ]
    assert [m.modulname for m in _modules_in_week(rows, date(2027, 3, 1))] == ["Datiert", "Wiederkehrend"]


def test_modules_in_week_empty_input_and_input_not_modified():
    assert _modules_in_week([], date(2027, 3, 1)) == []
    rows = [make_module(datum=date(2027, 3, 2)), make_module(datum=date(2027, 5, 2))]
    snapshot = list(rows)
    _modules_in_week(rows, date(2027, 3, 1))
    assert rows == snapshot


def test_modules_in_week_partitions_the_dated_rows_over_calendar_weeks():
    rng = random.Random(11)
    base = date(2026, 12, 14)
    rows = [make_module(datum=date.fromordinal(base.toordinal() + rng.randint(0, 60))) for _ in range(40)]
    weeks = _calendar_weeks(rows)
    seen = []
    for monday, _label, count in weeks:
        in_week = _modules_in_week(rows, monday)
        assert len(in_week) == count
        seen.extend(id(m) for m in in_week)
    assert sorted(seen) == sorted(id(m) for m in rows)


# =============================================================================
# semester_label
# =============================================================================


@pytest.mark.parametrize(
    "day, expected",
    [
        (None, ""),
        (date(2027, 2, 1), "FS27"),
        (date(2027, 2, 22), "FS27"),
        (date(2027, 8, 31), "FS27"),
        (date(2027, 9, 1), "HS27"),
        (date(2026, 9, 14), "HS26"),
        (date(2026, 12, 31), "HS26"),
        (date(2027, 1, 1), "HS26"),  # January belongs to the autumn semester of the year before
        (date(2027, 1, 31), "HS26"),
        (date(2028, 2, 29), "FS28"),
        (date(2000, 3, 1), "FS00"),
        (date(2009, 10, 1), "HS09"),
        (date(2100, 1, 15), "HS99"),
    ],
)
def test_semester_label(day, expected):
    assert semester_label(day) == expected


def test_semester_label_every_day_of_a_year_is_fs_or_hs_with_the_right_boundaries():
    labels = {}
    day = date(2027, 1, 1)
    while day.year == 2027:
        labels[day] = semester_label(day)
        day = date.fromordinal(day.toordinal() + 1)
    fs_days = [d for d, label in labels.items() if label == "FS27"]
    assert min(fs_days) == date(2027, 2, 1) and max(fs_days) == date(2027, 8, 31)
    assert all(label in {"FS27", "HS26", "HS27"} for label in labels.values())


# =============================================================================
# _assign_weekday_lanes
# =============================================================================


def _lane_slot(start, end, name=""):
    return {"start": start, "end": end, "name": name}


def test_assign_weekday_lanes_empty_day_needs_one_lane():
    assert _assign_weekday_lanes([]) == 1


def test_assign_weekday_lanes_single_slot_is_lane_zero():
    slots = [_lane_slot("08:15:00", "10:00:00")]
    assert _assign_weekday_lanes(slots) == 1
    assert slots[0]["lane"] == 0


def test_assign_weekday_lanes_back_to_back_slots_share_a_lane():
    slots = [_lane_slot("08:00:00", "10:00:00", "a"), _lane_slot("10:00:00", "12:00:00", "b")]
    assert _assign_weekday_lanes(slots) == 1
    assert [s["lane"] for s in slots] == [0, 0]


def test_assign_weekday_lanes_overlap_opens_a_second_lane():
    slots = [_lane_slot("08:00:00", "10:00:00", "a"), _lane_slot("09:59:00", "11:00:00", "b")]
    assert _assign_weekday_lanes(slots) == 2
    assert [s["lane"] for s in slots] == [0, 1]


def test_assign_weekday_lanes_equal_start_longer_slot_gets_the_first_lane():
    slots = [_lane_slot("08:00:00", "09:00:00", "short"), _lane_slot("08:00:00", "11:00:00", "long")]
    _assign_weekday_lanes(slots)
    lanes = {s["name"]: s["lane"] for s in slots}
    assert lanes == {"long": 0, "short": 1}


def test_assign_weekday_lanes_reuses_a_freed_lane():
    slots = [
        _lane_slot("08:00:00", "12:00:00", "block"),
        _lane_slot("08:00:00", "09:00:00", "x"),
        _lane_slot("09:00:00", "10:00:00", "y"),
        _lane_slot("10:00:00", "11:00:00", "z"),
    ]
    assert _assign_weekday_lanes(slots) == 2
    assert {s["name"]: s["lane"] for s in slots} == {"block": 0, "x": 1, "y": 1, "z": 1}


def test_assign_weekday_lanes_three_way_conflict():
    slots = [_lane_slot("09:00:00", "10:00:00", n) for n in "abc"]
    assert _assign_weekday_lanes(slots) == 3
    assert sorted(s["lane"] for s in slots) == [0, 1, 2]


def test_assign_weekday_lanes_input_order_is_kept_and_other_keys_survive():
    slots = [_lane_slot("13:00:00", "14:00:00", "late"), _lane_slot("08:00:00", "09:00:00", "early")]
    _assign_weekday_lanes(slots)
    assert [s["name"] for s in slots] == ["late", "early"]
    assert all(set(s) == {"start", "end", "name", "lane"} for s in slots)
    assert [s["lane"] for s in slots] == [0, 0]


def test_assign_weekday_lanes_is_idempotent():
    slots = [
        _lane_slot("08:00:00", "10:00:00", "a"),
        _lane_slot("09:00:00", "11:00:00", "b"),
        _lane_slot("10:00:00", "12:00:00", "c"),
    ]
    first_count = _assign_weekday_lanes(slots)
    first = [s["lane"] for s in slots]
    assert _assign_weekday_lanes(slots) == first_count
    assert [s["lane"] for s in slots] == first


def test_assign_weekday_lanes_ignores_the_seconds_part():
    slots = [_lane_slot("08:00:59", "09:00:00"), _lane_slot("09:00:00", "10:00:30")]
    assert _assign_weekday_lanes(slots) == 1


def test_assign_weekday_lanes_random_days_are_valid_and_use_the_minimum_number_of_lanes():
    rng = random.Random(2027)
    for _ in range(150):
        count = rng.randint(1, 12)
        slots = []
        for i in range(count):
            start = rng.randint(7 * 60, 19 * 60)
            end = start + rng.choice([45, 60, 90, 120, 180])
            slots.append(
                _lane_slot(f"{start // 60:02d}:{start % 60:02d}:00", f"{end // 60:02d}:{end % 60:02d}:00", str(i))
            )
        lanes_needed = _assign_weekday_lanes(slots)

        def minutes(value):
            hours, mins, _secs = value.split(":")
            return int(hours) * 60 + int(mins)

        # 1) lane numbers are 0-based and within range
        assert {s["lane"] for s in slots} <= set(range(lanes_needed))
        # 2) no two slots in one lane overlap
        for lane in range(lanes_needed):
            in_lane = sorted((minutes(s["start"]), minutes(s["end"])) for s in slots if s["lane"] == lane)
            for (_s1, e1), (s2, _e2) in zip(in_lane, in_lane[1:]):
                assert e1 <= s2
        # 3) the lane count equals the maximum number of simultaneous slots (the optimum)
        starts = [minutes(s["start"]) for s in slots]
        depth = max(sum(1 for s in slots if minutes(s["start"]) <= t < minutes(s["end"])) for t in starts)
        assert lanes_needed == depth


# =============================================================================
# _mark_exam_sessions / _mark_conflicted_sessions
# =============================================================================


def _figure(customdata, line_color="white", line_width=1):
    marker = dict(line=dict(color=line_color, width=line_width))
    scatter = go.Scatter(
        x=list(range(len(customdata))), y=[1] * len(customdata), mode="markers", marker=marker, customdata=customdata
    )
    return go.Figure(scatter)


def test_mark_exam_sessions_figure_without_traces_is_fine():
    fig = go.Figure()
    _mark_exam_sessions(fig)
    _mark_conflicted_sessions(fig)
    assert len(fig.data) == 0


def test_mark_exam_sessions_trace_without_customdata_is_skipped():
    fig = go.Figure(go.Scatter(x=[1, 2], y=[1, 2], mode="markers", marker=dict(line=dict(color="white", width=1))))
    _mark_exam_sessions(fig)
    assert fig.data[0].marker.line.color == "white"
    assert fig.data[0].marker.line.width == 1


def test_mark_exam_sessions_without_selection_flag_every_exam_is_red_and_thick():
    fig = _figure([[True], [False], [True]], line_color="black", line_width=2)
    _mark_exam_sessions(fig)
    line = fig.data[0].marker.line
    assert line.color == (course_logic._EXAM_MARKER_COLOR, "black", course_logic._EXAM_MARKER_COLOR)
    assert line.width == (3, 2, 3)


def test_mark_exam_sessions_uses_a_default_outline_when_the_trace_has_none():
    fig = go.Figure(go.Scatter(x=[1, 2], y=[1, 2], mode="markers", customdata=[[True], [False]]))
    _mark_exam_sessions(fig)
    line = fig.data[0].marker.line
    assert line.color == (course_logic._EXAM_MARKER_COLOR, "rgba(255,255,255,0.6)")
    assert line.width == (3, 1)


def test_mark_exam_sessions_with_selected_index_distinguishes_three_cases():
    # columns: is_exam, <unused>, is_selected
    fig = _figure([[True, 0, True], [True, 0, False], [False, 0, True], [False, 0, False]])
    _mark_exam_sessions(fig, selected_index=2)
    line = fig.data[0].marker.line
    assert line.color == (
        course_logic._EXAM_MARKER_COLOR,  # selected exam: loud
        course_logic._EXAM_MARKER_COLOR_UNSELECTED,  # offered but not chosen exam: muted
        "white",  # plain sessions keep the outline
        "white",
    )
    assert line.width == (3, 3, 1, 1)


def test_mark_exam_sessions_selected_index_with_no_exam_changes_nothing():
    fig = _figure([[False, True], [False, False]])
    _mark_exam_sessions(fig, selected_index=1)
    assert fig.data[0].marker.line.color == "white"


def test_mark_exam_sessions_only_touches_traces_that_contain_an_exam():
    fig = go.Figure()
    for flags in ([[True]], [[False]]):
        marker = dict(line=dict(color="white", width=1))
        fig.add_trace(go.Scatter(x=[1], y=[1], mode="markers", marker=marker, customdata=flags))
    _mark_exam_sessions(fig)
    assert fig.data[0].marker.line.color == (course_logic._EXAM_MARKER_COLOR,)
    assert fig.data[1].marker.line.color == "white"


def test_mark_exam_sessions_treats_truthy_values_as_exam_flags():
    fig = _figure([[1], [0], ["x"], [""]])
    _mark_exam_sessions(fig)
    colors = fig.data[0].marker.line.color
    assert colors == (course_logic._EXAM_MARKER_COLOR, "white", course_logic._EXAM_MARKER_COLOR, "white")


def test_mark_conflicted_sessions_trace_without_customdata_is_skipped():
    fig = go.Figure(go.Scatter(x=[1], y=[1], mode="markers", marker=dict(line=dict(color="white", width=1))))
    _mark_conflicted_sessions(fig)
    assert fig.data[0].marker.line.color == "white"


def test_mark_conflicted_sessions_without_any_conflict_changes_nothing():
    fig = _figure([[True, False], [False, False]])
    _mark_conflicted_sessions(fig)
    assert fig.data[0].marker.line.color == "white"
    assert fig.data[0].marker.line.width == 1


def test_mark_conflicted_sessions_scalar_outline_is_expanded_per_point():
    fig = _figure([[False, True], [False, False]], line_color="white", line_width=1)
    _mark_conflicted_sessions(fig)
    line = fig.data[0].marker.line
    assert line.color == (course_logic._CONFLICT_MARKER_COLOR, "white")
    assert line.width == (4, 1)


def test_mark_conflicted_sessions_missing_outline_falls_back_to_defaults():
    fig = go.Figure(go.Scatter(x=[1, 2], y=[1, 2], mode="markers", customdata=[[False, False], [False, True]]))
    _mark_conflicted_sessions(fig)
    line = fig.data[0].marker.line
    assert line.color == ("rgba(255,255,255,0.6)", course_logic._CONFLICT_MARKER_COLOR)
    assert line.width == (1, 4)


def test_mark_conflicted_sessions_keeps_the_exam_outline_of_non_conflicting_points():
    # exam, no conflict | exam + conflict | plain + conflict | plain
    fig = _figure([[True, False], [True, True], [False, True], [False, False]])
    _mark_exam_sessions(fig)
    _mark_conflicted_sessions(fig)
    line = fig.data[0].marker.line
    assert line.color == (
        course_logic._EXAM_MARKER_COLOR,
        course_logic._CONFLICT_MARKER_COLOR,
        course_logic._CONFLICT_MARKER_COLOR,
        "white",
    )
    assert line.width == (3, 4, 4, 1)


def test_mark_conflicted_sessions_honours_a_custom_conflict_index():
    fig = _figure([[False, False, True], [False, True, False]])
    _mark_conflicted_sessions(fig, conflict_index=2)
    assert fig.data[0].marker.line.color == (course_logic._CONFLICT_MARKER_COLOR, "white")


def test_mark_conflicted_sessions_only_touches_traces_with_a_conflict():
    fig = go.Figure()
    for flags in ([[False, True]], [[False, False]]):
        marker = dict(line=dict(color="white", width=1))
        fig.add_trace(go.Scatter(x=[1], y=[1], mode="markers", marker=marker, customdata=flags))
    _mark_conflicted_sessions(fig)
    assert fig.data[0].marker.line.color == (course_logic._CONFLICT_MARKER_COLOR,)
    assert fig.data[1].marker.line.color == "white"


def test_marker_helpers_do_not_alter_the_customdata():
    data = [[True, True], [False, False]]
    fig = _figure(copy.deepcopy(data))
    _mark_exam_sessions(fig)
    _mark_conflicted_sessions(fig)
    assert [list(row) for row in fig.data[0].customdata] == data


def test_module_group_display_exactly_two_shared_words_are_enough_to_merge_titles():
    # boundary of the "at least two common words" rule: two shared words merge, the shortest title is not used
    rows = [
        make_module(modulname="Kolloquium Institut Allgemein", modul_nr="K1", kurs_nr="K1-1"),
        make_module(modulname="Kolloquium Institut Mental Health", modul_nr="K1", kurs_nr="K1-1"),
    ]
    assert _module_group_display("K1", rows) == "K1 - Kolloquium Institut"


def test_module_group_display_shared_words_must_be_a_prefix_not_just_common_words():
    rows = [
        make_module(modulname="Kolloquium Institut Allgemein", modul_nr="K1", kurs_nr="K1-1"),
        make_module(modulname="Kolloquium Forschung und Institut", modul_nr="K1", kurs_nr="K1-1"),
    ]
    # only "Kolloquium" is a shared start -> shortest title wins
    assert _module_group_display("K1", rows) == "K1 - Kolloquium Institut Allgemein"


def test_family_variant_overrides_prefix_exactly_40_percent_of_the_shortest_title_still_counts():
    # boundary: the shared start "AB C" (4 characters) is exactly 40 % of the shortest title (10 characters)
    rows = [_mk("AB C Alpha"), _mk("AB C Betas")]
    assert _family_variant_overrides(rows) == {_key(rows[0]): "Alpha", _key(rows[1]): "Betas"}


def test_family_variant_overrides_prefix_below_40_percent_of_the_shortest_title_is_ignored():
    # "AB C" is only 4 of 12 characters (33 %): too little in common to call the rows parallel offerings
    rows = [_mk("AB C Alphabet"), _mk("AB C Betas11")]
    assert min(len(r.modulname) for r in rows) == 12
    assert _family_variant_overrides(rows) == {}


def test_family_variant_overrides_label_of_exactly_60_characters_is_still_accepted():
    long_label = "x" * 60
    rows = [_mk("Kolloquium Institut Kurz"), _mk(f"Kolloquium Institut {long_label}")]
    assert _family_variant_overrides(rows) == {_key(rows[0]): "Kurz", _key(rows[1]): long_label}


def test_family_variant_overrides_label_longer_than_60_characters_is_not_a_group_name():
    rows = [_mk("Kolloquium Institut Kurz"), _mk(f"Kolloquium Institut {'x' * 61}")]
    assert _family_variant_overrides(rows) == {}
