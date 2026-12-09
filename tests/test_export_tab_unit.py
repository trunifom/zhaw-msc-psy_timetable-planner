"""
Direct tests for src/export_tab.py (Export tab of the planner).

The st.* calls are replaced by a recorder (monkeypatch), so every test sees exactly what a student would see
(warnings, captions, download buttons with their data) without a running app; the bridge button callback is
additionally run in a real AppTest. The page-level flows are covered in test_export_tab_ux.py and
test_export_tab_and_big_modules.py - this file adds the unit-level and edge cases.
"""

import io
import logging
from contextlib import contextmanager
from datetime import date
from pathlib import Path

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import app_settings as settings
import export_tab
from i18n import get_text
from plan_document import PlanCourse, PlanModule, PlanSummary

from .test_app_helpers import make_module

LANGS = ("de", "en", "fr")
SRC = str(Path(export_tab.__file__).resolve().parent)
STATE_KEYS = ("ui_language", "processed_modules", "main_tabs")


@pytest.fixture(autouse=True)
def _clean_state():
    for key in STATE_KEYS:
        st.session_state.pop(key, None)
    yield
    for key in STATE_KEYS:
        st.session_state.pop(key, None)


def set_lang(lang: str) -> None:
    st.session_state["ui_language"] = lang


class Recorder:
    """Stand-in for the st.* functions export_tab uses; keeps every call in order."""

    NAMES = (
        "subheader", "info", "warning", "success", "error", "caption", "markdown", "download_button", "button",
        "dataframe",
    )  # fmt: skip

    def __init__(self, monkeypatch):
        self.calls: list[tuple[str, tuple, dict]] = []
        for name in self.NAMES:
            monkeypatch.setattr(st, name, self._make(name))
        monkeypatch.setattr(st, "expander", self._context("expander"))
        monkeypatch.setattr(st, "spinner", self._context("spinner"))

    def _make(self, name):
        def record(*args, **kwargs):
            self.calls.append((name, args, kwargs))

        return record

    def _context(self, name):
        @contextmanager
        def manager(*args, **kwargs):
            self.calls.append((name, args, kwargs))
            self.calls.append((name + ":enter", (), {}))
            try:
                yield
            finally:
                self.calls.append((name + ":exit", (), {}))

        return manager

    def of(self, name):
        return [(args, kwargs) for n, args, kwargs in self.calls if n == name]

    def texts(self, name):
        return [str(args[0]) for args, _ in self.of(name)]

    def names(self):
        return [n for n, _, _ in self.calls]

    def downloads(self):
        return {kwargs["key"]: kwargs for _, kwargs in self.of("download_button")}

    def expander_labels(self):
        return [args[0] for args, _ in self.of("expander")]


@pytest.fixture
def ui(monkeypatch):
    return Recorder(monkeypatch)


def row(**overrides):
    defaults = dict(
        modulname="Statistik I", modul_nr="STA1", kurs_nr="STA1-1", datum=date(2027, 3, 1), ects=4,
        wochentag="montag", startzeit="08:15", endzeit="10:00",
    )  # fmt: skip
    defaults.update(overrides)
    return make_module(**defaults)


def small_plan():
    """Two courses of one module on different days: no clash, all dated, no groups."""
    return [
        row(datum=date(2027, 3, 1)),
        row(datum=date(2027, 3, 8)),
        row(modulname="Statistik II", kurs_nr="STA1-2", wochentag="dienstag", datum=date(2027, 3, 2)),
    ]


def two_groups(course_nr="DIG1-2", day=1):
    """One course offered as Gruppe A (Monday) and Gruppe B (Tuesday)."""
    module_nr = course_nr.split("-")[0]
    return [
        row(modulname=f"{course_nr} Kurs Gruppe A", kurs_nr=course_nr, modul_nr=module_nr, datum=date(2027, 3, day)),
        row(modulname=f"{course_nr} Kurs Gruppe B", kurs_nr=course_nr, modul_nr=module_nr,
            datum=date(2027, 3, day + 1), wochentag="dienstag"),
    ]  # fmt: skip


def unfold(data: bytes) -> str:
    return data.decode("utf-8").replace(chr(13) + chr(10) + " ", "")


def course(**overrides) -> PlanCourse:
    defaults = dict(
        modul_nr="M1", kurs_nr="M1-1", title="Titel", groups=[], lecturers=[], sessions=3, exams=1, undated=0,
        first_date=date(2027, 3, 1), last_date=date(2027, 6, 7), patterns=[], group_open=False, zusatz=False,
    )  # fmt: skip
    defaults.update(overrides)
    return PlanCourse(**defaults)


def one_module(*courses) -> PlanSummary:
    return PlanSummary(modules=[PlanModule("M", "Modul", list(courses))])


# ---------------------------------------------------------------- _export_file_stem


@pytest.mark.parametrize(
    ("day", "stem"),
    [
        (date(2027, 2, 1), "ZHAW_Stundenplan_FS27"),
        (date(2027, 8, 31), "ZHAW_Stundenplan_FS27"),
        (date(2027, 9, 1), "ZHAW_Stundenplan_HS27"),
        (date(2027, 12, 31), "ZHAW_Stundenplan_HS27"),
        (date(2028, 1, 31), "ZHAW_Stundenplan_HS27"),
        (date(2028, 2, 1), "ZHAW_Stundenplan_FS28"),
        (date(2005, 4, 1), "ZHAW_Stundenplan_FS05"),
        (date(2100, 4, 1), "ZHAW_Stundenplan_FS00"),
        (None, "ZHAW_Stundenplan"),
    ],
)
def test_export_file_stem_names_the_semester(day, stem):
    assert export_tab._export_file_stem(day) == stem


