"""
Tests for src/tab_dashboard.py (Dashboard tab / "Semesteruebersicht"):

- _calculate_exam_feasibility(): pure function, called directly.
- _render_semester_week_list() and render_dashboard(): driven through
  streamlit.testing.v1.AppTest with hand-built ZHAWModule objects injected via
  st.session_state; assertions look at the metrics, captions, tables and
  messages a student actually sees.

All dates are fixed (spring 2027), so the tests do not depend on today's date.
"""

from datetime import date, time
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import tab_dashboard
from i18n import get_text
from models import ZHAWModule
from scheduler import find_time_conflicts
from tab_dashboard import _calculate_exam_feasibility

SRC = str(Path(tab_dashboard.__file__).resolve().parent)
LANGS = ("de", "en", "fr")

SCRIPT = """
import sys
sys.path.insert(0, r"{src}")
import streamlit as st
import pandas as pd
import tab_dashboard
{extra}
{call}
"""
DASHBOARD_CALL = 'tab_dashboard.render_dashboard(st.session_state["mods"])'
WEEKLIST_CALL = 'tab_dashboard._render_semester_week_list(st.session_state["mods"], st.session_state.get("cdates"))'

STATE_KEYS = ("ui_language",)


def mk(**overrides) -> ZHAWModule:
    """One Monday 2027-03-01 session of course A1-1; override what a test needs."""
    defaults = dict(
        modulname="Alpha Kurs",
        wochentag="montag",
        startzeit="08:15",
        endzeit="10:00",
        ects=0,
        datum=date(2027, 3, 1),
        modul_nr="A1",
        kurs_nr="A1-1",
    )
    defaults.update(overrides)
    return ZHAWModule(**defaults)


def alpha(**kw) -> ZHAWModule:
    return mk(**kw)


def beta(**kw) -> ZHAWModule:
    """Overlaps alpha (09:00-11:00 on the same Monday)."""
    base = dict(modulname="Beta Kurs", modul_nr="B1", kurs_nr="B1-1", startzeit="09:00", endzeit="11:00")
    base.update(kw)
    return mk(**base)


def gamma(**kw) -> ZHAWModule:
    """Tuesday 2027-03-09 13:00-15:00, no clash with anything."""
    base = dict(
        modulname="Gamma Kurs", modul_nr="C1", kurs_nr="C1-1", wochentag="dienstag", datum=date(2027, 3, 9),
        startzeit="13:00", endzeit="15:00",
    )
    base.update(kw)
    return mk(**base)


def exam(**kw) -> ZHAWModule:
    """Exam of course B1 on Tuesday 2027-06-01 09:00-11:00 (no regular session that day)."""
    base = dict(
        modulname="Beta Klausur", modul_nr="B1", kurs_nr="B1-1", wochentag="dienstag", datum=date(2027, 6, 1),
        startzeit="09:00", endzeit="11:00", ist_pruefung=True,
    )
    base.update(kw)
    return mk(**base)


def scenario_with_conflict() -> list[ZHAWModule]:
    """alpha/beta clash on 1 March; gamma is free; one exam without a clash."""
    return [alpha(), beta(), gamma(), exam()]


@pytest.fixture(autouse=True)
def _restore_module_attributes():
    """Some scenarios patch a function of tab_dashboard from inside the AppTest script; that module is shared by the
    whole pytest process, so put every attribute back after each test."""
    saved = dict(vars(tab_dashboard))
    yield
    for name, value in saved.items():
        if vars(tab_dashboard).get(name) is not value:
            setattr(tab_dashboard, name, value)


@pytest.fixture(autouse=True)
def _clean_session_state():
    for key in STATE_KEYS:
        st.session_state.pop(key, None)
    yield
    for key in STATE_KEYS:
        st.session_state.pop(key, None)


def run_script(call, mods, lang="de", state=None, extra="") -> AppTest:
    at = AppTest.from_string(SCRIPT.format(src=SRC, extra=extra, call=call), default_timeout=60)
    at.session_state["mods"] = mods
    at.session_state["ui_language"] = lang
    for key, value in (state or {}).items():
        at.session_state[key] = value
    at.run()
    assert not at.exception, at.exception
    return at


def dash(mods, lang="de", state=None, extra="") -> AppTest:
    return run_script(DASHBOARD_CALL, mods, lang, state, extra)


def tr(lang, key, **kwargs):
    return get_text(lang, key, **kwargs)


def metrics(at: AppTest) -> dict[str, str]:
    return {m.label: m.value for m in at.metric}


def values(at: AppTest, kind: str) -> list[str]:
    return [str(e.value) for e in getattr(at, kind)]


def frame_with_column(at: AppTest, column: str) -> pd.DataFrame:
    """The (first) table on the page that has `column`."""
    for element in at.dataframe:
        if column in element.value.columns:
            return element.value
    raise AssertionError(f"no table with column {column!r}; got {[list(e.value.columns) for e in at.dataframe]}")


def card_titles(at: AppTest) -> list[str]:
    return [v for v in values(at, "markdown") if "zp-card-title" in v]


def has_card(at: AppTest, title: str) -> bool:
    return any(f'<span class="zp-card-title">{title}</span>' in v for v in values(at, "markdown"))


def charts(at: AppTest) -> list:
    return list(at.get("plotly_chart"))


# ---------------------------------------------------------------------------
# _calculate_exam_feasibility (direct)
# ---------------------------------------------------------------------------


def set_lang(lang: str) -> None:
    st.session_state["ui_language"] = lang


def col(key: str) -> str:
    return get_text(st.session_state["ui_language"], f"col.{key}")


def test_feasibility_empty_selection_gives_empty_frame():
    df = _calculate_exam_feasibility([])
    assert isinstance(df, pd.DataFrame)
    assert df.empty


def test_feasibility_without_any_exam_gives_empty_frame():
    assert _calculate_exam_feasibility([alpha(), beta(), gamma()]).empty


def test_feasibility_dated_exam_without_clash_is_ok():
    set_lang("en")
    df = _calculate_exam_feasibility([alpha(), exam()])
    assert len(df) == 1
    row = df.iloc[0]
    assert row[col("conflicts")] == 0
    assert row[col("status")] == get_text("en", "exam.status_ok")
    assert row[col("date")] == "2027-06-01"
    assert row[col("time")] == "09:00 - 11:00"


def test_feasibility_columns_and_their_order():
    set_lang("de")
    df = _calculate_exam_feasibility([exam()])
    assert list(df.columns) == [col(k) for k in ("exam_name", "module", "date", "time", "conflicts", "status")]


def test_feasibility_overlap_on_same_date_counts_conflict():
    set_lang("de")
    clash = exam(datum=date(2027, 3, 1), startzeit="09:30", endzeit="11:00")
    df = _calculate_exam_feasibility([alpha(), clash])
    assert df.iloc[0][col("conflicts")] == 1
    assert df.iloc[0][col("status")] == get_text("de", "exam.status_conflict")


