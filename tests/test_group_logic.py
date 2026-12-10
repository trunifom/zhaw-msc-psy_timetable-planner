"""
Direct tests for src/group_logic.py: which group ("Halbklasse 1", "Gruppe A", ...)
a session belongs to, which groups of a course the student picked and which
courses still have an undecided group.

The functions are pure functions of ZHAWModule objects; the only outside input is
`st.session_state["variant_overrides"]` (title-based group labels of one upload),
which an autouse fixture clears before and after every test.
"""

import copy

import pytest
import streamlit as st

from group_logic import (
    _component_group_dimensions,
    _component_selected_rows,
    _module_variant,
    _module_variant_label,
    _partner_label,
    _selected_course_variants,
    _short_code_with_group,
    _undecided_group_courses,
    _variant_parts,
)

from .test_app_helpers import make_module

_STATE_KEYS = ("variant_overrides", "ui_language")


@pytest.fixture(autouse=True)
def _clean_session_state():
    def _clear():
        for key in _STATE_KEYS:
            if key in st.session_state:
                del st.session_state[key]

    _clear()
    yield
    _clear()


def mk(title, kurs="A11-1", modul="A11", **kw):
    """A module with a Kurs-/Modul-Nr; title carries the group suffix."""
    return make_module(modulname=title, kurs_nr=kurs, modul_nr=modul, **kw)


# --------------------------------------------------------------------------
# _module_variant
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "title, expected",
    [
        ("Statistik II", ""),
        ("Statistik II/Gruppe A", "GRUPPE A"),
        ("Statistik II - Gruppe b", "GRUPPE B"),
        ("Statistik II Gr. C", "GRUPPE C"),
        ("Grundlagen - Halbklasse 1", "HALBKLASSE 1"),
        ("Supervision/Teilklasse 3", "TEILKLASSE 3"),
        ("Seminar/Durchführung 2", "DURCHFÜHRUNG 2"),
        ("Suchtberatung: Ganzklasse", "GANZKLASSE"),
        ("Statistik II/Gruppe A/Prüfung", "GRUPPE A | PRUEFUNG"),
        ("Statistik II/Prüfung", "PRUEFUNG"),
        ("Kurs/Halbklasse 1/Gruppe A", "HALBKLASSE 1 | GRUPPE A"),
        ("Kurs/Durchführung 1 / Gruppen C", "DURCHFÜHRUNG 1 | GRUPPE C"),
        ("Gruppe der Primaten", ""),
    ],
)
def test_module_variant_reads_the_title_marker(title, expected):
    assert _module_variant(mk(title)) == expected


def test_module_variant_without_overrides_in_session_is_empty():
    assert "variant_overrides" not in st.session_state
    assert _module_variant(mk("Kolloquium Institut A")) == ""


@pytest.mark.parametrize("empty", [None, {}])
def test_module_variant_tolerates_empty_overrides(empty):
    st.session_state["variant_overrides"] = empty
    assert _module_variant(mk("Kolloquium")) == ""


def test_module_variant_falls_back_to_family_override():
    st.session_state["variant_overrides"] = {("A11", "A11-1", "ZRM-Grundkurs (Tamara Schneider)"): "Tamara Schneider"}
    assert _module_variant(mk("ZRM-Grundkurs (Tamara Schneider)")) == "Tamara Schneider"


def test_module_variant_override_needs_the_full_key():
    st.session_state["variant_overrides"] = {("A11", "A11-1", "Kolloquium X"): "X"}
    assert _module_variant(mk("Kolloquium X")) == "X"
    assert _module_variant(mk("Kolloquium X", kurs="A11-2")) == ""
    assert _module_variant(mk("Kolloquium X", modul="B12")) == ""
    assert _module_variant(mk("Kolloquium Y")) == ""


def test_module_variant_override_for_module_without_numbers_uses_empty_strings():
    st.session_state["variant_overrides"] = {("", "", "Kolloquium X"): "X"}
    assert _module_variant(make_module(modulname="Kolloquium X")) == "X"


