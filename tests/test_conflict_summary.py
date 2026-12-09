"""
Direct tests for src/conflict_summary.py: the plain-language conflict sentences,
the "which group avoids which clash" overview and the note about undecided
groups. Pure helpers are called with hand-built ZHAWModule objects; the two
render functions are tested once with recorded stub widgets and once inside a
real Streamlit AppTest run.
"""

import contextlib
import re
from datetime import date
from pathlib import Path

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import conflict_summary
from i18n import get_text
from ui_text import c, t

from .test_app_helpers import make_module

SRC = str(Path(conflict_summary.__file__).resolve().parent)

MON = date(2027, 3, 1)
TUE = date(2027, 3, 2)
WED = date(2027, 3, 3)
NEXT_MON = date(2027, 3, 8)

_SESSION_KEYS = ("ui_language", "processed_modules", "variant_overrides")


@pytest.fixture(autouse=True)
def _clean_session_state():
    """Every test starts and ends without the session keys these functions read."""

    def clear():
        for key in _SESSION_KEYS:
            if key in st.session_state:
                del st.session_state[key]

    clear()
    yield
    clear()


def mk(**overrides):
    """make_module with a fixed Monday date and a default course identity."""
    defaults = dict(
        modulname="Kurs Alpha",
        modul_nr="AL1",
        kurs_nr="AL1-1",
        datum=MON,
        wochentag="montag",
    )
    defaults.update(overrides)
    return make_module(**defaults)


def tue(**overrides):
    return mk(datum=TUE, wochentag="dienstag", **overrides)


def wed(**overrides):
    return mk(datum=WED, wochentag="mittwoch", **overrides)


def dig(group, **overrides):
    """One session of the group course DIG1-2 (Monday unless overridden)."""
    return mk(modulname=f"Vertiefung Digitalisierung Gruppe {group}", modul_nr="DIG1", kurs_nr="DIG1-2", **overrides)


def other(code="AKP10", **overrides):
    """An ordinary single-group course."""
    defaults = dict(modulname=f"{code}-1 Decision-making", modul_nr=code, kurs_nr=f"{code}-1")
    defaults.update(overrides)
    return mk(**defaults)


def cell_styles(styled) -> dict:
    """(row, col) -> CSS declarations of every styled body cell of a Styler, parsed from its HTML."""
    html = styled.to_html()
    result = {}
    for selectors, body in re.findall(r"((?:#T_\w+_row\d+_col\d+(?:, )?)+)\s*\{([^}]*)\}", html):
        declarations = "; ".join(part.strip().rstrip(";") for part in body.strip().split(chr(10)) if part.strip())
        for row, col in re.findall(r"_row(\d+)_col(\d+)", selectors):
            result[(int(row), int(col))] = declarations
    return result


def by_group(overview: pd.DataFrame) -> dict:
    return {row[c("group")]: row for _, row in overview.iterrows()}


# ===================================================== _conflict_pair_sentences


def test_pair_sentences_empty_input_gives_empty_list():
    assert conflict_summary._conflict_pair_sentences([]) == []
    assert conflict_summary._conflict_pair_sentences([], []) == []


def test_pair_sentences_single_pair_has_labels_count_and_date():
    a, b = mk(modulname="AL1-1 Statistik"), other("BE1")
    result = conflict_summary._conflict_pair_sentences([(a, b)])
    assert result == [
        {
            "a": "AL1-1 - Statistik",
            "b": "BE1-1 - Decision-making",
            "count": 1,
            "dates": "2027-03-01",
            "tentative": False,
        }
    ]


def test_pair_sentences_names_are_sorted_alphabetically_regardless_of_pair_order():
    a, z = mk(modulname="AL1-1 Statistik"), other("ZZ9", modulname="ZZ9-1 Zoologie")
    forward = conflict_summary._conflict_pair_sentences([(a, z)])[0]
    backward = conflict_summary._conflict_pair_sentences([(z, a)])[0]
    assert forward["a"] < forward["b"]
    assert (forward["a"], forward["b"]) == (backward["a"], backward["b"])
    assert forward["a"].startswith("AL1-1")


def test_pair_sentences_merges_both_directions_into_one_pair():
    a1, b1 = mk(), other("BE1")
    a2, b2 = mk(datum=NEXT_MON), other("BE1", datum=NEXT_MON)
    result = conflict_summary._conflict_pair_sentences([(a1, b1), (b2, a2)])
    assert len(result) == 1
    assert result[0]["count"] == 2


def test_pair_sentences_dates_are_sorted_and_counted_once_each():
    a_dates = [NEXT_MON, MON, TUE]
    pairs = [(mk(datum=d, wochentag="montag"), other("BE1", datum=d, wochentag="montag")) for d in a_dates]
    result = conflict_summary._conflict_pair_sentences(pairs)[0]
    assert result["count"] == 3
    assert result["dates"] == "2027-03-01, 2027-03-02, 2027-03-08"


def test_pair_sentences_same_date_twice_counts_as_one_date():
    a1, b1 = mk(), other("BE1")
    a2, b2 = mk(startzeit="14:00", endzeit="15:00"), other("BE1", startzeit="14:00", endzeit="15:00")
    result = conflict_summary._conflict_pair_sentences([(a1, b1), (a2, b2)])[0]
    assert result["count"] == 1
    assert result["dates"] == "2027-03-01"


def test_pair_sentences_lists_at_most_four_example_dates_but_counts_all():
    days = [date(2027, 3, d) for d in (1, 2, 3, 4, 5, 6)]
    pairs = [(mk(datum=d), other("BE1", datum=d)) for d in days]
    result = conflict_summary._conflict_pair_sentences(pairs)[0]
    assert result["count"] == 6
    assert result["dates"] == "2027-03-01, 2027-03-02, 2027-03-03, 2027-03-04"


def test_pair_sentences_exactly_four_dates_are_all_shown():
    days = [date(2027, 3, d) for d in (1, 2, 3, 4)]
    result = conflict_summary._conflict_pair_sentences([(mk(datum=d), other("BE1", datum=d)) for d in days])[0]
    assert result["count"] == 4
    assert result["dates"].count("2027") == 4


def test_pair_sentences_sorted_by_most_affected_pair_first():
    one = (mk(modulname="AA1-1 Erster", modul_nr="AA1", kurs_nr="AA1-1"), other("BB1"))
    many = [
        (mk(modulname="ZZ1-1 Letzter", modul_nr="ZZ1", kurs_nr="ZZ1-1", datum=d), other("YY1", datum=d))
        for d in (MON, TUE, WED)
    ]
    result = conflict_summary._conflict_pair_sentences([one, *many])
    assert [r["count"] for r in result] == [3, 1]
    assert result[0]["a"].startswith("YY1-1") and result[0]["b"].startswith("ZZ1-1")
    assert result[1]["a"].startswith("AA1-1")


