"""
Direct tests for src/absence.py: the student's absence rules (period, single
dates, blocked weekdays/half-days), the sessions that collide with them, the
attendance traffic light ("Anwesenheits-Ampel") and the day-view entries.

Reference calendar used throughout: 2027-03-01 is a Monday (so 03-02 Tuesday,
03-03 Wednesday, 03-04 Thursday, 03-05 Friday, 03-08 the next Monday).
"""

from datetime import date, datetime, time, timedelta

import pandas as pd
import pytest
import streamlit as st

from absence import (
    _absence_conflict_dataframe,
    _absence_overlay_for_week,
    _absence_reasons_for_module,
    _absence_rules_summary,
    _absence_settings,
    _attendance_status_dataframe,
    _attendance_tier,
    _matches_halfday,
    _timetable_day_entries,
)
from i18n import get_text
from ui_text import c, t

from .test_app_helpers import make_module

MON = date(2027, 3, 1)
TUE = date(2027, 3, 2)
WED = date(2027, 3, 3)
THU = date(2027, 3, 4)
FRI = date(2027, 3, 5)
NEXT_MON = date(2027, 3, 8)

SESSION_KEYS = (
    "ui_language",
    "absence_period_enabled",
    "absence_period_start",
    "absence_period_end",
    "absence_dates_enabled",
    "absence_dates_values",
    "absence_blocked_enabled",
    "absence_blocked_days_values",
    "absence_blocked_day_halfdays",
)

WEEKDAY_KEYS = ["montag", "dienstag", "mittwoch", "donnerstag", "freitag"]
LANGS = ["de", "en", "fr"]


@pytest.fixture(autouse=True)
def clean_session_state():
    """Every test starts and ends without any of the keys absence.py reads."""

    def _clear():
        for key in SESSION_KEYS:
            if key in st.session_state:
                del st.session_state[key]

    _clear()
    yield
    _clear()


def lang(code):
    st.session_state["ui_language"] = code


def mk(start="08:15", end="10:00", **kw):
    """A dated Monday module (2027-03-01) with the given times."""
    kw.setdefault("datum", MON)
    return make_module(startzeit=start, endzeit=end, **kw)


def rules(**overrides):
    """A fully inactive settings dict; overrides switch single rules on."""
    base = {
        "period_enabled": False,
        "period_start": None,
        "period_end": None,
        "dates_enabled": False,
        "dates": set(),
        "blocked_enabled": False,
        "blocked_days": set(),
        "blocked_day_halfdays": {},
    }
    base.update(overrides)
    return base


# --- _absence_settings -------------------------------------------------------------------------


def test_settings_without_any_widget_state_is_all_inactive():
    assert _absence_settings() == {
        "period_enabled": False,
        "period_start": None,
        "period_end": None,
        "dates_enabled": False,
        "dates": set(),
        "blocked_enabled": False,
        "blocked_days": set(),
        "blocked_day_halfdays": {},
    }


def test_settings_pass_the_widget_values_through():
    st.session_state["absence_period_enabled"] = True
    st.session_state["absence_period_start"] = date(2027, 3, 1)
    st.session_state["absence_period_end"] = date(2027, 3, 7)
    st.session_state["absence_dates_enabled"] = True
    st.session_state["absence_dates_values"] = [MON, WED]
    st.session_state["absence_blocked_enabled"] = True
    st.session_state["absence_blocked_days_values"] = ["montag"]
    st.session_state["absence_blocked_day_halfdays"] = {"montag": "Nachmittag"}
    result = _absence_settings()
    assert result["period_enabled"] is True
    assert result["period_start"] == date(2027, 3, 1)
    assert result["period_end"] == date(2027, 3, 7)
    assert result["dates_enabled"] is True
    assert result["dates"] == {MON, WED}
    assert result["blocked_enabled"] is True
    assert result["blocked_days"] == {"montag"}
    assert result["blocked_day_halfdays"] == {"montag": "Nachmittag"}


@pytest.mark.parametrize("raw,expected", [(1, True), (0, False), ("", False), ("x", True), (None, False)])
def test_settings_enabled_flags_are_coerced_to_bool(raw, expected):
    st.session_state["absence_period_enabled"] = raw
    st.session_state["absence_dates_enabled"] = raw
    st.session_state["absence_blocked_enabled"] = raw
    result = _absence_settings()
    assert result["period_enabled"] is expected
    assert result["dates_enabled"] is expected
    assert result["blocked_enabled"] is expected


def test_settings_dates_are_deduplicated_into_a_set():
    st.session_state["absence_dates_values"] = [MON, MON, TUE]
    assert _absence_settings()["dates"] == {MON, TUE}


@pytest.mark.parametrize("raw", [None, [], ()])
def test_settings_empty_or_none_collections_become_empty(raw):
    st.session_state["absence_dates_values"] = raw
    st.session_state["absence_blocked_days_values"] = raw
    st.session_state["absence_blocked_day_halfdays"] = raw
    result = _absence_settings()
    assert result["dates"] == set()
    assert result["blocked_days"] == set()
    assert result["blocked_day_halfdays"] == {}


@pytest.mark.parametrize("token", ["montag", "Montag", "  MONTAG  ", "MoNtAg"])
def test_settings_blocked_days_accept_canonical_keys_in_any_case(token):
    st.session_state["absence_blocked_days_values"] = [token]
    assert _absence_settings()["blocked_days"] == {"montag"}


@pytest.mark.parametrize("code", LANGS)
@pytest.mark.parametrize("key", WEEKDAY_KEYS + ["samstag", "sonntag"])
def test_settings_blocked_days_accept_translated_labels(code, key):
    lang(code)
    st.session_state["absence_blocked_days_values"] = [get_text(code, f"weekday.{key}")]
    assert _absence_settings()["blocked_days"] == {key}


def test_settings_blocked_days_accept_translated_label_with_padding_and_case():
    lang("en")
    st.session_state["absence_blocked_days_values"] = ["  WEDNESDAY ", "friday"]
    assert _absence_settings()["blocked_days"] == {"mittwoch", "freitag"}


def test_settings_blocked_days_mix_keys_and_labels_without_duplicates():
    lang("fr")
    st.session_state["absence_blocked_days_values"] = ["mardi", "Mardi", "dienstag", "Jeudi"]
    assert _absence_settings()["blocked_days"] == {"dienstag", "donnerstag"}


@pytest.mark.parametrize("junk", ["", "   ", "Funday", "mon", "3", 3, None, 0.5])
def test_settings_blocked_days_ignore_unknown_tokens(junk):
    st.session_state["absence_blocked_days_values"] = [junk, "freitag"]
    assert _absence_settings()["blocked_days"] == {"freitag"}