def test_feasibility_counts_every_overlapping_regular_session():
    set_lang("de")
    clash = exam(datum=date(2027, 3, 1), startzeit="08:00", endzeit="12:00")
    others = [alpha(), beta(), gamma(datum=date(2027, 3, 1), wochentag="montag", startzeit="11:00", endzeit="11:30")]
    df = _calculate_exam_feasibility(others + [clash])
    assert df.iloc[0][col("conflicts")] == 3


def test_feasibility_touching_boundaries_are_no_conflict():
    set_lang("de")
    # alpha ends 10:00, exam starts 10:00 -> half-open intervals, no overlap
    touching = exam(datum=date(2027, 3, 1), startzeit="10:00", endzeit="11:00")
    df = _calculate_exam_feasibility([alpha(), touching])
    assert df.iloc[0][col("conflicts")] == 0
    assert df.iloc[0][col("status")] == get_text("de", "exam.status_ok")


def test_feasibility_overlap_on_a_different_date_is_ignored():
    set_lang("de")
    same_time_other_day = exam(datum=date(2027, 3, 2), startzeit="08:15", endzeit="10:00")
    df = _calculate_exam_feasibility([alpha(), same_time_other_day])
    assert df.iloc[0][col("conflicts")] == 0


def test_feasibility_undated_regular_row_never_clashes_with_dated_exam():
    set_lang("de")
    weekly = alpha(datum=None, wochentag="dienstag", startzeit="09:00", endzeit="11:00")
    df = _calculate_exam_feasibility([weekly, exam()])
    assert df.iloc[0][col("conflicts")] == 0
    assert df.iloc[0][col("status")] == get_text("de", "exam.status_ok")


def test_feasibility_undated_exam_is_unknown_not_ok():
    set_lang("en")
    df = _calculate_exam_feasibility([alpha(), exam(datum=None)])
    row = df.iloc[0]
    assert row[col("status")] == get_text("en", "exam.status_unknown")
    assert row[col("conflicts")] == 0
    assert row[col("date")] is None
    assert row[col("time")] == "09:00 - 11:00"


def test_feasibility_exam_versus_exam_overlap_is_not_counted():
    set_lang("de")
    first = exam()
    second = exam(modulname="Gamma Klausur", modul_nr="C1", kurs_nr="C1-1", startzeit="10:00", endzeit="12:00")
    df = _calculate_exam_feasibility([first, second])
    assert list(df[col("conflicts")]) == [0, 0]


def test_feasibility_one_row_per_exam_in_input_order():
    set_lang("de")
    late = exam(modulname="Spaet Klausur", modul_nr="Z9", kurs_nr="Z9-1", datum=date(2027, 6, 20))
    early = exam(modulname="Frueh Klausur", modul_nr="Y9", kurs_nr="Y9-1", datum=date(2027, 6, 2))
    df = _calculate_exam_feasibility([late, alpha(), early])
    assert list(df[col("module")]) == ["Z9", "Y9"]
    assert list(df[col("date")]) == ["2027-06-20", "2027-06-02"]


def test_feasibility_mixed_statuses_in_one_table():
    set_lang("en")
    ok = exam()
    clash = exam(modulname="Alpha Klausur", modul_nr="A1", kurs_nr="A1-1", datum=date(2027, 3, 1),
                 startzeit="09:00", endzeit="09:30")
    unknown = exam(modulname="Gamma Klausur", modul_nr="C1", kurs_nr="C1-1", datum=None)
    df = _calculate_exam_feasibility([alpha(), ok, clash, unknown])
    assert list(df[col("status")]) == [
        get_text("en", "exam.status_ok"),
        get_text("en", "exam.status_conflict"),
        get_text("en", "exam.status_unknown"),
    ]


def test_feasibility_exam_name_uses_module_label_and_module_the_group_title():
    set_lang("de")
    df = _calculate_exam_feasibility([exam()])
    row = df.iloc[0]
    assert row[col("exam_name")] == "B1 / B1-1 - Beta Klausur"
    assert row[col("module")] == "B1"


def test_feasibility_module_column_falls_back_to_base_title_without_modul_nr():
    set_lang("de")
    df = _calculate_exam_feasibility([exam(modul_nr=None, kurs_nr=None, modulname="Statistik Klausur")])
    assert df.iloc[0][col("module")] == "Statistik Klausur"
    assert df.iloc[0][col("exam_name")] == "Statistik Klausur"


@pytest.mark.parametrize("lang", LANGS)
def test_feasibility_status_texts_follow_the_language(lang):
    set_lang(lang)
    unknown = _calculate_exam_feasibility([exam(datum=None)]).iloc[0][get_text(lang, "col.status")]
    ok = _calculate_exam_feasibility([exam()]).iloc[0][get_text(lang, "col.status")]
    assert unknown == get_text(lang, "exam.status_unknown")
    assert ok == get_text(lang, "exam.status_ok")
    assert unknown != ok


def test_feasibility_zusatzmodul_session_counts_as_regular_session():
    set_lang("de")
    bachelor = alpha(ist_zusatzmodul=True, modul_nr="BSC1", kurs_nr="BSC1-1")
    clash = exam(datum=date(2027, 3, 1), startzeit="09:00", endzeit="10:00")
    assert _calculate_exam_feasibility([bachelor, clash]).iloc[0][col("conflicts")] == 1


def test_feasibility_does_not_mutate_the_selection():
    set_lang("de")
    mods = [alpha(), exam(datum=date(2027, 3, 1), startzeit="09:00", endzeit="10:00"), exam()]
    snapshot = [m.model_dump() for m in mods]
    ids = [id(m) for m in mods]
    _calculate_exam_feasibility(mods)
    assert [m.model_dump() for m in mods] == snapshot
    assert [id(m) for m in mods] == ids


def test_feasibility_is_idempotent():
    set_lang("de")
    mods = [alpha(), exam(datum=date(2027, 3, 1), startzeit="09:00", endzeit="10:00")]
    pd.testing.assert_frame_equal(_calculate_exam_feasibility(mods), _calculate_exam_feasibility(mods))


def test_feasibility_tolerates_plain_objects_without_optional_attributes():
    """Only getattr-style access is used for ist_pruefung/datum, so minimal row objects work."""
    set_lang("de")
    exam_like = SimpleNamespace(
        modulname="Probe Klausur", modul_nr="", kurs_nr="", ist_pruefung=True, datum=None,
        startzeit=time(9, 0), endzeit=time(10, 30),
    )
    regular = SimpleNamespace(
        modulname="Probe", modul_nr="", kurs_nr="", datum=None, startzeit=time(9, 0), endzeit=time(10, 0)
    )
    df = _calculate_exam_feasibility([regular, exam_like])
    assert len(df) == 1
    assert df.iloc[0][col("time")] == "09:00 - 10:30"
    assert df.iloc[0][col("status")] == get_text("de", "exam.status_unknown")


def test_feasibility_unicode_titles_survive():
    set_lang("de")
    df = _calculate_exam_feasibility([exam(modulname="Prüfung Ökologie – Übung", modul_nr=None, kurs_nr=None)])
    assert df.iloc[0][col("exam_name")] == "Prüfung Ökologie – Übung"


