"""
Direct tests for src/guided_planning.py.

Two kinds of tests live here:

* pure helpers (_clamp_session_date, _component_status_badge,
  _has_undistinguished_parallel_offerings) are called directly;
* the step functions draw widgets, so they run inside Streamlit's AppTest with
  a tiny script that calls ONE function with hand-built modules and stores its
  return value under st.session_state["_ret"] (see `run`). Heavy neighbours of
  render_guided_planning (semester grid, export bridge) are replaced inside the
  script and restored in a finally block, so nothing leaks into other tests.

The flow tests in test_guided_planning_flow.py and the big-module tests in
test_export_tab_and_big_modules.py are not repeated here.
"""

from datetime import date, timedelta
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import guided_planning
from i18n import get_text

from .test_app_helpers import make_module
from .test_export_tab_and_big_modules import mk

SRC = str(Path(guided_planning.__file__).resolve().parent)
LANGS = ["de", "en", "fr"]

_BARE_KEYS = ("ui_language", "variant_overrides", "probe_date", "probe_other")


@pytest.fixture(autouse=True)
def _clean_bare_session_state():
    """The pure helpers read the (bare-mode) session state: start and end every test without our keys."""
    for key in _BARE_KEYS:
        st.session_state.pop(key, None)
    yield
    for key in _BARE_KEYS:
        st.session_state.pop(key, None)


def tr(lang: str, key: str, **kwargs) -> str:
    return get_text(lang, key, **kwargs)


# ============================================================ AppTest harness

HEAD = """
import sys
sys.path.insert(0, r"__SRC__")
import streamlit as st
import guided_planning as gp


class _Card:
    '''Stands in for guided_step2_card: records that it was left before st.rerun().'''
    def __exit__(self, *args):
        st.session_state["_card_exits"] = st.session_state.get("_card_exits", 0) + 1


_mods = st.session_state["_mods"]
_with_ids = list(enumerate(_mods))
_ids = st.session_state.get("_visible_ids")
_visible = [(i, m) for i, m in _with_ids if _ids is None or i in _ids]
_include_exams = st.session_state.get("_include_exams", True)
"""

MODULE_BODY = """
st.session_state["_ret"] = gp._render_module_selection(_mods, _visible, _include_exams, _Card())
"""

COURSE_BODY = """
st.session_state["_ret"] = gp._render_course_selection(_visible, _with_ids, _include_exams)
"""

ROW_BODY = """
st.session_state["_ret"] = gp._render_row_selection(_visible, _with_ids, _include_exams)
"""

ABSENCE_BODY = """
_forced = st.session_state.get("_date_input_values")
_orig_date_input = st.date_input
try:
    if _forced is not None:
        _it = iter(_forced)
        st.date_input = lambda *a, **k: next(_it)
    gp._render_guided_absence_step(_mods)
finally:
    st.date_input = _orig_date_input
"""

GUIDED_BODY = """
_orig_grid = gp._render_semester_preview_grid
_orig_bridge = gp._render_export_bridge
try:
    gp._render_semester_preview_grid = lambda *a, **k: st.session_state.__setitem__("_grid_called", True)
    gp._render_export_bridge = lambda *a, **k: None
    st.session_state["_ret"] = gp.render_guided_planning(_mods)
finally:
    gp._render_semester_preview_grid = _orig_grid
    gp._render_export_bridge = _orig_bridge
"""


def run(body, mods, state=None, lang="de", timeout=90) -> AppTest:
    at = AppTest.from_string(HEAD.replace("__SRC__", SRC) + body, default_timeout=timeout)
    at.session_state["_mods"] = mods
    at.session_state["ui_language"] = lang
    for key, value in (state or {}).items():
        at.session_state[key] = value
    at.run()
    assert not at.exception, at.exception
    return at


def captions(at):
    return [str(e.value) for e in at.caption]


def markdowns(at):
    return [str(e.value) for e in at.markdown]


def frame_with(at, column):
    """The first dataframe in the app that has `column`."""
    for element in at.dataframe:
        if column in list(element.value.columns):
            return element.value
    raise AssertionError(f"no dataframe with column {column!r}; got {[list(e.value.columns) for e in at.dataframe]}")


def pills(at):
    return {p.key: p for p in at.get("button_group")}


def ret_keys(at):
    """(kurs_nr, titel) of the returned rows - a compact, order-preserving fingerprint."""
    return [(m.kurs_nr, m.modulname) for m in at.session_state["_ret"]]


def semester(first=date(2027, 3, 1), last=date(2027, 6, 14)):
    return [mk(modul_nr="S1", kurs_nr="S1-1", datum=first), mk(modul_nr="S1", kurs_nr="S1-1", datum=last)]


# ============================================================ _clamp_session_date


@pytest.mark.parametrize(
    "start, lower, upper, expected",
    [
        (date(2026, 1, 1), date(2027, 3, 1), date(2027, 6, 1), date(2027, 3, 1)),  # before lower
        (date(2028, 1, 1), date(2027, 3, 1), date(2027, 6, 1), date(2027, 6, 1)),  # after upper
        (date(2027, 4, 1), date(2027, 3, 1), date(2027, 6, 1), date(2027, 4, 1)),  # inside: untouched
        (date(2027, 3, 1), date(2027, 3, 1), date(2027, 6, 1), date(2027, 3, 1)),  # exactly lower
        (date(2027, 6, 1), date(2027, 3, 1), date(2027, 6, 1), date(2027, 6, 1)),  # exactly upper
        (date(2020, 1, 1), None, date(2027, 6, 1), date(2020, 1, 1)),  # open lower bound
        (date(2030, 1, 1), date(2027, 3, 1), None, date(2030, 1, 1)),  # open upper bound
        (date(2030, 1, 1), None, None, date(2030, 1, 1)),  # no bounds at all
        (date(2020, 1, 1), date(2027, 3, 1), None, date(2027, 3, 1)),  # only a lower bound
        (date(2030, 1, 1), None, date(2027, 6, 1), date(2027, 6, 1)),  # only an upper bound
    ],
)
def test_clamp_session_date_pulls_the_stored_date_into_range(start, lower, upper, expected):
    st.session_state["probe_date"] = start
    guided_planning._clamp_session_date("probe_date", lower, upper)
    assert st.session_state["probe_date"] == expected


def test_clamp_session_date_is_idempotent():
    st.session_state["probe_date"] = date(2030, 1, 1)
    guided_planning._clamp_session_date("probe_date", date(2027, 3, 1), date(2027, 6, 1))
    guided_planning._clamp_session_date("probe_date", date(2027, 3, 1), date(2027, 6, 1))
    assert st.session_state["probe_date"] == date(2027, 6, 1)


def test_clamp_session_date_missing_key_is_not_created():
    guided_planning._clamp_session_date("probe_date", date(2027, 3, 1), date(2027, 6, 1))
    assert "probe_date" not in st.session_state


@pytest.mark.parametrize("junk", [None, "2027-01-01", 20270101, 3.5, ["x"]])
def test_clamp_session_date_ignores_values_that_are_not_dates(junk):
    st.session_state["probe_date"] = junk
    guided_planning._clamp_session_date("probe_date", date(2027, 3, 1), date(2027, 6, 1))
    assert st.session_state["probe_date"] == junk


def test_clamp_session_date_with_crossed_bounds_prefers_the_lower_bound():
    # lower > upper cannot happen with real semester bounds; the documented order is lower first
    st.session_state["probe_date"] = date(2027, 1, 1)
    guided_planning._clamp_session_date("probe_date", date(2027, 6, 1), date(2027, 3, 1))
    assert st.session_state["probe_date"] == date(2027, 6, 1)


def test_clamp_session_date_only_touches_its_own_key():
    st.session_state["probe_date"] = date(2030, 1, 1)
    st.session_state["probe_other"] = date(2031, 1, 1)
    guided_planning._clamp_session_date("probe_date", None, date(2027, 6, 1))
    assert st.session_state["probe_other"] == date(2031, 1, 1)


# ============================================================ _component_status_badge

BADGE = guided_planning._component_status_badge
HK_DIMS = {"HALBKLASSE": ["HALBKLASSE 1", "HALBKLASSE 2"]}


@pytest.mark.parametrize("lang", LANGS)
def test_badge_for_an_excluded_component_is_grey_and_ignores_the_choice(lang):
    st.session_state["ui_language"] = lang
    expected = ":gray-badge[" + tr(lang, "guided.status_excluded") + "]"
    assert BADGE(HK_DIMS, {"HALBKLASSE": ["HALBKLASSE 1"]}, False) == expected
    assert BADGE({}, {}, False) == expected


def test_badge_excluded_literal_german_text():
    assert BADGE({}, {}, False) == ":gray-badge[Nicht dabei]"