def test_pair_sentences_equal_counts_are_ordered_by_first_name():
    p1 = (mk(modulname="BB1-1 B", modul_nr="BB1", kurs_nr="BB1-1"), other("CC1"))
    p2 = (mk(modulname="AA1-1 A", modul_nr="AA1", kurs_nr="AA1-1"), other("DD1"))
    result = conflict_summary._conflict_pair_sentences([p1, p2])
    assert [r["a"][:3] for r in result] == ["AA1", "BB1"]


def test_pair_sentences_keeps_groups_of_one_course_as_separate_pairs():
    ga = mk(modulname="Kurs Alpha Gruppe A")
    gb = mk(modulname="Kurs Alpha Gruppe B", startzeit="08:30")
    partner = other("AKP10")
    result = conflict_summary._conflict_pair_sentences([(ga, partner), (gb, partner)])
    assert len(result) == 2
    joined = " ".join(r["a"] + " " + r["b"] for r in result)
    assert "Gruppe A" in joined and "Gruppe B" in joined


def test_pair_sentences_keeps_groups_apart_also_for_long_real_titles():
    title = "Vertiefung von Aspekten der Digitalisierung"
    ga = mk(modulname=f"{title} Gruppe A", modul_nr="DIG1", kurs_nr="DIG1-2")
    gb = mk(modulname=f"{title} Gruppe B", modul_nr="DIG1", kurs_nr="DIG1-2", startzeit="08:30")
    partner = other("AKP10")
    result = conflict_summary._conflict_pair_sentences([(ga, partner), (gb, partner)])
    assert len(result) == 2
    shown = " ".join(entry["a"] + " " + entry["b"] for entry in result)
    assert "Gruppe A" in shown and "Gruppe B" in shown  # the cut-off title must not hide which group clashes


def test_pair_sentences_zusatzmodul_gets_graduation_cap_marker():
    cap = chr(0x1F393)
    bsc = mk(modulname="BS1-1 Biologie", modul_nr="BS1", kurs_nr="BS1-1", ist_zusatzmodul=True)
    msc = other("MS1")
    result = conflict_summary._conflict_pair_sentences([(bsc, msc)])[0]
    labels = {result["a"], result["b"]}
    assert f"{cap} BS1-1 - Biologie" in labels
    assert not any(label.startswith(cap) for label in labels - {f"{cap} BS1-1 - Biologie"})


def test_pair_sentences_regular_module_has_no_marker():
    result = conflict_summary._conflict_pair_sentences([(mk(), other("BE1"))])[0]
    assert chr(0x1F393) not in result["a"] + result["b"]


def test_pair_sentences_long_titles_are_shortened_with_ellipsis():
    long_title = "Wissenschaftstheoretische und methodologische Grundlagen der Psychologie"
    a = mk(modulname=long_title)
    result = conflict_summary._conflict_pair_sentences([(a, other("BE1"))])[0]
    names = [n for n in (result["a"], result["b"]) if n.startswith("AL1-1")]
    assert names[0].endswith(chr(0x2026))
    assert len(names[0]) <= len("AL1-1 - ") + 28


def test_pair_sentences_undated_row_shows_unknown_date_placeholder_de():
    undated = mk(datum=None)
    dated = other("BE1")
    result = conflict_summary._conflict_pair_sentences([(undated, dated)])[0]
    assert result["dates"] == get_text("de", "common.unknown_date")


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_pair_sentences_undated_placeholder_follows_language(lang):
    st.session_state["ui_language"] = lang
    result = conflict_summary._conflict_pair_sentences([(mk(datum=None), other("BE1"))])[0]
    assert result["dates"] == get_text(lang, "common.unknown_date")


def test_pair_sentences_date_label_comes_from_the_left_row():
    left = mk(datum=None)
    right = other("BE1", datum=MON)
    assert conflict_summary._conflict_pair_sentences([(left, right)])[0]["dates"] == t("common.unknown_date")
    assert conflict_summary._conflict_pair_sentences([(right, left)])[0]["dates"] == "2027-03-01"


def test_pair_sentences_does_not_mutate_inputs():
    a, b = mk(), other("BE1")
    before = (a.model_dump(), b.model_dump())
    pairs = [(a, b)]
    conflict_summary._conflict_pair_sentences(pairs, [a, b])
    assert pairs == [(a, b)]
    assert (a.model_dump(), b.model_dump()) == before


# ---- tentative flag (open exam slots)


def _exam(day, title="A11-5 Praesentation", **overrides):
    defaults = dict(modulname=title, modul_nr="A11", kurs_nr="A11-5", datum=day, pruefung_flag="Prüfung")
    defaults.update(overrides)
    return mk(**defaults)


def test_pair_sentences_exam_with_several_dates_is_tentative_with_selection():
    e1, e2 = _exam(MON), _exam(TUE)
    lesson = other("B1", datum=MON)
    result = conflict_summary._conflict_pair_sentences([(e1, lesson)], [e1, e2, lesson])
    assert result[0]["tentative"] is True


def test_pair_sentences_exam_with_single_date_is_certain():
    e1 = _exam(MON)
    lesson = other("B1", datum=MON)
    assert conflict_summary._conflict_pair_sentences([(e1, lesson)], [e1, lesson])[0]["tentative"] is False


def test_pair_sentences_without_selection_slots_are_taken_from_the_conflict_rows():
    # Both slots of the same exam collide with something: no selection needed to notice.
    e1, e2 = _exam(MON), _exam(TUE)
    pairs = [(e1, other("B1", datum=MON)), (e2, other("B1", datum=TUE))]
    result = conflict_summary._conflict_pair_sentences(pairs)
    assert [r["tentative"] for r in result] == [True]


def test_pair_sentences_without_selection_single_exam_row_is_certain():
    e1 = _exam(MON)
    assert conflict_summary._conflict_pair_sentences([(e1, other("B1"))])[0]["tentative"] is False


def test_pair_sentences_selection_overrides_conflict_rows_for_slot_detection():
    # Only one slot of the exam is in the (narrowed) selection -> certain,
    # even though the conflict rows alone show two slots.
    e1, e2 = _exam(MON), _exam(TUE)
    lesson1, lesson2 = other("B1", datum=MON), other("B1", datum=TUE)
    result = conflict_summary._conflict_pair_sentences([(e1, lesson1), (e2, lesson2)], [e1, lesson1, lesson2])
    assert result[0]["tentative"] is False


def test_pair_sentences_empty_selection_list_means_nothing_is_open():
    e1, e2 = _exam(MON), _exam(TUE)
    lesson1, lesson2 = other("B1", datum=MON), other("B1", datum=TUE)
    pairs = [(e1, lesson1), (e2, lesson2)]
    # None falls back to the conflict rows (two slots there -> tentative) ...
    assert conflict_summary._conflict_pair_sentences(pairs)[0]["tentative"] is True
    # ... an explicitly empty selection knows of no slot at all
    assert conflict_summary._conflict_pair_sentences(pairs, [])[0]["tentative"] is False


def test_pair_sentences_tentative_also_when_exam_is_the_right_side():
    e1, e2 = _exam(MON), _exam(TUE)
    lesson = other("B1", datum=MON)
    assert conflict_summary._conflict_pair_sentences([(lesson, e1)], [e1, e2, lesson])[0]["tentative"] is True