# ---------------------------------------------------------------------------
# _render_semester_week_list (AppTest)
# ---------------------------------------------------------------------------


def weeklist(mods, conflict_dates=None, lang="de") -> AppTest:
    state = {} if conflict_dates is None else {"cdates": conflict_dates}
    return run_script(WEEKLIST_CALL, mods, lang, state)


def test_week_list_without_dated_rows_shows_only_the_info_message():
    at = weeklist([alpha(datum=None)])
    assert values(at, "info") == [tr("de", "dashboard.chart.no_dated_rows")]
    assert len(at.expander) == 0


def test_week_list_empty_selection_shows_the_info_message():
    at = weeklist([])
    assert values(at, "info") == [tr("de", "dashboard.chart.no_dated_rows")]
    assert len(at.dataframe) == 0


def test_week_list_one_collapsed_expander_per_week_in_date_order():
    at = weeklist([gamma(), alpha(), beta(startzeit="12:00", endzeit="13:00")])
    assert [e.label for e in at.expander] == [
        tr("de", "dashboard.week_list.header", label="KW 9 (01.03. - 07.03.)", count=2),
        tr("de", "dashboard.week_list.header", label="KW 10 (08.03. - 14.03.)", count=1),
    ]
    assert [e.proto.expanded for e in at.expander] == [False, False]


def test_week_list_week_with_conflict_day_is_expanded_and_labelled():
    at = weeklist([alpha(), beta(), gamma()], conflict_dates={date(2027, 3, 1)})
    first, second = at.expander
    assert first.label == tr("de", "dashboard.week_list.header_conflict", label="KW 9 (01.03. - 07.03.)", count=2, conflicts=1)
    assert first.proto.expanded is True
    assert second.label == tr("de", "dashboard.week_list.header", label="KW 10 (08.03. - 14.03.)", count=1)
    assert second.proto.expanded is False


def test_week_list_conflict_count_is_number_of_days_not_sessions():
    mods = [alpha(), beta(), alpha(datum=date(2027, 3, 2), wochentag="dienstag")]
    at = weeklist(mods, conflict_dates={date(2027, 3, 1), date(2027, 3, 2)})
    assert at.expander[0].label.endswith("2 Konflikt(e)")
    assert "3 Termine" in at.expander[0].label


def test_week_list_conflict_dates_outside_the_selection_do_not_mark_anything():
    at = weeklist([alpha()], conflict_dates={date(2030, 1, 1)})
    assert at.expander[0].proto.expanded is False
    assert "Konflikt(e)" not in at.expander[0].label


def test_week_list_table_rows_sorted_by_start_time_with_conflict_marker():
    at = weeklist([beta(), alpha()], conflict_dates={date(2027, 3, 1)})
    df = at.expander[0].dataframe[0].value
    assert list(df[tr("de", "col.start")]) == ["08:15", "09:00"]
    assert list(df[tr("de", "col.end")]) == ["10:00", "11:00"]
    assert list(df[tr("de", "col.conflict")]) == [tr("de", "dashboard.week_list.conflict_marker")] * 2
    assert list(df[tr("de", "col.module")]) == ["A1 / A1-1 - Alpha Kurs", "B1 / B1-1 - Beta Kurs"]
    assert list(df[tr("de", "col.weekday")]) == [tr("de", "weekday.montag")] * 2


def test_week_list_marker_empty_for_non_conflict_days():
    at = weeklist([alpha(), gamma()], conflict_dates={date(2027, 3, 1)})
    first = at.expander[0].dataframe[0].value
    second = at.expander[1].dataframe[0].value
    assert list(first[tr("de", "col.conflict")]) == [tr("de", "dashboard.week_list.conflict_marker")]
    assert list(second[tr("de", "col.conflict")]) == [""]


def test_week_list_exam_column_says_yes_or_no():
    at = weeklist([alpha(), exam(datum=date(2027, 3, 1), startzeit="12:00", endzeit="13:00")])
    df = at.expander[0].dataframe[0].value
    assert list(df[tr("de", "col.exam")]) == [tr("de", "guided.no"), tr("de", "guided.yes")]


def test_week_list_undated_rows_are_skipped():
    at = weeklist([alpha(), alpha(datum=None, startzeit="14:00", endzeit="15:00")])
    assert len(at.expander) == 1
    assert len(at.expander[0].dataframe[0].value) == 1


def test_week_list_weeks_across_the_year_boundary_stay_chronological():
    mods = [
        alpha(datum=date(2027, 1, 5), wochentag="dienstag"),
        alpha(datum=date(2026, 12, 29), wochentag="dienstag"),
        alpha(datum=date(2026, 12, 15), wochentag="dienstag"),
    ]
    at = weeklist(mods)
    assert [e.label.split(" · ")[0] for e in at.expander] == [
        "KW 51 (14.12. - 20.12.)",
        "KW 53 (28.12. - 03.01.)",
        "KW 1 (04.01. - 10.01.)",
    ]


def test_week_list_date_cells_are_real_dates():
    at = weeklist([alpha()])
    df = at.expander[0].dataframe[0].value
    assert df.iloc[0][tr("de", "col.date")] == date(2027, 3, 1)


@pytest.mark.parametrize("lang", LANGS)
def test_week_list_texts_follow_the_language(lang):
    at = weeklist([alpha(), beta()], conflict_dates={date(2027, 3, 1)}, lang=lang)
    assert at.expander[0].label == tr(lang, "dashboard.week_list.header_conflict",
                                      label="KW 9 (01.03. - 07.03.)", count=2, conflicts=1)
    df = at.expander[0].dataframe[0].value
    assert tr(lang, "col.conflict") in df.columns
    assert list(df[tr(lang, "col.conflict")]) == [tr(lang, "dashboard.week_list.conflict_marker")] * 2


@pytest.mark.parametrize("lang", LANGS)
def test_week_list_info_text_follows_the_language(lang):
    assert values(weeklist([], lang=lang), "info") == [tr(lang, "dashboard.chart.no_dated_rows")]


def test_week_list_does_not_mutate_inputs():
    mods = [alpha(), beta()]
    snapshot = [m.model_dump() for m in mods]
    weeklist(mods, conflict_dates={date(2027, 3, 1)})
    assert [m.model_dump() for m in mods] == snapshot


# ---------------------------------------------------------------------------
# render_dashboard: empty selection
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("lang", LANGS)
def test_dashboard_empty_selection_shows_subheader_and_hint_only(lang):
    at = dash([], lang=lang)
    assert values(at, "subheader") == [tr(lang, "dashboard.subheader")]
    assert values(at, "info") == [tr(lang, "dashboard.no_modules")]
    assert len(at.metric) == 0
    assert len(at.dataframe) == 0
    assert len(charts(at)) == 0
    assert values(at, "caption") == []


# ---------------------------------------------------------------------------
# render_dashboard: key figures
# ---------------------------------------------------------------------------