@pytest.mark.parametrize("lang", LANGS)
def test_badge_with_every_group_still_chosen_is_orange_and_says_the_group_is_open(lang):
    st.session_state["ui_language"] = lang
    badge = BADGE(HK_DIMS, {"HALBKLASSE": ["HALBKLASSE 1", "HALBKLASSE 2"]}, True)
    assert badge == ":orange-badge[" + tr(lang, "guided.status_group_open") + "]"


def test_badge_with_a_narrowed_group_is_green_and_names_it():
    badge = BADGE(HK_DIMS, {"HALBKLASSE": ["HALBKLASSE 2"]}, True)
    assert badge == ":green-badge[✓ Halbklasse 2]"


def test_badge_names_use_display_names_for_group_markers():
    dims = {"GRUPPE": ["GRUPPE A", "GRUPPE B", "GRUPPE C"]}
    assert BADGE(dims, {"GRUPPE": ["GRUPPE B"]}, True) == ":green-badge[✓ Gruppe B]"
    assert BADGE(dims, {"GRUPPE": ["GRUPPE A", "GRUPPE C"]}, True) == ":green-badge[✓ Gruppe A, Gruppe C]"


def test_badge_shows_the_standard_variant_as_plain_text():
    dims = {"GRUPPE": ["GRUPPE A", "STANDARD"]}
    badge = BADGE(dims, {"GRUPPE": ["STANDARD"]}, True)
    assert badge == ":green-badge[✓ " + tr("de", "guided.variant_standard") + "]"


def test_badge_one_kind_narrowed_but_another_still_open_stays_orange():
    dims = {"GRUPPE": ["GRUPPE A", "GRUPPE B"], "HALBKLASSE": ["HALBKLASSE 1", "HALBKLASSE 2"]}
    chosen = {"GRUPPE": ["GRUPPE A"], "HALBKLASSE": ["HALBKLASSE 1", "HALBKLASSE 2"]}
    assert BADGE(dims, chosen, True).startswith(":orange-badge[")


def test_badge_all_kinds_narrowed_lists_every_kind_in_dimension_order():
    dims = {"GRUPPE": ["GRUPPE A", "GRUPPE B"], "HALBKLASSE": ["HALBKLASSE 1", "HALBKLASSE 2"]}
    chosen = {"GRUPPE": ["GRUPPE B"], "HALBKLASSE": ["HALBKLASSE 1"]}
    assert BADGE(dims, chosen, True) == ":green-badge[✓ Gruppe B, Halbklasse 1]"


def test_badge_truncates_very_long_name_lists_to_60_characters():
    values = [f"GRUPPE {letter}" for letter in "ABCDEFGHIJKLMNOP"]
    badge = BADGE({"GRUPPE": values}, {"GRUPPE": values[:15]}, True)
    assert badge.startswith(":green-badge[✓ ") and badge.endswith("]")
    names = badge[len(":green-badge[✓ ") : -1]
    assert len(names) == 60 and names.endswith("…")


def test_badge_does_not_modify_its_arguments():
    dims = {"GRUPPE": ["GRUPPE A", "GRUPPE B"]}
    chosen = {"GRUPPE": ["GRUPPE A"]}
    BADGE(dims, chosen, True)
    assert dims == {"GRUPPE": ["GRUPPE A", "GRUPPE B"]} and chosen == {"GRUPPE": ["GRUPPE A"]}


def test_badge_never_relies_on_colour_alone():
    assert "Nicht dabei" in BADGE({}, {}, False)
    assert "offen" in BADGE(HK_DIMS, {"HALBKLASSE": list(HK_DIMS["HALBKLASSE"])}, True)
    assert "✓" in BADGE(HK_DIMS, {"HALBKLASSE": ["HALBKLASSE 1"]}, True)


# ============================================================ _has_undistinguished_parallel_offerings

PARALLEL = guided_planning._has_undistinguished_parallel_offerings


def row(**overrides):
    defaults = dict(
        modulname="Methoden", modul_nr="M1", kurs_nr="M1-1", datum=date(2027, 3, 1), dozierende="Anna Muster"
    )
    defaults.update(overrides)
    return make_module(**defaults)


def test_parallel_empty_and_single_row_are_never_ambiguous():
    assert PARALLEL([]) is False
    assert PARALLEL([row()]) is False


def test_parallel_same_slot_with_different_lecturers_is_ambiguous():
    assert PARALLEL([row(dozierende="Anna Muster"), row(dozierende="Bernd Beispiel")]) is True


def test_parallel_same_course_on_different_dates_is_a_normal_series():
    assert PARALLEL([row(datum=date(2027, 3, 1)), row(datum=date(2027, 3, 8))]) is False


def test_parallel_same_day_different_times_is_not_parallel():
    assert PARALLEL([row(startzeit="08:15", endzeit="10:00"), row(startzeit="10:15", endzeit="12:00")]) is False


def test_parallel_same_start_but_different_end_is_not_parallel():
    assert PARALLEL([row(endzeit="10:00"), row(endzeit="11:00")]) is False


def test_parallel_different_course_numbers_are_different_slots():
    assert PARALLEL([row(kurs_nr="M1-1"), row(kurs_nr="M1-2")]) is False


def test_parallel_different_module_numbers_are_different_slots():
    assert PARALLEL([row(modul_nr="M1"), row(modul_nr="M2")]) is False


def test_parallel_different_titles_are_different_slots():
    assert PARALLEL([row(modulname="Methoden A1"), row(modulname="Methoden B2")]) is False


def test_parallel_missing_dates_on_the_same_weekday_count_as_same_slot():
    assert PARALLEL([row(datum=None), row(datum=None, dozierende="Bernd Beispiel")]) is True


def test_parallel_missing_dates_on_different_weekdays_do_not_count():
    # "None == None" alone must not make two undated rows look parallel (see the docstring)
    assert PARALLEL([row(datum=None, wochentag="montag"), row(datum=None, wochentag="dienstag")]) is False


def test_parallel_dated_and_undated_row_are_not_the_same_slot():
    assert PARALLEL([row(datum=date(2027, 3, 1)), row(datum=None)]) is False


def test_parallel_missing_identifiers_compare_equal_to_each_other():
    a = row(modul_nr=None, kurs_nr=None)
    b = row(modul_nr="", kurs_nr="", dozierende="Bernd Beispiel")
    assert PARALLEL([a, b]) is True


def test_parallel_detects_the_clash_anywhere_in_a_longer_list():
    rows = [row(datum=date(2027, 3, 1) + timedelta(weeks=i)) for i in range(5)]
    rows.append(row(datum=date(2027, 3, 15), dozierende="Bernd Beispiel"))
    assert PARALLEL(rows) is True


def test_parallel_a_weekly_series_of_many_sessions_is_fine():
    rows = [row(datum=date(2027, 3, 1) + timedelta(weeks=i)) for i in range(14)]
    assert PARALLEL(rows) is False


def test_parallel_accepts_any_iterable_of_row_like_objects():
    assert PARALLEL(iter([row(), row(dozierende="B")])) is True
    assert PARALLEL(tuple([row()])) is False


def test_parallel_does_not_reorder_or_modify_its_input():
    rows = [row(dozierende="A"), row(dozierende="B")]
    snapshot = [r.model_copy() for r in rows]
    PARALLEL(rows)
    assert rows == snapshot


# ============================================================ _render_guided_absence_step


def test_absence_defaults_answer_no_to_every_question_and_store_nothing():
    at = run(ABSENCE_BODY, semester())
    state = at.session_state
    assert [r.value for r in at.radio] == [tr("de", "guided.no")] * 3
    assert state["absence_blocked_enabled"] is False
    assert state["absence_blocked_days_values"] == []
    assert state["absence_blocked_day_halfdays"] == {}
    assert state["absence_period_enabled"] is False
    assert state["absence_period_start"] is None and state["absence_period_end"] is None
    assert state["absence_dates_enabled"] is False
    assert state["absence_dates_values"] == []
    assert len(at.date_input) == 0 and len(at.multiselect) == 0


@pytest.mark.parametrize("lang", LANGS)
def test_absence_semester_caption_shows_the_range_in_the_ui_language(lang):
    at = run(ABSENCE_BODY, semester(), lang=lang)
    assert tr(lang, "guided.semester_range", start="01.03.2027", end="14.06.2027") in captions(at)


def test_absence_semester_caption_is_missing_when_no_row_has_a_date():
    at = run(ABSENCE_BODY, [mk(datum=None), mk(datum=None, kurs_nr="M1-2")])
    range_prefix = tr("de", "guided.semester_range", start="", end="").split(":")[0]
    assert not any(c.startswith(range_prefix) for c in captions(at))