def test_pair_sentences_regular_course_with_repeated_title_is_never_tentative():
    s1, s2 = mk(), mk(datum=NEXT_MON)
    partner = other("BE1")
    result = conflict_summary._conflict_pair_sentences([(s1, partner)], [s1, s2, partner])
    assert result[0]["tentative"] is False


def test_pair_sentences_exams_with_different_titles_are_not_slots_of_each_other():
    e1 = _exam(MON, title="A11-5 Praesentation")
    e2 = _exam(TUE, title="A11-5 Schriftlich")
    lesson = other("B1", datum=MON)
    assert conflict_summary._conflict_pair_sentences([(e1, lesson)], [e1, e2, lesson])[0]["tentative"] is False


def test_pair_sentences_exam_title_comparison_ignores_case_and_outer_blanks():
    e1 = _exam(MON, title="A11-5 Praesentation")
    e2 = _exam(TUE, title="a11-5 PRAESENTATION")
    lesson = other("B1", datum=MON)
    assert conflict_summary._conflict_pair_sentences([(e1, lesson)], [e1, e2, lesson])[0]["tentative"] is True


def test_pair_sentences_exam_slot_key_falls_back_to_modul_nr_without_kurs_nr():
    e1 = _exam(MON, kurs_nr=None)
    e2 = _exam(TUE, kurs_nr=None)
    lesson = other("B1", datum=MON)
    assert conflict_summary._conflict_pair_sentences([(e1, lesson)], [e1, e2, lesson])[0]["tentative"] is True


def test_pair_sentences_tentative_is_sticky_across_dates_of_the_same_pair():
    e1, e2 = _exam(MON), _exam(TUE)
    lesson_a, lesson_b = other("B1", datum=MON), other("B1", datum=TUE)
    result = conflict_summary._conflict_pair_sentences([(e1, lesson_a), (e2, lesson_b)], [e1, e2, lesson_a, lesson_b])
    assert len(result) == 1
    assert result[0]["tentative"] is True
    assert result[0]["count"] == 2


# ================================================================ _conflict_pair_line


def _pair(**overrides):
    base = {"a": "AL1-1 - Statistik", "b": "BE1-1 - Methoden", "count": 2, "dates": "2027-03-01, 2027-03-08"}
    base.update(overrides)
    return base


def test_pair_line_is_a_markdown_bullet():
    assert conflict_summary._conflict_pair_line(_pair()).startswith("- ")


def test_pair_line_plural_names_both_courses_count_and_dates():
    line = conflict_summary._conflict_pair_line(_pair())
    expected = "- **AL1-1 - Statistik** und **BE1-1 - Methoden** überschneiden sich an 2 Terminen"
    assert line == expected + " (z. B. 2027-03-01, 2027-03-08)."


def test_pair_line_single_date_uses_singular_sentence():
    line = conflict_summary._conflict_pair_line(_pair(count=1, dates="2027-03-01"))
    assert line == "- **AL1-1 - Statistik** und **BE1-1 - Methoden** überschneiden sich an 1 Termin (2027-03-01)."
    assert "Terminen" not in line


@pytest.mark.parametrize("count", [2, 3, 10, 99])
def test_pair_line_plural_form_for_every_count_above_one(count):
    line = conflict_summary._conflict_pair_line(_pair(count=count))
    assert f"an {count} Terminen" in line


@pytest.mark.parametrize(
    ("lang", "fragment_one", "fragment_many"),
    [
        ("de", "an 1 Termin (", "an 2 Terminen"),
        ("en", "overlap on 1 date (", "overlap on 2 dates"),
        ("fr", "se chevauchent à 1 date (", "se chevauchent à 2 dates"),
    ],
)
def test_pair_line_follows_ui_language(lang, fragment_one, fragment_many):
    st.session_state["ui_language"] = lang
    assert fragment_one in conflict_summary._conflict_pair_line(_pair(count=1, dates="2027-03-01"))
    assert fragment_many in conflict_summary._conflict_pair_line(_pair(count=2))


def test_pair_line_tentative_appends_maybe_note():
    line = conflict_summary._conflict_pair_line(_pair(tentative=True))
    assert line.endswith(t("conflicts.maybe_note"))
    assert line.count(t("conflicts.maybe_note")) == 1
    assert " " + t("conflicts.maybe_note") in line


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_pair_line_tentative_note_is_localized(lang):
    st.session_state["ui_language"] = lang
    assert conflict_summary._conflict_pair_line(_pair(tentative=True)).endswith(get_text(lang, "conflicts.maybe_note"))


@pytest.mark.parametrize("flag", [False, None, 0])
def test_pair_line_falsy_tentative_adds_no_note(flag):
    assert t("conflicts.maybe_note") not in conflict_summary._conflict_pair_line(_pair(tentative=flag))


def test_pair_line_missing_tentative_key_is_fine():
    pair = _pair()
    assert "tentative" not in pair
    assert t("conflicts.maybe_note") not in conflict_summary._conflict_pair_line(pair)


def test_pair_line_keeps_markdown_special_characters_of_titles_verbatim():
    line = conflict_summary._conflict_pair_line(_pair(a="X1 - Ärzte & Co (neu)", b="Y1 - Über-Ich"))
    assert "**X1 - Ärzte & Co (neu)**" in line and "**Y1 - Über-Ich**" in line


def test_pair_line_is_single_line():
    line = conflict_summary._conflict_pair_line(_pair(tentative=True))
    assert chr(10) not in line


def test_pair_line_roundtrip_from_sentences():
    a, b = mk(modulname="AL1-1 Statistik"), other("BE1")
    pair = conflict_summary._conflict_pair_sentences([(a, b)])[0]
    line = conflict_summary._conflict_pair_line(pair)
    assert pair["a"] in line and pair["b"] in line and "2027-03-01" in line
    assert "1 Termin" in line


# ================================================================ _group_conflict_overview


def test_overview_empty_inputs_give_empty_frame():
    assert conflict_summary._group_conflict_overview([], []).empty


def test_overview_has_the_documented_columns_in_order():
    ga, gb, x = dig("A"), dig("B", datum=TUE, wochentag="dienstag"), other()
    overview = conflict_summary._group_conflict_overview([ga, gb, x], [ga, gb, x])
    assert list(overview.columns) == [
        c("course"),
        c("group"),
        c("group_selected"),
        c("group_sessions"),
        c("group_conflicts"),
        c("group_collides_with"),
        c("status"),
    ]


def test_overview_row_values_for_a_conflicting_and_a_free_group():
    ga, gb, x = dig("A"), dig("B", datum=TUE, wochentag="dienstag"), other()
    overview = conflict_summary._group_conflict_overview([ga, gb, x], [ga, gb, x])
    rows = by_group(overview)
    a, b = rows["Gruppe A"], rows["Gruppe B"]
    assert a[c("course")] == "DIG1-2 - Vertiefung Digitalisierung"
    assert a[c("group_sessions")] == 1 and a[c("group_conflicts")] == 1
    assert a[c("group_collides_with")] == "AKP10-1 (1x)"
    assert a[c("status")] == t("conflicts.groups_status_conflict")
    assert b[c("group_sessions")] == 1 and b[c("group_conflicts")] == 0
    assert b[c("group_collides_with")] == "-"
    assert b[c("status")] == t("conflicts.groups_status_free")