def test_dashboard_metrics_for_a_scenario_with_conflict_and_exam():
    at = dash(scenario_with_conflict(), lang="en")
    assert metrics(at) == {
        tr("en", "dashboard.metric.base_courses"): "3",
        tr("en", "dashboard.metric.rows"): "4",
        tr("en", "dashboard.metric.exams"): "1",
        tr("en", "dashboard.metric.conflict_pairs"): "1",
    }


def test_dashboard_metric_order_is_courses_rows_exams_conflicts():
    at = dash(scenario_with_conflict(), lang="de")
    assert [m.label for m in at.metric] == [
        tr("de", "dashboard.metric.base_courses"),
        tr("de", "dashboard.metric.rows"),
        tr("de", "dashboard.metric.exams"),
        tr("de", "dashboard.metric.conflict_pairs"),
    ]


def test_dashboard_base_courses_counts_distinct_group_titles_not_rows():
    mods = [alpha(), alpha(datum=date(2027, 3, 8)), alpha(datum=date(2027, 3, 15)), gamma()]
    m = metrics(dash(mods, lang="de"))
    assert m[tr("de", "dashboard.metric.base_courses")] == "2"
    assert m[tr("de", "dashboard.metric.rows")] == "4"


def test_dashboard_without_conflict_says_so_with_a_success_message():
    at = dash([alpha(), gamma()], lang="de")
    assert metrics(at)[tr("de", "dashboard.metric.conflict_pairs")] == "0"
    assert tr("de", "conflicts.none") in values(at, "success")
    assert values(at, "warning") == []


def test_dashboard_with_conflict_warns_with_the_pair_count_and_no_success_message():
    at = dash([alpha(), beta(), gamma()], lang="de")
    assert values(at, "warning") == [tr("de", "dashboard.glance.conflicts", count=1)]
    assert tr("de", "conflicts.none") not in values(at, "success")


def test_dashboard_conflict_metric_equals_scheduler_pair_count():
    mods = [alpha(), beta(), beta(modulname="Delta Kurs", modul_nr="D1", kurs_nr="D1-1"), gamma()]
    expected = len(find_time_conflicts(mods))
    assert expected == 3
    assert metrics(dash(mods))[tr("de", "dashboard.metric.conflict_pairs")] == str(expected)
    assert values(dash(mods), "warning") == [tr("de", "dashboard.glance.conflicts", count=expected)]


def test_dashboard_workload_caption_for_dated_weeks():
    # weeks: KW 9 = 105 + 120 min, KW 10 = 120, KW 22 = 120 -> mean 155 min = 2.6 h = 3.4 lessons
    at = dash(scenario_with_conflict(), lang="en")
    assert tr("en", "dashboard.glance.workload", hours=2.6, lessons=3.4, weeks=3) in values(at, "caption")


def test_dashboard_workload_caption_single_dated_week():
    # two 90 minute sessions in one week -> 3.0 h = 4.0 lessons over 1 week
    mods = [alpha(startzeit="08:00", endzeit="09:30"), gamma(datum=date(2027, 3, 3), wochentag="mittwoch",
                                                              startzeit="10:00", endzeit="11:30")]
    at = dash(mods, lang="en")
    assert tr("en", "dashboard.glance.workload", hours=3.0, lessons=4.0, weeks=1) in values(at, "caption")


def test_dashboard_workload_caption_undated_rows_repeat_every_week():
    mods = [alpha(datum=None, startzeit="08:00", endzeit="10:00")]
    at = dash(mods, lang="en")
    assert tr("en", "dashboard.glance.workload", hours=2.0, lessons=2.7, weeks=0) in values(at, "caption")


def test_dashboard_workload_caption_mixes_undated_and_dated_rows():
    # 120 min recurring + a dated 60 min week -> 180 min = 3.0 h = 4.0 lessons, 1 observed week
    mods = [alpha(datum=None, startzeit="08:00", endzeit="10:00"), gamma(startzeit="13:00", endzeit="14:00")]
    at = dash(mods, lang="en")
    assert tr("en", "dashboard.glance.workload", hours=3.0, lessons=4.0, weeks=1) in values(at, "caption")


def test_dashboard_intro_caption_is_shown():
    at = dash([alpha()], lang="de")
    assert tr("de", "dashboard.caption") in values(at, "caption")


@pytest.mark.parametrize("lang", LANGS)
def test_dashboard_all_texts_follow_the_language(lang):
    at = dash(scenario_with_conflict(), lang=lang)
    assert values(at, "subheader") == [tr(lang, "dashboard.subheader")]
    assert metrics(at) == {
        tr(lang, "dashboard.metric.base_courses"): "3",
        tr(lang, "dashboard.metric.rows"): "4",
        tr(lang, "dashboard.metric.exams"): "1",
        tr(lang, "dashboard.metric.conflict_pairs"): "1",
    }
    assert values(at, "warning") == [tr(lang, "dashboard.glance.conflicts", count=1)]
    assert tr(lang, "dashboard.glance.workload", hours=2.6, lessons=3.4, weeks=3) in values(at, "caption")
    assert has_card(at, tr(lang, "dashboard.section.glance"))
    assert has_card(at, tr(lang, "dashboard.section.attendance"))
    assert has_card(at, tr(lang, "dashboard.section.exams"))
    assert has_card(at, tr(lang, "dashboard.section.visuals"))


def test_dashboard_unknown_language_falls_back_to_german():
    at = dash([alpha()], lang="xx")
    assert values(at, "subheader") == [tr("de", "dashboard.subheader")]


def test_dashboard_is_idempotent_across_reruns():
    at = dash(scenario_with_conflict(), lang="en")
    first = (metrics(at), values(at, "caption"), values(at, "warning"), values(at, "markdown"))
    at.run()
    assert not at.exception
    assert (metrics(at), values(at, "caption"), values(at, "warning"), values(at, "markdown")) == first


def test_dashboard_does_not_mutate_modules_or_unrelated_session_state():
    mods = scenario_with_conflict()
    snapshot = [m.model_dump() for m in mods]
    at = dash(mods, lang="en", state={"sentinel": [1, 2, 3], "selected_module_keys": ["A1"]})
    assert [m.model_dump() for m in mods] == snapshot
    assert at.session_state["sentinel"] == [1, 2, 3]
    assert at.session_state["selected_module_keys"] == ["A1"]


# ---------------------------------------------------------------------------
# render_dashboard: Zusatzmodule (second upload) metric and critical first sessions
# ---------------------------------------------------------------------------


def bachelor(**kw) -> ZHAWModule:
    """A Bachelor Zusatzmodul session overlapping alpha on 1 March (first session of its course)."""
    base = dict(
        modulname="Basiskurs", modul_nr="BSC1", kurs_nr="BSC1-1", ist_zusatzmodul=True,
        startzeit="09:00", endzeit="10:30",
    )
    base.update(kw)
    return mk(**base)