def test_module_variant_title_marker_wins_over_override():
    st.session_state["variant_overrides"] = {("A11", "A11-1", "Stat/Gruppe A"): "Something Else"}
    assert _module_variant(mk("Stat/Gruppe A")) == "GRUPPE A"


def test_module_variant_does_not_modify_overrides():
    overrides = {("A11", "A11-1", "Kurs"): "Lbl"}
    st.session_state["variant_overrides"] = overrides
    _module_variant(mk("Kurs"))
    assert overrides == {("A11", "A11-1", "Kurs"): "Lbl"}


# --------------------------------------------------------------------------
# _module_variant_label
# --------------------------------------------------------------------------
def test_module_variant_label_is_standard_without_a_variant():
    assert _module_variant_label(mk("Statistik")) == "STANDARD"


def test_module_variant_label_is_the_variant_when_there_is_one():
    assert _module_variant_label(mk("Statistik/Gruppe B")) == "GRUPPE B"


def test_module_variant_label_uses_override():
    st.session_state["variant_overrides"] = {("A11", "A11-1", "Kurs"): "Quantitativ"}
    assert _module_variant_label(mk("Kurs")) == "Quantitativ"


def test_module_variant_label_distinguishes_exam_from_standard():
    assert _module_variant_label(mk("Statistik/Prüfung")) == "PRUEFUNG"


# --------------------------------------------------------------------------
# _variant_parts
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "title, expected",
    [
        ("Statistik", []),
        ("Statistik/Gruppe A", [("GRUPPE", "GRUPPE A")]),
        ("Statistik/Halbklasse 2", [("HALBKLASSE", "HALBKLASSE 2")]),
        ("Statistik/Teilklasse 1", [("TEILKLASSE", "TEILKLASSE 1")]),
        ("Statistik/Durchführung 3", [("DURCHFÜHRUNG", "DURCHFÜHRUNG 3")]),
        ("Statistik/Durchfuehrung 3", [("DURCHFÜHRUNG", "DURCHFUEHRUNG 3")]),
        ("Statistik/Ganzklasse", []),
        ("Statistik/Prüfung", []),
        ("Statistik/Gruppe A/Prüfung", [("GRUPPE", "GRUPPE A")]),
        ("Statistik/Halbklasse 1/Gruppe A", [("HALBKLASSE", "HALBKLASSE 1"), ("GRUPPE", "GRUPPE A")]),
        ("Statistik/Durchführung 1/Gruppe C", [("DURCHFÜHRUNG", "DURCHFÜHRUNG 1"), ("GRUPPE", "GRUPPE C")]),
    ],
)
def test_variant_parts_dimension_and_value(title, expected):
    assert _variant_parts(mk(title)) == expected


@pytest.mark.parametrize("marker", ["PRUEFUNG", "pruefung", "Pruefung", "GANZKLASSE", "ganzklasse", "Ganzklasse"])
def test_variant_parts_drops_exam_and_ganzklasse_markers_from_overrides_in_any_case(marker):
    st.session_state["variant_overrides"] = {("A11", "A11-1", "Kurs"): marker}
    assert _variant_parts(mk("Kurs")) == []


def test_variant_parts_strips_whitespace_and_skips_empty_parts_from_overrides():
    st.session_state["variant_overrides"] = {("A11", "A11-1", "Kurs"): "  Gruppe A  |  | Halbklasse 1 "}
    assert _variant_parts(mk("Kurs")) == [("GRUPPE", "Gruppe A"), ("HALBKLASSE", "Halbklasse 1")]


def test_variant_parts_title_based_label_counts_as_a_group_choice():
    st.session_state["variant_overrides"] = {("A11", "A11-1", "K (Maike Vogel)"): "Maike Vogel"}
    assert _variant_parts(mk("K (Maike Vogel)")) == [("GRUPPE", "Maike Vogel")]


def test_variant_parts_returns_independent_lists():
    row = mk("Statistik/Gruppe A")
    first = _variant_parts(row)
    first.append(("X", "Y"))
    assert _variant_parts(row) == [("GRUPPE", "GRUPPE A")]


# --------------------------------------------------------------------------
# _component_group_dimensions
# --------------------------------------------------------------------------
def test_dimensions_empty_rows():
    assert _component_group_dimensions([]) == {}