def test_settings_return_copies_not_the_session_objects():
    halfdays = {"montag": "Vormittag"}
    st.session_state["absence_blocked_day_halfdays"] = halfdays
    result = _absence_settings()
    result["blocked_day_halfdays"]["dienstag"] = "Nachmittag"
    assert halfdays == {"montag": "Vormittag"}


def test_settings_do_not_change_the_stored_lists():
    stored = ["Montag", "Funday"]
    st.session_state["absence_blocked_days_values"] = stored
    _absence_settings()
    assert stored == ["Montag", "Funday"]


# --- _absence_rules_summary --------------------------------------------------------------------


def test_summary_of_inactive_rules_is_empty():
    assert _absence_rules_summary(rules()) == []


def test_summary_period_is_formatted_day_month_year():
    lang("de")
    summary = _absence_rules_summary(
        rules(period_enabled=True, period_start=date(2027, 3, 1), period_end=date(2027, 3, 7))
    )
    assert summary == ["Zeitraum: 01.03.2027 bis 07.03.2027"]


@pytest.mark.parametrize(
    "overrides",
    [
        {"period_enabled": False, "period_start": MON, "period_end": FRI},
        {"period_enabled": True, "period_start": None, "period_end": FRI},
        {"period_enabled": True, "period_start": MON, "period_end": None},
        {"period_enabled": True, "period_start": None, "period_end": None},
    ],
)
def test_summary_period_needs_enabled_flag_and_both_dates(overrides):
    assert _absence_rules_summary(rules(**overrides)) == []


@pytest.mark.parametrize("code", LANGS)
def test_summary_period_text_follows_the_language(code):
    lang(code)
    summary = _absence_rules_summary(rules(period_enabled=True, period_start=MON, period_end=FRI))
    assert summary == [get_text(code, "dashboard.absence.period", start="01.03.2027", end="05.03.2027")]
    assert "01.03.2027" in summary[0] and "05.03.2027" in summary[0]


def test_summary_dates_are_sorted_and_formatted():
    lang("de")
    summary = _absence_rules_summary(rules(dates_enabled=True, dates={FRI, MON, WED}))
    assert summary == ["Einzeltage: 01.03.2027, 03.03.2027, 05.03.2027"]


def test_summary_dates_up_to_five_have_no_ellipsis():
    dates = {date(2027, 3, d) for d in range(1, 6)}
    summary = _absence_rules_summary(rules(dates_enabled=True, dates=dates))
    assert summary == [t("dashboard.absence.dates", dates="01.03.2027, 02.03.2027, 03.03.2027, 04.03.2027, 05.03.2027")]
    assert not summary[0].endswith("...")


def test_summary_dates_beyond_five_show_the_earliest_five_and_an_ellipsis():
    dates = {date(2027, 3, d) for d in range(1, 9)}  # 8 dates
    summary = _absence_rules_summary(rules(dates_enabled=True, dates=dates))
    assert summary == [
        t("dashboard.absence.dates", dates="01.03.2027, 02.03.2027, 03.03.2027, 04.03.2027, 05.03.2027 ...")
    ]
    assert "08.03.2027" not in summary[0]


def test_summary_exactly_six_dates_hides_only_the_sixth():
    dates = {date(2027, 3, d) for d in range(1, 7)}
    text = _absence_rules_summary(rules(dates_enabled=True, dates=dates))[0]
    assert text.endswith("05.03.2027 ...")
    assert "06.03.2027" not in text


@pytest.mark.parametrize(
    "overrides", [{"dates_enabled": False, "dates": {MON}}, {"dates_enabled": True, "dates": set()}]
)
def test_summary_dates_need_flag_and_content(overrides):
    assert _absence_rules_summary(rules(**overrides)) == []


def test_summary_blocked_days_list_each_days_own_halfday_monday_first():
    lang("de")
    summary = _absence_rules_summary(
        rules(
            blocked_enabled=True,
            blocked_days={"freitag", "montag", "mittwoch"},
            blocked_day_halfdays={"mittwoch": "Nachmittag", "freitag": "Vormittag", "montag": "Ganzer Tag"},
        )
    )
    assert summary == ["Blockierte Tage/Halbtage: Montag (Ganzer Tag), Mittwoch (Nachmittag), Freitag (Vormittag)"]


def test_summary_blocked_day_without_halfday_entry_defaults_to_full_day():
    lang("en")
    summary = _absence_rules_summary(rules(blocked_enabled=True, blocked_days={"dienstag"}))
    assert summary == ["Blocked days/half-days: Tuesday (Full day)"]


def test_summary_blocked_days_work_without_the_halfdays_key():
    settings = rules(blocked_enabled=True, blocked_days={"montag"})
    del settings["blocked_day_halfdays"]
    assert _absence_rules_summary(settings) == [
        t("dashboard.absence.blocked_days", days=f"Montag ({t('guided.full_day')})")
    ]


@pytest.mark.parametrize(
    "overrides",
    [{"blocked_enabled": False, "blocked_days": {"montag"}}, {"blocked_enabled": True, "blocked_days": set()}],
)
def test_summary_blocked_days_need_flag_and_days(overrides):
    assert _absence_rules_summary(rules(**overrides)) == []


def test_summary_unknown_weekday_key_is_listed_after_the_known_days():
    summary = _absence_rules_summary(rules(blocked_enabled=True, blocked_days={"xyz", "freitag", "montag"}))
    text = summary[0]
    assert text.index("Montag") < text.index("Freitag") < text.index("xyz")


def test_summary_combines_all_three_rules_in_fixed_order():
    summary = _absence_rules_summary(
        rules(
            period_enabled=True,
            period_start=MON,
            period_end=FRI,
            dates_enabled=True,
            dates={NEXT_MON},
            blocked_enabled=True,
            blocked_days={"dienstag"},
        )
    )
    assert len(summary) == 3
    assert summary[0].startswith("Zeitraum")
    assert summary[1].startswith("Einzeltage")
    assert summary[2].startswith("Blockierte")


@pytest.mark.parametrize("code", LANGS)
def test_summary_blocked_days_use_translated_weekday_and_halfday(code):
    lang(code)
    summary = _absence_rules_summary(
        rules(
            blocked_enabled=True,
            blocked_days={"mittwoch"},
            blocked_day_halfdays={"mittwoch": t("guided.afternoon")},
        )
    )
    expected_days = f"{get_text(code, 'weekday.mittwoch')} ({get_text(code, 'guided.afternoon')})"
    assert summary == [get_text(code, "dashboard.absence.blocked_days", days=expected_days)]


def test_summary_does_not_change_the_settings():
    settings = rules(dates_enabled=True, dates={FRI, MON}, blocked_enabled=True, blocked_days={"freitag", "montag"})
    before = {k: (set(v) if isinstance(v, set) else v) for k, v in settings.items()}
    _absence_rules_summary(settings)
    assert settings == before


# --- _matches_halfday --------------------------------------------------------------------------