def test_dashboard_has_no_zusatz_metric_without_second_upload():
    at = dash([alpha(), bachelor()], lang="de")
    assert len(at.metric) == 4
    assert tr("de", "dashboard.metric.zusatzmodule") not in metrics(at)


def test_dashboard_zusatz_metric_counts_selected_zusatz_rows():
    mods = [alpha(), bachelor(), bachelor(datum=date(2027, 3, 8), startzeit="09:00", endzeit="10:00")]
    at = dash(mods, lang="de", state={"processed_modules_zusatz": [bachelor()]})
    m = metrics(at)
    assert len(at.metric) == 5
    assert at.metric[4].label == tr("de", "dashboard.metric.zusatzmodule")
    assert m[tr("de", "dashboard.metric.zusatzmodule")] == "2"
    assert m[tr("de", "dashboard.metric.rows")] == "3"


def test_dashboard_metric_row_has_exactly_one_column_per_tile():
    without = dash([alpha(), bachelor()], lang="de")
    assert len(without.columns) == 4
    assert [len(col.children) for col in without.columns] == [1, 1, 1, 1]
    # left to right: base courses, rows, exams, conflict pairs
    assert [col.children[0].label for col in without.columns] == [
        tr("de", "dashboard.metric.base_courses"),
        tr("de", "dashboard.metric.rows"),
        tr("de", "dashboard.metric.exams"),
        tr("de", "dashboard.metric.conflict_pairs"),
    ]
    with_upload = dash([alpha(), bachelor()], lang="de", state={"processed_modules_zusatz": [bachelor()]})
    assert len(with_upload.columns) == 5
    assert [len(col.children) for col in with_upload.columns] == [1, 1, 1, 1, 1]
    assert with_upload.columns[4].children[0].label == tr("de", "dashboard.metric.zusatzmodule")


def test_dashboard_zusatz_metric_is_zero_when_upload_exists_but_nothing_selected():
    at = dash([alpha()], lang="de", state={"processed_modules_zusatz": [bachelor()]})
    assert metrics(at)[tr("de", "dashboard.metric.zusatzmodule")] == "0"


def test_dashboard_no_passerelle_card_without_second_upload():
    at = dash([alpha(), bachelor()], lang="de")
    assert not has_card(at, tr("de", "dashboard.section.passerelle_critical"))
    assert values(at, "error") == []


def test_dashboard_passerelle_card_reports_critical_first_session_conflict():
    at = dash([alpha(), bachelor()], lang="en", state={"processed_modules_zusatz": [bachelor()]})
    assert has_card(at, tr("en", "dashboard.section.passerelle_critical"))
    assert values(at, "error") == [tr("en", "dashboard.passerelle_critical.found", count=1)]
    assert tr("en", "dashboard.passerelle_critical.see_conflicts_tab") in values(at, "caption")
    assert tr("en", "dashboard.passerelle_critical.none") not in values(at, "success")


def test_dashboard_passerelle_card_without_clash_shows_success():
    at = dash([alpha(), bachelor(datum=date(2027, 3, 2), wochentag="dienstag")], lang="en",
              state={"processed_modules_zusatz": [bachelor()]})
    assert values(at, "error") == []
    assert tr("en", "dashboard.passerelle_critical.none") in values(at, "success")
    assert tr("en", "dashboard.passerelle_critical.see_conflicts_tab") not in values(at, "caption")


def test_dashboard_passerelle_clash_in_a_later_session_is_not_critical():
    # both courses have three sessions; only their third session (no longer protected) collides
    earlier_alpha = [alpha(datum=date(2027, 2, 15)), alpha(datum=date(2027, 2, 22))]
    course = [
        bachelor(datum=date(2027, 2, 16), wochentag="dienstag"),
        bachelor(datum=date(2027, 2, 23), wochentag="dienstag"),
        bachelor(datum=date(2027, 3, 1)),
    ]
    at = dash(earlier_alpha + [alpha()] + course, lang="en", state={"processed_modules_zusatz": [bachelor()]})
    assert values(at, "error") == []
    assert tr("en", "dashboard.passerelle_critical.none") in values(at, "success")
    # still an ordinary conflict in the overview
    assert metrics(at)[tr("en", "dashboard.metric.conflict_pairs")] == "1"


def test_dashboard_passerelle_card_has_why_expander_with_explanation_and_tips():
    at = dash([alpha(), bachelor()], lang="en", state={"processed_modules_zusatz": [bachelor()]})
    labels = [e.label for e in at.expander]
    assert tr("en", "passerelle_critical.why_expander_title") in labels
    expander = at.expander[labels.index(tr("en", "passerelle_critical.why_expander_title"))]
    assert [m.value for m in expander.markdown] == [
        tr("en", "passerelle_critical.why_body"),
        tr("en", "passerelle_critical.tips_body"),
    ]
    assert expander.proto.expanded is False


@pytest.mark.parametrize("lang", LANGS)
def test_dashboard_passerelle_texts_follow_the_language(lang):
    at = dash([alpha(), bachelor()], lang=lang, state={"processed_modules_zusatz": [bachelor()]})
    assert values(at, "error") == [tr(lang, "dashboard.passerelle_critical.found", count=1)]
    assert tr(lang, "dashboard.passerelle_critical.caption") in values(at, "caption")


# ---------------------------------------------------------------------------
# render_dashboard: absence rules
# ---------------------------------------------------------------------------


def test_dashboard_without_absence_rules_has_no_absence_card():
    at = dash(scenario_with_conflict(), lang="de")
    assert not has_card(at, tr("de", "dashboard.section.absence"))
    assert tr("de", "dashboard.absence.active") not in values(at, "caption")


def test_dashboard_period_rule_without_dates_is_not_active():
    at = dash([alpha()], lang="de", state={"absence_period_enabled": True})
    assert not has_card(at, tr("de", "dashboard.section.absence"))


def test_dashboard_disabled_rule_values_are_ignored():
    state = {"absence_period_enabled": False, "absence_period_start": date(2027, 3, 1), "absence_period_end": date(2027, 3, 5)}
    assert not has_card(dash([alpha()], lang="de", state=state), tr("de", "dashboard.section.absence"))


def test_dashboard_period_rule_hits_are_listed_with_count_and_reason():
    state = {
        "absence_period_enabled": True,
        "absence_period_start": date(2027, 3, 1),
        "absence_period_end": date(2027, 3, 5),
    }
    at = dash(scenario_with_conflict(), lang="en", state=state)
    assert has_card(at, tr("en", "dashboard.section.absence"))
    assert tr("en", "dashboard.absence.active") in values(at, "caption")
    assert "- " + tr("en", "dashboard.absence.period", start="01.03.2027", end="05.03.2027") in values(at, "markdown")
    assert values(at, "warning") == [
        tr("en", "dashboard.glance.conflicts", count=1),
        tr("en", "dashboard.absence.current_selection_conflicts", count=2),
    ]
    table = frame_with_column(at, tr("en", "col.reason"))
    assert len(table) == 2
    assert set(table[tr("en", "col.reason")]) == {tr("en", "absence.reason.period")}
    assert set(table[tr("en", "col.module")]) == {"A1 / A1-1 - Alpha Kurs", "B1 / B1-1 - Beta Kurs"}
    assert tr("en", "dashboard.absence.see_conflicts_tab") in values(at, "caption")


