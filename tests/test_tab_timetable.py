"""
Tests for src/tab_timetable.py (Wochenplan tab): render_timetable() and
_render_timetable_day_details(), driven through streamlit.testing.v1.AppTest
with hand-built ZHAWModule objects injected via st.session_state. Assertions
look at what a student sees: metrics, the week picker, captions, the
day picker, the entries of a day and the details table.

All dates are fixed (spring 2027), so the tests do not depend on today's date.
"""

import json
from datetime import date
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import tab_timetable
from i18n import get_text
from models import ZHAWModule

SRC = str(Path(tab_timetable.__file__).resolve().parent)
LANGS = ("de", "en", "fr")

SCRIPT = """
import sys
sys.path.insert(0, r"{src}")
import streamlit as st
import tab_timetable
{extra}
{call}
"""
TIMETABLE_CALL = 'tab_timetable.render_timetable(st.session_state["mods"])'
DAYS_CALL = 'tab_timetable._render_timetable_day_details(st.session_state["mods"])'

DOT = " · "  # separator between date/title/room/badges in the day view
DASH = "–"  # en dash between start and end time


def mk(**overrides) -> ZHAWModule:
    """Monday 2027-03-01 08:00-10:00 session of course A1-1 in room E1.01."""
    defaults = dict(
        modulname="Alpha Kurs",
        wochentag="montag",
        startzeit="08:00",
        endzeit="10:00",
        ects=0,
        datum=date(2027, 3, 1),
        modul_nr="A1",
        kurs_nr="A1-1",
        raum="E1.01",
    )
    defaults.update(overrides)
    return ZHAWModule(**defaults)


def week_scenario() -> list[ZHAWModule]:
    """
    KW 9 (from 1 March): Mon Alpha 2 h, Wed Delta 2 h.
    KW 10 (from 8 March): Mon Alpha 2 h, Mon Zeta 1 h, Tue Beta 1.5 h, Thu Eps 1 h.
    No clashes. KW 10 is the busiest week (4 sessions), Monday its busiest day (2).
    """
    return [
        mk(),
        mk(modulname="Delta Kurs", modul_nr="D1", kurs_nr="D1-1", wochentag="mittwoch", datum=date(2027, 3, 3),
           startzeit="10:00", endzeit="12:00"),
        mk(datum=date(2027, 3, 8)),
        mk(modulname="Zeta Kurs", modul_nr="Z1", kurs_nr="Z1-1", datum=date(2027, 3, 8), startzeit="14:00",
           endzeit="15:00"),
        mk(modulname="Beta Kurs", modul_nr="B1", kurs_nr="B1-1", wochentag="dienstag", datum=date(2027, 3, 9),
           startzeit="13:00", endzeit="14:30", raum="N/A"),
        mk(modulname="Eps Kurs", modul_nr="E1", kurs_nr="E1-1", wochentag="donnerstag", datum=date(2027, 3, 11),
           startzeit="08:00", endzeit="09:00"),
    ]


def run_script(call, mods, lang="de", state=None, extra="") -> AppTest:
    at = AppTest.from_string(SCRIPT.format(src=SRC, extra=extra, call=call), default_timeout=60)
    at.session_state["mods"] = mods
    at.session_state["ui_language"] = lang
    for key, value in (state or {}).items():
        at.session_state[key] = value
    at.run()
    assert not at.exception, at.exception
    return at


def tt(mods, lang="de", state=None, extra="") -> AppTest:
    return run_script(TIMETABLE_CALL, mods, lang, state, extra)


def days(mods, lang="de", state=None, extra="") -> AppTest:
    return run_script(DAYS_CALL, mods, lang, state, extra)


def tr(lang, key, **kwargs):
    return get_text(lang, key, **kwargs)


def metrics(at: AppTest) -> dict[str, str]:
    return {m.label: m.value for m in at.metric}


def values(at: AppTest, kind: str) -> list[str]:
    return [str(e.value) for e in getattr(at, kind)]


def charts(at: AppTest) -> list:
    return list(at.get("plotly_chart"))


def has_card(at: AppTest, title: str) -> bool:
    return any(f'<span class="zp-card-title">{title}</span>' in v for v in values(at, "markdown"))