@pytest.mark.parametrize("start", ["00:00", "08:15", "11:59", "12:00", "17:45", "23:00"])
def test_full_day_matches_every_start_time(start):
    assert _matches_halfday(mk(start, "23:59"), t("guided.full_day")) is True


@pytest.mark.parametrize(
    "start,morning,afternoon",
    [
        ("00:00", True, False),
        ("08:15", True, False),
        ("11:00", True, False),
        ("11:59", True, False),
        ("12:00", False, True),
        ("12:01", False, True),
        ("13:30", False, True),
        ("18:00", False, True),
    ],
)
def test_morning_and_afternoon_split_at_noon_by_start_time(start, morning, afternoon):
    module = mk(start, "23:00")
    assert _matches_halfday(module, t("guided.morning")) is morning
    assert _matches_halfday(module, t("guided.afternoon")) is afternoon


def test_halfday_is_judged_by_start_not_end():
    spanning = mk("11:00", "13:00")  # starts in the morning, runs into the afternoon
    assert _matches_halfday(spanning, t("guided.morning")) is True
    assert _matches_halfday(spanning, t("guided.afternoon")) is False


@pytest.mark.parametrize("code", LANGS)
def test_halfday_labels_of_every_language_work_in_that_language(code):
    lang(code)
    early, late = mk("09:00", "10:00"), mk("14:00", "15:00")
    assert _matches_halfday(early, get_text(code, "guided.morning")) is True
    assert _matches_halfday(late, get_text(code, "guided.morning")) is False
    assert _matches_halfday(late, get_text(code, "guided.afternoon")) is True
    assert _matches_halfday(early, get_text(code, "guided.afternoon")) is False
    assert _matches_halfday(early, get_text(code, "guided.full_day")) is True


@pytest.mark.parametrize("unknown", ["", "Abend", "morning-ish", None, "vormittag"])
def test_unknown_halfday_never_matches(unknown):
    assert _matches_halfday(mk("09:00", "10:00"), unknown) is False
    assert _matches_halfday(mk("15:00", "16:00"), unknown) is False


def test_time_objects_work_as_well_as_strings_for_module_times():
    module = make_module(startzeit=time(12, 0), endzeit=time(13, 0), datum=MON)
    assert _matches_halfday(module, t("guided.afternoon")) is True
    assert _matches_halfday(module, t("guided.morning")) is False


# --- _absence_reasons_for_module ---------------------------------------------------------------


def test_reasons_without_active_rules_are_empty():
    assert _absence_reasons_for_module(mk(), rules()) == []


def test_reasons_period_is_inclusive_at_both_ends():
    settings = rules(period_enabled=True, period_start=TUE, period_end=THU)
    reason = [t("absence.reason.period")]
    assert _absence_reasons_for_module(mk(datum=TUE, wochentag="dienstag"), settings) == reason
    assert _absence_reasons_for_module(mk(datum=WED, wochentag="mittwoch"), settings) == reason
    assert _absence_reasons_for_module(mk(datum=THU, wochentag="donnerstag"), settings) == reason


def test_reasons_period_excludes_the_days_just_outside():
    settings = rules(period_enabled=True, period_start=TUE, period_end=THU)
    assert _absence_reasons_for_module(mk(datum=MON), settings) == []
    assert _absence_reasons_for_module(mk(datum=FRI, wochentag="freitag"), settings) == []


def test_reasons_single_day_period_matches_only_that_day():
    settings = rules(period_enabled=True, period_start=WED, period_end=WED)
    assert _absence_reasons_for_module(mk(datum=WED, wochentag="mittwoch"), settings) != []
    assert _absence_reasons_for_module(mk(datum=THU, wochentag="donnerstag"), settings) == []


def test_reasons_reversed_period_matches_nothing():
    settings = rules(period_enabled=True, period_start=FRI, period_end=MON)
    assert _absence_reasons_for_module(mk(datum=WED, wochentag="mittwoch"), settings) == []


@pytest.mark.parametrize(
    "overrides",
    [
        {"period_enabled": False, "period_start": MON, "period_end": FRI},
        {"period_enabled": True, "period_start": None, "period_end": FRI},
        {"period_enabled": True, "period_start": MON, "period_end": None},
    ],
)
def test_reasons_period_needs_flag_and_both_ends(overrides):
    assert _absence_reasons_for_module(mk(datum=WED, wochentag="mittwoch"), rules(**overrides)) == []


def test_reasons_undated_module_cannot_hit_a_period_or_a_date():
    settings = rules(period_enabled=True, period_start=MON, period_end=FRI, dates_enabled=True, dates={MON})
    assert _absence_reasons_for_module(mk(datum=None), settings) == []


def test_reasons_single_date_hit_and_miss():
    settings = rules(dates_enabled=True, dates={MON, FRI})
    assert _absence_reasons_for_module(mk(datum=MON), settings) == [t("absence.reason.date")]
    assert _absence_reasons_for_module(mk(datum=FRI, wochentag="freitag"), settings) == [t("absence.reason.date")]
    assert _absence_reasons_for_module(mk(datum=TUE, wochentag="dienstag"), settings) == []


def test_reasons_dates_rule_is_ignored_when_disabled():
    assert _absence_reasons_for_module(mk(), rules(dates_enabled=False, dates={MON})) == []


def test_reasons_dates_rule_with_empty_set_matches_nothing():
    assert _absence_reasons_for_module(mk(), rules(dates_enabled=True, dates=set())) == []


def test_reasons_blocked_full_day_hits_every_session_of_that_weekday():
    settings = rules(
        blocked_enabled=True, blocked_days={"montag"}, blocked_day_halfdays={"montag": t("guided.full_day")}
    )
    for start, end in [("08:15", "10:00"), ("13:00", "17:00")]:
        reasons = _absence_reasons_for_module(mk(start, end), settings)
        assert reasons == [t("absence.reason.weekday_halfday", halfday=t("guided.full_day"))]


def test_reasons_blocked_weekday_does_not_hit_other_weekdays():
    settings = rules(blocked_enabled=True, blocked_days={"montag"})
    assert _absence_reasons_for_module(mk(datum=TUE, wochentag="dienstag"), settings) == []


def test_reasons_blocked_rule_is_ignored_when_disabled():
    settings = rules(blocked_enabled=False, blocked_days={"montag"})
    assert _absence_reasons_for_module(mk(), settings) == []


def test_reasons_blocked_without_halfday_entry_blocks_the_whole_day():
    settings = rules(blocked_enabled=True, blocked_days={"montag"})
    assert _absence_reasons_for_module(mk("16:00", "18:00"), settings) != []
    del settings["blocked_day_halfdays"]
    assert _absence_reasons_for_module(mk("16:00", "18:00"), settings) != []