def test_dimensions_single_value_is_nothing_to_choose():
    rows = [mk("K/Gruppe A"), mk("K/Gruppe A")]
    assert _component_group_dimensions(rows) == {}


def test_dimensions_only_common_rows():
    assert _component_group_dimensions([mk("Kurs"), mk("K/Ganzklasse"), mk("K/Prüfung")]) == {}


def test_dimensions_two_groups_sorted_and_deduplicated():
    rows = [mk("K/Gruppe C"), mk("K/Gruppe A"), mk("K/Gruppe B"), mk("K/Gruppe A")]
    assert _component_group_dimensions(rows) == {"GRUPPE": ["GRUPPE A", "GRUPPE B", "GRUPPE C"]}


def test_dimensions_exam_and_common_rows_do_not_add_values():
    rows = [mk("K/Gruppe A"), mk("K/Gruppe B"), mk("K/Gruppe A/Prüfung"), mk("Kurs")]
    assert _component_group_dimensions(rows) == {"GRUPPE": ["GRUPPE A", "GRUPPE B"]}


def test_dimensions_independent_kinds_are_listed_separately_and_sorted_by_kind():
    rows = [
        mk("K/Halbklasse 1/Gruppe A"),
        mk("K/Halbklasse 2/Gruppe B"),
        mk("K/Halbklasse 1/Gruppe B"),
    ]
    assert _component_group_dimensions(rows) == {
        "GRUPPE": ["GRUPPE A", "GRUPPE B"],
        "HALBKLASSE": ["HALBKLASSE 1", "HALBKLASSE 2"],
    }
    assert list(_component_group_dimensions(rows)) == ["GRUPPE", "HALBKLASSE"]


def test_dimensions_kind_with_one_value_is_left_out_while_the_other_stays():
    rows = [mk("K/Halbklasse 1/Gruppe A"), mk("K/Halbklasse 1/Gruppe B")]
    assert _component_group_dimensions(rows) == {"GRUPPE": ["GRUPPE A", "GRUPPE B"]}


def test_dimensions_durchfuehrung_and_gruppe():
    rows = [mk("K/Durchführung 1/Gruppe C"), mk("K/Durchführung 2/Gruppe C")]
    assert _component_group_dimensions(rows) == {"DURCHFÜHRUNG": ["DURCHFÜHRUNG 1", "DURCHFÜHRUNG 2"]}


def test_dimensions_does_not_modify_rows():
    rows = [mk("K/Gruppe A"), mk("K/Gruppe B")]
    before = copy.deepcopy(rows)
    _component_group_dimensions(rows)
    assert rows == before


# --------------------------------------------------------------------------
# _component_selected_rows
# --------------------------------------------------------------------------
def _group_rows():
    common = mk("Kurs")
    ga = mk("K/Gruppe A")
    gb = mk("K/Gruppe B")
    return common, ga, gb


def test_selected_rows_excluded_component_contributes_nothing():
    common, ga, gb = _group_rows()
    assert _component_selected_rows([common, ga, gb], False, {"GRUPPE": ["GRUPPE A"]}) == []
    assert _component_selected_rows([], False, {}) == []


def test_selected_rows_included_without_choices_keeps_everything():
    rows = list(_group_rows())
    assert _component_selected_rows(rows, True, {}) == rows


def test_selected_rows_empty_rows():
    assert _component_selected_rows([], True, {"GRUPPE": ["GRUPPE A"]}) == []


def test_selected_rows_filters_to_chosen_group_and_keeps_common_rows():
    common, ga, gb = _group_rows()
    result = _component_selected_rows([common, ga, gb], True, {"GRUPPE": ["GRUPPE A"]})
    assert result == [common, ga]
    assert gb not in result


def test_selected_rows_several_chosen_values_of_one_kind():
    common, ga, gb = _group_rows()
    gc = mk("K/Gruppe C")
    result = _component_selected_rows([common, ga, gb, gc], True, {"GRUPPE": ["GRUPPE A", "GRUPPE C"]})
    assert result == [common, ga, gc]


