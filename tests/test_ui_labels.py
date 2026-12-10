"""
Direct tests for src/ui_labels.py: weekday names, group display names, the
BSc/MSc source marker and the date/origin wording of conflicts, in de/en/fr.
"""

from datetime import date, datetime
from types import SimpleNamespace

import pytest
import streamlit as st

from models import Weekday
from ui_labels import (
    _conflict_date_label,
    _conflict_origin_label,
    _plan_variant_label,
    _variant_display_name,
    _weekday_label,
    _weekday_labels_in_order,
    _zusatzmodul_marker,
)

from .test_app_helpers import make_module

_STATE_KEYS = ("ui_language", "variant_overrides")
LANGS = ("de", "en", "fr")

WEEKDAYS = {
    "de": ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"],
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    "fr": ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"],
}
RAW_WEEKDAYS = ["montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag"]


@pytest.fixture(autouse=True)
def _clean_session_state():
    def _clear():
        for key in _STATE_KEYS:
            if key in st.session_state:
                del st.session_state[key]

    _clear()
    yield
    _clear()


def lang(code):
    st.session_state["ui_language"] = code


def mk(title, **kw):
    return make_module(modulname=title, kurs_nr="A11-1", modul_nr="A11", **kw)


# --------------------------------------------------------------------------
# _weekday_label
# --------------------------------------------------------------------------
@pytest.mark.parametrize("code", LANGS)
@pytest.mark.parametrize("index", range(7))
def test_weekday_label_all_days_all_languages(code, index):
    lang(code)
    module = make_module(wochentag=RAW_WEEKDAYS[index])
    assert _weekday_label(module) == WEEKDAYS[code][index]


def test_weekday_label_defaults_to_german():
    assert _weekday_label(make_module(wochentag="mittwoch")) == "Mittwoch"


@pytest.mark.parametrize("alias, expected", [("Mo", "Montag"), ("FRI", "Freitag"), (" Sunday ", "Sonntag")])
def test_weekday_label_accepts_what_the_model_normalised(alias, expected):
    assert _weekday_label(make_module(wochentag=alias)) == expected


def test_weekday_label_works_with_the_enum_member_itself():
    lang("fr")
    assert _weekday_label(SimpleNamespace(wochentag=Weekday.THURSDAY)) == "Jeudi"


@pytest.mark.parametrize("raw", ["MONTAG", " Montag ", "montag", "MoNtAg"])
def test_weekday_label_plain_strings_are_normalised(raw):
    assert _weekday_label(SimpleNamespace(wochentag=raw)) == "Montag"


@pytest.mark.parametrize("code", LANGS)
@pytest.mark.parametrize("raw, expected", [("feiertag", "Feiertag"), ("FEIERTAG", "Feiertag"), ("xyz", "Xyz")])
def test_weekday_label_unknown_value_falls_back_to_capitalised_raw_value(code, raw, expected):
    lang(code)
    assert _weekday_label(SimpleNamespace(wochentag=raw)) == expected


def test_weekday_label_empty_value_gives_empty_string():
    assert _weekday_label(SimpleNamespace(wochentag="")) == ""


def test_weekday_label_returns_str_and_never_a_translation_key():
    for code in LANGS:
        lang(code)
        for raw in RAW_WEEKDAYS:
            label = _weekday_label(SimpleNamespace(wochentag=raw))
            assert isinstance(label, str) and not label.startswith("weekday.")


# --------------------------------------------------------------------------
# _weekday_labels_in_order
# --------------------------------------------------------------------------
@pytest.mark.parametrize("code", LANGS)
def test_weekday_labels_in_order(code):
    lang(code)
    assert _weekday_labels_in_order() == WEEKDAYS[code]


def test_weekday_labels_in_order_defaults_to_german_monday_first():
    labels = _weekday_labels_in_order()
    assert labels[0] == "Montag"
    assert labels[-1] == "Sonntag"
    assert len(labels) == 7 == len(set(labels))


@pytest.mark.parametrize("code", LANGS)
def test_weekday_labels_in_order_is_not_alphabetical_and_matches_row_labels(code):
    lang(code)
    labels = _weekday_labels_in_order()
    assert labels != sorted(labels)
    assert labels == [_weekday_label(make_module(wochentag=raw)) for raw in RAW_WEEKDAYS]