def test_overview_group_labels_are_title_cased():
    ga, gb = dig("A"), dig("B", datum=TUE, wochentag="dienstag")
    overview = conflict_summary._group_conflict_overview([ga, gb], [ga, gb])
    assert list(overview[c("group")]) == ["Gruppe A", "Gruppe B"]


def test_overview_without_any_selected_conflict_partner_everything_is_free():
    ga, gb = dig("A"), dig("B", datum=TUE, wochentag="dienstag")
    overview = conflict_summary._group_conflict_overview([ga, gb], [ga, gb])
    assert set(overview[c("status")]) == {t("conflicts.groups_status_free")}
    assert set(overview[c("group_conflicts")]) == {0}


def test_overview_groups_at_the_same_time_do_not_collide_with_each_other():
    ga, gb = dig("A"), dig("B")  # same slot, same course
    overview = conflict_summary._group_conflict_overview([ga, gb], [ga, gb])
    assert list(overview[c("group_conflicts")]) == [0, 0]
    assert set(overview[c("status")]) == {t("conflicts.groups_status_free")}


def test_overview_counts_every_conflicting_session_and_names_partner_once_with_count():
    ga1 = dig("A")
    ga2 = dig("A", datum=NEXT_MON)
    gb = dig("B", datum=TUE, wochentag="dienstag")
    x1, x2 = other(), other(datum=NEXT_MON)
    sel = [ga1, ga2, gb, x1, x2]
    overview = conflict_summary._group_conflict_overview(sel, sel)
    a = by_group(overview)["Gruppe A"]
    assert a[c("group_sessions")] == 2
    assert a[c("group_conflicts")] == 2
    assert a[c("group_collides_with")] == "AKP10-1 (2x)"


def test_overview_collides_with_lists_most_frequent_partner_first():
    ga1, ga2 = dig("A"), dig("A", datum=NEXT_MON)
    gb = dig("B", datum=TUE, wochentag="dienstag")
    once = other("ZZ1")
    twice1, twice2 = other("MM1"), other("MM1", datum=NEXT_MON)
    sel = [ga1, ga2, gb, once, twice1, twice2]
    a = by_group(conflict_summary._group_conflict_overview(sel, sel))["Gruppe A"]
    assert a[c("group_collides_with")] == "MM1-1 (2x), ZZ1-1 (1x)"
    assert a[c("group_conflicts")] == 3


def test_overview_collides_with_shows_at_most_four_partners_but_counts_all_sessions():
    ga = dig("A")
    gb = dig("B", datum=TUE, wochentag="dienstag")
    partners = [other(code) for code in ("P1", "P2", "P3", "P4", "P5")]
    sel = [ga, gb, *partners]
    a = by_group(conflict_summary._group_conflict_overview(sel, sel))["Gruppe A"]
    assert a[c("group_conflicts")] == 5
    assert a[c("group_collides_with")] == "P1-1 (1x), P2-1 (1x), P3-1 (1x), P4-1 (1x)"


def test_overview_partner_label_keeps_the_partners_own_group():
    ga, gb = dig("A"), dig("B", datum=TUE, wochentag="dienstag")
    qa = mk(modulname="Seminar Gruppe A", modul_nr="Q1", kurs_nr="Q1-1")
    sel = [ga, gb, qa]
    a = by_group(conflict_summary._group_conflict_overview(sel, sel))["Gruppe A"]
    assert a[c("group_collides_with")] == "Q1-1 Gruppe A (1x)"


def test_overview_partner_without_kurs_nr_is_named_by_its_title():
    ga, gb = dig("A"), dig("B", datum=TUE, wochentag="dienstag")
    free = mk(modulname="Freie Veranstaltung", modul_nr=None, kurs_nr=None)
    sel = [ga, gb, free]
    a = by_group(conflict_summary._group_conflict_overview(sel, sel))["Gruppe A"]
    assert a[c("group_collides_with")] == "Freie Veranstaltung (1x)"


def test_overview_partner_conflict_is_judged_by_date_not_just_weekday():
    ga, gb = dig("A"), dig("B", datum=TUE, wochentag="dienstag")
    x_next_week = other(datum=NEXT_MON)  # also a Monday, another date
    sel = [ga, gb, x_next_week]
    overview = conflict_summary._group_conflict_overview(sel, sel)
    assert set(overview[c("group_conflicts")]) == {0}


def test_overview_adjacent_times_are_not_a_conflict():
    ga, gb = dig("A", startzeit="08:00", endzeit="10:00"), dig("B", datum=TUE, wochentag="dienstag")
    x = other(startzeit="10:00", endzeit="12:00")
    overview = conflict_summary._group_conflict_overview([ga, gb, x], [ga, gb, x])
    assert set(overview[c("status")]) == {t("conflicts.groups_status_free")}


def test_overview_conflicts_between_other_courses_are_not_attributed_to_any_group():
    ga, gb = dig("A", datum=WED, wochentag="mittwoch"), dig("B", datum=TUE, wochentag="dienstag")
    x, y = other("X1"), other("Y1")  # clash with each other on Monday, not with a DIG group
    overview = conflict_summary._group_conflict_overview([ga, gb, x, y], [ga, gb, x, y])
    assert list(overview[c("group_conflicts")]) == [0, 0]
    assert list(overview[c("group_collides_with")]) == ["-", "-"]


def test_overview_other_conflicts_do_not_hide_a_real_group_conflict():
    ga, gb = dig("A"), dig("B", datum=TUE, wochentag="dienstag")
    x, y = other("X1"), other("Y1")  # X and Y clash with each other AND with Gruppe A
    sel = [ga, gb, x, y]
    a = by_group(conflict_summary._group_conflict_overview(sel, sel))["Gruppe A"]
    assert a[c("group_conflicts")] == 2
    assert a[c("group_collides_with")] == "X1-1 (1x), Y1-1 (1x)"


def test_overview_group_selected_marker_reflects_the_selection():
    ga, gb = dig("A"), dig("B", datum=TUE, wochentag="dienstag")
    rows = by_group(conflict_summary._group_conflict_overview([ga], [ga, gb]))
    assert rows["Gruppe A"][c("group_selected")] == "✓"
    assert rows["Gruppe B"][c("group_selected")] == "–"


def test_overview_group_with_one_selected_session_out_of_many_counts_as_selected():
    a1, a2 = dig("A"), dig("A", datum=NEXT_MON)
    gb = dig("B", datum=TUE, wochentag="dienstag")
    rows = by_group(conflict_summary._group_conflict_overview([a2], [a1, a2, gb]))
    assert rows["Gruppe A"][c("group_selected")] == "✓"
    assert rows["Gruppe A"][c("group_sessions")] == 2