def test_selected_rows_empty_choice_list_drops_every_row_of_that_kind_but_keeps_common():
    common, ga, gb = _group_rows()
    assert _component_selected_rows([common, ga, gb], True, {"GRUPPE": []}) == [common]


def test_selected_rows_ganzklasse_and_exam_without_group_are_always_kept():
    ganz = mk("K/Ganzklasse")
    exam = mk("K/Prüfung")
    ga = mk("K/Gruppe A")
    gb = mk("K/Gruppe B")
    result = _component_selected_rows([ganz, exam, ga, gb], True, {"GRUPPE": ["GRUPPE B"]})
    assert result == [ganz, exam, gb]


def test_selected_rows_exam_of_a_group_follows_that_group():
    exam_a = mk("K/Gruppe A/Prüfung")
    exam_b = mk("K/Gruppe B/Prüfung")
    assert _component_selected_rows([exam_a, exam_b], True, {"GRUPPE": ["GRUPPE B"]}) == [exam_b]


def test_selected_rows_all_kinds_must_match():
    r11 = mk("K/Halbklasse 1/Gruppe A")
    r12 = mk("K/Halbklasse 1/Gruppe B")
    r21 = mk("K/Halbklasse 2/Gruppe A")
    r22 = mk("K/Halbklasse 2/Gruppe B")
    chosen = {"HALBKLASSE": ["HALBKLASSE 1"], "GRUPPE": ["GRUPPE B"]}
    assert _component_selected_rows([r11, r12, r21, r22], True, chosen) == [r12]


def test_selected_rows_kind_not_offered_never_filters():
    r1 = mk("K/Halbklasse 1/Gruppe A")
    r2 = mk("K/Halbklasse 1/Gruppe B")
    # only the Gruppe choice is offered/stored, the Halbklasse one is absent -> no filtering by it
    assert _component_selected_rows([r1, r2], True, {"GRUPPE": ["GRUPPE A"]}) == [r1]


def test_selected_rows_choice_for_unrelated_kind_is_ignored():
    common, ga, gb = _group_rows()
    assert _component_selected_rows([common, ga, gb], True, {"HALBKLASSE": ["HALBKLASSE 1"]}) == [common, ga, gb]


def test_selected_rows_keeps_input_order_and_returns_a_new_list():
    common, ga, gb = _group_rows()
    rows = [gb, common, ga]
    result = _component_selected_rows(rows, True, {})
    assert result == rows
    assert result is not rows


def test_selected_rows_does_not_modify_inputs():
    common, ga, gb = _group_rows()
    rows = [common, ga, gb]
    chosen = {"GRUPPE": ["GRUPPE A"]}
    _component_selected_rows(rows, True, chosen)
    assert rows == [common, ga, gb]
    assert chosen == {"GRUPPE": ["GRUPPE A"]}


def test_selected_rows_match_is_exact_not_case_insensitive():
    ga = mk("K/Gruppe A")
    assert _component_selected_rows([ga], True, {"GRUPPE": ["gruppe a"]}) == []


# --------------------------------------------------------------------------
# _partner_label
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "title, expected",
    [
        ("Statistik", "A11-1"),
        ("Statistik/Gruppe A", "A11-1 Gruppe A"),
        ("Statistik - Halbklasse 2", "A11-1 Halbklasse 2"),
        ("Seminar/Durchführung 2", "A11-1 Durchführung 2"),
        ("Statistik/Ganzklasse", "A11-1 Ganzklasse"),
    ],
)
def test_partner_label_kurs_nr_and_title_cased_variant(title, expected):
    assert _partner_label(mk(title)) == expected


def test_partner_label_without_kurs_nr_uses_the_base_title():
    assert _partner_label(make_module(modulname="Statistik/Gruppe A")) == "Statistik Gruppe A"
    assert _partner_label(make_module(modulname="Statistik")) == "Statistik"


def test_partner_label_blank_kurs_nr_is_treated_as_missing():
    assert _partner_label(mk("Statistik", kurs="  ")) == "Statistik"