def blocked(day_halfdays: dict[str, str]) -> dict:
    """Session state of the absence rule "blocked weekdays" (keys are weekday keys)."""
    return {
        "absence_blocked_enabled": True,
        "absence_blocked_days_values": list(day_halfdays),
        "absence_blocked_day_halfdays": day_halfdays,
    }


def when_lines(at: AppTest) -> list[str]:
    """The "08:00–10:00" style time cells of the day view."""
    return [v for v in values(at, "markdown") if "**" in v and DASH in v]


# ---------------------------------------------------------------------------
# render_timetable: empty selection and general frame
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _restore_module_attributes():
    """Some scenarios patch a function of tab_timetable from inside the AppTest script; that module is shared by the
    whole pytest process, so put every attribute back after each test."""
    saved = dict(vars(tab_timetable))
    yield
    for name, value in saved.items():
        if vars(tab_timetable).get(name) is not value:
            setattr(tab_timetable, name, value)


@pytest.mark.parametrize("lang", LANGS)
def test_timetable_empty_selection_shows_subheader_and_guidance(lang):
    at = tt([], lang=lang)
    assert values(at, "subheader") == [tr(lang, "timetable.subheader")]
    assert values(at, "info") == [tr(lang, "app.info.no_selection_guided")]
    assert len(at.metric) == 0
    assert len(at.selectbox) == 0
    assert len(charts(at)) == 0
    assert len(at.dataframe) == 0


def test_timetable_has_chart_and_daily_cards_with_captions():
    at = tt(week_scenario(), lang="en")
    assert has_card(at, tr("en", "timetable.section.chart"))
    assert has_card(at, tr("en", "timetable.section.daily_details"))
    assert tr("en", "timetable.caption") in values(at, "caption")
    assert tr("en", "timetable.save_hint") in values(at, "caption")
    assert len(charts(at)) == 1


def test_timetable_missing_chart_shows_no_data_info_and_no_save_hint():
    extra = "tab_timetable._weekly_grid_figure = lambda modules, color_sequence=None: None"
    at = tt(week_scenario(), lang="de", extra=extra)
    assert tr("de", "dashboard.chart.no_data") in values(at, "info")
    assert tr("de", "timetable.save_hint") not in values(at, "caption")
    assert len(charts(at)) == 0
    # the rest of the tab still works
    assert len(at.metric) == 3


def test_timetable_is_idempotent_across_reruns():
    at = tt(week_scenario(), lang="en")
    first = (metrics(at), values(at, "caption"), values(at, "markdown"), at.selectbox[0].value)
    at.run()
    assert not at.exception
    assert (metrics(at), values(at, "caption"), values(at, "markdown"), at.selectbox[0].value) == first


def test_timetable_does_not_mutate_modules_or_unrelated_session_state():
    mods = week_scenario()
    snapshot = [m.model_dump() for m in mods]
    at = tt(mods, lang="en", state={"sentinel": {"a": 1}, "selected_module_keys": ["A1"]})
    assert [m.model_dump() for m in mods] == snapshot
    assert at.session_state["sentinel"] == {"a": 1}
    assert at.session_state["selected_module_keys"] == ["A1"]


# ---------------------------------------------------------------------------
# render_timetable: week picker
# ---------------------------------------------------------------------------


def test_timetable_week_picker_lists_all_weeks_option_then_calendar_weeks():
    at = tt(week_scenario(), lang="en")
    picker = at.selectbox(key="timetable_week")
    assert picker.label == tr("en", "timetable.week_label")
    assert picker.options == [tr("en", "timetable.week_all"), "KW 9 (01.03.)", "KW 10 (08.03.)"]


def test_timetable_starts_with_the_busiest_week():
    at = tt(week_scenario(), lang="en")
    assert at.selectbox(key="timetable_week").value == "KW 10 (08.03.)"


def test_timetable_busiest_week_tie_starts_with_the_earlier_week():
    mods = [mk(), mk(datum=date(2027, 3, 8))]
    assert tt(mods, lang="en").selectbox(key="timetable_week").value == "KW 9 (01.03.)"