def test_dashboard_period_rule_without_hit_says_so():
    state = {
        "absence_period_enabled": True,
        "absence_period_start": date(2027, 4, 1),
        "absence_period_end": date(2027, 4, 5),
    }
    at = dash([alpha(), gamma()], lang="en", state=state)
    assert tr("en", "dashboard.absence.current_selection_none") in values(at, "success")
    assert tr("en", "dashboard.absence.active") in values(at, "caption")
    with pytest.raises(AssertionError):
        frame_with_column(at, tr("en", "col.reason"))


def test_dashboard_period_bounds_are_inclusive():
    state = {
        "absence_period_enabled": True,
        "absence_period_start": date(2027, 3, 9),
        "absence_period_end": date(2027, 3, 9),
    }
    at = dash([alpha(), gamma()], lang="en", state=state)
    table = frame_with_column(at, tr("en", "col.reason"))
    assert list(table[tr("en", "col.module")]) == ["C1 / C1-1 - Gamma Kurs"]


def test_dashboard_single_dates_rule_lists_dates_and_hits():
    state = {"absence_dates_enabled": True, "absence_dates_values": [date(2027, 3, 9), date(2027, 3, 1)]}
    at = dash([alpha(), gamma()], lang="en", state=state)
    assert "- " + tr("en", "dashboard.absence.dates", dates="01.03.2027, 09.03.2027") in values(at, "markdown")
    table = frame_with_column(at, tr("en", "col.reason"))
    assert set(table[tr("en", "col.reason")]) == {tr("en", "absence.reason.date")}
    assert len(table) == 2


def test_dashboard_single_dates_rule_shortens_after_five_dates():
    days = [date(2027, 4, d) for d in range(1, 8)]
    at = dash([alpha()], lang="en", state={"absence_dates_enabled": True, "absence_dates_values": days})
    expected = "01.04.2027, 02.04.2027, 03.04.2027, 04.04.2027, 05.04.2027 ..."
    assert "- " + tr("en", "dashboard.absence.dates", dates=expected) in values(at, "markdown")


def test_dashboard_blocked_day_afternoon_does_not_hit_morning_sessions():
    state = {
        "absence_blocked_enabled": True,
        "absence_blocked_days_values": ["montag"],
        "absence_blocked_day_halfdays": {"montag": tr("en", "guided.afternoon")},
    }
    at = dash([alpha(), beta()], lang="en", state=state)
    day_rule = tr("en", "dashboard.absence.blocked_days", days=f"{tr('en', 'weekday.montag')} ({tr('en', 'guided.afternoon')})")
    assert "- " + day_rule in values(at, "markdown")
    assert tr("en", "dashboard.absence.current_selection_none") in values(at, "success")


def test_dashboard_blocked_day_full_day_hits_every_session_of_that_weekday():
    state = {
        "absence_blocked_enabled": True,
        "absence_blocked_days_values": ["montag"],
        "absence_blocked_day_halfdays": {"montag": tr("en", "guided.full_day")},
    }
    at = dash([alpha(), beta(), gamma()], lang="en", state=state)
    table = frame_with_column(at, tr("en", "col.reason"))
    assert len(table) == 2
    reason = tr("en", "absence.reason.weekday_halfday", halfday=tr("en", "guided.full_day"))
    assert set(table[tr("en", "col.reason")]) == {reason}


def test_dashboard_blocked_day_morning_hits_only_morning_sessions():
    state = {
        "absence_blocked_enabled": True,
        "absence_blocked_days_values": ["dienstag"],
        "absence_blocked_day_halfdays": {"dienstag": tr("en", "guided.morning")},
    }
    afternoon_tuesday = gamma()  # 13:00
    morning_tuesday = gamma(startzeit="09:00", endzeit="10:00", modul_nr="M2", kurs_nr="M2-1", modulname="Morgen Kurs")
    at = dash([afternoon_tuesday, morning_tuesday], lang="en", state=state)
    table = frame_with_column(at, tr("en", "col.reason"))
    assert list(table[tr("en", "col.module")]) == ["M2 / M2-1 - Morgen Kurs"]


def test_dashboard_blocked_days_accept_translated_labels_in_the_stored_values():
    state = {
        "absence_blocked_enabled": True,
        "absence_blocked_days_values": [tr("fr", "weekday.montag")],  # "Lundi"
        "absence_blocked_day_halfdays": {"montag": tr("fr", "guided.full_day")},
    }
    at = dash([alpha()], lang="fr", state=state)
    assert tr("fr", "dashboard.absence.current_selection_conflicts", count=1) in values(at, "warning")


def test_dashboard_blocked_days_rule_lists_days_in_weekday_order_with_their_halfday():
    state = {
        "absence_blocked_enabled": True,
        "absence_blocked_days_values": ["freitag", "montag"],
        "absence_blocked_day_halfdays": {"freitag": tr("en", "guided.morning")},
    }
    at = dash([alpha()], lang="en", state=state)
    days = f"{tr('en', 'weekday.montag')} ({tr('en', 'guided.full_day')}), {tr('en', 'weekday.freitag')} ({tr('en', 'guided.morning')})"
    assert "- " + tr("en", "dashboard.absence.blocked_days", days=days) in values(at, "markdown")


def test_dashboard_several_absence_rules_are_listed_each_on_its_own_line():
    state = {
        "absence_period_enabled": True,
        "absence_period_start": date(2027, 3, 8),
        "absence_period_end": date(2027, 3, 12),
        "absence_dates_enabled": True,
        "absence_dates_values": [date(2027, 3, 1)],
    }
    at = dash([alpha(), gamma()], lang="en", state=state)
    bullets = [v for v in values(at, "markdown") if v.startswith("- ")]
    assert bullets == [
        "- " + tr("en", "dashboard.absence.period", start="08.03.2027", end="12.03.2027"),
        "- " + tr("en", "dashboard.absence.dates", dates="01.03.2027"),
    ]
    table = frame_with_column(at, tr("en", "col.reason"))
    assert len(table) == 2


def test_dashboard_row_hit_by_two_rules_shows_both_reasons_but_counts_once():
    state = {
        "absence_period_enabled": True,
        "absence_period_start": date(2027, 3, 1),
        "absence_period_end": date(2027, 3, 1),
        "absence_dates_enabled": True,
        "absence_dates_values": [date(2027, 3, 1)],
    }
    at = dash([alpha()], lang="en", state=state)
    table = frame_with_column(at, tr("en", "col.reason"))
    assert len(table) == 1
    assert table.iloc[0][tr("en", "col.reason")] == f"{tr('en', 'absence.reason.period')}, {tr('en', 'absence.reason.date')}"
    assert tr("en", "dashboard.absence.current_selection_conflicts", count=1) in values(at, "warning")