def test_reasons_blocked_morning_only_hits_morning_sessions():
    settings = rules(
        blocked_enabled=True, blocked_days={"montag"}, blocked_day_halfdays={"montag": t("guided.morning")}
    )
    assert _absence_reasons_for_module(mk("08:15", "10:00"), settings) != []
    assert _absence_reasons_for_module(mk("13:15", "15:00"), settings) == []


def test_reasons_blocked_afternoon_only_hits_afternoon_sessions():
    settings = rules(
        blocked_enabled=True, blocked_days={"montag"}, blocked_day_halfdays={"montag": t("guided.afternoon")}
    )
    assert _absence_reasons_for_module(mk("08:15", "10:00"), settings) == []
    assert _absence_reasons_for_module(mk("12:00", "14:00"), settings) != []


def test_reasons_every_blocked_day_has_its_own_halfday():
    settings = rules(
        blocked_enabled=True,
        blocked_days={"montag", "mittwoch", "freitag"},
        blocked_day_halfdays={
            "montag": t("guided.full_day"),
            "mittwoch": t("guided.afternoon"),
            "freitag": t("guided.morning"),
        },
    )
    mon_late = mk("15:00", "17:00")
    wed_early = mk("08:15", "10:00", datum=WED, wochentag="mittwoch")
    wed_late = mk("15:00", "17:00", datum=WED, wochentag="mittwoch")
    fri_early = mk("08:15", "10:00", datum=FRI, wochentag="freitag")
    fri_late = mk("15:00", "17:00", datum=FRI, wochentag="freitag")
    assert _absence_reasons_for_module(mon_late, settings) != []
    assert _absence_reasons_for_module(wed_early, settings) == []
    assert _absence_reasons_for_module(wed_late, settings) != []
    assert _absence_reasons_for_module(fri_early, settings) != []
    assert _absence_reasons_for_module(fri_late, settings) == []


def test_reasons_blocked_text_names_the_halfday():
    settings = rules(
        blocked_enabled=True, blocked_days={"montag"}, blocked_day_halfdays={"montag": t("guided.morning")}
    )
    assert _absence_reasons_for_module(mk(), settings) == ["Blockierter Tag/Halbtag (Vormittag)"]


def test_reasons_undated_module_still_hits_a_blocked_weekday():
    settings = rules(blocked_enabled=True, blocked_days={"montag"})
    assert _absence_reasons_for_module(mk(datum=None), settings) != []


@pytest.mark.parametrize(
    "alias,key", [("Montag", "montag"), ("mo", "montag"), ("monday", "montag"), ("Mi", "mittwoch")]
)
def test_reasons_weekday_aliases_of_the_model_are_normalised(alias, key):
    settings = rules(blocked_enabled=True, blocked_days={key})
    assert _absence_reasons_for_module(mk(datum=None, wochentag=alias), settings) != []


def test_reasons_collect_all_matching_rules_in_fixed_order():
    settings = rules(
        period_enabled=True,
        period_start=MON,
        period_end=FRI,
        dates_enabled=True,
        dates={MON},
        blocked_enabled=True,
        blocked_days={"montag"},
        blocked_day_halfdays={"montag": t("guided.full_day")},
    )
    assert _absence_reasons_for_module(mk(), settings) == [
        t("absence.reason.period"),
        t("absence.reason.date"),
        t("absence.reason.weekday_halfday", halfday=t("guided.full_day")),
    ]


@pytest.mark.parametrize("code", LANGS)
def test_reasons_are_translated(code):
    lang(code)
    settings = rules(dates_enabled=True, dates={MON})
    assert _absence_reasons_for_module(mk(), settings) == [get_text(code, "absence.reason.date")]


def test_reasons_do_not_change_settings_or_module():
    settings = rules(dates_enabled=True, dates={MON})
    module = mk()
    snapshot = module.model_dump()
    _absence_reasons_for_module(module, settings)
    assert settings["dates"] == {MON}
    assert module.model_dump() == snapshot


# --- _absence_conflict_dataframe ---------------------------------------------------------------


def test_conflict_table_of_no_modules_is_empty():
    assert _absence_conflict_dataframe([], rules(dates_enabled=True, dates={MON})).empty


def test_conflict_table_without_hits_is_an_empty_frame_without_columns():
    result = _absence_conflict_dataframe([mk(), mk(datum=TUE, wochentag="dienstag")], rules())
    assert result.empty
    assert list(result.columns) == []


def test_conflict_table_columns_and_single_row_content():
    lang("de")
    module = mk("08:15", "10:00", modulname="Statistik II", modul_nr="M1", kurs_nr="M1-1")
    result = _absence_conflict_dataframe([module], rules(dates_enabled=True, dates={MON}))
    assert list(result.columns) == [c("date"), c("weekday"), c("module"), c("time"), c("reason")]
    assert len(result) == 1
    row = result.iloc[0]
    assert row[c("date")] == "2027-03-01"
    assert row[c("weekday")] == "Montag"
    assert row[c("module")] == "M1 / M1-1 - Statistik II"
    assert row[c("time")] == "08:15 - 10:00"
    assert row[c("reason")] == "Einzelner Fehltag"


def test_conflict_table_lists_only_the_affected_sessions():
    hit = mk(modulname="Betroffen", datum=MON)
    miss = mk(modulname="Frei", datum=TUE, wochentag="dienstag")
    result = _absence_conflict_dataframe([miss, hit], rules(dates_enabled=True, dates={MON}))
    assert list(result[c("module")]) == ["Betroffen"]


def test_conflict_table_joins_several_reasons_with_comma():
    settings = rules(period_enabled=True, period_start=MON, period_end=FRI, dates_enabled=True, dates={MON})
    result = _absence_conflict_dataframe([mk()], settings)
    assert result.iloc[0][c("reason")] == f"{t('absence.reason.period')}, {t('absence.reason.date')}"


def test_conflict_table_shows_placeholder_for_undated_rows():
    settings = rules(blocked_enabled=True, blocked_days={"montag"})
    result = _absence_conflict_dataframe([mk(datum=None)], settings)
    assert result.iloc[0][c("date")] == t("common.unknown_date")


def test_conflict_table_is_sorted_by_date_then_time_independent_of_input_order():
    settings = rules(period_enabled=True, period_start=MON, period_end=NEXT_MON)
    late_monday = mk("14:00", "16:00", modulname="B Spaet")
    early_monday = mk("08:15", "10:00", modulname="A Frueh")
    next_week = mk("08:15", "10:00", modulname="C Spaeter", datum=NEXT_MON)
    expected = ["A Frueh", "B Spaet", "C Spaeter"]
    assert list(_absence_conflict_dataframe([next_week, late_monday, early_monday], settings)[c("module")]) == expected
    assert list(_absence_conflict_dataframe([early_monday, next_week, late_monday], settings)[c("module")]) == expected