def test_weekday_labels_in_order_returns_a_fresh_list():
    first = _weekday_labels_in_order()
    first.clear()
    assert len(_weekday_labels_in_order()) == 7


# --------------------------------------------------------------------------
# _variant_display_name
# --------------------------------------------------------------------------
STANDARD_LABELS = [("de", "Übrige Termine"), ("en", "Other sessions"), ("fr", "Autres séances")]


@pytest.mark.parametrize("code, expected", STANDARD_LABELS)
def test_variant_display_name_standard_is_plain_text(code, expected):
    lang(code)
    assert _variant_display_name("STANDARD") == expected


@pytest.mark.parametrize(
    "variant, expected",
    [
        ("GRUPPE A", "Gruppe A"),
        ("GRUPPE A+B", "Gruppe A+B"),
        ("GRUPPE A & B", "Gruppe A & B"),
        ("GRUPPE 12", "Gruppe 12"),
        ("HALBKLASSE 1", "Halbklasse 1"),
        ("TEILKLASSE 3", "Teilklasse 3"),
        ("DURCHFÜHRUNG 2", "Durchführung 2"),
        ("DURCHFUEHRUNG 2", "Durchfuehrung 2"),
    ],
)
def test_variant_display_name_markers_read_as_words(variant, expected):
    assert _variant_display_name(variant) == expected


@pytest.mark.parametrize(
    "variant",
    ["Tamara Schneider", "Maike Vogel", "Quantitativ", "Institut für Mental Health", "gruppe a", "Gruppe A"],
)
def test_variant_display_name_title_labels_keep_their_spelling(variant):
    assert _variant_display_name(variant) == variant


def test_variant_display_name_uppercase_group_label_not_starting_with_gruppe_is_kept():
    # e.g. a combined teaching-group marker taken from a title
    assert _variant_display_name("TK1 GRUPPE A & GRUPPE B") == "TK1 GRUPPE A & GRUPPE B"
    assert _variant_display_name("ZRM") == "ZRM"
    # never shown in practice (_variant_parts drops them), but the function leaves them alone
    assert _variant_display_name("GANZKLASSE") == "GANZKLASSE"
    assert _variant_display_name("PRUEFUNG") == "PRUEFUNG"


def test_variant_display_name_empty_string_stays_empty():
    assert _variant_display_name("") == ""


@pytest.mark.parametrize("variant", ["GRUPPE A", "HALBKLASSE 2", "Maike Vogel", "DURCHFÜHRUNG 1", "STANDARD"])
def test_variant_display_name_is_idempotent(variant):
    once = _variant_display_name(variant)
    assert _variant_display_name(once) == once


# --------------------------------------------------------------------------
# _plan_variant_label
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "title, expected",
    [
        ("Statistik", ""),
        ("Statistik/Gruppe A", "Gruppe A"),
        ("Statistik - Halbklasse 1", "Halbklasse 1"),
        ("Statistik/Halbklasse 1/Gruppe A", "Halbklasse 1 · Gruppe A"),
        ("Statistik/Durchführung 2/Gruppe C", "Durchführung 2 · Gruppe C"),
        ("Statistik/Ganzklasse", ""),
        ("Statistik/Prüfung", ""),
        ("Statistik/Gruppe B/Prüfung", "Gruppe B"),
    ],
)
def test_plan_variant_label(title, expected):
    assert _plan_variant_label(mk(title)) == expected


def test_plan_variant_label_uses_title_based_labels_unchanged():
    st.session_state["variant_overrides"] = {("A11", "A11-1", "ZRM (Maike Vogel)"): "Maike Vogel"}
    assert _plan_variant_label(mk("ZRM (Maike Vogel)")) == "Maike Vogel"


@pytest.mark.parametrize("code, expected", STANDARD_LABELS)
def test_plan_variant_label_standard_part_is_translated(code, expected):
    lang(code)
    st.session_state["variant_overrides"] = {("A11", "A11-1", "Extra"): "STANDARD"}
    assert _plan_variant_label(mk("Extra")) == expected


def test_plan_variant_label_does_not_depend_on_language_for_group_markers():
    row = mk("Statistik/Halbklasse 1/Gruppe A")
    labels = set()
    for code in LANGS:
        lang(code)
        labels.add(_plan_variant_label(row))
    assert labels == {"Halbklasse 1 · Gruppe A"}