def test_dashboard_absence_rule_changes_attendance_table():
    mods = [alpha(), alpha(datum=date(2027, 3, 8)), alpha(datum=date(2027, 3, 15)), alpha(datum=date(2027, 3, 22))]
    state = {"absence_dates_enabled": True, "absence_dates_values": [date(2027, 3, 1), date(2027, 3, 8), date(2027, 3, 15)]}
    table = frame_with_column(dash(mods, lang="en", state=state), tr("en", "col.attendable_pct"))
    assert list(table[tr("en", "col.attendable_pct")]) == [25.0]
    assert list(table[tr("en", "col.attendance_status")]) == [tr("en", "attendance.status.critical")]


@pytest.mark.parametrize("lang", LANGS)
def test_dashboard_absence_texts_follow_the_language(lang):
    state = {
        "absence_period_enabled": True,
        "absence_period_start": date(2027, 3, 1),
        "absence_period_end": date(2027, 3, 5),
    }
    at = dash([alpha()], lang=lang, state=state)
    assert has_card(at, tr(lang, "dashboard.section.absence"))
    assert tr(lang, "dashboard.absence.active") in values(at, "caption")
    assert tr(lang, "dashboard.absence.current_selection_conflicts", count=1) in values(at, "warning")
    table = frame_with_column(at, tr(lang, "col.reason"))
    assert list(table[tr(lang, "col.reason")]) == [tr(lang, "absence.reason.period")]


# ---------------------------------------------------------------------------
# render_dashboard: attendance traffic light
# ---------------------------------------------------------------------------


def test_dashboard_attendance_table_percentages_and_order():
    at = dash(scenario_with_conflict(), lang="en")
    table = frame_with_column(at, tr("en", "col.attendable_pct"))
    assert list(table[tr("en", "col.base_course")]) == ["A1", "B1", "C1"]
    assert list(table[tr("en", "col.attendable_pct")]) == [0.0, 50.0, 100.0]
    assert list(table[tr("en", "col.rows")]) == [1, 2, 1]
    assert list(table[tr("en", "col.attendance_status")]) == [
        tr("en", "attendance.status.critical"),
        tr("en", "attendance.status.critical"),
        tr("en", "attendance.status.ok"),
    ]


def test_dashboard_attendance_without_known_requirement_has_blank_requirement_column():
    table = frame_with_column(dash([alpha(), gamma()], lang="en"), tr("en", "col.attendable_pct"))
    assert list(table[tr("en", "col.attendance_req_pct")]) == ["", ""]


def test_dashboard_attendance_uses_the_stated_requirement_when_the_source_has_it():
    mods = [
        alpha(anwesenheitspflicht_prozent=80),
        alpha(datum=date(2027, 3, 8), anwesenheitspflicht_prozent=80),
        alpha(datum=date(2027, 3, 15), anwesenheitspflicht_prozent=80),
        beta(datum=date(2027, 3, 15)),  # clashes with the third alpha session -> 2 of 3 attendable
    ]
    table = frame_with_column(dash(mods, lang="en"), tr("en", "col.attendable_pct"))
    row = table[table[tr("en", "col.base_course")] == "A1"].iloc[0]
    assert row[tr("en", "col.attendance_req_pct")] == "80"
    assert row[tr("en", "col.attendable_pct")] == 66.7
    assert row[tr("en", "col.attendance_status")] == tr("en", "attendance.status.critical")


def test_dashboard_attendance_warning_band_between_fifty_and_eighty_percent():
    mods = [alpha(datum=date(2027, 3, 1) + pd.Timedelta(days=7 * i).to_pytimedelta()) for i in range(4)]
    mods.append(beta(datum=date(2027, 3, 1)))  # clashes with the first alpha session only
    table = frame_with_column(dash(mods, lang="en"), tr("en", "col.attendable_pct"))
    row = table[table[tr("en", "col.base_course")] == "A1"].iloc[0]
    assert row[tr("en", "col.attendable_pct")] == 75.0
    assert row[tr("en", "col.attendance_status")] == tr("en", "attendance.status.warning")


def test_dashboard_attendance_card_has_short_caption_and_help_popover():
    at = dash([alpha()], lang="en")
    assert tr("en", "dashboard.attendance.short") in values(at, "caption")
    assert len(at.get("popover")) == 1
    assert tr("en", "dashboard.attendance.caption") in values(at, "markdown")


def test_dashboard_attendance_empty_frame_shows_info_instead_of_table():
    """_attendance_status_dataframe never returns an empty frame for a non-empty selection, so force it."""
    extra = "tab_dashboard._attendance_status_dataframe = lambda modules, settings: pd.DataFrame()"
    at = dash([alpha()], lang="de", extra=extra)
    assert values(at, "info") == [tr("de", "dashboard.attendance.none")]
    assert len([e for e in at.dataframe if tr("de", "col.attendable_pct") in e.value.columns]) == 0


@pytest.mark.parametrize("lang", LANGS)
def test_dashboard_attendance_status_text_follows_the_language(lang):
    table = frame_with_column(dash([alpha()], lang=lang), tr(lang, "col.attendable_pct"))
    assert list(table[tr(lang, "col.attendance_status")]) == [tr(lang, "attendance.status.ok")]


# ---------------------------------------------------------------------------
# render_dashboard: exams card
# ---------------------------------------------------------------------------


def test_dashboard_without_exam_has_no_exam_card():
    at = dash([alpha(), gamma()], lang="en")
    assert not has_card(at, tr("en", "dashboard.section.exams"))
    assert metrics(at)[tr("en", "dashboard.metric.exams")] == "0"


def test_dashboard_exam_card_shows_the_feasibility_table():
    at = dash([alpha(), exam()], lang="en")
    assert has_card(at, tr("en", "dashboard.section.exams"))
    table = frame_with_column(at, tr("en", "col.exam_name"))
    assert list(table[tr("en", "col.exam_name")]) == ["B1 / B1-1 - Beta Klausur"]
    assert list(table[tr("en", "col.date")]) == ["2027-06-01"]
    assert list(table[tr("en", "col.time")]) == ["09:00 - 11:00"]
    assert list(table[tr("en", "col.status")]) == [tr("en", "exam.status_ok")]


def test_dashboard_exam_card_flags_a_clash_and_an_unknown_date():
    clash = exam(modulname="Alpha Klausur", modul_nr="A1", kurs_nr="A1-1", datum=date(2027, 3, 1),
                 startzeit="09:00", endzeit="09:30")
    unknown = exam(modulname="Gamma Klausur", modul_nr="C1", kurs_nr="C1-1", datum=None)
    at = dash([alpha(), clash, unknown], lang="en")
    table = frame_with_column(at, tr("en", "col.exam_name"))
    assert list(table[tr("en", "col.status")]) == [tr("en", "exam.status_conflict"), tr("en", "exam.status_unknown")]
    assert list(table[tr("en", "col.conflicts")]) == [1, 0]
    assert pd.isna(table.iloc[1][tr("en", "col.date")])  # None (pandas 2) or NaN (pandas 3): an empty cell