def test_conflict_table_sorts_same_date_and_weekday_by_start_time_text():
    settings = rules(dates_enabled=True, dates={MON})
    noon = mk("12:00", "13:00", modulname="Mittag")
    morning = mk("09:00", "10:00", modulname="Morgen")
    result = _absence_conflict_dataframe([noon, morning], settings)
    assert list(result[c("time")]) == ["09:00 - 10:00", "12:00 - 13:00"]


def test_conflict_table_keeps_each_occurrence_of_a_repeated_module():
    settings = rules(dates_enabled=True, dates={MON, NEXT_MON})
    sessions = [mk(modulname="Serie", datum=MON), mk(modulname="Serie", datum=NEXT_MON)]
    result = _absence_conflict_dataframe(sessions, settings)
    assert list(result[c("date")]) == ["2027-03-01", "2027-03-08"]


@pytest.mark.parametrize("code", LANGS)
def test_conflict_table_columns_and_texts_follow_the_language(code):
    lang(code)
    result = _absence_conflict_dataframe([mk()], rules(dates_enabled=True, dates={MON}))
    assert list(result.columns) == [get_text(code, f"col.{k}") for k in ("date", "weekday", "module", "time", "reason")]
    assert result.iloc[0][c("weekday")] == get_text(code, "weekday.montag")
    assert result.iloc[0][c("reason")] == get_text(code, "absence.reason.date")


def test_conflict_table_leaves_the_input_list_untouched():
    settings = rules(dates_enabled=True, dates={MON})
    modules = [mk(modulname="Zeta", datum=TUE, wochentag="dienstag"), mk(modulname="Alpha")]
    order_before = [m.modulname for m in modules]
    _absence_conflict_dataframe(modules, settings)
    assert [m.modulname for m in modules] == order_before


# --- _attendance_tier --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "pct,expected",
    [
        (0.0, ("danger", "critical")),
        (49.9, ("danger", "critical")),
        (50.0, ("danger", "critical")),
        (50.1, ("warning", "warning")),
        (66.7, ("warning", "warning")),
        (80.0, ("warning", "warning")),
        (80.1, ("success", "ok")),
        (100.0, ("success", "ok")),
    ],
)
def test_tier_without_known_requirement_uses_the_50_and_80_bands(pct, expected):
    assert _attendance_tier(pct, None) == expected


@pytest.mark.parametrize(
    "pct,req,expected",
    [
        (79.9, 80.0, ("danger", "critical")),
        (80.0, 80.0, ("success", "ok")),
        (80.1, 80.0, ("success", "ok")),
        (99.9, 100.0, ("danger", "critical")),
        (100.0, 100.0, ("success", "ok")),
        (50.0, 50.0, ("success", "ok")),
        (49.0, 50.0, ("danger", "critical")),
        (10.0, 10.0, ("success", "ok")),
    ],
)
def test_tier_with_known_requirement_compares_exactly(pct, req, expected):
    assert _attendance_tier(pct, req) == expected


def test_tier_with_known_requirement_has_no_warning_band():
    # 60 % would be "warning" without data, but against a stated 50 % it is plainly fine.
    assert _attendance_tier(60.0, None) == ("warning", "warning")
    assert _attendance_tier(60.0, 50.0) == ("success", "ok")


def test_tier_requirement_of_zero_is_a_known_requirement_not_a_missing_one():
    # 0.0 is falsy: it must not fall back to the generic bands (which would call 10 % critical).
    assert _attendance_tier(10.0, 0.0) == ("success", "ok")
    assert _attendance_tier(0.0, 0.0) == ("success", "ok")


def test_tier_returns_a_pair_of_strings():
    tone, suffix = _attendance_tier(75.0, None)
    assert isinstance(tone, str) and isinstance(suffix, str)


# --- _attendance_status_dataframe --------------------------------------------------------------


def _course(n_sessions, **kw):
    """n weekly sessions (all Mondays from 2027-03-01) of one course, one per week."""
    return [mk(datum=MON + timedelta(weeks=i), **kw) for i in range(n_sessions)]


def test_attendance_of_no_modules_is_empty():
    assert _attendance_status_dataframe([], rules()).empty


def test_attendance_columns_and_order():
    lang("de")
    result = _attendance_status_dataframe([mk(modul_nr="M1")], rules())
    assert list(result.columns) == [
        c("base_course"),
        c("rows"),
        c("attendance_req_pct"),
        c("attendable_pct"),
        c("attendance_status"),
    ]
    assert "_at_risk_rows" not in result.columns


def test_attendance_free_course_is_fully_attendable_and_green():
    lang("de")
    result = _attendance_status_dataframe(_course(3, modul_nr="M1"), rules())
    row = result.iloc[0]
    assert len(result) == 1
    assert row[c("base_course")] == "M1"
    assert row[c("rows")] == 3
    assert row[c("attendable_pct")] == 100.0
    assert row[c("attendance_status")] == "Im grünen Bereich"
    assert row[c("attendance_req_pct")] == ""


def test_attendance_one_blocked_session_of_four_is_75_percent_warning():
    sessions = _course(4, modul_nr="M1")
    settings = rules(dates_enabled=True, dates={MON})
    row = _attendance_status_dataframe(sessions, settings).iloc[0]
    assert row[c("attendable_pct")] == 75.0
    assert row[c("attendance_status")] == t("attendance.status.warning")


@pytest.mark.parametrize(
    "n_sessions,blocked,pct,status",
    [
        (10, 1, 90.0, "ok"),
        (5, 1, 80.0, "warning"),
        (4, 2, 50.0, "critical"),
        (4, 3, 25.0, "critical"),
        (2, 2, 0.0, "critical"),
        (3, 1, 66.7, "warning"),
        (3, 2, 33.3, "critical"),
        (7, 1, 85.7, "ok"),
    ],
)
def test_attendance_percentage_is_rounded_and_mapped_to_the_band(n_sessions, blocked, pct, status):
    sessions = _course(n_sessions, modul_nr="M1")
    blocked_dates = {s.datum for s in sessions[:blocked]}
    row = _attendance_status_dataframe(sessions, rules(dates_enabled=True, dates=blocked_dates)).iloc[0]
    assert row[c("attendable_pct")] == pct
    assert row[c("attendance_status")] == t(f"attendance.status.{status}")


def test_attendance_time_conflict_between_two_courses_hits_both():
    a = mk("08:15", "10:00", modulname="Kurs A", modul_nr="A1", kurs_nr="A1-1")
    b = mk("09:00", "11:00", modulname="Kurs B", modul_nr="B1", kurs_nr="B1-1")
    result = _attendance_status_dataframe([a, b], rules()).set_index(c("base_course"))
    assert result.loc["A1", c("attendable_pct")] == 0.0
    assert result.loc["B1", c("attendable_pct")] == 0.0