def test_absence_questions_are_asked_in_the_order_weekdays_period_dates():
    at = run(ABSENCE_BODY, semester())
    assert [r.key for r in at.radio] == ["q_blocked_days", "q_absence_period", "q_absent_dates"]
    assert [r.label for r in at.radio] == [
        tr("de", "guided.q.blocked_days"),
        tr("de", "guided.q.absence_period"),
        tr("de", "guided.q.absent_dates"),
    ]


def test_absence_blocked_weekday_choices_are_monday_to_friday_only():
    at = run(ABSENCE_BODY, semester())
    at.radio(key="q_blocked_days").set_value(tr("de", "guided.yes")).run()
    assert at.multiselect(key="blocked_days").options == ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag"]


def test_absence_blocked_days_default_to_the_whole_day():
    at = run(ABSENCE_BODY, semester())
    at.radio(key="q_blocked_days").set_value(tr("de", "guided.yes")).run()
    at.multiselect(key="blocked_days").set_value(["mittwoch"]).run()
    assert at.session_state["absence_blocked_enabled"] is True
    assert at.session_state["absence_blocked_days_values"] == ["mittwoch"]
    assert at.session_state["absence_blocked_day_halfdays"] == {"mittwoch": tr("de", "guided.full_day")}


def test_absence_blocked_halfdays_are_kept_per_weekday_and_ordered_monday_first():
    previous = {"montag": tr("de", "guided.afternoon"), "freitag": tr("de", "guided.morning")}
    at = run(ABSENCE_BODY, semester())
    at.radio(key="q_blocked_days").set_value(tr("de", "guided.yes")).run()
    at.session_state["absence_blocked_day_halfdays"] = previous  # what an earlier edit of the table left behind
    at.multiselect(key="blocked_days").set_value(["freitag", "montag", "mittwoch"]).run()
    halfdays = at.session_state["absence_blocked_day_halfdays"]
    assert list(halfdays) == ["montag", "mittwoch", "freitag"]
    assert halfdays == {
        "montag": tr("de", "guided.afternoon"),
        "mittwoch": tr("de", "guided.full_day"),  # new weekday: default
        "freitag": tr("de", "guided.morning"),
    }


def test_absence_deselected_weekdays_are_dropped_from_the_halfday_map():
    previous = {"montag": tr("de", "guided.afternoon"), "dienstag": tr("de", "guided.morning")}
    at = run(ABSENCE_BODY, semester())
    at.radio(key="q_blocked_days").set_value(tr("de", "guided.yes")).run()
    at.session_state["absence_blocked_day_halfdays"] = previous
    at.multiselect(key="blocked_days").set_value(["dienstag"]).run()
    assert at.session_state["absence_blocked_day_halfdays"] == {"dienstag": tr("de", "guided.morning")}


def test_absence_blocked_day_editor_is_keyed_by_the_selected_weekdays():
    at = run(ABSENCE_BODY, semester())
    at.radio(key="q_blocked_days").set_value(tr("de", "guided.yes")).run()
    at.multiselect(key="blocked_days").set_value(["freitag", "montag"]).run()
    assert "blocked_day_halfday_editor_montag_freitag" in at.session_state


def _edit_halfday(at, day_key, i18n_key, *extra_reruns):
    at.session_state[f"blocked_day_halfday_editor_{day_key}"] = {
        "edited_rows": {0: {tr("de", "col.period"): tr("de", i18n_key)}}, "added_rows": [], "deleted_rows": [],
    }
    at.run()
    for _ in extra_reruns:
        at.run()
    assert not at.exception
    return at.session_state["absence_blocked_day_halfdays"][day_key]


def test_absence_halfday_can_be_changed_twice_in_a_row():
    """Regression 2026-12-17: the table was re-seeded from its own result on every rerun, so
    Streamlit rebuilt it after each edit and every second change in a row was dropped
    (morning, then afternoon -> stayed morning)."""
    at = run(ABSENCE_BODY, semester())
    at.radio(key="q_blocked_days").set_value(tr("de", "guided.yes")).run()
    at.multiselect(key="blocked_days").set_value(["montag"]).run()
    for key in ("guided.morning", "guided.afternoon", "guided.morning", "guided.full_day", "guided.afternoon"):
        assert _edit_halfday(at, "montag", key) == tr("de", key)


def test_absence_halfday_choice_survives_other_clicks_between_edits():
    at = run(ABSENCE_BODY, semester())
    at.radio(key="q_blocked_days").set_value(tr("de", "guided.yes")).run()
    at.multiselect(key="blocked_days").set_value(["montag"]).run()
    for key in ("guided.afternoon", "guided.morning", "guided.afternoon"):
        assert _edit_halfday(at, "montag", key, "other click", "and another") == tr("de", key)


def test_absence_halfday_table_starts_from_the_whole_day_after_hiding_it():
    at = run(ABSENCE_BODY, semester())
    at.radio(key="q_blocked_days").set_value(tr("de", "guided.yes")).run()
    at.multiselect(key="blocked_days").set_value(["montag"]).run()
    _edit_halfday(at, "montag", "guided.morning")
    at.radio(key="q_blocked_days").set_value(tr("de", "guided.no")).run()
    assert "blocked_day_halfday_seed" not in at.session_state
    at.radio(key="q_blocked_days").set_value(tr("de", "guided.yes")).run()
    at.multiselect(key="blocked_days").set_value(["montag"]).run()
    assert at.session_state["absence_blocked_day_halfdays"] == {"montag": tr("de", "guided.full_day")}


def test_absence_period_defaults_to_first_semester_day_and_the_day_after():
    at = run(ABSENCE_BODY, semester())
    at.radio(key="q_absence_period").set_value(tr("de", "guided.yes")).run()
    assert at.session_state["absence_start"] == date(2027, 3, 1)
    assert at.session_state["absence_end"] == date(2027, 3, 2)
    assert at.session_state["absence_period_enabled"] is True
    assert at.session_state["absence_period_start"] == date(2027, 3, 1)
    assert at.session_state["absence_period_end"] == date(2027, 3, 2)
    assert not at.error


def test_absence_period_date_inputs_are_labelled_and_bounded_by_the_semester():
    at = run(ABSENCE_BODY, semester())
    at.radio(key="q_absence_period").set_value(tr("de", "guided.yes")).run()
    start, end = at.date_input(key="absence_start"), at.date_input(key="absence_end")
    assert (start.label, end.label) == (tr("de", "guided.absence_from"), tr("de", "guided.absence_to"))
    assert start.min == date(2027, 3, 1) and start.max == date(2027, 6, 14)
    assert end.min == date(2027, 3, 1) and end.max == date(2027, 6, 14)


def test_absence_period_start_on_the_last_semester_day_caps_the_default_end():
    at = run(ABSENCE_BODY, semester(), state={"absence_start": date(2027, 6, 14)})
    at.radio(key="q_absence_period").set_value(tr("de", "guided.yes")).run()
    assert at.session_state["absence_start"] == date(2027, 6, 14)
    assert at.session_state["absence_end"] == date(2027, 6, 14)
    assert not at.error  # a one-day period on the last day is valid


def test_absence_moving_the_start_past_the_end_advances_the_end_by_one_day():
    at = run(ABSENCE_BODY, semester())
    at.radio(key="q_absence_period").set_value(tr("de", "guided.yes")).run()
    at.date_input(key="absence_start").set_value(date(2027, 4, 10)).run()
    assert at.session_state["absence_end"] == date(2027, 4, 11)
    assert at.session_state["absence_period_start"] == date(2027, 4, 10)
    assert at.session_state["absence_period_end"] == date(2027, 4, 11)


def test_absence_a_manually_chosen_later_end_is_not_overwritten_by_a_start_change():
    at = run(ABSENCE_BODY, semester())
    at.radio(key="q_absence_period").set_value(tr("de", "guided.yes")).run()
    at.date_input(key="absence_end").set_value(date(2027, 5, 1)).run()
    at.date_input(key="absence_start").set_value(date(2027, 3, 15)).run()
    assert at.session_state["absence_end"] == date(2027, 5, 1)


def test_absence_an_unrelated_rerun_keeps_the_chosen_period():
    at = run(ABSENCE_BODY, semester())
    at.radio(key="q_absence_period").set_value(tr("de", "guided.yes")).run()
    at.date_input(key="absence_end").set_value(date(2027, 5, 1)).run()
    at.radio(key="q_absent_dates").set_value(tr("de", "guided.yes")).run()
    assert at.session_state["absence_end"] == date(2027, 5, 1)
    assert at.session_state["absence_start"] == date(2027, 3, 1)