def test_dashboard_exam_card_is_the_only_table_with_exam_columns():
    at = dash(scenario_with_conflict(), lang="en")
    exam_tables = [e for e in at.dataframe if tr("en", "col.exam_name") in e.value.columns]
    assert len(exam_tables) == 1


@pytest.mark.parametrize("lang", LANGS)
def test_dashboard_exam_card_status_follows_the_language(lang):
    at = dash([alpha(), exam(datum=None)], lang=lang)
    table = frame_with_column(at, tr(lang, "col.exam_name"))
    assert list(table[tr(lang, "col.status")]) == [tr(lang, "exam.status_unknown")]


# ---------------------------------------------------------------------------
# render_dashboard: charts
# ---------------------------------------------------------------------------


def test_dashboard_renders_weekday_and_semester_chart_with_headlines():
    at = dash(scenario_with_conflict(), lang="en")
    assert len(charts(at)) == 2
    markdown = values(at, "markdown")
    assert tr("en", "dashboard.chart.weekday_headline", day=tr("en", "weekday.montag"), count=2) in markdown
    assert tr("en", "dashboard.chart.semester_headline", label="KW 9 (01.03. - 07.03.)", count=2) in markdown
    assert tr("en", "dashboard.chart.weekday_caption") in values(at, "caption")
    assert tr("en", "dashboard.chart.semester_caption") in values(at, "caption")


def test_dashboard_weekday_headline_names_busiest_weekday_with_count():
    mods = [gamma(), gamma(datum=date(2027, 3, 16)), gamma(datum=date(2027, 3, 23)), alpha()]
    at = dash(mods, lang="de")
    assert tr("de", "dashboard.chart.weekday_headline", day=tr("de", "weekday.dienstag"), count=3) in values(at, "markdown")


def test_dashboard_semester_view_defaults_to_heatmap_and_offers_both_views():
    at = dash([alpha()], lang="en")
    radio = at.radio(key="dash_semester_view")
    assert radio.options == [tr("en", "chart.view_mode_heatmap"), tr("en", "chart.view_mode_list")]
    assert radio.value == tr("en", "chart.view_mode_heatmap")
    assert radio.label == tr("en", "dashboard.semester_view_label")
    assert len(at.expander) == 0


def test_dashboard_list_view_shows_week_expanders_instead_of_the_heatmap():
    at = dash(scenario_with_conflict(), lang="en")
    at.radio(key="dash_semester_view").set_value(tr("en", "chart.view_mode_list")).run()
    assert not at.exception
    assert len(charts(at)) == 1  # only the weekday bar chart remains
    assert [e.label for e in at.expander] == [
        tr("en", "dashboard.week_list.header_conflict", label="KW 9 (01.03. - 07.03.)", count=2, conflicts=1),
        tr("en", "dashboard.week_list.header", label="KW 10 (08.03. - 14.03.)", count=1),
        tr("en", "dashboard.week_list.header", label="KW 22 (31.05. - 06.06.)", count=1),
    ]
    assert [e.proto.expanded for e in at.expander] == [True, False, False]


def test_dashboard_list_view_marks_the_clash_day_in_the_week_table():
    at = dash(scenario_with_conflict(), lang="en")
    at.radio(key="dash_semester_view").set_value(tr("en", "chart.view_mode_list")).run()
    df = at.expander[0].dataframe[0].value
    assert list(df[tr("en", "col.conflict")]) == [tr("en", "dashboard.week_list.conflict_marker")] * 2


def test_dashboard_switching_back_to_heatmap_restores_the_chart():
    at = dash([alpha()], lang="en")
    at.radio(key="dash_semester_view").set_value(tr("en", "chart.view_mode_list")).run()
    at.radio(key="dash_semester_view").set_value(tr("en", "chart.view_mode_heatmap")).run()
    assert len(charts(at)) == 2
    assert len(at.expander) == 0


def test_dashboard_list_view_without_dated_rows_shows_info():
    at = dash([alpha(datum=None)], lang="en", state={"dash_semester_view": tr("en", "chart.view_mode_list")})
    assert tr("en", "dashboard.chart.no_dated_rows") in values(at, "info")
    assert len(at.expander) == 0


def test_dashboard_heatmap_without_dated_rows_shows_info_instead_of_chart():
    at = dash([alpha(datum=None)], lang="de")
    assert tr("de", "dashboard.chart.no_dated_rows") in values(at, "info")
    assert len(charts(at)) == 1  # weekday chart only


def test_dashboard_without_dated_rows_semester_title_falls_back_to_the_static_label():
    at = dash([alpha(datum=None)], lang="de")
    markdown = values(at, "markdown")
    assert tr("de", "dashboard.section.semester_timeline") in markdown
    assert not any("dichteste Woche" in v for v in markdown)


def test_dashboard_missing_weekday_chart_shows_no_data_info():
    extra = "tab_dashboard._weekday_bar_figure = lambda modules, color_sequence=None: None"
    at = dash([alpha()], lang="de", extra=extra)
    assert tr("de", "dashboard.chart.no_data") in values(at, "info")
    assert len(charts(at)) == 1  # the semester heatmap is still drawn


def test_dashboard_week_list_gets_conflict_days_of_the_selection():
    at = dash([alpha(), beta(), gamma()], lang="de", state={"dash_semester_view": tr("de", "chart.view_mode_list")})
    labels = [e.label for e in at.expander]
    assert labels[0].endswith(tr("de", "dashboard.week_list.header_conflict", label="", count=2, conflicts=1).split(" · ", 1)[1])
    assert at.expander[0].proto.expanded is True and at.expander[1].proto.expanded is False


# ---------------------------------------------------------------------------
# render_dashboard: note about undecided groups
# ---------------------------------------------------------------------------


def group_rows() -> list[ZHAWModule]:
    return [
        mk(modulname=f"A11-4 Coaching - Gruppe {g}", modul_nr="A11", kurs_nr="A11-4",
           datum=date(2027, 3, 2), wochentag="dienstag", startzeit=f"{8 + i}:15", endzeit=f"{9 + i}:00")
        for i, g in enumerate("AB")
    ]


def test_dashboard_notes_courses_whose_group_is_still_undecided():
    rows = group_rows()
    at = dash(rows, lang="en", state={"processed_modules": rows})
    assert tr("en", "conflicts.groups_undecided_note", courses="A11-4") in values(at, "caption")


def test_dashboard_no_undecided_note_once_a_group_is_chosen():
    rows = group_rows()
    at = dash(rows[:1], lang="en", state={"processed_modules": rows})
    assert not any("A11-4" in v and "Gruppe" not in v for v in values(at, "caption"))
    assert tr("en", "conflicts.groups_undecided_note", courses="A11-4") not in values(at, "caption")


def test_dashboard_no_undecided_note_without_the_full_dataset():
    at = dash(group_rows(), lang="en")
    assert tr("en", "conflicts.groups_undecided_note", courses="A11-4") not in values(at, "caption")