def test_attendance_back_to_back_sessions_are_not_a_conflict():
    a = mk("08:00", "10:00", modul_nr="A1", kurs_nr="A1-1")
    b = mk("10:00", "12:00", modul_nr="B1", kurs_nr="B1-1")
    result = _attendance_status_dataframe([a, b], rules())
    assert list(result[c("attendable_pct")]) == [100.0, 100.0]


def test_attendance_overlapping_rows_of_the_same_course_do_not_count_as_conflict():
    group_a = mk("08:15", "10:00", modulname="Praktikum/Gruppe A", modul_nr="P1", kurs_nr="P1-1")
    group_b = mk("08:15", "10:00", modulname="Praktikum/Gruppe B", modul_nr="P1", kurs_nr="P1-1")
    row = _attendance_status_dataframe([group_a, group_b], rules()).iloc[0]
    assert row[c("rows")] == 2
    assert row[c("attendable_pct")] == 100.0


def test_attendance_session_with_conflict_and_absence_counts_once_not_twice():
    # The 03-01 session of course A overlaps with course B AND is an absence date: union, not sum.
    course_a = [
        mk("08:15", "10:00", modulname="Kurs A", modul_nr="A1", kurs_nr="A1-1", datum=MON),
        mk("08:15", "10:00", modulname="Kurs A", modul_nr="A1", kurs_nr="A1-1", datum=NEXT_MON),
    ]
    clash = mk("09:00", "10:30", modulname="Kurs B", modul_nr="B1", kurs_nr="B1-1", datum=MON)
    settings = rules(dates_enabled=True, dates={MON})
    result = _attendance_status_dataframe(course_a + [clash], settings).set_index(c("base_course"))
    assert result.loc["A1", c("attendable_pct")] == 50.0  # only the 03-01 session is at risk, counted once
    assert result.loc["B1", c("attendable_pct")] == 0.0


def test_attendance_groups_by_modul_nr_across_different_titles():
    one = mk(modulname="Statistik II/Gruppe A", modul_nr="M5", kurs_nr="M5-1", datum=MON)
    two = mk(modulname="Statistik II Uebung", modul_nr="M5", kurs_nr="M5-2", datum=THU, wochentag="donnerstag")
    result = _attendance_status_dataframe([one, two], rules())
    assert list(result[c("base_course")]) == ["M5"]
    assert result.iloc[0][c("rows")] == 2


def test_attendance_without_modul_nr_groups_by_base_title_ignoring_the_variant():
    a = mk(modulname="Statistik II/Gruppe A", datum=MON)
    b = mk(modulname="Statistik II/Gruppe B", datum=NEXT_MON)
    other = mk(modulname="Ethik", datum=TUE, wochentag="dienstag")
    result = _attendance_status_dataframe([a, b, other], rules())
    assert sorted(result[c("base_course")]) == ["Ethik", "Statistik II"]
    assert result.set_index(c("base_course")).loc["Statistik II", c("rows")] == 2


def test_attendance_is_sorted_worst_first_then_by_course_name():
    settings = rules(dates_enabled=True, dates={MON})
    ok_course = mk(modulname="Z gut", modul_nr="Z1", datum=TUE, wochentag="dienstag")
    bad_b = mk(modulname="B schlecht", modul_nr="B1", datum=MON)
    bad_a = mk(modulname="A schlecht", modul_nr="A1", datum=MON)
    result = _attendance_status_dataframe([ok_course, bad_b, bad_a], settings)
    assert list(result[c("base_course")]) == ["A1", "B1", "Z1"]
    assert list(result[c("attendable_pct")]) == [0.0, 0.0, 100.0]


def test_attendance_known_requirement_replaces_the_generic_bands():
    sessions = _course(4, modul_nr="M1", anwesenheitspflicht_prozent=70)
    settings = rules(dates_enabled=True, dates={MON})  # 75 % attendable
    row = _attendance_status_dataframe(sessions, settings).iloc[0]
    assert row[c("attendable_pct")] == 75.0
    assert row[c("attendance_status")] == t("attendance.status.ok")  # without data it would be "warning"
    assert row[c("attendance_req_pct")] == "70"


def test_attendance_requirement_higher_than_attendable_is_critical():
    sessions = _course(4, modul_nr="M1", anwesenheitspflicht_prozent=80)
    settings = rules(dates_enabled=True, dates={MON})  # 75 % attendable < 80 %
    row = _attendance_status_dataframe(sessions, settings).iloc[0]
    assert row[c("attendance_status")] == t("attendance.status.critical")


def test_attendance_requirement_exactly_met_is_ok():
    sessions = _course(5, modul_nr="M1", anwesenheitspflicht_prozent=80)
    row = _attendance_status_dataframe(sessions, rules(dates_enabled=True, dates={MON})).iloc[0]
    assert row[c("attendable_pct")] == 80.0
    assert row[c("attendance_status")] == t("attendance.status.ok")


@pytest.mark.parametrize("req,shown", [(80, "80"), (66.5, "66.5"), (100, "100"), (0, "0"), (12.25, "12.25")])
def test_attendance_requirement_is_shown_as_compact_text(req, shown):
    module = mk(modul_nr="M1", anwesenheitspflicht_prozent=req)
    row = _attendance_status_dataframe([module], rules()).iloc[0]
    assert row[c("attendance_req_pct")] == shown


def test_attendance_first_known_requirement_of_a_course_wins():
    first = mk(modul_nr="M1", datum=MON)
    second = mk(modul_nr="M1", datum=NEXT_MON, anwesenheitspflicht_prozent=80)
    third = mk(modul_nr="M1", datum=date(2027, 3, 15), anwesenheitspflicht_prozent=100)
    row = _attendance_status_dataframe([first, second, third], rules()).iloc[0]
    assert row[c("attendance_req_pct")] == "80"


def test_attendance_requirement_belongs_to_its_own_course_only():
    with_req = mk(modul_nr="M1", anwesenheitspflicht_prozent=100, datum=MON)
    without = mk(modul_nr="M2", datum=TUE, wochentag="dienstag")
    result = _attendance_status_dataframe([with_req, without], rules()).set_index(c("base_course"))
    assert result.loc["M1", c("attendance_req_pct")] == "100"
    assert result.loc["M2", c("attendance_req_pct")] == ""


@pytest.mark.parametrize("garbage", ["k.A.", "tbd", "", object()])
def test_attendance_unparseable_requirement_is_treated_as_unknown(garbage):
    module = mk(modul_nr="M1").model_copy(update={"anwesenheitspflicht_prozent": garbage})
    row = _attendance_status_dataframe([module], rules()).iloc[0]
    assert row[c("attendance_req_pct")] == ""
    assert row[c("attendance_status")] == t("attendance.status.ok")


def test_attendance_numeric_text_requirement_is_accepted():
    module = mk(modul_nr="M1").model_copy(update={"anwesenheitspflicht_prozent": "80"})
    row = _attendance_status_dataframe([module], rules()).iloc[0]
    assert row[c("attendance_req_pct")] == "80"


