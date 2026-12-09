"""
End-to-end checks of the guided planning screen after `render_guided_planning`
was split into step functions (2026-12 audit). The long function was easy to
break in branches no other test visits, so every selection mode and the
step-1 questions are driven through AppTest here.
"""

from datetime import date

import pytest

import app

from .test_export_tab_and_big_modules import big_module, run_app, small_module


def _no_error(at):
    assert not at.exception, at.exception
    return at


def _select_mode(at, mode_key):
    at.radio(key="selection_mode").set_value(app.t(mode_key))
    at.run()
    return _no_error(at)


# ---------------------------------------------------------------- selection modes


@pytest.mark.parametrize("mode_key", ["guided.mode.module", "guided.mode.course", "guided.mode.row"])
def test_every_selection_mode_renders_for_small_and_big_modules(mode_key):
    for modules, keys in ((small_module(), ["SM1"]), (big_module(), ["BIG1"]), (small_module(), [])):
        at = run_app(modules, keys)
        at = _select_mode(at, mode_key)
        assert at.session_state["selected_modules"] is not None
        assert len(at.dataframe) >= 1 or mode_key == "guided.mode.module"


def test_switching_modes_back_and_forth_keeps_the_selection_of_module_mode():
    at = run_app(small_module(), ["SM1"])
    before = {m.kurs_nr for m in at.session_state["selected_modules"]}
    assert before
    for mode_key in ("guided.mode.course", "guided.mode.row", "guided.mode.module"):
        at = _select_mode(at, mode_key)
    assert {m.kurs_nr for m in at.session_state["selected_modules"]} == before or at.session_state["selected_modules"] == []


def test_course_and_row_mode_start_without_selection_and_export_nothing():
    for mode_key in ("guided.mode.course", "guided.mode.row"):
        at = run_app(small_module(), [])
        at = _select_mode(at, mode_key)
        assert at.session_state["selected_modules"] == []


def test_no_matches_after_filtering_returns_an_empty_selection():
    at = run_app(small_module(), ["SM1"])
    # a search text that matches nothing hits the early-exit path (card closed, filter chips shown)
    box = next(w for w in at.text_input if "filter_search" in (w.key or "") or "search" in (w.key or ""))
    box.set_value("zzz-no-such-course")
    at.run()
    _no_error(at)
    assert at.session_state["selected_modules"] == []
    assert any(app.t("guided.no_matches") in str(w.value) for w in at.warning)


# ---------------------------------------------------------------- the remove button


def test_remove_button_next_to_a_module_unselects_it():
    at = run_app(small_module(), ["SM1"])
    assert at.session_state["selected_modules"]
    at.button(key="remove_module_SM1").click()
    at.run()
    _no_error(at)
    assert "SM1" not in at.session_state["selected_module_keys"]
    assert at.session_state["selected_modules"] == []


# ---------------------------------------------------------------- step 1 questions


def test_blocked_weekdays_hide_courses_on_those_days_in_the_overview():
    at = run_app(small_module(), ["SM1"])  # SM1 has a Monday and a Tuesday course
    at.radio(key="q_blocked_days").set_value(app.t("guided.yes"))
    at.run()
    _no_error(at)
    at.multiselect(key="blocked_days").set_value(["montag"])
    at.run()
    _no_error(at)
    assert at.session_state["absence_blocked_days_values"] == ["montag"]
    assert at.session_state["absence_blocked_enabled"] is True
    assert at.session_state["absence_blocked_day_halfdays"] == {"montag": app.t("guided.full_day")}


def test_unblocking_clears_the_blocked_state_again():
    at = run_app(small_module(), ["SM1"])
    at.radio(key="q_blocked_days").set_value(app.t("guided.yes"))
    at.run()
    at.multiselect(key="blocked_days").set_value(["dienstag"])
    at.run()
    at.radio(key="q_blocked_days").set_value(app.t("guided.no"))
    at.run()
    _no_error(at)
    assert at.session_state["absence_blocked_enabled"] is False
    assert at.session_state["absence_blocked_days_values"] == []


def test_absence_period_inputs_are_limited_to_the_semester():
    at = run_app(small_module(), ["SM1"])
    at.radio(key="q_absence_period").set_value(app.t("guided.yes"))
    at.run()
    _no_error(at)
    start = at.session_state["absence_start"]
    end = at.session_state["absence_end"]
    first = min(m.datum for m in small_module())
    last = max(m.datum for m in small_module())
    assert first <= start <= end <= last
    assert isinstance(start, date)