def test_partner_label_keeps_spelling_of_title_based_labels():
    st.session_state["variant_overrides"] = {("A11", "A11-1", "ZRM (Maike Vogel)"): "Maike Vogel"}
    assert _partner_label(mk("ZRM (Maike Vogel)")) == "A11-1 Maike Vogel"


def test_partner_label_has_no_surrounding_whitespace():
    label = _partner_label(mk("Statistik/Gruppe A"))
    assert label == label.strip()


# --------------------------------------------------------------------------
# _selected_course_variants
# --------------------------------------------------------------------------
def test_selected_course_variants_empty_inputs():
    assert _selected_course_variants([], []) == {}
    assert _selected_course_variants([mk("K/Gruppe A")], []) == {}
    assert _selected_course_variants([], [mk("K/Gruppe A")]) == {}


def test_selected_course_variants_groups_all_rows_of_the_selected_course_by_label():
    ga1, ga2, gb, common = mk("K/Gruppe A"), mk("K/Gruppe A"), mk("K/Gruppe B"), mk("Kurs")
    result = _selected_course_variants([ga1], [ga1, ga2, gb, common])
    assert result == {("A11", "A11-1", False): {"GRUPPE A": [ga1, ga2], "GRUPPE B": [gb], "STANDARD": [common]}}


def test_selected_course_variants_rows_of_unselected_courses_are_left_out():
    sel = mk("K/Gruppe A", kurs="A11-1")
    other = mk("L/Gruppe A", kurs="A11-2")
    result = _selected_course_variants([sel], [sel, other])
    assert list(result) == [("A11", "A11-1", False)]


def test_selected_course_variants_courses_without_kurs_nr_are_skipped():
    a = make_module(modulname="K/Gruppe A")
    b = make_module(modulname="K/Gruppe B")
    assert _selected_course_variants([a], [a, b]) == {}
    blank = mk("K/Gruppe A", kurs="  ")
    assert _selected_course_variants([blank], [blank]) == {}


def test_selected_course_variants_exam_rows_are_neither_trigger_nor_member():
    ga = mk("K/Gruppe A")
    exam = mk("K/Gruppe A/Prüfung")
    flagged = mk("K/Gruppe B", ist_pruefung=True)
    assert _selected_course_variants([exam], [ga, exam]) == {}
    result = _selected_course_variants([ga], [ga, exam, flagged])
    assert result == {("A11", "A11-1", False): {"GRUPPE A": [ga]}}


def test_selected_course_variants_zusatzmodul_is_its_own_course_identity():
    master = mk("K/Gruppe A")
    zusatz = mk("K/Gruppe A", ist_zusatzmodul=True)
    result = _selected_course_variants([master], [master, zusatz])
    assert result == {("A11", "A11-1", False): {"GRUPPE A": [master]}}
    both = _selected_course_variants([master, zusatz], [master, zusatz])
    assert set(both) == {("A11", "A11-1", False), ("A11", "A11-1", True)}


def test_selected_course_variants_rows_only_come_from_all_modules():
    sel = mk("K/Gruppe A")
    result = _selected_course_variants([sel], [])
    assert result == {}


def test_selected_course_variants_keeps_the_order_of_all_modules():
    rows = [mk("K/Gruppe B"), mk("K/Gruppe A"), mk("K/Gruppe B")]
    result = _selected_course_variants([rows[1]], rows)
    variants = result[("A11", "A11-1", False)]
    assert variants["GRUPPE B"] == [rows[0], rows[2]]
    assert list(variants) == ["GRUPPE B", "GRUPPE A"]


def test_selected_course_variants_does_not_modify_inputs():
    sel = [mk("K/Gruppe A")]
    allm = [sel[0], mk("K/Gruppe B")]
    sel_before, all_before = list(sel), list(allm)
    _selected_course_variants(sel, allm)
    assert sel == sel_before
    assert allm == all_before


# --------------------------------------------------------------------------
# _undecided_group_courses
# --------------------------------------------------------------------------
def test_undecided_empty():
    assert _undecided_group_courses([], []) == []


def test_undecided_all_groups_selected():
    ga, gb = mk("K/Gruppe A"), mk("K/Gruppe B")
    assert _undecided_group_courses([ga, gb], [ga, gb]) == ["A11-1"]