@pytest.mark.parametrize("day", [date(2027, 3, 1), date(2026, 10, 12), None])
def test_export_file_stem_is_a_safe_file_name(day):
    stem = export_tab._export_file_stem(day)
    assert stem.replace("_", "").isalnum() and stem.isascii()
    assert not set(stem) & set(' /\\:*?"<>|')


# ---------------------------------------------------------------- _go_to_export_tab


@pytest.mark.parametrize("lang", LANGS)
def test_go_to_export_tab_selects_the_translated_tab_label(lang):
    set_lang(lang)
    export_tab._go_to_export_tab()
    assert st.session_state["main_tabs"] == get_text(lang, "app.tab.export")


def test_go_to_export_tab_overwrites_the_current_tab_and_nothing_else():
    st.session_state["main_tabs"] = "Konfliktanalyse"
    st.session_state["unrelated_probe"] = 7
    try:
        export_tab._go_to_export_tab()
        assert st.session_state["main_tabs"] == "Export"
        assert st.session_state["unrelated_probe"] == 7
    finally:
        st.session_state.pop("unrelated_probe", None)


def test_go_to_export_tab_is_idempotent():
    export_tab._go_to_export_tab()
    export_tab._go_to_export_tab()
    assert st.session_state["main_tabs"] == "Export"


# ---------------------------------------------------------------- _render_export_bridge


def test_bridge_shows_hint_and_a_primary_button_wired_to_the_callback(ui):
    export_tab._render_export_bridge([row()])
    assert ui.texts("caption") == [get_text("de", "guided.next_to_export_hint")]
    ((args, kwargs),) = ui.of("button")
    assert args == (get_text("de", "guided.next_to_export"),)
    assert kwargs == {"key": "goto_export", "type": "primary", "on_click": export_tab._go_to_export_tab}


@pytest.mark.parametrize("lang", LANGS)
def test_bridge_texts_follow_the_language(ui, lang):
    set_lang(lang)
    export_tab._render_export_bridge([row()])
    assert ui.texts("caption") == [get_text(lang, "guided.next_to_export_hint")]
    assert ui.of("button")[0][0] == (get_text(lang, "guided.next_to_export"),)


@pytest.mark.parametrize("empty", [[], None])
def test_bridge_is_hidden_without_a_selection(ui, empty):
    export_tab._render_export_bridge(empty)
    assert ui.calls == []


def test_bridge_is_hidden_when_the_export_lives_in_the_sidebar(ui, monkeypatch):
    monkeypatch.setattr(settings, "EXPORT_SECTION_PLACEMENT", "sidebar")
    export_tab._render_export_bridge([row()])
    assert ui.calls == []


def test_bridge_shown_when_placement_is_main_even_for_one_row(ui, monkeypatch):
    monkeypatch.setattr(settings, "EXPORT_SECTION_PLACEMENT", "main")
    export_tab._render_export_bridge([object()])
    assert ui.names() == ["caption", "button"]


def test_clicking_the_bridge_button_switches_the_tab_in_a_real_app():
    script = (
        f"import sys\nsys.path.insert(0, r'{SRC}')\nimport export_tab\n"
        "export_tab._render_export_bridge([object()])\n"
    )
    at = AppTest.from_string(script, default_timeout=30).run()
    assert not at.exception, at.exception
    assert at.button(key="goto_export").label == get_text("de", "guided.next_to_export")
    at.button(key="goto_export").click().run()
    assert not at.exception, at.exception
    assert at.session_state["main_tabs"] == get_text("de", "app.tab.export")


# ---------------------------------------------------------------- _build_export_file


def test_build_export_file_returns_what_the_builder_returns():
    assert export_tab._build_export_file("ICS", lambda: b"BEGIN:VCALENDAR") == b"BEGIN:VCALENDAR"


def test_build_export_file_keeps_empty_bytes_distinct_from_failure():
    assert export_tab._build_export_file("Excel", lambda: b"") == b""


def test_build_export_file_calls_the_builder_exactly_once():
    calls = []
    export_tab._build_export_file("ICS", lambda: calls.append(1) or b"x")
    assert calls == [1]


@pytest.mark.parametrize("error", [ValueError("odd character"), RuntimeError("x"), KeyError("k"), OSError("disk")])
def test_build_export_file_swallows_ordinary_errors_and_returns_none(error):
    def builder():
        raise error

    assert export_tab._build_export_file("PDF", builder) is None


def test_build_export_file_logs_the_traceback_with_the_format_label(caplog):
    def builder():
        raise ValueError("secret detail")

    with caplog.at_level(logging.ERROR, logger=export_tab.logger.name):
        export_tab._build_export_file("Excel", builder)
    record = caplog.records[-1]
    assert "Excel" in record.getMessage()
    assert record.exc_info and record.exc_info[0] is ValueError


@pytest.mark.parametrize("exception", [KeyboardInterrupt, SystemExit])
def test_build_export_file_does_not_swallow_process_level_exceptions(exception):
    def builder():
        raise exception()

    with pytest.raises(exception):
        export_tab._build_export_file("ICS", builder)


def test_build_export_file_writes_nothing_to_the_log_on_success(caplog):
    with caplog.at_level(logging.DEBUG, logger=export_tab.logger.name):
        export_tab._build_export_file("ICS", lambda: b"ok")
    assert caplog.records == []


# ---------------------------------------------------------------- build_plan_summary_for_selection


def test_plan_summary_of_nothing_is_empty():
    summary = export_tab.build_plan_summary_for_selection([])
    assert summary.modules == [] and summary.sessions == [] and summary.is_empty


def test_plan_summary_groups_courses_by_module_key_and_labels_them_with_number_and_title():
    summary = export_tab.build_plan_summary_for_selection(small_plan())
    assert len(summary.modules) == 1
    module = summary.modules[0]
    assert module.key == "STA1"
    assert module.label.startswith("STA1")
    assert [c.kurs_nr for c in module.courses] == ["STA1-1", "STA1-2"]