def test_absence_remembered_end_after_the_new_semester_end_is_pulled_back():
    at = run(ABSENCE_BODY, semester(), state={"absence_start": date(2027, 3, 1), "absence_end": date(2029, 1, 1)})
    at.radio(key="q_absence_period").set_value(tr("de", "guided.yes")).run()
    assert at.session_state["absence_end"] == date(2027, 6, 14)


def test_absence_remembered_start_before_the_new_semester_is_pulled_forward():
    at = run(ABSENCE_BODY, semester(), state={"absence_start": date(2020, 1, 1)})
    at.radio(key="q_absence_period").set_value(tr("de", "guided.yes")).run()
    assert at.session_state["absence_start"] == date(2027, 3, 1)
    assert at.session_state["absence_end"] >= at.session_state["absence_start"]


def test_absence_period_without_any_dated_row_still_renders_with_default_dates():
    at = run(ABSENCE_BODY, [mk(datum=None)])
    at.radio(key="q_absence_period").set_value(tr("de", "guided.yes")).run()
    assert not at.exception
    start, end = at.session_state["absence_start"], at.session_state["absence_end"]
    assert end - start == timedelta(days=1)


def test_absence_switching_the_period_back_to_no_stores_no_period_but_keeps_the_flag_false():
    at = run(ABSENCE_BODY, semester())
    at.radio(key="q_absence_period").set_value(tr("de", "guided.yes")).run()
    at.radio(key="q_absence_period").set_value(tr("de", "guided.no")).run()
    assert at.session_state["absence_period_enabled"] is False
    assert at.session_state["absence_period_start"] is None
    assert at.session_state["absence_period_end"] is None


def test_absence_backwards_period_shows_an_error_and_stores_no_period():
    at = run(
        ABSENCE_BODY,
        semester(),
        state={
            "_date_input_values": [date(2027, 4, 20), date(2027, 4, 10)],
            "q_absence_period": tr("de", "guided.yes"),
        },
    )
    assert tr("de", "guided.absence_invalid_order") in [str(e.value) for e in at.error]
    assert at.session_state["absence_period_enabled"] is True
    assert at.session_state["absence_period_start"] is None
    assert at.session_state["absence_period_end"] is None


def test_absence_period_before_the_semester_shows_the_range_error_and_stores_nothing():
    at = run(
        ABSENCE_BODY,
        semester(),
        state={"_date_input_values": [date(2027, 2, 1), date(2027, 3, 5)], "q_absence_period": tr("de", "guided.yes")},
    )
    expected = tr("de", "guided.absence_out_of_range", start="01.03.2027", end="14.06.2027")
    assert [str(e.value) for e in at.error] == [expected]
    assert at.session_state["absence_period_start"] is None and at.session_state["absence_period_end"] is None


def test_absence_period_ending_after_the_semester_shows_the_range_error():
    at = run(
        ABSENCE_BODY,
        semester(),
        state={"_date_input_values": [date(2027, 6, 1), date(2027, 7, 30)], "q_absence_period": tr("de", "guided.yes")},
    )
    assert [str(e.value) for e in at.error] == [
        tr("de", "guided.absence_out_of_range", start="01.03.2027", end="14.06.2027")
    ]
    assert at.session_state["absence_period_end"] is None


def test_absence_backwards_and_out_of_range_period_reports_both_problems():
    at = run(
        ABSENCE_BODY,
        semester(),
        state={"_date_input_values": [date(2027, 8, 1), date(2027, 7, 1)], "q_absence_period": tr("de", "guided.yes")},
    )
    errors = [str(e.value) for e in at.error]
    assert tr("de", "guided.absence_invalid_order") in errors
    assert len(errors) == 2


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_absence_range_error_text_follows_the_ui_language(lang):
    at = run(
        ABSENCE_BODY,
        semester(),
        lang=lang,
        state={"_date_input_values": [date(2027, 2, 1), date(2027, 3, 5)], "q_absence_period": tr(lang, "guided.yes")},
    )
    assert [str(e.value) for e in at.error] == [
        tr(lang, "guided.absence_out_of_range", start="01.03.2027", end="14.06.2027")
    ]


def test_absence_valid_period_after_an_invalid_one_is_stored_again():
    at = run(
        ABSENCE_BODY,
        semester(),
        state={
            "_date_input_values": [date(2027, 4, 20), date(2027, 4, 10)],
            "q_absence_period": tr("de", "guided.yes"),
        },
    )
    assert at.session_state["absence_period_start"] is None
    at.session_state["_date_input_values"] = [date(2027, 4, 10), date(2027, 4, 20)]
    at.run()
    assert not at.error
    assert at.session_state["absence_period_start"] == date(2027, 4, 10)
    assert at.session_state["absence_period_end"] == date(2027, 4, 20)


def test_absence_absent_dates_offer_each_lecture_day_once_in_order():
    mods = [
        mk(datum=date(2027, 3, 9)),
        mk(datum=date(2027, 3, 2), kurs_nr="M1-2"),
        mk(datum=date(2027, 3, 9), kurs_nr="M1-3"),  # same day again
        mk(datum=None, kurs_nr="M1-4"),
    ]
    at = run(ABSENCE_BODY, mods)
    at.radio(key="q_absent_dates").set_value(tr("de", "guided.yes")).run()
    assert at.multiselect(key="absent_dates").options == ["02.03.2027", "09.03.2027"]


def test_absence_picked_absent_dates_are_stored_as_date_objects():
    at = run(ABSENCE_BODY, semester())
    at.radio(key="q_absent_dates").set_value(tr("de", "guided.yes")).run()
    at.multiselect(key="absent_dates").set_value([date(2027, 6, 14)]).run()
    assert at.session_state["absence_dates_enabled"] is True
    assert at.session_state["absence_dates_values"] == [date(2027, 6, 14)]


def test_absence_without_any_dated_row_says_no_dates_were_found():
    at = run(ABSENCE_BODY, [mk(datum=None)])
    at.radio(key="q_absent_dates").set_value(tr("de", "guided.yes")).run()
    assert tr("de", "guided.no_dates_found") in captions(at)
    assert len(at.multiselect) == 0
    assert at.session_state["absence_dates_enabled"] is True
    assert at.session_state["absence_dates_values"] == []


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_absence_no_dates_hint_follows_the_ui_language(lang):
    at = run(ABSENCE_BODY, [mk(datum=None)], lang=lang)
    at.radio(key="q_absent_dates").set_value(tr(lang, "guided.yes")).run()
    assert tr(lang, "guided.no_dates_found") in captions(at)


def test_absence_switching_absent_dates_back_to_no_clears_the_values():
    at = run(ABSENCE_BODY, semester())
    at.radio(key="q_absent_dates").set_value(tr("de", "guided.yes")).run()
    at.multiselect(key="absent_dates").set_value([date(2027, 3, 1)]).run()
    at.radio(key="q_absent_dates").set_value(tr("de", "guided.no")).run()
    assert at.session_state["absence_dates_enabled"] is False
    assert at.session_state["absence_dates_values"] == []


def test_absence_stand_alone_events_do_not_stretch_the_semester():
    mods = semester() + [mk(modul_nr="", kurs_nr="", modulname="Diplomfeier Master", datum=date(2027, 9, 22))]
    at = run(ABSENCE_BODY, mods)
    assert tr("de", "guided.semester_range", start="01.03.2027", end="14.06.2027") in captions(at)


# ============================================================ render_guided_planning: filters, groups, exams
def lecturer_modules():
    return [
        mk(modul_nr="L1", kurs_nr="L1-1", modulname="Statistik", dozierende="Anna Muster & Bob Beispiel"),
        mk(modul_nr="L2", kurs_nr="L2-1", modulname="Methoden", dozierende="Carl Test", datum=date(2027, 3, 2)),
        mk(modul_nr="L3", kurs_nr="L3-1", modulname="Seminar", dozierende="N/A", datum=date(2027, 3, 3)),
    ]


def group_modules():
    """One course with two groups, each with its own exam, plus an unrelated second module."""
    return [
        mk(modul_nr="G1", kurs_nr="G1-1", modulname="Stat/Gruppe A", datum=date(2027, 3, 1)),
        mk(modul_nr="G1", kurs_nr="G1-1", modulname="Stat/Gruppe B", datum=date(2027, 3, 2), wochentag="dienstag"),
        mk(modul_nr="G1", kurs_nr="G1-1", modulname="Stat/Gruppe A/Prüfung", datum=date(2027, 6, 1)),
        mk(
            modul_nr="G1", kurs_nr="G1-1", modulname="Stat/Gruppe B/Prüfung", datum=date(2027, 6, 2),
            wochentag="dienstag",
        ),
        mk(modul_nr="G2", kurs_nr="G2-1", modulname="Other", datum=date(2027, 3, 3), wochentag="mittwoch"),
    ]