def test_timetable_busiest_week_across_the_year_boundary_uses_real_dates():
    mods = [
        mk(datum=date(2026, 12, 29), wochentag="dienstag"),
        mk(datum=date(2027, 1, 5), wochentag="dienstag"),
        mk(datum=date(2027, 1, 6), wochentag="mittwoch", modul_nr="B1", kurs_nr="B1-1"),
    ]
    at = tt(mods, lang="en")
    assert at.selectbox[0].options[1:] == ["KW 53 (28.12.)", "KW 1 (04.01.)"]
    assert at.selectbox[0].value == "KW 1 (04.01.)"


def test_timetable_without_dated_rows_has_no_week_picker_but_still_summary_and_chart():
    mods = [mk(datum=None), mk(datum=None, wochentag="dienstag", startzeit="13:00", endzeit="14:00",
                               modul_nr="B1", kurs_nr="B1-1", modulname="Beta Kurs")]
    at = tt(mods, lang="en")
    assert len(at.selectbox) == 0
    assert metrics(at)[tr("en", "timetable.summary.slots")] == "2"
    assert metrics(at)[tr("en", "timetable.summary.hours")] == "3.0 h"
    assert len(charts(at)) == 1


def test_timetable_week_picker_key_keeps_the_choice_over_reruns():
    at = tt(week_scenario(), lang="en")
    at.selectbox(key="timetable_week").set_value("KW 9 (01.03.)").run()
    assert not at.exception
    at.run()
    assert at.selectbox(key="timetable_week").value == "KW 9 (01.03.)"
    assert metrics(at)[tr("en", "timetable.summary.slots")] == "2"


@pytest.mark.parametrize("lang", LANGS)
def test_timetable_week_picker_texts_follow_the_language(lang):
    at = tt(week_scenario(), lang=lang)
    picker = at.selectbox(key="timetable_week")
    assert picker.label == tr(lang, "timetable.week_label")
    assert picker.options[0] == tr(lang, "timetable.week_all")


# ---------------------------------------------------------------------------
# render_timetable: "at a glance" numbers
# ---------------------------------------------------------------------------


def test_timetable_summary_for_the_busiest_week():
    at = tt(week_scenario(), lang="en")
    assert metrics(at) == {
        tr("en", "timetable.summary.slots"): "4",
        tr("en", "timetable.summary.hours"): "5.5 h",
        tr("en", "timetable.summary.busiest_day"): tr("en", "weekday.montag"),
    }
    assert [m.label for m in at.metric] == [
        tr("en", "timetable.summary.slots"),
        tr("en", "timetable.summary.hours"),
        tr("en", "timetable.summary.busiest_day"),
    ]
    assert at.metric[2].proto.help == tr("en", "timetable.summary.busiest_day_help", count=2)


def test_timetable_summary_for_the_other_week_after_switching():
    at = tt(week_scenario(), lang="en")
    at.selectbox(key="timetable_week").set_value("KW 9 (01.03.)").run()
    assert metrics(at)[tr("en", "timetable.summary.slots")] == "2"
    assert metrics(at)[tr("en", "timetable.summary.hours")] == "4.0 h"
    # tie between Monday and Wednesday: the weekday seen first (Monday) wins
    assert metrics(at)[tr("en", "timetable.summary.busiest_day")] == tr("en", "weekday.montag")
    assert at.metric[2].proto.help == tr("en", "timetable.summary.busiest_day_help", count=1)


def test_timetable_all_weeks_merges_recurring_slots():
    at = tt(week_scenario(), lang="en")
    at.selectbox(key="timetable_week").set_value(tr("en", "timetable.week_all")).run()
    # Alpha (every Monday) counts once: Alpha, Delta, Zeta, Beta, Eps
    assert metrics(at)[tr("en", "timetable.summary.slots")] == "5"
    assert metrics(at)[tr("en", "timetable.summary.hours")] == "7.5 h"
    assert metrics(at)[tr("en", "timetable.summary.busiest_day")] == tr("en", "weekday.montag")
    assert at.metric[2].proto.help == tr("en", "timetable.summary.busiest_day_help", count=2)