def test_plan_summary_counts_sessions_per_course_and_period():
    summary = export_tab.build_plan_summary_for_selection(small_plan())
    first, second = summary.courses
    assert (first.sessions, second.sessions) == (2, 1)
    assert (first.first_date, first.last_date) == (date(2027, 3, 1), date(2027, 3, 8))
    assert (summary.first_date, summary.last_date) == (date(2027, 3, 1), date(2027, 3, 8))
    assert len(summary.regular_sessions) == 3 and summary.exams == []


def test_plan_summary_course_title_has_no_code_group_marker_or_exam_suffix():
    rows = [row(modulname="STA1-1 Statistik I - HALBKLASSE 2", kurs_nr="STA1-1")]
    summary = export_tab.build_plan_summary_for_selection(rows)
    assert summary.courses[0].title == "Statistik I"
    assert summary.courses[0].groups == ["Halbklasse 2"]


def test_plan_summary_reports_groups_with_the_apps_variant_labels():
    summary = export_tab.build_plan_summary_for_selection(two_groups())
    assert summary.courses[0].groups == ["Gruppe A", "Gruppe B"]


def test_plan_summary_marks_a_course_group_open_when_every_group_is_selected():
    rows = two_groups()
    st.session_state["processed_modules"] = rows
    summary = export_tab.build_plan_summary_for_selection(rows)
    assert summary.undecided_courses == ["DIG1-2"]
    assert summary.courses[0].group_open is True


def test_plan_summary_is_decided_once_a_single_group_is_selected():
    ga, gb = two_groups()
    st.session_state["processed_modules"] = [ga, gb]
    summary = export_tab.build_plan_summary_for_selection([gb])
    assert summary.undecided_courses == [] and summary.courses[0].group_open is False


def test_plan_summary_without_processed_modules_does_not_crash_and_reports_no_open_groups():
    assert "processed_modules" not in st.session_state
    summary = export_tab.build_plan_summary_for_selection(small_plan())
    assert summary.undecided_courses == []


def test_plan_summary_treats_none_processed_modules_like_an_empty_list():
    st.session_state["processed_modules"] = None
    assert export_tab.build_plan_summary_for_selection(small_plan()).undecided_courses == []


def test_plan_summary_separates_exams_from_regular_sessions():
    rows = [row(), row(modulname="STA1-1 Statistik I Prüfung", datum=date(2027, 6, 14), ist_pruefung=True)]
    summary = export_tab.build_plan_summary_for_selection(rows)
    assert len(summary.exams) == 1 and len(summary.regular_sessions) == 1
    assert summary.courses[0].exams == 1


def test_plan_summary_detects_clashes_between_courses():
    rows = [row(), row(modulname="Methoden", modul_nr="MET1", kurs_nr="MET1-1")]
    summary = export_tab.build_plan_summary_for_selection(rows)
    assert len(summary.conflicts) == 1
    assert all(s.in_conflict for s in summary.sessions)


def test_plan_summary_flags_zusatzmodule():
    summary = export_tab.build_plan_summary_for_selection([row(ist_zusatzmodul=True)])
    assert summary.courses[0].zusatz is True


def test_plan_summary_falls_back_to_the_title_when_modul_nr_is_missing():
    rows = [row(modul_nr=None, kurs_nr=None, modulname="Freies Wahlfach")]
    summary = export_tab.build_plan_summary_for_selection(rows)
    assert summary.modules[0].key == "BASIS::freies wahlfach"
    assert summary.modules[0].label == "Freies Wahlfach"


def test_plan_summary_keeps_rows_without_date_and_counts_them():
    summary = export_tab.build_plan_summary_for_selection([row(datum=None), row(datum=date(2027, 3, 8))])
    assert summary.undated_count == 1
    assert summary.courses[0].undated == 1


def test_plan_summary_does_not_modify_the_selection():
    rows = small_plan()
    snapshot = [m.model_dump() for m in rows]
    export_tab.build_plan_summary_for_selection(rows)
    assert [m.model_dump() for m in rows] == snapshot and len(rows) == 3


def test_plan_summary_handles_unicode_titles():
    summary = export_tab.build_plan_summary_for_selection([row(modulname="Grüsse aus Zürich – Übung ✓")])
    assert "Zürich" in summary.courses[0].title


# ---------------------------------------------------------------- _render_export_counts


def test_counts_line_for_a_real_plan(ui):
    rows = small_plan() + [row(modulname="STA1-1 Statistik I Prüfung", datum=date(2027, 6, 14), ist_pruefung=True)]
    export_tab._render_export_counts(export_tab.build_plan_summary_for_selection(rows))
    assert ui.texts("caption") == ["1 Modul(e) · 2 Kurs(e) · 3 Termine · 1 Prüfung(en)"]


def test_counts_line_for_an_empty_summary_says_zero_everywhere(ui):
    export_tab._render_export_counts(PlanSummary())
    assert ui.texts("caption") == ["0 Modul(e) · 0 Kurs(e) · 0 Termine · 0 Prüfung(en)"]


@pytest.mark.parametrize("lang", LANGS)
def test_counts_line_follows_the_language(ui, lang):
    set_lang(lang)
    export_tab._render_export_counts(one_module(course(), course(kurs_nr="M1-2")))
    assert ui.texts("caption") == [get_text(lang, "export.overview_counts", modules=1, courses=2, sessions=0, exams=0)]


def test_counts_line_uses_one_caption_and_nothing_else(ui):
    export_tab._render_export_counts(PlanSummary())
    assert ui.names() == ["caption"]


# ---------------------------------------------------------------- _render_export_details