def test_attendance_unparseable_requirement_does_not_block_a_later_valid_one():
    bad = mk(modul_nr="M1", datum=MON).model_copy(update={"anwesenheitspflicht_prozent": "tbd"})
    good = mk(modul_nr="M1", datum=NEXT_MON, anwesenheitspflicht_prozent=60)
    row = _attendance_status_dataframe([bad, good], rules()).iloc[0]
    assert row[c("attendance_req_pct")] == "60"


@pytest.mark.parametrize("code", LANGS)
def test_attendance_columns_and_status_follow_the_language(code):
    lang(code)
    sessions = _course(2, modul_nr="M1")
    result = _attendance_status_dataframe(sessions, rules(dates_enabled=True, dates={MON, NEXT_MON}))
    assert list(result.columns) == [
        get_text(code, f"col.{k}")
        for k in ("base_course", "rows", "attendance_req_pct", "attendable_pct", "attendance_status")
    ]
    assert result.iloc[0][c("attendance_status")] == get_text(code, "attendance.status.critical")


def test_attendance_rows_are_integers_and_percentages_floats():
    result = _attendance_status_dataframe(_course(3, modul_nr="M1"), rules())
    assert pd.api.types.is_integer_dtype(result[c("rows")])
    assert pd.api.types.is_float_dtype(result[c("attendable_pct")])


def test_attendance_does_not_change_modules_or_settings():
    modules = _course(3, modul_nr="M1")
    snapshot = [m.model_dump() for m in modules]
    settings = rules(dates_enabled=True, dates={MON})
    _attendance_status_dataframe(modules, settings)
    assert [m.model_dump() for m in modules] == snapshot
    assert settings["dates"] == {MON}


def test_attendance_blocked_weekday_rule_feeds_the_percentage():
    sessions = _course(4, modul_nr="M1")  # four Mondays, all starting 08:15
    morning = rules(blocked_enabled=True, blocked_days={"montag"}, blocked_day_halfdays={"montag": t("guided.morning")})
    assert _attendance_status_dataframe(sessions, morning).iloc[0][c("attendable_pct")] == 0.0
    afternoon = rules(
        blocked_enabled=True, blocked_days={"montag"}, blocked_day_halfdays={"montag": t("guided.afternoon")}
    )
    assert _attendance_status_dataframe(sessions, afternoon).iloc[0][c("attendable_pct")] == 100.0


# --- _absence_overlay_for_week -----------------------------------------------------------------


@pytest.mark.parametrize(
    "settings",
    [
        {},
        rules(),
        rules(blocked_enabled=False, blocked_days={"montag"}),
        rules(blocked_enabled=True, blocked_days=set()),
        {"blocked_enabled": True},
    ],
)
def test_overlay_is_empty_without_active_blocked_days(settings):
    assert _absence_overlay_for_week(settings).empty


def test_overlay_columns_and_labels():
    lang("de")
    settings = rules(blocked_enabled=True, blocked_days={"montag"})
    result = _absence_overlay_for_week(settings)
    assert list(result.columns) == [c("weekday"), c("module"), c("start"), c("end"), c("type")]
    row = result.iloc[0]
    assert row[c("weekday")] == "Montag"
    assert row[c("module")] == "Abwesenheit"
    assert row[c("type")] == "Abwesenheit"


@pytest.mark.parametrize(
    "halfday_key,start,end",
    [
        ("guided.full_day", "00:00", "23:59"),
        ("guided.morning", "00:00", "12:00"),
        ("guided.afternoon", "12:00", "23:59"),
    ],
)
@pytest.mark.parametrize("code", LANGS)
def test_overlay_time_range_per_halfday(code, halfday_key, start, end):
    lang(code)
    settings = rules(
        blocked_enabled=True,
        blocked_days={"mittwoch"},
        blocked_day_halfdays={"mittwoch": get_text(code, halfday_key)},
    )
    row = _absence_overlay_for_week(settings).iloc[0]
    assert row[c("start")] == pd.Timestamp(f"1970-01-01 {start}:00")
    assert row[c("end")] == pd.Timestamp(f"1970-01-01 {end}:00")
    assert row[c("weekday")] == get_text(code, "weekday.mittwoch")


@pytest.mark.parametrize("halfdays", [{}, {"montag": "Irgendwas"}, {"montag": ""}, {"dienstag": "Nachmittag"}])
def test_overlay_missing_or_unknown_halfday_spans_the_whole_day(halfdays):
    settings = rules(blocked_enabled=True, blocked_days={"montag"}, blocked_day_halfdays=halfdays)
    row = _absence_overlay_for_week(settings).iloc[0]
    assert row[c("start")] == pd.Timestamp("1970-01-01 00:00:00")
    assert row[c("end")] == pd.Timestamp("1970-01-01 23:59:00")


def test_overlay_gives_each_blocked_day_its_own_bar_in_weekday_order():
    settings = rules(
        blocked_enabled=True,
        blocked_days={"freitag", "montag", "mittwoch"},
        blocked_day_halfdays={
            "montag": t("guided.full_day"),
            "mittwoch": t("guided.afternoon"),
            "freitag": t("guided.morning"),
        },
    )
    result = _absence_overlay_for_week(settings)
    assert list(result[c("weekday")]) == ["Montag", "Mittwoch", "Freitag"]
    assert [ts.strftime("%H:%M") for ts in result[c("start")]] == ["00:00", "12:00", "00:00"]
    assert [ts.strftime("%H:%M") for ts in result[c("end")]] == ["23:59", "23:59", "12:00"]


def test_overlay_uses_the_shared_1970_dummy_date():
    settings = rules(blocked_enabled=True, blocked_days={"montag", "donnerstag"})
    result = _absence_overlay_for_week(settings)
    for column in (c("start"), c("end")):
        assert all(isinstance(ts, datetime) for ts in result[column])
        assert {ts.date() for ts in result[column]} == {date(1970, 1, 1)}


def test_overlay_accepts_a_list_of_blocked_days():
    settings = rules(blocked_enabled=True, blocked_days=["dienstag", "montag"])
    assert list(_absence_overlay_for_week(settings)[c("weekday")]) == ["Montag", "Dienstag"]


def test_overlay_unknown_day_key_is_placed_last_instead_of_failing():
    settings = rules(blocked_enabled=True, blocked_days={"xyz", "montag"})
    result = _absence_overlay_for_week(settings)
    assert len(result) == 2
    assert result.iloc[0][c("weekday")] == "Montag"


def test_overlay_does_not_change_the_settings():
    settings = rules(
        blocked_enabled=True, blocked_days={"montag"}, blocked_day_halfdays={"montag": t("guided.morning")}
    )
    _absence_overlay_for_week(settings)
    assert settings["blocked_days"] == {"montag"}
    assert settings["blocked_day_halfdays"] == {"montag": t("guided.morning")}