def test_timetable_undated_rows_appear_in_every_week():
    mods = week_scenario() + [mk(datum=None, wochentag="freitag", startzeit="08:00", endzeit="09:00",
                                 modul_nr="F1", kurs_nr="F1-1", modulname="Fix Kurs")]
    at = tt(mods, lang="en")
    assert metrics(at)[tr("en", "timetable.summary.slots")] == "5"  # KW 10 + the recurring slot
    assert metrics(at)[tr("en", "timetable.summary.hours")] == "6.5 h"
    at.selectbox(key="timetable_week").set_value("KW 9 (01.03.)").run()
    assert metrics(at)[tr("en", "timetable.summary.slots")] == "3"
    assert metrics(at)[tr("en", "timetable.summary.hours")] == "5.0 h"


def test_timetable_hours_are_shown_with_one_decimal():
    mods = [mk(startzeit="08:00", endzeit="09:40")]  # 100 minutes
    assert metrics(tt(mods, lang="en"))[tr("en", "timetable.summary.hours")] == "1.7 h"


def test_timetable_hours_total_starts_from_zero_minutes():
    # 32 minutes = 0.533 h -> "0.5 h"; a stray extra minute (33 = 0.55 h) would round up to "0.6 h"
    mods = [mk(startzeit="08:00", endzeit="08:32")]
    assert metrics(tt(mods, lang="en"))[tr("en", "timetable.summary.hours")] == "0.5 h"
    # 2 minutes = 0.033 h -> "0.0 h"; with one extra minute (3 = 0.05 h) it would read "0.1 h"
    mods = [mk(startzeit="08:00", endzeit="08:02")]
    assert metrics(tt(mods, lang="en"))[tr("en", "timetable.summary.hours")] == "0.0 h"


def test_timetable_chart_offers_a_two_times_png_download_named_stundenplan():
    (chart,) = charts(tt([mk()], lang="en"))
    config = json.loads(chart.proto.config)
    assert config == {"toImageButtonOptions": {"format": "png", "filename": "stundenplan", "scale": 2}}


def test_timetable_busiest_day_is_the_weekday_with_most_slots():
    mods = [
        mk(wochentag="mittwoch", datum=date(2027, 3, 3)),
        mk(wochentag="mittwoch", datum=date(2027, 3, 3), startzeit="10:00", endzeit="11:00",
           modul_nr="B1", kurs_nr="B1-1", modulname="Beta Kurs"),
        mk(datum=date(2027, 3, 1), modul_nr="C1", kurs_nr="C1-1", modulname="Gamma Kurs"),
    ]
    at = tt(mods, lang="de")
    assert metrics(at)[tr("de", "timetable.summary.busiest_day")] == tr("de", "weekday.mittwoch")
    assert at.metric[2].proto.help == tr("de", "timetable.summary.busiest_day_help", count=2)


@pytest.mark.parametrize("lang", LANGS)
def test_timetable_summary_labels_follow_the_language(lang):
    at = tt(week_scenario(), lang=lang)
    assert metrics(at) == {
        tr(lang, "timetable.summary.slots"): "4",
        tr(lang, "timetable.summary.hours"): "5.5 h",
        tr(lang, "timetable.summary.busiest_day"): tr(lang, "weekday.montag"),
    }


def test_timetable_notes_courses_whose_group_is_still_undecided():
    rows = [
        mk(modulname=f"A11-4 Coaching - Gruppe {g}", modul_nr="A11", kurs_nr="A11-4", datum=date(2027, 3, 2),
           wochentag="dienstag", startzeit=f"{8 + i}:15", endzeit=f"{9 + i}:00")
        for i, g in enumerate("AB")
    ]
    at = tt(rows, lang="en", state={"processed_modules": rows})
    assert tr("en", "conflicts.groups_undecided_note", courses="A11-4") in values(at, "caption")
    at_decided = tt(rows[:1], lang="en", state={"processed_modules": rows})
    assert tr("en", "conflicts.groups_undecided_note", courses="A11-4") not in values(at_decided, "caption")


# ---------------------------------------------------------------------------
# render_timetable: the week choice filters the day details
# ---------------------------------------------------------------------------