def details_frames(ui):
    return [args[0] for args, _ in ui.of("dataframe")]


def cell(ui, column, lang="de"):
    return details_frames(ui)[0].iloc[0][get_text(lang, f"export.col_{column}")]


def test_details_are_collapsed_under_the_heading(ui):
    export_tab._render_export_details(one_module(course()))
    ((args, kwargs),) = ui.of("expander")
    assert args == (get_text("de", "export.details_heading"),) and kwargs == {"expanded": False}


def test_details_of_an_empty_summary_draw_nothing_inside_the_expander(ui):
    export_tab._render_export_details(PlanSummary())
    assert ui.names() == ["expander", "expander:enter", "expander:exit"]


def test_details_draw_label_and_table_per_module_in_order(ui):
    summary = PlanSummary(
        modules=[PlanModule("A", "Modul A", [course()]), PlanModule("B", "Modul B", [course(kurs_nr="B-1")])]
    )
    export_tab._render_export_details(summary)
    assert ui.texts("markdown") == ["**Modul A**", "**Modul B**"]
    assert len(details_frames(ui)) == 2
    assert ui.names().index("markdown") < ui.names().index("dataframe")


def test_details_table_columns_and_hide_index(ui):
    export_tab._render_export_details(one_module(course()))
    ((args, kwargs),) = ui.of("dataframe")
    assert list(args[0].columns) == [
        get_text("de", f"export.col_{name}") for name in ("course", "title", "group", "sessions", "exams", "period")
    ]
    assert kwargs == {"hide_index": True, "width": "stretch"}


@pytest.mark.parametrize("lang", LANGS)
def test_details_column_headers_follow_the_language(ui, lang):
    set_lang(lang)
    export_tab._render_export_details(one_module(course()))
    columns = list(details_frames(ui)[0].columns)
    assert columns[0] == get_text(lang, "export.col_course") and columns[-1] == get_text(lang, "export.col_period")


def test_details_row_values(ui):
    export_tab._render_export_details(
        one_module(course(kurs_nr="M1-1", title="Statistik", groups=["Gruppe A"], sessions=14, exams=2))
    )
    assert details_frames(ui)[0].iloc[0].tolist() == ["M1-1", "Statistik", "Gruppe A", 14, 2, "01.03.–07.06.2027"]


def test_details_join_several_groups_with_commas(ui):
    export_tab._render_export_details(one_module(course(groups=["Halbklasse 1", "Gruppe B"])))
    assert cell(ui, "group") == "Halbklasse 1, Gruppe B"


def test_details_show_a_dash_when_there_is_no_group_and_no_period(ui):
    export_tab._render_export_details(one_module(course(groups=[], first_date=None, last_date=None)))
    assert cell(ui, "group") == "–" and cell(ui, "period") == "–"


@pytest.mark.parametrize("lang", LANGS)
def test_details_mark_a_course_whose_group_is_still_open(ui, lang):
    set_lang(lang)
    export_tab._render_export_details(one_module(course(groups=[], group_open=True)))
    assert cell(ui, "group", lang) == get_text(lang, "export.group_open")


def test_details_append_the_open_marker_after_the_known_groups(ui):
    export_tab._render_export_details(one_module(course(groups=["Gruppe A", "Gruppe B"], group_open=True)))
    assert cell(ui, "group") == "Gruppe A, Gruppe B (Gruppe noch offen)"


def test_details_mark_zusatzmodule_in_the_title(ui):
    export_tab._render_export_details(
        one_module(course(title="Zusatz Kurs", zusatz=True), course(kurs_nr="M1-2", title="Normal"))
    )
    titles = details_frames(ui)[0][get_text("de", "export.col_title")].tolist()
    assert titles == ["Zusatz Kurs 🎓", "Normal"]


def test_details_use_the_short_code_when_a_course_has_no_number(ui):
    export_tab._render_export_details(one_module(course(kurs_nr="", title="Freies Wahlfach im Frühling")))
    assert cell(ui, "course") == "Freies Wahlfac"  # first 14 characters


def test_details_period_of_a_single_day(ui):
    export_tab._render_export_details(one_module(course(first_date=date(2027, 4, 9), last_date=date(2027, 4, 9))))
    assert cell(ui, "period") == "09.04.2027"


def test_details_period_across_the_turn_of_the_year(ui):
    export_tab._render_export_details(
        one_module(course(first_date=date(2026, 12, 14), last_date=date(2027, 1, 11)))
    )
    assert cell(ui, "period") == "14.12.2026–11.01.2027"


def test_details_module_without_courses_gives_an_empty_table(ui):
    export_tab._render_export_details(PlanSummary(modules=[PlanModule("M", "Leeres Modul", [])]))
    assert ui.texts("markdown") == ["**Leeres Modul**"]
    assert details_frames(ui)[0].empty


def test_details_of_a_real_plan_list_every_course_once(ui):
    export_tab._render_export_details(export_tab.build_plan_summary_for_selection(small_plan()))
    frame = details_frames(ui)[0]
    assert isinstance(frame, pd.DataFrame)
    assert frame[get_text("de", "export.col_course")].tolist() == ["STA1-1", "STA1-2"]
    assert frame[get_text("de", "export.col_sessions")].tolist() == [2, 1]


def test_details_do_not_modify_the_summary(ui):
    summary = one_module(course(groups=["A"], group_open=True))
    export_tab._render_export_details(summary)
    assert summary.modules[0].courses[0].groups == ["A"]


# ---------------------------------------------------------------- _render_calendar_howto


def test_howto_is_a_collapsed_expander_with_the_title(ui):
    export_tab._render_calendar_howto()
    ((args, kwargs),) = ui.of("expander")
    assert args == (get_text("de", "export.howto_title"),) and kwargs == {"expanded": False}