def test_overview_unticked_group_still_reports_what_if_conflicts():
    ga, gb, x = dig("A"), dig("B", datum=TUE, wochentag="dienstag"), other()
    rows = by_group(conflict_summary._group_conflict_overview([gb, x], [ga, gb, x]))
    assert rows["Gruppe A"][c("group_conflicts")] == 1
    assert rows["Gruppe A"][c("group_selected")] == "–"


def test_overview_course_not_in_selection_is_not_listed():
    ga, gb = dig("A"), dig("B", datum=TUE, wochentag="dienstag")
    x = other()
    assert conflict_summary._group_conflict_overview([x], [ga, gb, x]).empty


def test_overview_selected_modules_missing_from_all_modules_give_nothing():
    ga, x = dig("A"), other()
    assert conflict_summary._group_conflict_overview([ga, x], []).empty


def test_overview_single_group_course_is_skipped():
    ga, x = dig("A"), other()
    assert conflict_summary._group_conflict_overview([ga, x], [ga, x]).empty


def test_overview_course_without_group_suffix_is_skipped():
    plain1, plain2 = other("P1"), other("P1", datum=NEXT_MON)
    assert conflict_summary._group_conflict_overview([plain1, plain2], [plain1, plain2]).empty


def test_overview_course_without_kurs_nr_is_skipped():
    ga = mk(modulname="Vertiefung Gruppe A", modul_nr="Z9", kurs_nr=None)
    gb = mk(modulname="Vertiefung Gruppe B", modul_nr="Z9", kurs_nr=None, datum=TUE, wochentag="dienstag")
    assert conflict_summary._group_conflict_overview([ga, gb], [ga, gb]).empty


def test_overview_ganzklasse_next_to_one_group_keeps_both_labels():
    gk = mk(modulname="Seminar Ganzklasse", modul_nr="S1", kurs_nr="S1-1")
    ga = mk(modulname="Seminar Gruppe A", modul_nr="S1", kurs_nr="S1-1", datum=TUE, wochentag="dienstag")
    overview = conflict_summary._group_conflict_overview([gk, ga], [gk, ga])
    # one real group + a common label: both stay listed (unchanged behaviour of _selectable_group_names)
    assert sorted(overview[c("group")]) == ["Ganzklasse", "Gruppe A"]


def test_overview_exam_rows_are_ignored_as_group_offering_and_for_collisions():
    ga, gb = dig("A"), dig("B", datum=TUE, wochentag="dienstag")
    exam = mk(
        modulname="Vertiefung Digitalisierung Prüfung",
        modul_nr="DIG1",
        kurs_nr="DIG1-2",
        pruefung_flag="Prüfung",
        datum=WED,
        wochentag="mittwoch",
    )
    x_on_exam_day = other(datum=WED, wochentag="mittwoch")
    sel = [ga, gb, exam, x_on_exam_day]
    overview = conflict_summary._group_conflict_overview(sel, sel)
    assert len(overview) == 2
    assert list(overview[c("group_sessions")]) == [1, 1]
    assert set(overview[c("status")]) == {t("conflicts.groups_status_free")}


def test_overview_exam_of_another_course_does_not_count_as_group_but_still_collides():
    ga, gb = dig("A"), dig("B", datum=TUE, wochentag="dienstag")
    exam = other("EX1", pruefung_flag="Prüfung")
    sel = [ga, gb, exam]
    a = by_group(conflict_summary._group_conflict_overview(sel, sel))["Gruppe A"]
    assert a[c("group_conflicts")] == 1
    assert a[c("group_collides_with")] == "EX1-1 (1x)"


def test_overview_common_sessions_are_part_of_every_group():
    ga, gb = dig("A", datum=TUE, wochentag="dienstag"), dig("B", datum=WED, wochentag="mittwoch")
    common = mk(modulname="Vertiefung Digitalisierung", modul_nr="DIG1", kurs_nr="DIG1-2")
    x = other()  # collides with the common Monday session only
    sel = [ga, gb, common, x]
    overview = conflict_summary._group_conflict_overview(sel, sel)
    assert "Standard" not in set(overview[c("group")])
    assert list(overview[c("group_sessions")]) == [2, 2]
    assert list(overview[c("group_conflicts")]) == [1, 1]
    assert set(overview[c("status")]) == {t("conflicts.groups_status_conflict")}


def test_overview_three_groups_each_get_their_own_row():
    groups = [dig("A"), dig("B", datum=TUE, wochentag="dienstag"), dig("C", datum=WED, wochentag="mittwoch")]
    x = other()
    sel = [*groups, x]
    overview = conflict_summary._group_conflict_overview(sel, sel)
    assert list(overview[c("group")]) == ["Gruppe A", "Gruppe B", "Gruppe C"]
    assert list(overview[c("group_conflicts")]) == [1, 0, 0]


def test_overview_halbklasse_variants_are_groups_too():
    h1 = mk(modulname="Grundlagen Halbklasse 1", modul_nr="IN1", kurs_nr="IN1-1")
    h2 = mk(modulname="Grundlagen Halbklasse 2", modul_nr="IN1", kurs_nr="IN1-1", datum=TUE, wochentag="dienstag")
    x = other()
    overview = conflict_summary._group_conflict_overview([h1, h2, x], [h1, h2, x])
    assert list(overview[c("group")]) == ["Halbklasse 1", "Halbklasse 2"]
    assert list(overview[c("group_conflicts")]) == [1, 0]


def test_overview_course_label_strips_code_prefix_from_title():
    ga = mk(modulname="DIG1-2 Vertiefung Gruppe A", modul_nr="DIG1", kurs_nr="DIG1-2")
    gb = mk(modulname="DIG1-2 Vertiefung Gruppe B", modul_nr="DIG1", kurs_nr="DIG1-2", datum=TUE, wochentag="dienstag")
    overview = conflict_summary._group_conflict_overview([ga, gb], [ga, gb])
    assert set(overview[c("course")]) == {"DIG1-2 - Vertiefung"}


def test_overview_courses_are_listed_in_identity_order():
    def group_course(modul, kurs, day, wd):
        return [
            mk(
                modulname=f"{kurs} Titel Gruppe {g}",
                modul_nr=modul,
                kurs_nr=kurs,
                datum=day if g == "A" else TUE,
                wochentag=wd if g == "A" else "dienstag",
            )
            for g in "AB"
        ]

    late = group_course("ZZ1", "ZZ1-1", MON, "montag")
    early = group_course("AA1", "AA1-1", MON, "montag")
    sel = late + early
    overview = conflict_summary._group_conflict_overview(sel, sel)
    assert list(overview[c("course")]) == ["AA1-1 - Titel"] * 2 + ["ZZ1-1 - Titel"] * 2