def match_caption(count, lang="de"):
    return tr(lang, "guided.step2_match_count", count=count)


def ret_titles(at):
    return [m.modulname for m in at.session_state["_ret"]]


def test_lecturer_filter_lists_every_person_once_and_starts_inactive():
    at = run(GUIDED_BODY, lecturer_modules())
    assert at.multiselect(key="filter_lecturers").options == ["Anna Muster", "Bob Beispiel", "Carl Test"]
    assert at.multiselect(key="filter_lecturers").value == []
    assert match_caption(3) in captions(at)


def test_lecturer_filter_keeps_only_rows_taught_by_the_chosen_person():
    at = run(GUIDED_BODY, lecturer_modules())
    at.multiselect(key="filter_lecturers").set_value(["Carl Test"]).run()
    assert not at.exception, at.exception
    assert match_caption(1) in captions(at)
    assert frame_with(at, tr("de", "col.module_group"))[tr("de", "col.module_group")].tolist() == ["L2 - Methoden"]


def test_lecturer_filter_matches_a_person_named_in_a_multi_lecturer_row():
    at = run(GUIDED_BODY, lecturer_modules())
    at.multiselect(key="filter_lecturers").set_value(["Bob Beispiel"]).run()
    assert match_caption(1) in captions(at)
    frame = frame_with(at, tr("de", "col.module_group"))
    assert frame[tr("de", "col.module_group")].tolist() == ["L1 - Statistik"]


def test_lecturer_filter_with_two_people_is_a_union():
    at = run(GUIDED_BODY, lecturer_modules())
    at.multiselect(key="filter_lecturers").set_value(["Anna Muster", "Carl Test"]).run()
    assert match_caption(2) in captions(at)
    frame = frame_with(at, tr("de", "col.module_group"))
    assert frame[tr("de", "col.module_group")].tolist() == ["L1 - Statistik", "L2 - Methoden"]


def test_lecturer_filter_hides_rows_without_a_lecturer():
    at = run(GUIDED_BODY, lecturer_modules())
    at.multiselect(key="filter_lecturers").set_value(["Carl Test"]).run()
    shown = frame_with(at, tr("de", "col.module_group"))[tr("de", "col.module_group")].tolist()
    assert "L3 - Seminar" not in shown


def test_include_exams_checkbox_is_ticked_by_default_and_exams_are_selected():
    at = run(GUIDED_BODY, group_modules(), state={"selected_module_keys": ["G1"]})
    assert at.checkbox(key="include_exams").value is True
    assert ret_titles(at) == ["Stat/Gruppe A", "Stat/Gruppe B", "Stat/Gruppe A/Prüfung", "Stat/Gruppe B/Prüfung"]


def test_unticking_include_exams_drops_the_exam_rows_and_reports_all_exams_in_the_caption():
    at = run(GUIDED_BODY, group_modules(), state={"selected_module_keys": ["G1"]})
    at.checkbox(key="include_exams").uncheck().run()
    assert ret_titles(at) == ["Stat/Gruppe A", "Stat/Gruppe B"]
    assert tr("de", "guided.module_caption", exams=2, open=1) in captions(at)


def test_exams_follow_the_chosen_group():
    at = run(GUIDED_BODY, group_modules(), state={"selected_module_keys": ["G1"]})
    pill = pills(at)["variant_multi::G1::G1-1"]
    assert pill.options == ["Gruppe A", "Gruppe B"]
    pill.set_value(["Gruppe A"]).run()
    assert not at.exception, at.exception
    assert ret_titles(at) == ["Stat/Gruppe A", "Stat/Gruppe A/Prüfung"]
    assert tr("de", "guided.module_caption", exams=1, open=0) in captions(at)


def test_exams_of_an_excluded_component_are_dropped_with_it():
    at = run(GUIDED_BODY, group_modules(), state={"selected_module_keys": ["G1"]})
    at.checkbox(key="include_component_G1::G1-1").uncheck().run()
    assert not at.exception, at.exception
    assert ret_titles(at) == []
    assert tr("de", "guided.no_component_selected") in [str(w.value) for w in at.warning]


def status_frame(at):
    return frame_with(at, tr("de", "col.open_choice_components"))


def test_undecided_group_is_counted_as_hint_not_as_open_choice():
    at = run(GUIDED_BODY, group_modules(), state={"selected_module_keys": ["G1"]})
    row = status_frame(at).iloc[0]
    assert row[tr("de", "col.open_choice_components")] == 0
    assert row[tr("de", "col.status")] == tr("de", "guided.status.complete")
    assert tr("de", "guided.module_caption", exams=2, open=1) in captions(at)
    assert tr("de", "guided.groups_undecided_hint", components="G1-1") in captions(at)


def test_choosing_a_group_clears_the_undecided_hint_and_keeps_the_module_complete():
    at = run(GUIDED_BODY, group_modules(), state={"selected_module_keys": ["G1"]})
    at.get("button_group")[0].set_value(["Gruppe B"]).run()
    row = status_frame(at).iloc[0]
    assert row[tr("de", "col.open_choice_components")] == 0
    assert row[tr("de", "col.status")] == tr("de", "guided.status.complete")
    assert tr("de", "guided.module_caption", exams=1, open=0) in captions(at)
    assert not any("G1-1" in text and "Gruppe" in text and "noch keine" in text for text in captions(at))


def test_status_table_with_selected_module_follows_the_modules_heading():
    at = run(GUIDED_BODY, group_modules(), state={"selected_module_keys": ["G1"]})
    assert tr("de", "guided.module_status_heading") in markdowns(at)
    assert len(status_frame(at)) == 1


def test_no_selected_module_shows_neither_status_heading_nor_status_table():
    at = run(GUIDED_BODY, group_modules(), state={"selected_module_keys": []})
    assert tr("de", "guided.module_status_heading") not in markdowns(at)
    assert not any(tr("de", "col.open_choice_components") in list(e.value.columns) for e in at.dataframe)


# ============================================================ course mode: period column
def period_of(at, base):
    frame = frame_with(at, tr("de", "col.period"))
    return frame.set_index(tr("de", "col.base_course"))[tr("de", "col.period")][base]


def test_course_period_runs_from_the_earliest_to_the_latest_date_regardless_of_row_order():
    mods = [
        mk(modul_nr="P1", kurs_nr="P1-1", modulname="Kurs", datum=date(2027, 6, 14)),
        mk(modul_nr="P1", kurs_nr="P1-1", modulname="Kurs", datum=date(2027, 4, 5)),
        mk(modul_nr="P1", kurs_nr="P1-1", modulname="Kurs", datum=date(2027, 3, 1)),
        mk(modul_nr="P1", kurs_nr="P1-1", modulname="Kurs", datum=date(2027, 5, 10)),
    ]
    at = run(COURSE_BODY, mods)
    assert period_of(at, "Kurs") == "2027-03-01 - 2027-06-14"


def test_course_period_of_a_single_session_repeats_that_date():
    at = run(COURSE_BODY, [mk(modul_nr="P1", kurs_nr="P1-1", modulname="Einzel", datum=date(2027, 3, 9))])
    assert period_of(at, "Einzel") == "2027-03-09 - 2027-03-09"


def test_course_period_ignores_rows_without_a_date_and_is_empty_without_any():
    mods = [
        mk(modul_nr="P1", kurs_nr="P1-1", modulname="Gemischt", datum=date(2027, 3, 1)),
        mk(modul_nr="P1", kurs_nr="P1-1", modulname="Gemischt", datum=None),
        mk(modul_nr="P1", kurs_nr="P1-1", modulname="Gemischt", datum=date(2027, 3, 22)),
        mk(modul_nr="P2", kurs_nr="P2-1", modulname="Ohne Datum", datum=None),
    ]
    at = run(COURSE_BODY, mods)
    assert period_of(at, "Gemischt") == "2027-03-01 - 2027-03-22"
    assert period_of(at, "Ohne Datum") == ""


def test_course_period_counts_rows_and_exams_per_course():
    mods = [
        mk(modul_nr="P1", kurs_nr="P1-1", modulname="Kurs", datum=date(2027, 3, 1)),
        mk(modul_nr="P1", kurs_nr="P1-1", modulname="Kurs/Prüfung", datum=date(2027, 6, 7)),
    ]
    at = run(COURSE_BODY, mods)
    frame = frame_with(at, tr("de", "col.period"))
    assert len(frame) == 1
    row = frame.iloc[0]
    assert row[tr("de", "col.rows")] == 2
    assert row[tr("de", "col.exam_dates")] == 1
    assert row[tr("de", "col.period")] == "2027-03-01 - 2027-06-07"