def test_howto_lists_the_three_calendar_apps_as_one_bullet_list_first(ui):
    export_tab._render_calendar_howto()
    steps = ui.texts("markdown")[0].split(chr(10))
    assert len(steps) == 3 and all(line.startswith("- ") for line in steps)
    assert ["Outlook" in steps[0], "Google" in steps[1], "Apple" in steps[2]] == [True, True, True]


def test_howto_continues_with_new_calendar_colours_tentative_and_update_in_order(ui):
    export_tab._render_calendar_howto()
    keys = ("export.howto_new_calendar", "export.howto_colors", "export.howto_tentative", "export.howto_update")
    assert ui.texts("markdown")[1:] == [get_text("de", key) for key in keys]


@pytest.mark.parametrize("lang", LANGS)
def test_howto_is_fully_translated(ui, lang):
    set_lang(lang)
    export_tab._render_calendar_howto()
    body = (chr(10)).join(ui.texts("markdown"))
    assert get_text(lang, "export.howto_outlook") in body and get_text(lang, "export.howto_update") in body
    assert ui.expander_labels() == [get_text(lang, "export.howto_title")]
    assert "export.howto" not in body


def test_howto_mentions_the_outlook_categories_for_colours(ui):
    export_tab._render_calendar_howto()
    colours = ui.texts("markdown")[2]
    assert "Outlook" in colours and "ZHAW Unterricht" in colours


def test_howto_draws_everything_inside_the_expander(ui):
    export_tab._render_calendar_howto()
    names = ui.names()
    assert names[:2] == ["expander", "expander:enter"] and names[-1] == "expander:exit"
    assert names.count("markdown") == 5


# ---------------------------------------------------------------- render_export_section: nothing selected


@pytest.mark.parametrize("empty", [[], None])
def test_section_without_selection_only_says_so(ui, empty):
    export_tab.render_export_section(empty)
    assert ui.names() == ["subheader", "info"]
    assert ui.texts("info") == [get_text("de", "export.no_selection")]


@pytest.mark.parametrize("lang", LANGS)
def test_section_without_selection_follows_the_language(ui, lang):
    set_lang(lang)
    export_tab.render_export_section([])
    assert ui.texts("subheader") == [get_text(lang, "export.subheader")]
    assert ui.texts("info") == [get_text(lang, "export.no_selection")]