def test_overview_two_group_courses_collide_with_each_other_per_group():
    da, db = dig("A"), dig("B", datum=TUE, wochentag="dienstag")
    qa = mk(modulname="Seminar Gruppe A", modul_nr="Q1", kurs_nr="Q1-1", datum=TUE, wochentag="dienstag")
    qb = mk(modulname="Seminar Gruppe B", modul_nr="Q1", kurs_nr="Q1-1", datum=WED, wochentag="mittwoch")
    sel = [da, db, qa, qb]
    overview = conflict_summary._group_conflict_overview(sel, sel)
    dig_rows = overview[overview[c("course")].str.startswith("DIG1-2")]
    # DIG Gruppe B (Tue) collides with Q1 Gruppe A (Tue); DIG Gruppe A (Mon) is free
    assert list(dig_rows[c("status")]) == [t("conflicts.groups_status_free"), t("conflicts.groups_status_conflict")]
    assert dig_rows.iloc[1][c("group_collides_with")] == "Q1-1 Gruppe A (1x)"


def test_overview_zusatzmodul_with_same_numbers_is_a_different_course_and_can_collide():
    ga, gb = dig("A"), dig("B", datum=TUE, wochentag="dienstag")
    bsc = mk(modulname="Vertiefung Digitalisierung BSc", modul_nr="DIG1", kurs_nr="DIG1-2", ist_zusatzmodul=True)
    sel = [ga, gb, bsc]
    a = by_group(conflict_summary._group_conflict_overview(sel, sel))["Gruppe A"]
    assert a[c("group_conflicts")] == 1


def test_overview_uses_variant_overrides_for_titles_without_group_suffix():
    k1 = mk(modulname="Kolloquium Allgemein", modul_nr="K1", kurs_nr="K1-1")
    k2 = mk(modulname="Kolloquium Institut", modul_nr="K1", kurs_nr="K1-1", datum=TUE, wochentag="dienstag")
    x = other()
    st.session_state["variant_overrides"] = {
        ("K1", "K1-1", "Kolloquium Allgemein"): "ALLGEMEIN",
        ("K1", "K1-1", "Kolloquium Institut"): "INSTITUT",
    }
    sel = [k1, k2, x]
    overview = conflict_summary._group_conflict_overview(sel, sel)
    assert list(overview[c("group")]) == ["Allgemein", "Institut"]
    assert list(overview[c("group_conflicts")]) == [1, 0]


def test_overview_without_overrides_those_titles_are_not_groups():
    k1 = mk(modulname="Kolloquium Allgemein", modul_nr="K1", kurs_nr="K1-1")
    k2 = mk(modulname="Kolloquium Institut", modul_nr="K1", kurs_nr="K1-1", datum=TUE, wochentag="dienstag")
    assert conflict_summary._group_conflict_overview([k1, k2], [k1, k2]).empty


def test_overview_identical_duplicate_rows_do_not_count_as_conflict():
    ga, gb = dig("A"), dig("B", datum=TUE, wochentag="dienstag")
    x1, x2 = other(), other()  # literal duplicate rows of one session: counted as one clash only
    sel = [ga, gb, x1, x2]
    a = by_group(conflict_summary._group_conflict_overview(sel, sel))["Gruppe A"]
    assert a[c("group_conflicts")] == 1


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_overview_text_follows_ui_language(lang):
    st.session_state["ui_language"] = lang
    ga, gb, x = dig("A"), dig("B", datum=TUE, wochentag="dienstag"), other()
    overview = conflict_summary._group_conflict_overview([ga, gb, x], [ga, gb, x])
    assert list(overview.columns)[1] == get_text(lang, "col.group")
    assert list(overview[get_text(lang, "col.status")]) == [
        get_text(lang, "conflicts.groups_status_conflict"),
        get_text(lang, "conflicts.groups_status_free"),
    ]


def test_overview_does_not_mutate_inputs():
    ga, gb, x = dig("A"), dig("B", datum=TUE, wochentag="dienstag"), other()
    sel, everything = [ga, x], [ga, gb, x]
    snapshot = [m.model_dump() for m in everything]
    conflict_summary._group_conflict_overview(sel, everything)
    assert sel == [ga, x] and everything == [ga, gb, x]
    assert [m.model_dump() for m in everything] == snapshot


def test_overview_is_idempotent():
    ga, gb, x = dig("A"), dig("B", datum=TUE, wochentag="dienstag"), other()
    first = conflict_summary._group_conflict_overview([ga, gb, x], [ga, gb, x])
    second = conflict_summary._group_conflict_overview([ga, gb, x], [ga, gb, x])
    pd.testing.assert_frame_equal(first, second)


def test_overview_unicode_titles_survive():
    ga = mk(modulname="Übung Östliche Psychologie Gruppe A", modul_nr="UE1", kurs_nr="UE1-1")
    gb = mk(
        modulname="Übung Östliche Psychologie Gruppe B",
        modul_nr="UE1",
        kurs_nr="UE1-1",
        datum=TUE,
        wochentag="dienstag",
    )
    overview = conflict_summary._group_conflict_overview([ga, gb], [ga, gb])
    assert set(overview[c("course")]) == {"UE1-1 - Übung Östliche Psychologie"}


# ================================================================ render functions (stubs)


class Recorder:
    """Records the st.* / card / popover calls the render functions make."""

    def __init__(self):
        self.captions = []
        self.dataframes = []
        self.popovers = []
        self.cards = []


@pytest.fixture
def recorder(monkeypatch):
    rec = Recorder()

    @contextlib.contextmanager
    def fake_card(key, title="", subtitle=""):
        rec.cards.append((key, title))
        yield

    monkeypatch.setattr(conflict_summary, "card", fake_card)
    monkeypatch.setattr(conflict_summary, "_help_popover", lambda body: rec.popovers.append(body))
    monkeypatch.setattr(conflict_summary.st, "caption", lambda text, *a, **k: rec.captions.append(text))
    monkeypatch.setattr(conflict_summary.st, "dataframe", lambda data, *a, **k: rec.dataframes.append((data, k)))
    return rec


def _group_scenario():
    ga, gb = dig("A"), dig("B", datum=TUE, wochentag="dienstag")
    return ga, gb, other()


def test_undecided_note_shown_for_course_with_all_groups_selected(recorder):
    ga, gb, x = _group_scenario()
    st.session_state["processed_modules"] = [ga, gb, x]
    conflict_summary._render_undecided_groups_note([ga, gb, x])
    assert recorder.captions == [t("conflicts.groups_undecided_note", courses="DIG1-2")]
    assert "DIG1-2" in recorder.captions[0]


def test_undecided_note_silent_once_a_group_is_chosen(recorder):
    ga, gb, x = _group_scenario()
    st.session_state["processed_modules"] = [ga, gb, x]
    conflict_summary._render_undecided_groups_note([gb, x])
    assert recorder.captions == []


def test_undecided_note_silent_without_processed_modules_in_session(recorder):
    ga, gb, x = _group_scenario()
    conflict_summary._render_undecided_groups_note([ga, gb, x])
    assert recorder.captions == []


def test_undecided_note_silent_when_processed_modules_is_none(recorder):
    st.session_state["processed_modules"] = None
    conflict_summary._render_undecided_groups_note([dig("A")])
    assert recorder.captions == []