# ============================================================ row mode: hidden exams
def exam_rows():
    return [
        mk(modul_nr="R1", kurs_nr="R1-1", modulname="Kurs", datum=date(2027, 3, 1)),
        mk(modul_nr="R1", kurs_nr="R1-1", modulname="Kurs/Prüfung", datum=date(2027, 6, 1)),
        mk(modul_nr="R1", kurs_nr="R1-1", modulname="Kurs/Prüfung", datum=date(2027, 6, 2)),
    ]


def test_row_mode_without_exams_hides_them_and_counts_each_hidden_row():
    at = run(ROW_BODY, exam_rows(), state={"_include_exams": False})
    assert tr("de", "guided.exams_hidden_caption", count=2) in captions(at)
    frame = frame_with(at, tr("de", "col.id"))
    assert frame[tr("de", "col.module")].tolist() == ["Kurs"]


def test_row_mode_with_exams_lists_every_row_and_shows_no_hidden_caption():
    at = run(ROW_BODY, exam_rows(), state={"_include_exams": True})
    assert not any("ausgeblendet" in text for text in captions(at))
    frame = frame_with(at, tr("de", "col.id"))
    assert frame[tr("de", "col.module")].tolist() == ["Kurs", "Kurs/Prüfung", "Kurs/Prüfung"]


# ============================================================ filter block of render_guided_planning
def filter_modules():
    return [
        mk(modul_nr="F1", kurs_nr="F1-1", modulname="Alpha Kurs", modultyp="Vorlesung", dozierende="Zora Muster"),
        mk(
            modul_nr="F2", kurs_nr="F2-1", modulname="Beta Seminar", modultyp="Seminar", wochentag="dienstag",
            datum=date(2027, 3, 2), dozierende="Yves Test",
        ),
        mk(
            modul_nr="F3", kurs_nr="F3-1", modulname="Gamma", modultyp="Vorlesung", wochentag="mittwoch",
            datum=date(2027, 3, 3), ist_zusatzmodul=True,
        ),
    ]


def listed_modules(at):
    column = tr("de", "col.module_group")
    return frame_with(at, column)[column].tolist()


def test_filters_start_inactive_and_offer_only_values_present_in_the_data():
    at = run(GUIDED_BODY, filter_modules())
    assert match_caption(3) in captions(at)
    assert at.multiselect(key="filter_modul_nr").options == ["F1", "F2", "F3"]
    assert at.multiselect(key="filter_kurs_nr").options == ["F1-1", "F2-1", "F3-1"]
    assert at.multiselect(key="filter_base_search").options == ["Alpha Kurs", "Beta Seminar", "Gamma"]
    assert at.multiselect(key="filter_module_types").options == ["Seminar", "Vorlesung"]
    assert sorted(at.multiselect(key="filter_weekdays").options) == ["Dienstag", "Mittwoch", "Montag"]
    assert listed_modules(at) == ["F1 - Alpha Kurs", "F2 - Beta Seminar", "F3 - Gamma"]


def test_filter_by_module_number():
    at = run(GUIDED_BODY, filter_modules())
    at.multiselect(key="filter_modul_nr").set_value(["F2"]).run()
    assert match_caption(1) in captions(at)
    assert listed_modules(at) == ["F2 - Beta Seminar"]


def test_filter_by_course_number():
    at = run(GUIDED_BODY, filter_modules())
    at.multiselect(key="filter_kurs_nr").set_value(["F3-1", "F1-1"]).run()
    assert match_caption(2) in captions(at)
    assert listed_modules(at) == ["F1 - Alpha Kurs", "F3 - Gamma"]


def test_filter_by_module_type():
    at = run(GUIDED_BODY, filter_modules())
    at.multiselect(key="filter_module_types").set_value(["Vorlesung"]).run()
    assert match_caption(2) in captions(at)
    assert listed_modules(at) == ["F1 - Alpha Kurs", "F3 - Gamma"]


def test_filter_by_weekday():
    at = run(GUIDED_BODY, filter_modules())
    at.multiselect(key="filter_weekdays").set_value(["Mittwoch"]).run()
    assert match_caption(1) in captions(at)
    assert listed_modules(at) == ["F3 - Gamma"]


def test_filter_by_base_course_name():
    at = run(GUIDED_BODY, filter_modules())
    at.multiselect(key="filter_base_search").set_value(["Beta Seminar"]).run()
    assert match_caption(1) in captions(at)
    assert listed_modules(at) == ["F2 - Beta Seminar"]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("ALPHA", ["F1 - Alpha Kurs"]),
        ("yves", ["F2 - Beta Seminar"]),
        ("seminar", ["F2 - Beta Seminar"]),
        ("  gamma ", ["F3 - Gamma"]),
    ],
)
def test_free_text_search_covers_title_lecturer_and_type_case_insensitively(text, expected):
    at = run(GUIDED_BODY, filter_modules())
    next(w for w in at.text_input if (w.key or "").startswith("filter_search")).set_value(text).run()
    assert match_caption(len(expected)) in captions(at)
    assert listed_modules(at) == expected


def test_zusatzmodul_radio_is_only_offered_when_such_rows_exist():
    without = run(GUIDED_BODY, filter_modules()[:2])
    assert not any(r.key == "filter_zusatzmodule_mode" for r in without.radio)
    with_zusatz = run(GUIDED_BODY, filter_modules())
    radio = with_zusatz.radio(key="filter_zusatzmodule_mode")
    assert radio.options == [
        tr("de", "guided.filter.zusatzmodule_all"),
        tr("de", "guided.filter.zusatzmodule_only"),
        tr("de", "guided.filter.zusatzmodule_hide"),
    ]
    assert radio.value == tr("de", "guided.filter.zusatzmodule_all")


@pytest.mark.parametrize(
    "mode, expected",
    [
        ("zusatzmodule_all", ["F1 - Alpha Kurs", "F2 - Beta Seminar", "F3 - Gamma"]),
        ("zusatzmodule_only", ["F3 - Gamma"]),
        ("zusatzmodule_hide", ["F1 - Alpha Kurs", "F2 - Beta Seminar"]),
    ],
)
def test_zusatzmodul_filter_modes(mode, expected):
    at = run(GUIDED_BODY, filter_modules())
    at.radio(key="filter_zusatzmodule_mode").set_value(tr("de", f"guided.filter.{mode}")).run()
    assert match_caption(len(expected)) in captions(at)
    assert listed_modules(at) == expected


def test_filters_combine_as_an_intersection():
    at = run(GUIDED_BODY, filter_modules())
    at.multiselect(key="filter_module_types").set_value(["Vorlesung"]).run()
    at.multiselect(key="filter_weekdays").set_value(["Montag", "Dienstag"]).run()
    assert match_caption(1) in captions(at)
    assert listed_modules(at) == ["F1 - Alpha Kurs"]


def test_filter_without_any_match_warns_and_empties_the_selection():
    at = run(GUIDED_BODY, filter_modules(), state={"selected_module_keys": ["F1"]})
    assert len(at.session_state["_ret"]) == 1
    at.multiselect(key="filter_module_types").set_value(["Seminar"]).run()
    at.multiselect(key="filter_weekdays").set_value(["Montag"]).run()
    assert match_caption(0) in captions(at)
    assert tr("de", "guided.no_matches") in [str(w.value) for w in at.warning]
    assert at.session_state["_ret"] == []
    assert at.session_state["selected_modules"] == []


def test_filter_hiding_a_selected_module_says_so_but_keeps_it_selected():
    at = run(GUIDED_BODY, filter_modules(), state={"selected_module_keys": ["F1"]})
    assert not at.info
    at.multiselect(key="filter_weekdays").set_value(["Dienstag"]).run()
    assert [str(i.value) for i in at.info] == [tr("de", "guided.filters_hide_selection_hint", count=1)]
    assert ret_keys(at) == [("F1-1", "Alpha Kurs")]


# ============================================================ big modules start unchecked, once
def big_rows():
    """Five single-session courses in one module: the threshold at which components start unchecked."""
    return [
        mk(
            modul_nr="B1", kurs_nr=f"B1-{n}", modulname=f"B1-{n} Kurs", datum=date(2027, 3, n),
            wochentag=["montag", "dienstag", "mittwoch", "donnerstag", "freitag"][n - 1],
        )
        for n in range(1, 6)
    ]


def component_boxes(at):
    return {cb.key.split("::")[1]: cb.value for cb in at.checkbox if (cb.key or "").startswith("include_component_B1")}


def test_big_module_starts_with_every_component_unchecked_and_remembers_the_default_was_applied():
    at = run(GUIDED_BODY, big_rows(), state={"selected_module_keys": ["B1"]})
    assert component_boxes(at) == {f"B1-{n}": False for n in range(1, 6)}
    assert at.session_state["_ret"] == []
    assert at.session_state["module_defaults_applied"] == ["B1"]
    assert sorted(at.session_state["excluded_module_components"]) == [f"B1::B1-{n}" for n in range(1, 6)]