def test_section_without_selection_builds_no_files(ui, monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("must not build files for an empty plan")

    monkeypatch.setattr(export_tab, "generate_ics_download", boom)
    monkeypatch.setattr(export_tab, "generate_excel_download", boom)
    monkeypatch.setattr(export_tab, "generate_plan_pdf", boom)
    export_tab.render_export_section([])
    assert ui.of("download_button") == [] and ui.of("spinner") == []


# ---------------------------------------------------------------- render_export_section: the downloads


@pytest.fixture
def with_pdf(monkeypatch):
    monkeypatch.setattr(settings, "SHOW_PLAN_DOCUMENT_EXPORT", True)


@pytest.fixture
def without_pdf(monkeypatch):
    monkeypatch.setattr(settings, "SHOW_PLAN_DOCUMENT_EXPORT", False)


def test_section_offers_calendar_then_excel_then_pdf(ui, with_pdf):
    export_tab.render_export_section(small_plan())
    assert list(ui.downloads()) == ["download_ics", "download_excel", "download_pdf"]


def test_section_ics_button_is_the_primary_action_with_semester_file_name(ui, with_pdf):
    export_tab.render_export_section(small_plan())
    ics = ui.downloads()["download_ics"]
    assert ics["file_name"] == "ZHAW_Stundenplan_FS27.ics" and ics["mime"] == "text/calendar"
    assert ics["type"] == "primary" and ics["label"] == get_text("de", "export.download_ics")
    assert ics["help"] == get_text("de", "export.download_ics_help")


def test_section_excel_and_pdf_buttons_have_their_mime_types_and_file_names(ui, with_pdf):
    export_tab.render_export_section(small_plan())
    downloads = ui.downloads()
    assert downloads["download_excel"]["file_name"] == "ZHAW_Stundenplan_FS27.xlsx"
    assert downloads["download_excel"]["mime"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    assert downloads["download_pdf"]["file_name"] == "ZHAW_Stundenplan_FS27.pdf"
    assert downloads["download_pdf"]["mime"] == "application/pdf"
    assert "type" not in downloads["download_excel"] and "type" not in downloads["download_pdf"]


def test_section_ics_payload_is_a_calendar_with_the_semester_in_its_name_and_one_event_per_row(ui, without_pdf):
    export_tab.render_export_section(small_plan())
    text = unfold(ui.downloads()["download_ics"]["data"])
    assert text.startswith("BEGIN:VCALENDAR") and text.rstrip().endswith("END:VCALENDAR")
    assert f"X-WR-CALNAME:{get_text('de', 'export.calendar_name')} FS27" in text
    assert text.count("BEGIN:VEVENT") == 3 and text.count("END:VEVENT") == 3


@pytest.mark.parametrize("lang", LANGS)
def test_section_calendar_name_is_translated_but_keeps_the_semester(ui, without_pdf, lang):
    set_lang(lang)
    export_tab.render_export_section(small_plan())
    text = unfold(ui.downloads()["download_ics"]["data"])
    assert f"X-WR-CALNAME:{get_text(lang, 'export.calendar_name')} FS27" in text


def test_section_excel_payload_is_a_workbook_with_the_selected_sessions(ui, without_pdf):
    export_tab.render_export_section(small_plan())
    data = ui.downloads()["download_excel"]["data"]
    assert data[:2] == b"PK"
    sheets = pd.read_excel(io.BytesIO(data), sheet_name=None)
    assert len(sheets) == 2
    assert len(next(iter(sheets.values()))) == 3


def test_section_pdf_payload_is_a_pdf_document(ui, with_pdf):
    export_tab.render_export_section(small_plan())
    assert ui.downloads()["download_pdf"]["data"][:5] == b"%PDF-"


def test_section_hides_the_pdf_when_the_switch_is_off(ui, without_pdf, monkeypatch):
    monkeypatch.setattr(export_tab, "generate_plan_pdf", lambda *a, **k: pytest.fail("PDF must not be built"))
    export_tab.render_export_section(small_plan())
    assert list(ui.downloads()) == ["download_ics", "download_excel"]
    assert get_text("de", "export.section_summary") not in "".join(ui.texts("markdown"))


def test_section_headings_are_one_per_purpose_in_order(ui, with_pdf):
    export_tab.render_export_section(small_plan())
    headings = [m for m in ui.texts("markdown") if m.startswith("**") and m.endswith("**")]
    keys = ("export.section_calendar", "export.section_table", "export.section_summary")
    assert headings[:3] == [f"**{get_text('de', key)}**" for key in keys]


def test_section_headings_come_directly_before_their_buttons(ui, with_pdf):
    export_tab.render_export_section(small_plan())
    table_heading = f"**{get_text('de', 'export.section_table')}**"
    position = next(i for i, (n, a, _) in enumerate(ui.calls) if n == "markdown" and a[0] == table_heading)
    assert ui.names()[position + 1] == "download_button"
    assert ui.calls[position + 1][2]["key"] == "download_excel"


def test_section_notes_below_the_buttons(ui, with_pdf):
    export_tab.render_export_section(small_plan())
    captions = ui.texts("caption")
    assert get_text("de", "export.ics_summary", count=3) in captions
    assert get_text("de", "export.downloads_note_excel") in captions
    assert get_text("de", "export.downloads_note_pdf") in captions


def test_section_ics_summary_counts_the_selected_rows(ui, without_pdf):
    export_tab.render_export_section([row(datum=date(2027, 3, d)) for d in (1, 8, 15, 22, 29)])
    assert get_text("de", "export.ics_summary", count=5) in ui.texts("caption")


def test_section_wraps_file_building_in_a_spinner_and_draws_the_buttons_after_it(ui, without_pdf):
    export_tab.render_export_section(small_plan())
    assert ui.of("spinner")[0][0] == (get_text("de", "export.spinner"),)
    names = ui.names()
    assert names.index("spinner:exit") < names.index("download_button")


def test_section_details_are_rendered_last_and_collapsed(ui, without_pdf):
    export_tab.render_export_section(small_plan())
    ((_, details_kwargs),) = [(a, k) for a, k in ui.of("expander") if a[0] == get_text("de", "export.details_heading")]
    assert details_kwargs == {"expanded": False}
    assert ui.expander_labels()[-1] == get_text("de", "export.details_heading")
    assert ui.names()[-1] == "expander:exit"


def test_section_howto_sits_in_the_calendar_part_between_the_two_buttons(ui, without_pdf):
    export_tab.render_export_section(small_plan())
    assert ui.expander_labels() == [get_text("de", "export.howto_title"), get_text("de", "export.details_heading")]
    names = ui.names()
    first_button, last_button = names.index("download_button"), len(names) - 1 - names[::-1].index("download_button")
    assert first_button < names.index("expander") < last_button


def test_section_shows_the_counts_line_before_anything_else_visible(ui, without_pdf):
    export_tab.render_export_section(small_plan())
    first_visible = next(c for c in ui.calls if c[0] in ("caption", "warning", "success", "download_button"))
    assert first_visible[0] == "caption"
    assert first_visible[1][0] == get_text("de", "export.overview_counts", modules=1, courses=2, sessions=3, exams=0)


def test_section_does_not_modify_the_selection(ui, with_pdf):
    rows = small_plan()
    snapshot = [m.model_dump() for m in rows]
    export_tab.render_export_section(rows)
    assert [m.model_dump() for m in rows] == snapshot


def test_section_is_repeatable(ui, without_pdf):
    rows = small_plan()
    export_tab.render_export_section(rows)
    skipped = ("download_button", "dataframe")
    first = [(n, a) for n, a, _ in ui.calls if n not in skipped]
    first_frames = details_frames(ui)
    ui.calls.clear()
    export_tab.render_export_section(rows)
    assert [(n, a) for n, a, _ in ui.calls if n not in skipped] == first
    assert all(a.equals(b) for a, b in zip(details_frames(ui), first_frames)) and len(first_frames) == 1


# ---------------------------------------------------------------- render_export_section: file names / semester


def test_file_names_use_hs_for_an_autumn_plan_and_calendar_name_follows(ui, without_pdf):
    export_tab.render_export_section([row(datum=date(2026, 10, 5)), row(datum=date(2026, 10, 12))])
    downloads = ui.downloads()
    assert downloads["download_ics"]["file_name"] == "ZHAW_Stundenplan_HS26.ics"
    assert f"{get_text('de', 'export.calendar_name')} HS26" in unfold(downloads["download_ics"]["data"])


def test_file_names_fall_back_to_the_plain_stem_when_nothing_has_a_date(ui, without_pdf):
    export_tab.render_export_section([row(datum=None)])
    downloads = ui.downloads()
    assert downloads["download_ics"]["file_name"] == "ZHAW_Stundenplan.ics"
    assert downloads["download_excel"]["file_name"] == "ZHAW_Stundenplan.xlsx"
    name_line = [
        line for line in unfold(downloads["download_ics"]["data"]).splitlines() if line.startswith("X-WR-CALNAME:")
    ]
    assert name_line == [f"X-WR-CALNAME:{get_text('de', 'export.calendar_name')}"]


def test_semester_is_taken_from_the_whole_course_list_when_available(ui, without_pdf):
    st.session_state["processed_modules"] = [row(datum=date(2027, 2, 22)), row(datum=date(2027, 5, 3))]
    export_tab.render_export_section([row(datum=date(2027, 5, 3))])
    assert ui.downloads()["download_ics"]["file_name"] == "ZHAW_Stundenplan_FS27.ics"


def test_semester_comes_from_the_selection_when_no_course_list_is_stored(ui, without_pdf):
    export_tab.render_export_section([row(datum=date(2026, 9, 21))])
    assert ui.downloads()["download_ics"]["file_name"] == "ZHAW_Stundenplan_HS26.ics"


# ---------------------------------------------------------------- render_export_section: warnings


def test_clean_plan_gets_the_all_set_line_and_no_warning(ui, without_pdf):
    export_tab.render_export_section(small_plan())
    assert ui.texts("success") == [get_text("de", "export.all_ready")]
    assert ui.texts("warning") == []


def test_clash_is_announced_with_count_and_tab_name_and_blocks_the_all_set_line(ui, without_pdf):
    rows = [row(), row(modulname="Methoden", modul_nr="MET1", kurs_nr="MET1-1")]
    export_tab.render_export_section(rows)
    assert ui.texts("warning") == [
        get_text("de", "export.conflicts_warning", count=1, tab=get_text("de", "app.tab.conflicts"))
    ]
    assert ui.texts("success") == []


@pytest.mark.parametrize("lang", LANGS)
def test_clash_warning_is_in_the_active_language(ui, without_pdf, lang):
    set_lang(lang)
    rows = [row(), row(modulname="Methoden", modul_nr="MET1", kurs_nr="MET1-1")]
    export_tab.render_export_section(rows)
    assert ui.texts("warning") == [
        get_text(lang, "export.conflicts_warning", count=1, tab=get_text(lang, "app.tab.conflicts"))
    ]


def test_open_groups_are_announced_with_the_course_numbers(ui, without_pdf):
    rows = two_groups()
    st.session_state["processed_modules"] = rows
    export_tab.render_export_section(rows)
    assert ui.texts("warning") == [get_text("de", "export.groups_undecided_warning", courses="DIG1-2")]
    assert ui.texts("success") == []


def test_several_open_courses_are_listed_comma_separated(ui, without_pdf):
    rows = two_groups("DIG1-2", day=1) + two_groups("PRA2-1", day=8)
    st.session_state["processed_modules"] = rows
    export_tab.render_export_section(rows)
    assert ui.texts("warning") == [get_text("de", "export.groups_undecided_warning", courses="DIG1-2, PRA2-1")]


def test_sessions_without_a_date_are_announced_with_their_number(ui, without_pdf):
    export_tab.render_export_section([row(datum=None), row(datum=None, kurs_nr="STA1-2"), row()])
    assert get_text("de", "export.ics_missing_dates", count=2) in ui.texts("warning")
    assert ui.texts("success") == []


def test_all_three_warnings_can_appear_together_in_a_fixed_order(ui, without_pdf):
    clash = row(modulname="Methoden", modul_nr="MET1", kurs_nr="MET1-1")
    undated = row(modulname="Ohne Datum", modul_nr="UND1", kurs_nr="UND1-1", datum=None, wochentag="freitag")
    rows = [*two_groups(), clash, undated]
    st.session_state["processed_modules"] = rows
    export_tab.render_export_section(rows)
    assert ui.texts("warning") == [
        get_text("de", "export.conflicts_warning", count=1, tab=get_text("de", "app.tab.conflicts")),
        get_text("de", "export.groups_undecided_warning", courses="DIG1-2"),
        get_text("de", "export.ics_missing_dates", count=1),
    ]


def test_warnings_come_before_the_first_download_button(ui, without_pdf):
    export_tab.render_export_section([row(datum=None)])
    names = ui.names()
    assert names.index("warning") < names.index("download_button")


def test_slot_exam_note_is_a_caption_and_does_not_prevent_the_all_set_line(ui, without_pdf):
    exams = [
        row(modulname="STA1-1 Statistik I Prüfung", ist_pruefung=True, datum=date(2027, 6, d), startzeit=f"{h}:00",
            endzeit=f"{h + 1}:00", wochentag=wd)
        for d, h, wd in ((14, 9, "montag"), (15, 9, "dienstag"))
    ]  # fmt: skip
    export_tab.render_export_section([row(), *exams])
    assert get_text("de", "export.exam_slots_note", courses="STA1-1") in ui.texts("caption")
    assert ui.texts("success") == [get_text("de", "export.all_ready")]


@pytest.mark.parametrize("lang", LANGS)
def test_language_note_for_the_calendar_text_only_outside_german(ui, without_pdf, lang):
    set_lang(lang)
    export_tab.render_export_section(small_plan())
    assert (get_text(lang, "export.language_note") in ui.texts("caption")) is (lang != "de")


# ---------------------------------------------------------------- render_export_section: failure isolation


@pytest.fixture
def failing(monkeypatch):
    def make(name):
        def boom(*args, **kwargs):
            raise ValueError("odd character in the data: SECRET-DETAIL")

        monkeypatch.setattr(export_tab, name, boom)

    return make


@pytest.mark.parametrize(
    ("broken", "label", "survivors"),
    [
        ("generate_ics_download", "ICS", ["download_excel", "download_pdf"]),
        ("generate_excel_download", "Excel", ["download_ics", "download_pdf"]),
        ("generate_plan_pdf", "PDF", ["download_ics", "download_excel"]),
    ],
)
def test_one_failing_format_keeps_the_other_downloads(ui, with_pdf, failing, broken, label, survivors):
    failing(broken)
    export_tab.render_export_section(small_plan())
    assert sorted(ui.downloads()) == sorted(survivors)
    assert ui.texts("error") == [get_text("de", "export.error_format", format=label)]


def test_failing_ics_hides_the_ics_only_parts(ui, without_pdf, failing):
    failing("generate_ics_download")
    export_tab.render_export_section(small_plan())
    assert get_text("de", "export.ics_summary", count=3) not in ui.texts("caption")
    assert get_text("de", "export.howto_title") not in ui.expander_labels()
    assert get_text("de", "export.downloads_note_excel") in ui.texts("caption")


def test_failing_excel_keeps_calendar_and_its_howto(ui, without_pdf, failing):
    failing("generate_excel_download")
    export_tab.render_export_section(small_plan())
    assert get_text("de", "export.howto_title") in ui.expander_labels()
    assert get_text("de", "export.downloads_note_excel") not in ui.texts("caption")


def test_failing_pdf_with_pdf_switched_off_is_never_attempted_so_no_error(ui, without_pdf, failing):
    failing("generate_plan_pdf")
    export_tab.render_export_section(small_plan())
    assert ui.texts("error") == [] and sorted(ui.downloads()) == ["download_excel", "download_ics"]


def test_all_formats_failing_shows_three_format_errors_and_still_the_recap(ui, with_pdf, failing):
    for name in ("generate_ics_download", "generate_excel_download", "generate_plan_pdf"):
        failing(name)
    export_tab.render_export_section(small_plan())
    assert ui.downloads() == {}
    assert ui.texts("error") == [get_text("de", "export.error_format", format=f) for f in ("ICS", "Excel", "PDF")]
    assert get_text("de", "export.error") not in ui.texts("error")
    assert get_text("de", "export.details_heading") in ui.expander_labels()


def test_a_failing_format_never_shows_the_exception_text(ui, with_pdf, failing):
    failing("generate_excel_download")
    export_tab.render_export_section(small_plan())
    assert "SECRET-DETAIL" not in " ".join(str(c) for c in ui.calls)


def test_a_failing_format_is_logged_with_traceback(ui, with_pdf, failing, caplog):
    failing("generate_plan_pdf")
    with caplog.at_level(logging.ERROR, logger=export_tab.logger.name):
        export_tab.render_export_section(small_plan())
    assert any("PDF" in r.getMessage() and r.exc_info for r in caplog.records)


@pytest.mark.parametrize("lang", LANGS)
def test_format_error_text_is_translated(ui, without_pdf, failing, lang):
    set_lang(lang)
    failing("generate_excel_download")
    export_tab.render_export_section(small_plan())
    assert ui.texts("error") == [get_text(lang, "export.error_format", format="Excel")]


def test_failing_summary_shows_one_generic_message_and_no_downloads(ui, with_pdf, monkeypatch, caplog):
    def broken(modules):
        raise RuntimeError("SECRET-DETAIL")

    monkeypatch.setattr(export_tab, "build_plan_summary_for_selection", broken)
    with caplog.at_level(logging.ERROR, logger=export_tab.logger.name):
        export_tab.render_export_section(small_plan())
    assert ui.texts("error") == [get_text("de", "export.error")]
    assert ui.downloads() == {}
    assert "SECRET-DETAIL" not in " ".join(str(c) for c in ui.calls)
    record = caplog.records[-1]
    assert "3 selected module(s)" in record.getMessage() and record.exc_info[0] is RuntimeError


def test_a_failure_after_the_files_were_built_still_ends_in_the_generic_message(ui, without_pdf, monkeypatch):
    def broken(summary):
        raise RuntimeError("recap failed")

    monkeypatch.setattr(export_tab, "_render_export_counts", broken)
    export_tab.render_export_section(small_plan())
    assert ui.texts("error") == [get_text("de", "export.error")]
    assert ui.downloads() == {}


def test_unusual_characters_in_course_names_do_not_break_any_format(ui, with_pdf):
    rows = [
        row(modulname="Kurs mit Ümläuten, Komma; Semikolon \\ Backslash 🎓", kurs_nr="U1-1", modul_nr="U1"),
        row(modulname="Línea ñ – 日本語 <b>tag</b> & Ampersand", kurs_nr="U1-2", modul_nr="U1", wochentag="dienstag",
            datum=date(2027, 3, 2)),
        row(modulname="Zeile" + chr(10) + "Umbruch", kurs_nr="U1-3", modul_nr="U1", wochentag="mittwoch",
            datum=date(2027, 3, 3)),
    ]  # fmt: skip
    export_tab.render_export_section(rows)
    assert sorted(ui.downloads()) == ["download_excel", "download_ics", "download_pdf"]
    assert ui.texts("error") == []


# ---------------------------------------------------------------- the section in a real app


def test_section_runs_in_a_real_app_and_offers_working_download_buttons():
    script = (
        f"import sys\nsys.path.insert(0, r'{SRC}')\n"
        "import streamlit as st\nimport export_tab\nfrom datetime import date\nfrom models import ZHAWModule\n"
        "rows = [ZHAWModule(modulname='Statistik I', modul_nr='STA1', kurs_nr='STA1-1', datum=date(2027, 3, 1), "
        "wochentag='montag', startzeit='08:15', endzeit='10:00', ects=4)]\n"
        "export_tab.render_export_section(rows)\n"
    )
    at = AppTest.from_string(script, default_timeout=60).run()
    assert not at.exception, at.exception
    assert [e.value for e in at.success] == [get_text("de", "export.all_ready")]
    counts = get_text("de", "export.overview_counts", modules=1, courses=1, sessions=1, exams=0)
    assert counts in [c.value for c in at.caption]
    assert at.subheader[0].value == get_text("de", "export.subheader")