# --- _timetable_day_entries --------------------------------------------------------------------


def test_day_entries_of_an_empty_day_are_empty():
    assert _timetable_day_entries([], rules(), set()) == []


def test_day_entries_basic_fields():
    module = mk(
        "08:15",
        "12:00",
        modulname="AS1-1 Klinische Gerontopsychologie",
        modul_nr="AS1",
        kurs_nr="AS1-1",
        raum="HAA 1.01",
    )
    entry = _timetable_day_entries([module], rules(), set())[0]
    assert entry == {
        "date": MON,
        "time": "08:15" + chr(0x2013) + "12:00",
        "title": "AS1-1 - Klinische Gerontopsychologie",
        "room": "HAA 1.01",
        "badges": [],
    }


def test_day_entries_are_sorted_by_date_then_start_time():
    later_day = mk("08:00", "09:00", modulname="Naechste Woche", datum=NEXT_MON)
    afternoon = mk("14:00", "16:00", modulname="Nachmittag")
    morning = mk("08:15", "10:00", modulname="Morgen")
    titles = [e["title"] for e in _timetable_day_entries([later_day, afternoon, morning], rules(), set())]
    assert titles == ["Morgen", "Nachmittag", "Naechste Woche"]


def test_day_entries_put_undated_rows_after_dated_ones_each_sorted_by_time():
    undated_early = mk("07:00", "08:00", modulname="Ohne Datum frueh", datum=None)
    undated_late = mk("18:00", "19:00", modulname="Ohne Datum spaet", datum=None)
    dated = mk("20:00", "21:00", modulname="Mit Datum")
    titles = [e["title"] for e in _timetable_day_entries([undated_late, dated, undated_early], rules(), set())]
    assert titles == ["Mit Datum", "Ohne Datum frueh", "Ohne Datum spaet"]


def test_day_entries_undated_row_has_date_none():
    entry = _timetable_day_entries([mk(datum=None)], rules(), set())[0]
    assert entry["date"] is None


def test_day_entries_do_not_reorder_the_input_list():
    late, early = mk("14:00", "15:00", modulname="Spaet"), mk("08:00", "09:00", modulname="Frueh")
    modules = [late, early]
    _timetable_day_entries(modules, rules(), set())
    assert modules == [late, early]


def test_day_entries_time_uses_an_en_dash_and_zero_padded_hours():
    entry = _timetable_day_entries([mk("07:05", "09:00")], rules(), set())[0]
    assert entry["time"] == "07:05" + chr(0x2013) + "09:00"


def test_day_entries_title_is_shortened_to_60_characters():
    long_name = "Wissenschaftstheoretische und methodologische Grundlagen der Psychologie im Alltag"
    title = _timetable_day_entries([mk(modulname=long_name)], rules(), set())[0]["title"]
    assert len(title) <= 60
    assert title.endswith(chr(0x2026))


@pytest.mark.parametrize(
    "room,expected",
    [
        ("HAA 1.01", "HAA 1.01"),
        ("  HAA 1.01  ", "HAA 1.01"),
        ("N/A", ""),
        ("n/a", ""),
        ("  N/A ", ""),
        (None, ""),
        ("", ""),
        ("   ", ""),
    ],
)
def test_day_entries_room_hides_placeholders(room, expected):
    module = mk().model_copy(update={"raum": room})
    assert _timetable_day_entries([module], rules(), set())[0]["room"] == expected


def test_day_entries_default_room_of_the_model_is_hidden():
    assert _timetable_day_entries([mk()], rules(), set())[0]["room"] == ""


def test_day_entries_exam_badge():
    entry = _timetable_day_entries([mk(ist_pruefung=True)], rules(), set())[0]
    assert entry["badges"] == [t("col.exam")]


def test_day_entries_conflict_badge_is_matched_by_object_identity():
    flagged = mk(modulname="Konflikt")
    lookalike = mk(modulname="Konflikt")  # equal content, different object
    entries = _timetable_day_entries([flagged, lookalike], rules(), {id(flagged)})
    assert entries[0]["badges"] == [chr(0x26A0) + " " + t("timetable.badge_conflict")]
    assert entries[1]["badges"] == []


def test_day_entries_absence_badge_lists_all_reasons():
    settings = rules(period_enabled=True, period_start=MON, period_end=FRI, dates_enabled=True, dates={MON})
    badges = _timetable_day_entries([mk()], settings, set())[0]["badges"]
    assert badges == [chr(0x2715) + " " + f"{t('absence.reason.period')}, {t('absence.reason.date')}"]


def test_day_entries_no_absence_badge_when_nothing_matches():
    settings = rules(dates_enabled=True, dates={FRI})
    assert _timetable_day_entries([mk()], settings, set())[0]["badges"] == []


def test_day_entries_additional_module_gets_the_bsc_marker():
    entry = _timetable_day_entries([mk(ist_zusatzmodul=True)], rules(), set())[0]
    assert entry["badges"] == [chr(0x1F393) + " BSc"]


def test_day_entries_badge_order_is_exam_conflict_absence_zusatzmodul():
    module = mk(ist_pruefung=True, ist_zusatzmodul=True)
    settings = rules(dates_enabled=True, dates={MON})
    badges = _timetable_day_entries([module], settings, {id(module)})[0]["badges"]
    assert badges == [
        t("col.exam"),
        chr(0x26A0) + " " + t("timetable.badge_conflict"),
        chr(0x2715) + " " + t("absence.reason.date"),
        chr(0x1F393) + " " + t("col.source.bsc"),
    ]


@pytest.mark.parametrize("code", LANGS)
def test_day_entries_badges_follow_the_language(code):
    lang(code)
    module = mk(ist_pruefung=True)
    badges = _timetable_day_entries([module], rules(dates_enabled=True, dates={MON}), {id(module)})[0]["badges"]
    assert badges == [
        get_text(code, "col.exam"),
        chr(0x26A0) + " " + get_text(code, "timetable.badge_conflict"),
        chr(0x2715) + " " + get_text(code, "absence.reason.date"),
    ]


def test_day_entries_have_exactly_the_documented_keys():
    entry = _timetable_day_entries([mk()], rules(), set())[0]
    assert set(entry) == {"date", "time", "title", "room", "badges"}


def test_day_entries_one_entry_per_session_including_identical_ones():
    twin_a, twin_b = mk(modulname="Doppelt"), mk(modulname="Doppelt")
    assert len(_timetable_day_entries([twin_a, twin_b], rules(), set())) == 2


def test_day_entries_badge_lists_are_independent_between_entries():
    first, second = mk(modulname="Eins", ist_pruefung=True), mk(modulname="Zwei")
    entries = _timetable_day_entries([first, second], rules(), set())
    entries[0]["badges"].append("extra")
    assert entries[1]["badges"] == []