# --------------------------------------------------------------------------
# _zusatzmodul_marker
# --------------------------------------------------------------------------
@pytest.mark.parametrize("code", LANGS)
def test_zusatzmodul_marker_bsc_and_msc(code):
    lang(code)
    assert _zusatzmodul_marker(make_module(ist_zusatzmodul=True)) == "BSc"
    assert _zusatzmodul_marker(make_module(ist_zusatzmodul=False)) == "MSc"


def test_zusatzmodul_marker_defaults_to_msc():
    assert _zusatzmodul_marker(make_module()) == "MSc"


@pytest.mark.parametrize("value, expected", [(True, "BSc"), (1, "BSc"), (False, "MSc"), (0, "MSc"), (None, "MSc")])
def test_zusatzmodul_marker_truthiness(value, expected):
    assert _zusatzmodul_marker(SimpleNamespace(ist_zusatzmodul=value)) == expected


def test_zusatzmodul_marker_object_without_the_attribute_is_msc():
    assert _zusatzmodul_marker(SimpleNamespace()) == "MSc"


def test_zusatzmodul_marker_is_never_blank():
    assert _zusatzmodul_marker(make_module()).strip() != ""


# --------------------------------------------------------------------------
# _conflict_date_label
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "value, expected",
    [
        (date(2027, 3, 1), "2027-03-01"),
        (date(2027, 12, 31), "2027-12-31"),
        (date(2028, 2, 29), "2028-02-29"),
        (datetime(2027, 3, 1, 14, 30), "2027-03-01"),
    ],
)
def test_conflict_date_label_iso_date(value, expected):
    assert _conflict_date_label(SimpleNamespace(datum=value)) == expected


@pytest.mark.parametrize("code, expected", [("de", "Ohne Datum"), ("en", "Without date"), ("fr", "Sans date")])
def test_conflict_date_label_unknown_date_is_localised(code, expected):
    lang(code)
    assert _conflict_date_label(make_module(datum=None)) == expected
    assert _conflict_date_label(SimpleNamespace()) == expected


def test_conflict_date_label_on_a_real_module_with_date():
    assert _conflict_date_label(make_module(datum=date(2027, 3, 1))) == "2027-03-01"


def test_conflict_date_label_is_language_independent_for_known_dates():
    row = make_module(datum=date(2027, 3, 1))
    results = set()
    for code in LANGS:
        lang(code)
        results.add(_conflict_date_label(row))
    assert results == {"2027-03-01"}


# --------------------------------------------------------------------------
# _conflict_origin_label
# --------------------------------------------------------------------------
def _side(zusatz):
    return make_module(ist_zusatzmodul=zusatz)


@pytest.mark.parametrize("code", LANGS)
@pytest.mark.parametrize(
    "left, right, expected",
    [
        (False, False, "Master ↔ Master"),
        (True, False, "Bachelor ↔ Master"),
        (False, True, "Bachelor ↔ Master"),
        (True, True, "Bachelor ↔ Bachelor"),
    ],
)
def test_conflict_origin_label(code, left, right, expected):
    lang(code)
    assert _conflict_origin_label(_side(left), _side(right)) == expected


def test_conflict_origin_label_is_symmetric():
    for left in (False, True):
        for right in (False, True):
            forward = _conflict_origin_label(_side(left), _side(right))
            assert forward == _conflict_origin_label(_side(right), _side(left))


def test_conflict_origin_label_objects_without_the_flag_count_as_master():
    assert _conflict_origin_label(SimpleNamespace(), SimpleNamespace()) == "Master ↔ Master"
    assert _conflict_origin_label(SimpleNamespace(), _side(True)) == "Bachelor ↔ Master"


@pytest.mark.parametrize("flag", [1, "yes", [0]])
def test_conflict_origin_label_truthy_flags_count_as_bachelor(flag):
    side = SimpleNamespace(ist_zusatzmodul=flag)
    assert _conflict_origin_label(side, side) == "Bachelor ↔ Bachelor"


def test_conflict_origin_label_none_flag_counts_as_master():
    side = SimpleNamespace(ist_zusatzmodul=None)
    assert _conflict_origin_label(side, side) == "Master ↔ Master"