def test_timetable_day_picker_only_offers_days_of_the_chosen_week():
    at = tt(week_scenario(), lang="en")  # KW 10: Mon, Tue, Thu
    assert at.radio(key="timetable_day").options == [
        tr("en", "timetable.day_pick_option", day=tr("en", "weekday.montag"), count=2),
        tr("en", "timetable.day_pick_option", day=tr("en", "weekday.dienstag"), count=1),
        tr("en", "timetable.day_pick_option", day=tr("en", "weekday.donnerstag"), count=1),
    ]
    at.selectbox(key="timetable_week").set_value("KW 9 (01.03.)").run()
    assert at.radio(key="timetable_day").options == [
        tr("en", "timetable.day_pick_option", day=tr("en", "weekday.montag"), count=1),
        tr("en", "timetable.day_pick_option", day=tr("en", "weekday.mittwoch"), count=1),
    ]


def test_timetable_all_weeks_day_picker_counts_every_session():
    at = tt(week_scenario(), lang="en")
    at.selectbox(key="timetable_week").set_value(tr("en", "timetable.week_all")).run()
    assert at.radio(key="timetable_day").options[0] == tr(
        "en", "timetable.day_pick_option", day=tr("en", "weekday.montag"), count=3
    )


def test_timetable_selected_week_day_entries_show_only_that_week():
    at = tt(week_scenario(), lang="en")
    texts = values(at, "markdown")
    assert "A1-1 - Alpha Kurs · E1.01" in texts
    assert not any("Delta" in v for v in texts)  # only in KW 9


def test_timetable_absence_blocked_day_appears_in_day_picker_even_without_sessions():
    at = tt(week_scenario(), lang="en", state=blocked({"freitag": tr("en", "guided.morning")}))
    options = at.radio(key="timetable_day").options
    assert tr("en", "timetable.day_pick_option", day=tr("en", "weekday.freitag"), count=0) in options
    assert len(options) == 4


# ---------------------------------------------------------------------------
# _render_timetable_day_details
# ---------------------------------------------------------------------------


def test_day_details_render_nothing_without_sessions_or_blocked_days():
    at = days([], lang="de")
    assert len(at.radio) == 0
    assert len(at.markdown) == 0
    assert len(at.expander) == 0


def test_day_details_blocked_rule_disabled_does_not_create_days():
    state = blocked({"freitag": "Ganzer Tag"})
    state["absence_blocked_enabled"] = False
    at = days([], lang="de", state=state)
    assert len(at.radio) == 0


def test_day_details_only_blocked_days_are_enough_to_show_the_picker():
    at = days([], lang="en", state=blocked({"mittwoch": tr("en", "guided.full_day")}))
    assert at.radio[0].options == [tr("en", "timetable.day_pick_option", day=tr("en", "weekday.mittwoch"), count=0)]


def test_day_details_picker_label_options_and_default():
    at = days(week_scenario(), lang="en")
    radio = at.radio(key="timetable_day")
    assert radio.label == tr("en", "timetable.day_pick_label")
    assert radio.options == [
        tr("en", "timetable.day_pick_option", day=tr("en", "weekday.montag"), count=3),
        tr("en", "timetable.day_pick_option", day=tr("en", "weekday.dienstag"), count=1),
        tr("en", "timetable.day_pick_option", day=tr("en", "weekday.mittwoch"), count=1),
        tr("en", "timetable.day_pick_option", day=tr("en", "weekday.donnerstag"), count=1),
    ]
    assert radio.value == "montag"


def test_day_details_weekend_day_is_offered_only_when_something_takes_place():
    mods = [mk(wochentag="samstag", datum=date(2027, 3, 6))]
    at = days(mods, lang="en")
    assert at.radio[0].options == [tr("en", "timetable.day_pick_option", day=tr("en", "weekday.samstag"), count=1)]


def test_day_details_stored_day_that_is_not_offered_anymore_is_dropped():
    at = days(week_scenario(), lang="en", state={"timetable_day": "freitag"})
    assert at.radio(key="timetable_day").value == "montag"


def test_day_details_stored_valid_day_is_kept():
    at = days(week_scenario(), lang="en", state={"timetable_day": "dienstag"})
    assert at.radio(key="timetable_day").value == "dienstag"
    assert "B1-1 - Beta Kurs" in values(at, "markdown")
    assert not any("Alpha" in v for v in values(at, "markdown"))