def test_big_module_default_is_not_reapplied_after_the_student_ticked_a_component():
    at = run(GUIDED_BODY, big_rows(), state={"selected_module_keys": ["B1"]})
    at.checkbox(key="include_component_B1::B1-2").check().run()
    at.checkbox(key="include_exams").uncheck().run()  # an unrelated rerun
    assert component_boxes(at) == {"B1-1": False, "B1-2": True, "B1-3": False, "B1-4": False, "B1-5": False}
    assert ret_keys(at) == [("B1-2", "B1-2 Kurs")]
    assert "B1::B1-2" not in at.session_state["excluded_module_components"]


def test_small_module_starts_with_every_component_checked():
    at = run(GUIDED_BODY, big_rows()[:4], state={"selected_module_keys": ["B1"]})
    assert component_boxes(at) == {f"B1-{n}": True for n in range(1, 5)}
    assert len(at.session_state["_ret"]) == 4
    assert at.session_state["excluded_module_components"] == []


def excluded_badges(at):
    badge = guided_planning._component_status_badge({}, {}, False)
    return [text for text in markdowns(at) if text == badge]


def test_nothing_ticked_counts_the_module_as_one_open_choice_and_marks_each_component_excluded():
    at = run(GUIDED_BODY, big_rows(), state={"selected_module_keys": ["B1"]})
    row = status_frame(at).iloc[0]
    assert row[tr("de", "col.open_choice_components")] == 1
    assert row[tr("de", "col.selected_rows")] == 0
    assert row[tr("de", "col.status")] == tr("de", "guided.status.incomplete")
    assert len(excluded_badges(at)) == 5


def test_only_excluded_components_without_groups_get_the_grey_badge():
    at = run(GUIDED_BODY, big_rows(), state={"selected_module_keys": ["B1"]})
    at.checkbox(key="include_component_B1::B1-1").check().run()
    at.checkbox(key="include_component_B1::B1-3").check().run()
    assert len(excluded_badges(at)) == 3
    row = status_frame(at).iloc[0]
    assert row[tr("de", "col.open_choice_components")] == 0
    assert row[tr("de", "col.status")] == tr("de", "guided.status.complete")


def test_excluded_component_with_groups_shows_exactly_one_excluded_badge():
    at = run(GUIDED_BODY, group_modules(), state={"selected_module_keys": ["G1"]})
    assert excluded_badges(at) == []
    at.checkbox(key="include_component_G1::G1-1").uncheck().run()
    assert len(excluded_badges(at)) == 1
    assert status_frame(at).iloc[0][tr("de", "col.open_choice_components")] == 1


def _names_of(badge):
    return badge[len(":green-badge[✓ ") : -1]


def test_badge_name_list_of_exactly_60_characters_is_not_shortened():
    chosen = ["GRUPPE A", "GRUPPE B", "GRUPPE C", "GRUPPE D", "GRUPPE AB", "GRUPPE CD"]
    badge = BADGE({"GRUPPE": chosen + ["GRUPPE Z"]}, {"GRUPPE": chosen}, True)
    names = _names_of(badge)
    assert names == "Gruppe A, Gruppe B, Gruppe C, Gruppe D, Gruppe Ab, Gruppe Cd"
    assert len(names) == 60


def test_badge_name_list_of_61_characters_is_cut_to_60_with_an_ellipsis():
    chosen = ["GRUPPE AB", "GRUPPE CD", "GRUPPE EF", "GRUPPE A", "GRUPPE B", "GRUPPE C"]
    badge = BADGE({"GRUPPE": chosen + ["GRUPPE Z"]}, {"GRUPPE": chosen}, True)
    names = _names_of(badge)
    assert len(names) == 60 and names.endswith("…")
    assert names == "Gruppe Ab, Gruppe Cd, Gruppe Ef, Gruppe A, Gruppe B, Gruppe…"


# ============================================================ status table: conflicts
def clash_modules():
    """Module C1 has two courses at the same time (a clash); module C2 is conflict-free."""
    return [
        mk(modul_nr="C1", kurs_nr="C1-1", modulname="C1-1 Eins", datum=date(2027, 3, 1)),
        mk(modul_nr="C1", kurs_nr="C1-2", modulname="C1-2 Zwei", datum=date(2027, 3, 1)),
        mk(modul_nr="C2", kurs_nr="C2-1", modulname="C2-1 Frei", datum=date(2027, 3, 3), wochentag="mittwoch"),
    ]


def test_status_table_marks_a_clashing_module_as_complete_with_conflicts_and_counts_its_rows():
    at = run(GUIDED_BODY, clash_modules(), state={"selected_module_keys": ["C1", "C2"]})
    frame = status_frame(at)  # one row per module, ordered C1, C2
    assert frame[tr("de", "col.module_group")].str[:2].tolist() == ["C1", "C2"]
    assert frame[tr("de", "col.status")].tolist() == [
        tr("de", "guided.status.complete_conflicts"),
        tr("de", "guided.status.complete"),
    ]
    assert frame[tr("de", "col.conflict_rows")].tolist() == [2, 0]
    assert frame[tr("de", "col.selected_rows")].tolist() == [2, 1]


def test_status_turns_back_to_complete_once_the_clashing_component_is_excluded():
    at = run(GUIDED_BODY, clash_modules(), state={"selected_module_keys": ["C1"]})
    at.checkbox(key="include_component_C1::C1-2").uncheck().run()
    row = status_frame(at).iloc[0]
    assert row[tr("de", "col.status")] == tr("de", "guided.status.complete")
    assert row[tr("de", "col.conflict_rows")] == 0


def test_a_single_clashing_row_per_module_already_counts_as_a_conflict():
    mods = [
        mk(modul_nr="C1", kurs_nr="C1-1", modulname="C1-1 Eins", datum=date(2027, 3, 1)),
        mk(modul_nr="C2", kurs_nr="C2-1", modulname="C2-1 Zwei", datum=date(2027, 3, 1)),
    ]
    at = run(GUIDED_BODY, mods, state={"selected_module_keys": ["C1", "C2"]})
    frame = status_frame(at)
    assert frame[tr("de", "col.conflict_rows")].tolist() == [1, 1]
    assert frame[tr("de", "col.status")].tolist() == [tr("de", "guided.status.complete_conflicts")] * 2


# ============================================================ component section headings
def heading_texts(at, count_choice, count_plain, big=False):
    plain_key = "guided.components_plain_heading" if big else "guided.components_mandatory_heading"
    return (
        tr("de", "guided.components_choose_heading", count=count_choice),
        tr("de", plain_key, count=count_plain),
    )


def test_module_with_group_and_plain_components_gets_two_headings_choice_first():
    mods = group_modules() + [
        mk(modul_nr="G1", kurs_nr="G1-2", modulname="Praxis", datum=date(2027, 3, 4), wochentag="donnerstag"),
    ]
    at = run(GUIDED_BODY, mods, state={"selected_module_keys": ["G1"]})
    choose, plain = heading_texts(at, 1, 1)
    shown = [text for text in markdowns(at) if text in (choose, plain)]
    assert shown == [choose, plain]


def test_module_with_only_group_components_has_no_section_headings():
    at = run(GUIDED_BODY, group_modules(), state={"selected_module_keys": ["G1"]})
    choose, plain = heading_texts(at, 1, 0)
    assert choose not in markdowns(at) and plain not in markdowns(at)


def test_module_with_only_plain_components_has_no_section_headings():
    at = run(GUIDED_BODY, group_modules()[-1:], state={"selected_module_keys": ["G2"]})
    prefix = tr("de", "guided.components_choose_heading", count=0).split("0")[0]
    assert not any(text.startswith(prefix) for text in markdowns(at))
    assert tr("de", "guided.components_mandatory_heading", count=1) not in markdowns(at)


# ============================================================ hints inside the module card
def exam_slot_modules(slots=2):
    rows = [mk(modul_nr="X1", kurs_nr="X1-1", modulname="Kurs X", datum=date(2027, 3, 1))]
    rows += [
        mk(modul_nr="X1", kurs_nr="X1-1", modulname="Kurs X/Prüfung", datum=date(2027, 6, 1 + n))
        for n in range(slots)
    ]
    return rows


def test_several_exam_dates_with_the_same_title_are_flagged_once_per_course():
    at = run(GUIDED_BODY, exam_slot_modules(2), state={"selected_module_keys": ["X1"]})
    assert tr("de", "guided.exam_slots_hint", courses="X1-1") in captions(at)
    assert len(at.session_state["_ret"]) == 3