def test_undecided_one_group_selected_is_decided():
    ga, gb = mk("K/Gruppe A"), mk("K/Gruppe B")
    assert _undecided_group_courses([ga], [ga, gb]) == []


def test_undecided_three_groups_two_selected_is_decided():
    ga, gb, gc = mk("K/Gruppe A"), mk("K/Gruppe B"), mk("K/Gruppe C")
    assert _undecided_group_courses([ga, gb], [ga, gb, gc]) == []
    assert _undecided_group_courses([ga, gb, gc], [ga, gb, gc]) == ["A11-1"]


def test_undecided_course_without_groups_is_never_undecided():
    a, b = mk("Kurs"), mk("Kurs")
    assert _undecided_group_courses([a, b], [a, b]) == []


def test_undecided_single_group_value_is_nothing_to_decide():
    ga1, ga2 = mk("K/Gruppe A"), mk("K/Gruppe A")
    assert _undecided_group_courses([ga1, ga2], [ga1, ga2]) == []


def test_undecided_only_common_rows_selected_of_a_grouped_course():
    common, ga, gb = mk("Kurs"), mk("K/Gruppe A"), mk("K/Gruppe B")
    assert _undecided_group_courses([common], [common, ga, gb]) == []


def test_undecided_exam_rows_do_not_count():
    ga, gb = mk("K/Gruppe A"), mk("K/Gruppe B")
    exam_b = mk("K/Gruppe B/Prüfung")
    assert _undecided_group_courses([ga, exam_b], [ga, gb, exam_b]) == []


def test_undecided_when_one_of_two_kinds_is_still_open():
    r11a = mk("K/Halbklasse 1/Gruppe A")
    r11b = mk("K/Halbklasse 1/Gruppe B")
    r21a = mk("K/Halbklasse 2/Gruppe A")
    r21b = mk("K/Halbklasse 2/Gruppe B")
    everything = [r11a, r11b, r21a, r21b]
    # Halbklasse 1 chosen but both Gruppen still selected -> undecided
    assert _undecided_group_courses([r11a, r11b], everything) == ["A11-1"]
    # Gruppe A chosen but both Halbklassen still selected -> undecided
    assert _undecided_group_courses([r11a, r21a], everything) == ["A11-1"]
    # one Halbklasse and one Gruppe -> decided
    assert _undecided_group_courses([r11a], everything) == []


def test_undecided_several_courses_are_reported_in_identity_order():
    b1, b2 = mk("K/Gruppe A", kurs="B12-1", modul="B12"), mk("K/Gruppe B", kurs="B12-1", modul="B12")
    a1, a2 = mk("K/Gruppe A", kurs="A11-1", modul="A11"), mk("K/Gruppe B", kurs="A11-1", modul="A11")
    c1, c2 = mk("K/Gruppe A", kurs="C13-1", modul="C13"), mk("K/Gruppe B", kurs="C13-1", modul="C13")
    allm = [b1, b2, c1, c2, a1, a2]
    # c is narrowed down to one group, a and b are fully selected
    assert _undecided_group_courses([b1, b2, a1, a2, c1], allm) == ["A11-1", "B12-1"]


def test_undecided_course_not_in_selection_is_not_reported():
    ga, gb = mk("K/Gruppe A"), mk("K/Gruppe B")
    other_a, other_b = mk("L/Gruppe A", kurs="X1-1", modul="X1"), mk("L/Gruppe B", kurs="X1-1", modul="X1")
    assert _undecided_group_courses([ga, gb], [ga, gb, other_a, other_b]) == ["A11-1"]


def test_undecided_title_based_groups_via_overrides():
    st.session_state["variant_overrides"] = {
        ("A11", "A11-1", "ZRM (Tamara Schneider)"): "Tamara Schneider",
        ("A11", "A11-1", "ZRM (Maike Vogel)"): "Maike Vogel",
    }
    a, b = mk("ZRM (Tamara Schneider)"), mk("ZRM (Maike Vogel)")
    assert _undecided_group_courses([a, b], [a, b]) == ["A11-1"]
    assert _undecided_group_courses([a], [a, b]) == []