def test_day_details_switching_the_day_shows_that_days_entries():
    at = days(week_scenario(), lang="en")
    label = tr("en", "timetable.day_pick_option", day=tr("en", "weekday.donnerstag"), count=1)
    at.radio(key="timetable_day").set_value(label).run()
    assert not at.exception
    assert at.radio(key="timetable_day").value == "donnerstag"
    assert f"**08:00{DASH}09:00**" in values(at, "markdown")
    assert "E1-1 - Eps Kurs · E1.01" in values(at, "markdown")
    assert not any("Alpha" in v for v in values(at, "markdown"))


def test_day_details_entry_shows_time_title_and_room():
    at = days([mk()], lang="en")
    assert values(at, "markdown") == [f"**08:00{DASH}10:00**", "A1-1 - Alpha Kurs · E1.01"]


@pytest.mark.parametrize("room", ["N/A", "n/a", "", "   "])
def test_day_details_missing_room_is_not_shown(room):
    at = days([mk(raum=room)], lang="en")
    assert "A1-1 - Alpha Kurs" in values(at, "markdown")
    assert not any(DOT in v for v in values(at, "markdown"))


def test_day_details_entries_are_sorted_by_date_then_start_time():
    mods = [
        mk(datum=date(2027, 3, 8), startzeit="08:00", endzeit="09:00", modulname="Spaet Kurs", modul_nr="S1", kurs_nr="S1-1"),
        mk(datum=date(2027, 3, 1), startzeit="13:00", endzeit="14:00", modulname="Mittag Kurs", modul_nr="M1", kurs_nr="M1-1"),
        mk(datum=date(2027, 3, 1), startzeit="08:00", endzeit="09:00", modulname="Frueh Kurs", modul_nr="F1", kurs_nr="F1-1"),
    ]
    titles = [v for v in values(days(mods, lang="en"), "markdown") if "Kurs" in v]
    assert titles == ["F1-1 - Frueh Kurs · E1.01", "M1-1 - Mittag Kurs · E1.01", "S1-1 - Spaet Kurs · E1.01"]


def test_day_details_undated_rows_come_after_dated_rows():
    mods = [mk(datum=None, modulname="Woechentlich", modul_nr="W1", kurs_nr="W1-1", startzeit="07:00", endzeit="07:45"),
            mk()]
    titles = [v for v in values(days(mods, lang="en"), "markdown") if " - " in v and "**" not in v]
    assert titles == ["A1-1 - Alpha Kurs · E1.01", "W1-1 - Woechentlich · E1.01"]


def test_day_details_date_prefix_only_when_the_day_spans_several_dates():
    several = days([mk(), mk(datum=date(2027, 3, 8))], lang="en")
    assert f"01.03.{DOT}**08:00{DASH}10:00**" in values(several, "markdown")
    assert f"08.03.{DOT}**08:00{DASH}10:00**" in values(several, "markdown")
    single = days([mk()], lang="en")
    assert f"**08:00{DASH}10:00**" in values(single, "markdown")
    assert not any(v.startswith("01.03.") for v in values(single, "markdown"))


def test_day_details_undated_row_among_dated_rows_gets_no_date_prefix():
    at = days([mk(), mk(datum=None, startzeit="14:00", endzeit="15:00", modul_nr="W1", kurs_nr="W1-1",
                        modulname="Woechentlich")], lang="en")
    whens = when_lines(at)
    assert whens == [f"01.03.{DOT}**08:00{DASH}10:00**", f"**14:00{DASH}15:00**"]


def test_day_details_exam_badge():
    at = days([mk(ist_pruefung=True, modulname="Alpha Klausur")], lang="en")
    assert tr("en", "col.exam") in values(at, "caption")


def test_day_details_conflict_badge_on_both_sides_of_a_clash():
    clash = mk(modulname="Beta Kurs", modul_nr="B1", kurs_nr="B1-1", startzeit="09:00", endzeit="11:00")
    at = days([mk(), clash], lang="en")
    badge = "⚠ " + tr("en", "timetable.badge_conflict")
    assert values(at, "caption") == [badge, badge]


def test_day_details_no_conflict_badge_for_back_to_back_sessions():
    follow = mk(modulname="Beta Kurs", modul_nr="B1", kurs_nr="B1-1", startzeit="10:00", endzeit="11:00")
    assert values(days([mk(), follow], lang="en"), "caption") == []