def test_undecided_note_silent_for_empty_selection(recorder):
    ga, gb, x = _group_scenario()
    st.session_state["processed_modules"] = [ga, gb, x]
    conflict_summary._render_undecided_groups_note([])
    assert recorder.captions == []


def test_undecided_note_joins_several_courses_with_comma(recorder):
    def course(modul, kurs):
        return [
            mk(modulname=f"{kurs} Titel Gruppe {g}", modul_nr=modul, kurs_nr=kurs, datum=d, wochentag=wd)
            for g, d, wd in (("A", MON, "montag"), ("B", TUE, "dienstag"))
        ]

    rows = course("BB1", "BB1-1") + course("AA1", "AA1-1")
    st.session_state["processed_modules"] = rows
    conflict_summary._render_undecided_groups_note(rows)
    assert recorder.captions == [t("conflicts.groups_undecided_note", courses="AA1-1, BB1-1")]


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_undecided_note_is_localized(recorder, lang):
    st.session_state["ui_language"] = lang
    ga, gb, x = _group_scenario()
    st.session_state["processed_modules"] = [ga, gb, x]
    conflict_summary._render_undecided_groups_note([ga, gb, x])
    assert recorder.captions == [get_text(lang, "conflicts.groups_undecided_note", courses="DIG1-2")]


def test_group_overview_renders_nothing_without_group_courses(recorder):
    x, y = other("X1", datum=TUE, wochentag="dienstag"), other("Y1")
    conflict_summary._render_group_conflict_overview([x, y], [x, y])
    assert recorder.cards == [] and recorder.dataframes == [] and recorder.captions == [] and recorder.popovers == []


def test_group_overview_renders_nothing_for_empty_selection(recorder):
    conflict_summary._render_group_conflict_overview([], [])
    assert recorder.cards == []


def test_group_overview_card_title_short_caption_and_help(recorder):
    ga, gb, x = _group_scenario()
    conflict_summary._render_group_conflict_overview([ga, gb, x], [ga, gb, x])
    assert recorder.cards == [("conflicts-groups", t("conflicts.groups_title"))]
    assert recorder.captions[0] == t("conflicts.groups_short")
    assert recorder.popovers == [t("conflicts.groups_caption")]


def test_group_overview_table_is_the_overview_frame_without_index(recorder):
    ga, gb, x = _group_scenario()
    conflict_summary._render_group_conflict_overview([ga, gb, x], [ga, gb, x])
    ((styled, kwargs),) = recorder.dataframes
    expected = conflict_summary._group_conflict_overview([ga, gb, x], [ga, gb, x])
    pd.testing.assert_frame_equal(styled.data, expected)
    assert kwargs == {"hide_index": True, "width": "stretch"}


def test_group_overview_table_rows_are_tinted_by_status(recorder):
    ga, gb, x = _group_scenario()
    conflict_summary._render_group_conflict_overview([ga, gb, x], [ga, gb, x])
    styled = recorder.dataframes[0][0]
    css = cell_styles(styled)
    assert {css[(0, col)] for col in range(7)} == {"background-color: var(--zp-warning-bg)"}  # conflict row
    assert {css[(1, col)] for col in range(7)} == {"background-color: var(--zp-success-bg)"}  # free row


def test_group_overview_free_hint_lists_only_the_free_groups(recorder):
    groups = [dig("A"), dig("B", datum=TUE, wochentag="dienstag"), dig("C", datum=WED, wochentag="mittwoch")]
    sel = [*groups, other()]
    conflict_summary._render_group_conflict_overview(sel, sel)
    hint = t("conflicts.groups_free_hint", course="DIG1-2 - Vertiefung Digitalisierung", groups="Gruppe B, Gruppe C")
    assert recorder.captions[-1] == hint
    assert len(recorder.captions) == 2  # short caption + one hint


def test_group_overview_no_hint_when_every_group_is_free(recorder):
    ga, gb = dig("A"), dig("B", datum=TUE, wochentag="dienstag")
    conflict_summary._render_group_conflict_overview([ga, gb], [ga, gb])
    assert recorder.captions == [t("conflicts.groups_short")]


def test_group_overview_no_hint_when_no_group_is_free(recorder):
    ga, gb = dig("A"), dig("B", datum=TUE, wochentag="dienstag")
    x, y = other("X1"), other("Y1", datum=TUE, wochentag="dienstag")
    sel = [ga, gb, x, y]
    conflict_summary._render_group_conflict_overview(sel, sel)
    assert recorder.captions == [t("conflicts.groups_short")]


def test_group_overview_one_hint_per_course_with_a_free_choice(recorder):
    ga, gb = dig("A"), dig("B", datum=TUE, wochentag="dienstag")
    qa = mk(modulname="Seminar Gruppe A", modul_nr="Q1", kurs_nr="Q1-1")
    qb = mk(modulname="Seminar Gruppe B", modul_nr="Q1", kurs_nr="Q1-1", datum=WED, wochentag="mittwoch")
    sel = [ga, gb, qa, qb]  # DIG A and Q1 A clash on Monday; both B groups are free
    conflict_summary._render_group_conflict_overview(sel, sel)
    assert recorder.captions[1:] == [
        t("conflicts.groups_free_hint", course="DIG1-2 - Vertiefung Digitalisierung", groups="Gruppe B"),
        t("conflicts.groups_free_hint", course="Q1-1 - Seminar", groups="Gruppe B"),
    ]


def test_group_overview_course_with_all_groups_free_gets_no_hint_next_to_one_with_a_conflict(recorder):
    ga, gb = dig("A"), dig("B", datum=TUE, wochentag="dienstag")
    qa = mk(modulname="Seminar Gruppe A", modul_nr="Q1", kurs_nr="Q1-1", datum=WED, wochentag="mittwoch")
    qb = mk(modulname="Seminar Gruppe B", modul_nr="Q1", kurs_nr="Q1-1", datum=NEXT_MON)
    x = other()
    sel = [ga, gb, qa, qb, x]
    conflict_summary._render_group_conflict_overview(sel, sel)
    assert recorder.captions[1:] == [
        t("conflicts.groups_free_hint", course="DIG1-2 - Vertiefung Digitalisierung", groups="Gruppe B")
    ]


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_group_overview_texts_follow_language(recorder, lang):
    st.session_state["ui_language"] = lang
    ga, gb, x = _group_scenario()
    conflict_summary._render_group_conflict_overview([ga, gb, x], [ga, gb, x])
    assert recorder.cards[0][1] == get_text(lang, "conflicts.groups_title")
    assert recorder.captions[0] == get_text(lang, "conflicts.groups_short")
    assert recorder.captions[1] == get_text(
        lang, "conflicts.groups_free_hint", course="DIG1-2 - Vertiefung Digitalisierung", groups="Gruppe B"
    )
    html = recorder.dataframes[0][0].to_html()
    assert get_text(lang, "conflicts.groups_status_free") in html


# ================================================================ render functions (AppTest)