def test_undecided_returns_plain_list_of_kurs_nr_strings():
    ga, gb = mk("K/Gruppe A"), mk("K/Gruppe B")
    result = _undecided_group_courses([ga, gb], [ga, gb])
    assert isinstance(result, list)
    assert all(isinstance(item, str) for item in result)


def test_undecided_does_not_modify_inputs():
    ga, gb = mk("K/Gruppe A"), mk("K/Gruppe B")
    sel, allm = [ga, gb], [ga, gb]
    _undecided_group_courses(sel, allm)
    assert sel == [ga, gb]
    assert allm == [ga, gb]


# --------------------------------------------------------------------------
# _short_code_with_group
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "title, expected",
    [
        ("Digitalisierung", "A11-1"),
        ("Digitalisierung/Gruppe A", "A11-1 A"),
        ("Digitalisierung Gruppe b", "A11-1 B"),
        ("Digitalisierung/Gruppe A+B", "A11-1 A+B"),
        ("Digitalisierung/Gruppe 12", "A11-1 12"),
        ("Digitalisierung - Halbklasse 2", "A11-1 HK2"),
        ("Digitalisierung - Halbklasse 12", "A11-1 HK12"),
        ("Digitalisierung/Ganzklasse", "A11-1"),
        ("Digitalisierung/Prüfung", "A11-1"),
        ("Digitalisierung/Durchführung 2", "A11-1 D2"),
        ("Digitalisierung/Teilklasse 3", "A11-1 TK3"),
        ("Digitalisierung/Halbklasse 1/Gruppe A", "A11-1 HK1 A"),
        ("Digitalisierung/Durchführung 2/Gruppe C", "A11-1 D2 C"),
    ],
)
def test_short_code_with_group(title, expected):
    assert _short_code_with_group(mk(title)) == expected


def test_short_code_without_kurs_nr_uses_modul_nr_or_title_prefix():
    assert _short_code_with_group(make_module(modulname="Statistik/Gruppe A", modul_nr="AS1")) == "AS1 A"
    assert _short_code_with_group(make_module(modulname="Statistik/Gruppe A")) == "Statistik A"
    assert _short_code_with_group(make_module(modulname="Wissenschaftstheorie/Halbklasse 1")) == "Wissenscha HK1"


def test_short_code_with_group_label_from_title_override_stays_plain():
    st.session_state["variant_overrides"] = {("A11", "A11-1", "ZRM (Maike Vogel)"): "Maike Vogel"}
    assert _short_code_with_group(mk("ZRM (Maike Vogel)")) == "A11-1"


def test_short_code_with_group_override_of_group_vocabulary_is_shortened():
    # an override label that happens to read "GRUPPE C" still gets the compact marker
    st.session_state["variant_overrides"] = {("A11", "A11-1", "Kurs"): "GRUPPE C"}
    assert _short_code_with_group(mk("Kurs")) == "A11-1 C"


@pytest.mark.parametrize("name", ["A", "B"])
def test_short_code_with_group_parallel_groups_differ(name):
    other = "B" if name == "A" else "A"
    assert _short_code_with_group(mk(f"K/Gruppe {name}")) != _short_code_with_group(mk(f"K/Gruppe {other}"))


@pytest.mark.parametrize(
    "left, right",
    [
        ("K/Halbklasse 1/Gruppe A", "K/Halbklasse 1/Gruppe B"),
        ("K/Durchführung 1/Gruppe C", "K/Durchführung 2/Gruppe C"),
    ],
)
def test_short_code_with_group_stacked_markers_stay_distinguishable(left, right):
    assert _short_code_with_group(mk(left)) != _short_code_with_group(mk(right))


def test_module_does_not_leak_overrides_between_tests_first():
    assert "variant_overrides" not in st.session_state
    st.session_state["variant_overrides"] = {("A11", "A11-1", "Kurs"): "Leak"}


def test_module_does_not_leak_overrides_between_tests_second():
    assert "variant_overrides" not in st.session_state
    assert _module_variant(mk("Kurs")) == ""