def test_day_details_conflict_badge_uses_the_whole_selection_not_only_the_visible_day():
    # the clash partner is on the same date but a different weekday label; both are listed under their own day
    other_day = mk(modulname="Beta Kurs", modul_nr="B1", kurs_nr="B1-1", wochentag="dienstag", startzeit="09:00",
                   endzeit="11:00")
    # same date (2027-03-01), different weekday labels: the clash is detected by date, so Monday still carries the badge
    at = days([mk(), other_day], lang="en")
    assert values(at, "caption") == ["⚠ " + tr("en", "timetable.badge_conflict")]


def test_day_details_absence_badge_lists_the_reasons():
    state = {"absence_dates_enabled": True, "absence_dates_values": [date(2027, 3, 1)]}
    at = days([mk()], lang="en", state=state)
    assert values(at, "caption") == ["✕ " + tr("en", "absence.reason.date")]


def test_day_details_zusatzmodul_badge_marks_bachelor_rows():
    at = days([mk(ist_zusatzmodul=True)], lang="en")
    assert values(at, "caption") == ["🎓 " + tr("en", "col.source.bsc")]


def test_day_details_badges_are_joined_in_a_fixed_order():
    state = {"absence_dates_enabled": True, "absence_dates_values": [date(2027, 3, 1)]}
    clash = mk(modulname="Beta Kurs", modul_nr="B1", kurs_nr="B1-1", startzeit="09:00", endzeit="11:00")
    exam_row = mk(ist_pruefung=True, ist_zusatzmodul=True, modulname="Alpha Klausur")
    at = days([exam_row, clash], lang="en", state=state)
    assert values(at, "caption") == [
        DOT.join(
            [
                tr("en", "col.exam"),
                "⚠ " + tr("en", "timetable.badge_conflict"),
                "✕ " + tr("en", "absence.reason.date"),
                "🎓 " + tr("en", "col.source.bsc"),
            ]
        ),
        DOT.join(["⚠ " + tr("en", "timetable.badge_conflict"), "✕ " + tr("en", "absence.reason.date")]),
    ]


def test_day_details_blocked_day_without_sessions_warns_and_says_so():
    at = days(week_scenario(), lang="en", state=blocked({"freitag": tr("en", "guided.morning")}))
    label = tr("en", "timetable.day_pick_option", day=tr("en", "weekday.freitag"), count=0)
    at.radio(key="timetable_day").set_value(label).run()
    assert not at.exception
    assert values(at, "warning") == [tr("en", "timetable.blocked_day_warning", halfday=tr("en", "guided.morning"))]
    assert tr("en", "timetable.day_empty") in values(at, "caption")
    assert len(at.expander) == 0
    assert len(at.dataframe) == 0


def test_day_details_blocked_day_with_sessions_warns_and_still_lists_them():
    at = days([mk()], lang="en", state=blocked({"montag": tr("en", "guided.afternoon")}))
    assert values(at, "warning") == [tr("en", "timetable.blocked_day_warning", halfday=tr("en", "guided.afternoon"))]
    assert "A1-1 - Alpha Kurs · E1.01" in values(at, "markdown")
    assert len(at.expander) == 1
    # a morning session is not hit by an afternoon block, so no absence badge
    assert values(at, "caption") == []


def test_day_details_blocked_day_without_halfday_choice_means_full_day():
    state = blocked({"montag": tr("en", "guided.full_day")})
    state["absence_blocked_day_halfdays"] = {}
    at = days([mk()], lang="en", state=state)
    assert values(at, "warning") == [tr("en", "timetable.blocked_day_warning", halfday=tr("en", "guided.full_day"))]
    assert values(at, "caption") == ["✕ " + tr("en", "absence.reason.weekday_halfday", halfday=tr("en", "guided.full_day"))]


def test_day_details_day_that_is_not_blocked_has_no_warning():
    at = days(week_scenario(), lang="en", state=blocked({"dienstag": tr("en", "guided.full_day")}))
    assert at.radio(key="timetable_day").value == "montag"
    assert values(at, "warning") == []