APP_SCRIPT = f"""
import sys
sys.path.insert(0, r"{SRC}")
import streamlit as st
from datetime import date
from models import ZHAWModule
import conflict_summary


def mk(title, modul, kurs, day, wd):
    return ZHAWModule(modulname=title, modul_nr=modul, kurs_nr=kurs, datum=day, wochentag=wd,
                      startzeit="08:15", endzeit="10:00", ects=3)


ga = mk("Vertiefung Digitalisierung Gruppe A", "DIG1", "DIG1-2", date(2027, 3, 1), "montag")
gb = mk("Vertiefung Digitalisierung Gruppe B", "DIG1", "DIG1-2", date(2027, 3, 2), "dienstag")
x = mk("AKP10-1 Decision-making", "AKP10", "AKP10-1", date(2027, 3, 1), "montag")
everything = [ga, gb, x]
selection = everything if st.session_state.get("scenario") == "undecided" else [gb, x]
st.session_state["processed_modules"] = everything
conflict_summary._render_undecided_groups_note(selection)
conflict_summary._render_group_conflict_overview(selection, everything)
"""


def run_script(lang="de", scenario="undecided"):
    at = AppTest.from_string(APP_SCRIPT, default_timeout=30)
    at.session_state["ui_language"] = lang
    at.session_state["scenario"] = scenario
    at.run()
    assert not at.exception, at.exception
    return at


def test_apptest_overview_table_and_hint_are_displayed():
    at = run_script()
    assert len(at.dataframe) == 1
    frame = at.dataframe[0].value
    assert list(frame[c("group")]) == ["Gruppe A", "Gruppe B"]
    assert list(frame[c("status")]) == [t("conflicts.groups_status_conflict"), t("conflicts.groups_status_free")]
    captions = [e.value for e in at.caption]
    assert t("conflicts.groups_short") in captions
    assert t("conflicts.groups_free_hint", course="DIG1-2 - Vertiefung Digitalisierung", groups="Gruppe B") in captions


def test_apptest_undecided_note_only_with_all_groups_selected():
    undecided = [e.value for e in run_script(scenario="undecided").caption]
    decided = [e.value for e in run_script(scenario="decided").caption]
    note = t("conflicts.groups_undecided_note", courses="DIG1-2")
    assert note in undecided
    assert note not in decided


def test_apptest_english_rendering():
    at = run_script(lang="en")
    frame = at.dataframe[0].value
    assert list(frame[get_text("en", "col.status")]) == ["Conflict", "Free"]
    assert get_text("en", "conflicts.groups_title") in " ".join(m.value for m in at.markdown)


# ================================================ mutation-sweep additions (misc group)


def test_overview_partner_is_found_when_the_conflict_pair_lists_it_on_the_left(monkeypatch):
    # find_time_conflicts normally puts the earlier row first, but the overview must attribute a
    # pair correctly whichever side the group's own session is on
    ga, gb, x = dig("A"), dig("B", datum=TUE, wochentag="dienstag"), other()
    monkeypatch.setattr(conflict_summary, "find_time_conflicts", lambda rows: [(x, ga)])
    rows = by_group(conflict_summary._group_conflict_overview([ga, gb, x], [ga, gb, x]))
    assert rows["Gruppe A"][c("group_conflicts")] == 1
    assert rows["Gruppe A"][c("group_collides_with")] == "AKP10-1 (1x)"
    assert rows["Gruppe A"][c("status")] == t("conflicts.groups_status_conflict")
    assert rows["Gruppe B"][c("group_conflicts")] == 0


def test_overview_pair_inside_one_group_is_never_a_collision(monkeypatch):
    ga1, ga2 = dig("A"), dig("A", datum=NEXT_MON)
    gb = dig("B", datum=TUE, wochentag="dienstag")
    monkeypatch.setattr(conflict_summary, "find_time_conflicts", lambda rows: [(ga1, ga2), (ga2, ga1)])
    overview = conflict_summary._group_conflict_overview([ga1, ga2, gb], [ga1, ga2, gb])
    assert list(overview[c("group_conflicts")]) == [0, 0]
    assert list(overview[c("group_collides_with")]) == ["-", "-"]


def test_overview_pair_between_two_other_rows_is_never_attributed_to_a_group(monkeypatch):
    ga, gb = dig("A"), dig("B", datum=TUE, wochentag="dienstag")
    x, y = other("X1"), other("Y1")
    monkeypatch.setattr(conflict_summary, "find_time_conflicts", lambda rows: [(x, y), (y, x)])
    overview = conflict_summary._group_conflict_overview([ga, gb, x, y], [ga, gb, x, y])
    assert list(overview[c("group_conflicts")]) == [0, 0]


def test_pair_sentences_pairs_sharing_only_the_second_name_stay_separate():
    # AL1 vs ZZ9 and BE1 vs ZZ9 are two different pairs (the key must use both names)
    a, b = mk(modulname="AL1-1 Statistik"), other("BE1")
    z = other("ZZ9", modulname="ZZ9-1 Zoologie")
    result = conflict_summary._conflict_pair_sentences([(a, z), (b, z)])
    assert sorted((r["a"], r["b"], r["count"]) for r in result) == [
        ("AL1-1 - Statistik", "ZZ9-1 - Zoologie", 1),
        ("BE1-1 - Decision-making", "ZZ9-1 - Zoologie", 1),
    ]


def test_pair_sentences_pairs_sharing_only_the_first_name_stay_separate():
    a = mk(modulname="AL1-1 Statistik")
    b, z = other("BE1"), other("ZZ9", modulname="ZZ9-1 Zoologie")
    result = conflict_summary._conflict_pair_sentences([(a, b), (a, z)])
    assert sorted(r["b"] for r in result) == ["BE1-1 - Decision-making", "ZZ9-1 - Zoologie"]
    assert [r["count"] for r in result] == [1, 1]
    assert [r["tentative"] for r in result] == [False, False]


def test_pair_sentences_only_the_pair_with_an_open_exam_slot_is_tentative():
    e1, e2 = _exam(MON), _exam(TUE)
    lesson, plain = other("L1"), other("L2")
    result = conflict_summary._conflict_pair_sentences([(e1, lesson), (plain, other("L3"))], [e1, e2, lesson, plain])
    flags = {(r["a"], r["b"]): r["tentative"] for r in result}
    assert sorted(flags.values()) == [False, True]
    assert flags[("L2-1 - Decision-making", "L3-1 - Decision-making")] is False


def test_overview_course_label_strips_exactly_the_kurs_nr_from_the_title():
    # the code in the title has no "-n" part, so only the real Kurs-Nr (not a generic code pattern) can remove it
    ga = mk(modulname="DIGX Vertiefung Gruppe A", modul_nr="DIG1", kurs_nr="DIGX")
    gb = mk(modulname="DIGX Vertiefung Gruppe B", modul_nr="DIG1", kurs_nr="DIGX", datum=TUE, wochentag="dienstag")
    overview = conflict_summary._group_conflict_overview([ga, gb], [ga, gb])
    assert set(overview[c("course")]) == {"DIGX - Vertiefung"}