def test_a_single_exam_date_is_not_flagged_as_multi_slot():
    at = run(GUIDED_BODY, exam_slot_modules(1), state={"selected_module_keys": ["X1"]})
    assert tr("de", "guided.exam_slots_hint", courses="") not in captions(at)
    assert tr("de", "guided.exam_slots_hint", courses="X1-1") not in captions(at)


def test_multi_slot_hint_disappears_when_exams_are_left_out():
    at = run(GUIDED_BODY, exam_slot_modules(2), state={"selected_module_keys": ["X1"]})
    at.checkbox(key="include_exams").uncheck().run()
    assert tr("de", "guided.exam_slots_hint", courses="X1-1") not in captions(at)
    assert len(at.session_state["_ret"]) == 1


def parallel_modules():
    """Two half-classes in the same slot that differ only by lecturer."""
    return [
        mk(modul_nr="H1", kurs_nr="H1-1", modulname="Praktikum", dozierende="Anna Muster"),
        mk(modul_nr="H1", kurs_nr="H1-1", modulname="Praktikum", dozierende="Bob Beispiel"),
    ]


def test_parallel_offerings_without_group_marker_get_a_warning_caption_and_stay_selected():
    at = run(GUIDED_BODY, parallel_modules(), state={"selected_module_keys": ["H1"]})
    assert "⚠ " + tr("de", "guided.parallel_groups_hint", components="H1-1") in captions(at)
    assert len(at.session_state["_ret"]) == 2


def test_a_normal_weekly_series_gets_no_parallel_warning():
    mods = [
        mk(modul_nr="H1", kurs_nr="H1-1", modulname="Praktikum", datum=date(2027, 3, 1), dozierende="Anna Muster"),
        mk(modul_nr="H1", kurs_nr="H1-1", modulname="Praktikum", datum=date(2027, 3, 8), dozierende="Anna Muster"),
    ]
    at = run(GUIDED_BODY, mods, state={"selected_module_keys": ["H1"]})
    assert not any(text.startswith("⚠ ") for text in captions(at))


def test_excluded_parallel_component_is_not_warned_about():
    at = run(GUIDED_BODY, parallel_modules(), state={"selected_module_keys": ["H1"]})
    at.checkbox(key="include_component_H1::H1-1").uncheck().run()
    assert not any(text.startswith("⚠ ") for text in captions(at))


# ============================================================ selection mode switch
def test_selection_mode_radio_decides_which_table_is_shown():
    at = run(GUIDED_BODY, group_modules())
    assert at.radio(key="selection_mode").value == tr("de", "guided.mode.module")
    assert any(tr("de", "col.module_group") in list(e.value.columns) for e in at.dataframe)
    at.radio(key="selection_mode").set_value(tr("de", "guided.mode.course")).run()
    assert any(tr("de", "col.base_course") in list(e.value.columns) for e in at.dataframe)
    assert not any(tr("de", "col.module_group") in list(e.value.columns) for e in at.dataframe)
    at.radio(key="selection_mode").set_value(tr("de", "guided.mode.row")).run()
    assert any(tr("de", "col.id") in list(e.value.columns) for e in at.dataframe)
    assert not any(tr("de", "col.base_course") in list(e.value.columns) for e in at.dataframe)


# ============================================================ module table columns
def module_table_columns(at):
    for element in at.dataframe:
        if tr("de", "col.module_group") in list(element.value.columns):
            return list(element.proto.column_order)
    raise AssertionError("no module table")


MODULE_TABLE_BASE_COLUMNS = [
    tr("de", "col.module_group"),
    tr("de", "col.courses"),
    tr("de", "col.course_list"),
    tr("de", "col.rows"),
    tr("de", "col.exam_dates"),
    tr("de", "col.period"),
]


def test_module_table_hides_the_internal_key_and_the_source_column_without_a_zusatz_upload():
    at = run(GUIDED_BODY, group_modules())
    assert module_table_columns(at) == MODULE_TABLE_BASE_COLUMNS


def test_module_table_shows_the_source_column_when_a_zusatz_upload_exists_but_never_the_key():
    at = run(GUIDED_BODY, group_modules(), state={"processed_modules_zusatz": [group_modules()[0]]})
    assert module_table_columns(at) == MODULE_TABLE_BASE_COLUMNS + [tr("de", "col.source")]


def test_module_table_counts_courses_rows_exams_and_period_per_module():
    second_course = mk(modul_nr="G2", kurs_nr="G2-2", datum=date(2027, 3, 10), modulname="Other")
    at = run(GUIDED_BODY, group_modules() + [second_course])
    frame = frame_with(at, tr("de", "col.module_group")).set_index(tr("de", "col.module_group"))
    g1, g2 = frame.loc["G1 - Stat"], frame.loc["G2 - Other"]
    assert (g1[tr("de", "col.courses")], g1[tr("de", "col.course_list")]) == (1, "G1-1")
    assert (g1[tr("de", "col.rows")], g1[tr("de", "col.exam_dates")]) == (4, 2)
    assert g1[tr("de", "col.period")] == "2027-03-01 - 2027-06-02"
    assert (g2[tr("de", "col.courses")], g2[tr("de", "col.course_list")]) == (2, "G2-1, G2-2")
    assert (g2[tr("de", "col.rows")], g2[tr("de", "col.exam_dates")]) == (2, 0)
    assert g2[tr("de", "col.period")] == "2027-03-03 - 2027-03-10"


def test_course_table_labels_the_source_of_each_course_bsc_or_msc():
    mods = [
        mk(modul_nr="Z1", kurs_nr="Z1-1", modulname="Bachelorkurs", ist_zusatzmodul=True),
        mk(modul_nr="M1", kurs_nr="M1-1", modulname="Masterkurs", datum=date(2027, 3, 2)),
    ]
    at = run(COURSE_BODY, mods)
    frame = frame_with(at, tr("de", "col.source")).set_index(tr("de", "col.base_course"))
    assert frame[tr("de", "col.source")].to_dict() == {
        "Bachelorkurs": tr("de", "col.source.bsc"),
        "Masterkurs": tr("de", "col.source.msc"),
    }
    assert tr("de", "col.source.bsc") != tr("de", "col.source.msc")


def test_module_table_labels_the_source_of_each_module_bsc_or_msc():
    mods = [
        mk(modul_nr="Z1", kurs_nr="Z1-1", modulname="Bachelorkurs", ist_zusatzmodul=True),
        mk(modul_nr="M1", kurs_nr="M1-1", modulname="Masterkurs", datum=date(2027, 3, 2)),
    ]
    at = run(MODULE_BODY, mods)
    frame = frame_with(at, tr("de", "col.module_group")).set_index(tr("de", "col.module_group"))
    assert frame[tr("de", "col.source")].to_dict() == {
        "M1 - Masterkurs": tr("de", "col.source.msc"),
        "Z1 - Bachelorkurs": tr("de", "col.source.bsc"),
    }


def test_absence_a_single_day_period_survives_unrelated_reruns():
    at = run(ABSENCE_BODY, semester())
    at.radio(key="q_absence_period").set_value(tr("de", "guided.yes")).run()
    at.date_input(key="absence_end").set_value(date(2027, 3, 1)).run()
    assert at.session_state["absence_end"] == date(2027, 3, 1)
    at.radio(key="q_absent_dates").set_value(tr("de", "guided.yes")).run()
    at.radio(key="q_absent_dates").set_value(tr("de", "guided.no")).run()
    assert at.session_state["absence_start"] == date(2027, 3, 1)
    assert at.session_state["absence_end"] == date(2027, 3, 1)


def test_module_table_shows_a_dash_for_a_module_without_course_numbers():
    at = run(GUIDED_BODY, [mk(modul_nr="N1", kurs_nr=None, modulname="Ohne Kursnummer")])
    frame = frame_with(at, tr("de", "col.module_group"))
    assert frame[tr("de", "col.courses")].tolist() == [0]
    assert frame[tr("de", "col.course_list")].tolist() == ["–"]


def test_group_pills_are_disabled_while_the_component_is_excluded_and_keep_the_choice():
    at = run(GUIDED_BODY, group_modules(), state={"selected_module_keys": ["G1"]})
    key = "variant_multi::G1::G1-1"
    assert pills(at)[key].proto.disabled is False
    pills(at)[key].set_value(["Gruppe B"]).run()
    at.checkbox(key="include_component_G1::G1-1").uncheck().run()
    assert pills(at)[key].proto.disabled is True
    at.checkbox(key="include_component_G1::G1-1").check().run()
    assert pills(at)[key].proto.disabled is False
    assert ret_titles(at) == ["Stat/Gruppe B", "Stat/Gruppe B/Prüfung"]