def test_day_details_expander_table_has_all_columns_sorted_by_start():
    late = mk(startzeit="14:00", endzeit="16:00", modulname="Spaet Kurs", modul_nr="S1", kurs_nr="S1-1",
              dozierende="Dr. Müller", modultyp="Seminar", ist_pruefung=True)
    at = days([late, mk(dozierende="Prof. Meier")], lang="en")
    assert [e.label for e in at.expander] == [tr("en", "timetable.day_all_columns")]
    assert at.expander[0].proto.expanded is False
    df = at.expander[0].dataframe[0].value
    assert list(df.columns) == [tr("en", f"col.{k}") for k in
                                ("date", "start", "end", "module", "exam", "type", "room", "lecturers", "reason", "source")]
    assert list(df[tr("en", "col.start")]) == ["08:00", "14:00"]
    assert list(df[tr("en", "col.end")]) == ["10:00", "16:00"]
    assert list(df[tr("en", "col.module")]) == ["Alpha Kurs", "Spaet Kurs"]
    assert list(df[tr("en", "col.exam")]) == [tr("en", "guided.no"), tr("en", "guided.yes")]
    assert list(df[tr("en", "col.lecturers")]) == ["Prof. Meier", "Dr. Müller"]
    assert list(df[tr("en", "col.type")]) == ["N/A", "Seminar"]
    assert list(df[tr("en", "col.room")]) == ["E1.01", "E1.01"]
    assert list(df[tr("en", "col.date")]) == [date(2027, 3, 1), date(2027, 3, 1)]


def test_day_details_expander_table_reason_and_source_columns():
    state = {"absence_dates_enabled": True, "absence_dates_values": [date(2027, 3, 1)]}
    at = days([mk(), mk(ist_zusatzmodul=True, modul_nr="B1", kurs_nr="B1-1", modulname="Beta Kurs",
                        datum=date(2027, 3, 8))], lang="en", state=state)
    df = at.expander[0].dataframe[0].value
    reasons = dict(zip(df[tr("en", "col.module")], df[tr("en", "col.reason")]))
    sources = dict(zip(df[tr("en", "col.module")], df[tr("en", "col.source")]))
    assert reasons == {"Alpha Kurs": tr("en", "absence.reason.date"), "Beta Kurs": ""}
    assert sources == {"Alpha Kurs": tr("en", "col.source.msc"), "Beta Kurs": tr("en", "col.source.bsc")}


def test_day_details_expander_table_only_has_the_selected_day():
    at = days(week_scenario(), lang="en")  # Monday selected: Alpha twice, Zeta once
    df = at.expander[0].dataframe[0].value
    assert sorted(df[tr("en", "col.module")]) == ["Alpha Kurs", "Alpha Kurs", "Zeta Kurs"]


def test_day_details_undated_row_has_an_empty_date_cell():
    df = days([mk(datum=None)], lang="en").expander[0].dataframe[0].value
    assert df.iloc[0][tr("en", "col.date")] is None or df.iloc[0][tr("en", "col.date")] != df.iloc[0][tr("en", "col.date")]


@pytest.mark.parametrize("lang", LANGS)
def test_day_details_texts_follow_the_language(lang):
    state = blocked({"montag": tr(lang, "guided.full_day")})
    at = days([mk(ist_pruefung=True, modulname="Alpha Klausur")], lang=lang, state=state)
    assert at.radio[0].label == tr(lang, "timetable.day_pick_label")
    assert at.radio[0].options == [tr(lang, "timetable.day_pick_option", day=tr(lang, "weekday.montag"), count=1)]
    assert values(at, "warning") == [tr(lang, "timetable.blocked_day_warning", halfday=tr(lang, "guided.full_day"))]
    badges = values(at, "caption")[0]
    assert tr(lang, "col.exam") in badges
    assert tr(lang, "absence.reason.weekday_halfday", halfday=tr(lang, "guided.full_day")) in badges
    assert at.expander[0].label == tr(lang, "timetable.day_all_columns")


def test_day_details_is_idempotent_across_reruns():
    at = days(week_scenario(), lang="en")
    first = (values(at, "markdown"), values(at, "caption"), at.radio[0].value)
    at.run()
    assert not at.exception
    assert (values(at, "markdown"), values(at, "caption"), at.radio[0].value) == first


def test_day_details_do_not_mutate_the_modules():
    mods = week_scenario()
    snapshot = [m.model_dump() for m in mods]
    order = [id(m) for m in mods]
    days(mods, lang="en")
    assert [m.model_dump() for m in mods] == snapshot
    assert [id(m) for m in mods] == order
