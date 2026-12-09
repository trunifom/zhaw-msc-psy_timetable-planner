"""
Direct tests for src/tab_conflicts.py (render_conflict_analysis).

The renderer is driven outside a running Streamlit app: every st.* output
function it uses is replaced by a recorder (see `Ui`), so the tests can assert
on exactly what a student would see (messages, captions, table rows, table
styling, expander labels) without a browser. A few AppTest runs at the end
prove the same function also works inside a real script run.
"""

from contextlib import nullcontext
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest
import streamlit as st
from pandas.io.formats.style import Styler
from streamlit.testing.v1 import AppTest

import tab_conflicts
from course_logic import _module_label
from i18n import get_text
from scheduler import find_time_conflicts
from ui_text import c, t

from .test_app_helpers import make_module

SRC = str(Path(tab_conflicts.__file__).resolve().parent)

STATE_KEYS = (
    "ui_language",
    "processed_modules",
    "processed_modules_zusatz",
    "absence_period_enabled",
    "absence_period_start",
    "absence_period_end",
    "absence_dates_enabled",
    "absence_dates_values",
    "absence_blocked_enabled",
    "absence_blocked_days_values",
    "absence_blocked_day_halfdays",
)
WEEKDAYS = ["montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag"]
MONDAY = date(2027, 3, 1)  # a Monday, fixed so tests never depend on today's date


def _clear_state() -> None:
    for key in STATE_KEYS:
        if key in st.session_state:
            del st.session_state[key]


@pytest.fixture(autouse=True)
def clean_state():
    _clear_state()
    st.session_state["ui_language"] = "de"
    yield
    _clear_state()


class Ui:
    """Records what render_conflict_analysis draws, in call order."""

    def __init__(self):
        self.events: list[tuple] = []

    def kind(self, name: str) -> list[tuple]:
        return [e for e in self.events if e[0] == name]

    def texts(self, name: str) -> list[str]:
        return [e[1] for e in self.kind(name)]

    def frames(self):
        """Underlying DataFrames of every st.dataframe call, in order (Stylers unwrapped)."""
        return [e[1].data if isinstance(e[1], Styler) else e[1] for e in self.kind("dataframe")]

    def dataframe_calls(self):
        return self.kind("dataframe")

    def card_titles(self) -> list[str]:
        marker = '<span class="zp-card-title">'
        out = []
        for body in self.texts("markdown"):
            if marker in body:
                out.append(body.split(marker, 1)[1].split("</span>", 1)[0])
        return out

    def bullets(self) -> list[str]:
        return [body for body in self.texts("markdown") if body.startswith("- ")]

    def expander_labels(self) -> list[str]:
        return [e[1] for e in self.kind("expander")]

    def fingerprint(self) -> list[tuple]:
        """Comparable, uuid-free image of everything drawn (Stylers reduced to their data)."""
        out = []
        for event in self.events:
            if event[0] == "dataframe":
                data = event[1].data if isinstance(event[1], Styler) else event[1]
                out.append(("dataframe", data.to_csv(), isinstance(event[1], Styler)))
            else:
                out.append(event)
        return out


@pytest.fixture
def ui(monkeypatch) -> Ui:
    rec = Ui()

    def text_fn(name):
        def fn(body="", *args, **kwargs):
            rec.events.append((name, body))

        return fn

    for name in ("subheader", "info", "error", "success", "warning", "caption", "markdown", "write"):
        monkeypatch.setattr(st, name, text_fn(name))

    def dataframe(data, *args, **kwargs):
        rec.events.append(("dataframe", data, kwargs))

    def expander(label, expanded=False, **kwargs):
        rec.events.append(("expander", label, expanded))
        return nullcontext()

    monkeypatch.setattr(st, "dataframe", dataframe)
    monkeypatch.setattr(st, "expander", expander)
    monkeypatch.setattr(st, "container", lambda *a, **k: nullcontext())
    monkeypatch.setattr(st, "popover", lambda *a, **k: nullcontext())
    return rec


def mod(title, modul_nr, kurs_nr=None, day=MONDAY, start="08:15", end="10:00", **kwargs):
    kwargs.setdefault("wochentag", WEEKDAYS[day.weekday()] if day else "montag")
    return make_module(
        modulname=title, modul_nr=modul_nr, kurs_nr=kurs_nr, datum=day, startzeit=start, endzeit=end, **kwargs
    )


def render(selected, conflicts=None, all_modules=None):
    if conflicts is None:
        conflicts = find_time_conflicts(selected)
    tab_conflicts.render_conflict_analysis(conflicts, selected, selected if all_modules is None else all_modules)


def clash_pair(**second):
    """Two Master courses on Monday 2027-03-01 overlapping 09:00-10:00 (60 min)."""
    a = mod("Statistik", "M1", "M1-1")
    b = mod("Methoden", "M2", "M2-1", start="09:00", end="11:00", **second)
    return a, b


def set_period_absence(start=MONDAY, end=MONDAY + timedelta(days=6)):
    st.session_state["absence_period_enabled"] = True
    st.session_state["absence_period_start"] = start
    st.session_state["absence_period_end"] = end


def conflict_table(ui_rec):
    """The per-session table inside the 'details' expander (first dataframe)."""
    return ui_rec.frames()[0]


# =============================================================== empty / hints


def test_always_starts_with_the_localized_subheader(ui):
    render([])
    assert ui.texts("subheader") == ["Konfliktanalyse"]


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_subheader_and_empty_hint_follow_the_language(ui, lang):
    st.session_state["ui_language"] = lang
    render([])
    assert ui.texts("subheader") == [get_text(lang, "conflicts.subheader")]
    assert ui.texts("info") == [get_text(lang, "conflicts.empty_hint")]


def test_empty_selection_shows_only_the_hint_and_nothing_else(ui):
    render([])
    assert ui.texts("info") == [t("conflicts.empty_hint")]
    assert ui.kind("dataframe") == [] and ui.kind("error") == [] and ui.kind("success") == []
    assert ui.kind("expander") == [] and ui.card_titles() == []


def test_empty_selection_with_empty_everything(ui):
    tab_conflicts.render_conflict_analysis([], [], [])
    assert ui.texts("info") == [t("conflicts.empty_hint")]


def test_empty_selection_but_absence_hits_in_all_data_skips_the_hint(ui):
    set_period_absence()
    inside = mod("Statistik", "M1", "M1-1")
    render([], all_modules=[inside])
    assert t("conflicts.empty_hint") not in ui.texts("info")
    # nothing selected -> "no absence conflicts in the current selection", plus the all-data table
    assert ui.texts("success") == [t("conflicts.none"), t("conflicts.absence_selected_none")]
    assert t("conflicts.absence_course_none") in ui.texts("info")
    assert ui.texts("caption")[-1] == t("conflicts.absence_all_caption", count=1)
    assert len(ui.frames()) == 1 and len(ui.frames()[0]) == 1


def test_empty_selection_and_unaffected_all_data_still_shows_the_hint(ui):
    set_period_absence()
    outside = mod("Statistik", "M1", "M1-1", day=date(2027, 4, 12))
    render([], all_modules=[outside])
    assert ui.texts("info") == [t("conflicts.empty_hint")]


# ============================================================ headline message


def test_selection_without_any_problem_reports_all_clear(ui):
    a = mod("Statistik", "M1", "M1-1")
    b = mod("Methoden", "M2", "M2-1", start="10:15", end="12:00")
    render([a, b])
    assert ui.texts("success")[0] == t("conflicts.none")
    assert ui.kind("error") == [] and ui.kind("warning") == []
    assert ui.card_titles()[0] == t("conflicts.absence_title").strip("*")


def test_back_to_back_sessions_are_not_a_conflict(ui):
    a = mod("Statistik", "M1", "M1-1", start="08:00", end="10:00")
    b = mod("Methoden", "M2", "M2-1", start="10:00", end="12:00")
    render([a, b])
    assert ui.kind("error") == []
    assert ui.texts("success")[0] == t("conflicts.none")


def test_conflicts_are_reported_as_an_error_with_the_number_of_pairs(ui):
    a, b = clash_pair()
    render([a, b])
    assert ui.texts("error") == [t("conflicts.found", count=1)]
    assert t("conflicts.none") not in ui.texts("success")


def test_conflict_count_is_taken_from_the_given_pairs_not_recomputed(ui):
    """Caller computes the pairs once (see docstring); the tab must use exactly those."""
    a, b = clash_pair()
    c3 = mod("Klinik", "M3", "M3-1", start="09:30", end="10:30")
    render([a, b, c3], conflicts=[(a, b)])
    assert ui.texts("error") == [t("conflicts.found", count=1)]
    assert len(conflict_table(ui)) == 1


def test_three_way_overlap_counts_three_pairs(ui):
    a, b = clash_pair()
    c3 = mod("Klinik", "M3", "M3-1", start="09:30", end="10:30")
    render([a, b, c3])
    assert ui.texts("error") == [t("conflicts.found", count=3)]
    assert len(conflict_table(ui)) == 3


def test_no_time_conflict_but_absence_conflict_gets_the_mixed_warning(ui):
    set_period_absence()
    a = mod("Statistik", "M1", "M1-1")
    render([a])
    assert ui.texts("warning")[0] == t("conflicts.none_time_but_absence")
    assert t("conflicts.none") not in ui.texts("success")
    assert ui.kind("error") == []


def test_absence_outside_the_selection_does_not_trigger_the_mixed_warning(ui):
    set_period_absence()
    selected = mod("Statistik", "M1", "M1-1", day=date(2027, 5, 3))
    elsewhere = mod("Methoden", "M2", "M2-1")
    render([selected], all_modules=[selected, elsewhere])
    assert ui.texts("success")[0] == t("conflicts.none")
    assert t("conflicts.none_time_but_absence") not in ui.texts("warning")


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_headline_texts_in_every_language(ui, lang):
    st.session_state["ui_language"] = lang
    a, b = clash_pair()
    render([a, b])
    assert ui.texts("error") == [get_text(lang, "conflicts.found", count=1)]


def test_headline_texts_differ_between_languages():
    assert len({get_text(lang, "conflicts.found", count=2) for lang in ("de", "en", "fr")}) == 3


# ======================================================== conflict detail table


def test_conflict_detail_table_has_exactly_the_documented_columns_in_order(ui):
    a, b = clash_pair()
    render([a, b])
    assert list(conflict_table(ui).columns) == [
        c("date"),
        c("weekday"),
        c("module_1"),
        c("module_2"),
        c("time_1"),
        c("time_2"),
        c("overlap_min"),
        c("conflict_type"),
    ]


def test_conflict_detail_row_values(ui):
    a, b = clash_pair()
    render([a, b])
    row = conflict_table(ui).iloc[0]
    assert row[c("date")] == "2027-03-01"
    assert row[c("weekday")] == "Montag"
    assert row[c("module_1")] == "M1 / M1-1 - Statistik"
    assert row[c("module_2")] == "M2 / M2-1 - Methoden"
    assert row[c("time_1")] == "08:15 - 10:00"
    assert row[c("time_2")] == "09:00 - 11:00"
    assert row[c("overlap_min")] == 60
    assert row[c("conflict_type")] == t("conflicts.origin.master_master")


def test_overlap_minutes_for_contained_interval_is_the_shorter_session(ui):
    a = mod("Statistik", "M1", "M1-1", start="08:00", end="12:00")
    b = mod("Methoden", "M2", "M2-1", start="09:30", end="10:15")
    render([a, b])
    assert conflict_table(ui).iloc[0][c("overlap_min")] == 45


def test_left_side_is_the_row_that_comes_first_in_the_selection(ui):
    a, b = clash_pair()
    render([b, a])
    row = conflict_table(ui).iloc[0]
    assert row[c("module_1")] == _module_label(b)
    assert row[c("module_2")] == _module_label(a)
    assert row[c("time_1")] == "09:00 - 11:00"


def test_details_expander_is_collapsed_and_counts_sessions_not_pairs(ui):
    a1, b1 = clash_pair()
    a2 = mod("Statistik", "M1", "M1-1", day=MONDAY + timedelta(days=7))
    b2 = mod("Methoden", "M2", "M2-1", day=MONDAY + timedelta(days=7), start="09:00", end="11:00")
    render([a1, b1, a2, b2])
    event = ui.kind("expander")[0]
    assert event[1] == t("conflicts.details_expander", count=2)
    assert event[2] is False
    # two clashing sessions, but ONE pair of courses in the plain-language list
    assert len(ui.bullets()) == 1


def test_detail_table_drops_helper_and_percentage_columns(ui):
    a, b = clash_pair()
    render([a, b])
    columns = list(conflict_table(ui).columns)
    assert "_module_1_chart_label" not in columns and "_module_2_chart_label" not in columns
    assert c("overlap_pct_module_1") not in columns and c("overlap_pct_module_2") not in columns


def test_detail_table_is_sorted_by_date_then_longest_overlap_first(ui):
    later = MONDAY + timedelta(days=7)
    a1 = mod("Statistik", "M1", "M1-1", day=later, start="08:00", end="10:00")
    b1 = mod("Methoden", "M2", "M2-1", day=later, start="09:30", end="11:00")  # 30 min, later date
    a2 = mod("Statistik", "M1", "M1-1", day=MONDAY, start="08:00", end="10:00")
    b2 = mod("Methoden", "M2", "M2-1", day=MONDAY, start="08:30", end="10:00")  # 90 min, early date
    c3 = mod("Klinik", "M3", "M3-1", day=MONDAY, start="09:00", end="09:20")  # 20 min with both of them
    render([a1, b1, a2, b2, c3])
    table = conflict_table(ui)
    assert list(table[c("date")]) == ["2027-03-01"] * 3 + ["2027-03-08"]
    assert list(table[c("overlap_min")]) == [90, 20, 20, 30]


def test_detail_table_overlap_column_uses_a_light_to_dark_red_ramp(ui):
    a2 = mod("Statistik", "M1", "M1-1", day=MONDAY, start="08:00", end="10:00")
    b2 = mod("Methoden", "M2", "M2-1", day=MONDAY, start="08:30", end="10:00")  # 90 min
    c3 = mod("Klinik", "M3", "M3-1", day=MONDAY, start="09:00", end="09:20")  # 20 min
    render([a2, b2, c3])
    call = ui.dataframe_calls()[0]
    assert isinstance(call[1], Styler)
    html = call[1].to_html()
    assert "rgb(255, 245, 240)" in html  # the smallest overlap gets the lightest tint
    assert "rgb(103, 0, 13)" in html  # the largest the darkest
    assert call[2]["hide_index"] is True
    config = call[2]["column_config"][c("overlap_min")]
    assert config["label"] == c("overlap_min")
    assert config["type_config"]["format"] == "%d min"


def test_undated_conflict_shows_the_unknown_date_placeholder(ui):
    a = make_module(modulname="Statistik", modul_nr="M1", kurs_nr="M1-1")
    b = make_module(modulname="Methoden", modul_nr="M2", kurs_nr="M2-1", startzeit="09:00", endzeit="11:00")
    render([a, b])
    assert conflict_table(ui).iloc[0][c("date")] == t("common.unknown_date")
    assert ui.texts("error") == [t("conflicts.found", count=1)]


def test_unicode_titles_survive_into_the_table(ui):
    a = mod("Psychopathologie und Prävention", "M1", "M1-1")
    b = mod("Évaluation psychologique - Übung", "M2", "M2-1", start="09:00", end="11:00")
    render([a, b])
    row = conflict_table(ui).iloc[0]
    assert "Prävention" in row[c("module_1")]
    assert "Évaluation psychologique - Übung" in row[c("module_2")]


@pytest.mark.parametrize("lang,weekday", [("de", "Montag"), ("en", "Monday"), ("fr", "Lundi")])
def test_detail_table_columns_and_weekday_are_localized(ui, lang, weekday):
    st.session_state["ui_language"] = lang
    a, b = clash_pair()
    render([a, b])
    table = conflict_table(ui)
    assert table.iloc[0][get_text(lang, "col.weekday")] == weekday
    assert get_text(lang, "col.overlap_min") in table.columns
    assert table.iloc[0][get_text(lang, "col.conflict_type")] == get_text(lang, "conflicts.origin.master_master")


# ========================================== helper columns before the drop


@pytest.fixture
def full_conflict_frame(monkeypatch):
    """
    The wide conflict frame as built BEFORE the tab drops the helper columns
    (chart labels, overlap percentages) for display. Captured by wrapping
    DataFrame.drop, since nothing the student sees carries those columns.
    """
    seen = []
    original = pd.DataFrame.drop

    def spy(self, *args, **kwargs):
        if "_module_1_chart_label" in list(kwargs.get("columns", [])):
            seen.append(self.copy())
        return original(self, *args, **kwargs)

    monkeypatch.setattr(pd.DataFrame, "drop", spy)
    return seen


def test_overlap_percentages_are_relative_to_each_sessions_own_duration(ui, full_conflict_frame):
    a = mod("Statistik", "M1", "M1-1", start="08:00", end="09:30")  # 90 min
    b = mod("Methoden", "M2", "M2-1", start="09:00", end="10:00")  # 60 min, overlap 30 min
    render([a, b])
    (frame,) = full_conflict_frame
    row = frame.iloc[0]
    assert row[c("overlap_min")] == 30
    assert row[c("overlap_pct_module_1")] == 33.3  # 30 of the longer session
    assert row[c("overlap_pct_module_2")] == 50.0  # 30 of the shorter session


def test_overlap_percentage_of_a_fully_contained_session_is_one_hundred(ui, full_conflict_frame):
    long_ = mod("Statistik", "M1", "M1-1", start="08:00", end="12:00")  # 240 min
    short = mod("Methoden", "M2", "M2-1", start="09:30", end="10:15")  # 45 min, fully inside
    render([long_, short])
    row = full_conflict_frame[0].iloc[0]
    assert row[c("overlap_pct_module_1")] == 18.8  # 45 / 240 = 18.75 -> one decimal
    assert row[c("overlap_pct_module_2")] == 100.0
    # the sides follow the selection order: swapping them swaps the percentages
    full_conflict_frame.clear()
    render([short, long_])
    row = full_conflict_frame[0].iloc[0]
    assert row[c("overlap_pct_module_1")] == 100.0
    assert row[c("overlap_pct_module_2")] == 18.8


@pytest.mark.parametrize("zero_side", ["left", "right"])
def test_zero_length_session_in_a_given_pair_gives_zero_percent_not_a_crash(ui, full_conflict_frame, zero_side):
    point = mod("Statistik", "M1", "M1-1", start="09:00", end="09:30")
    point.endzeit = point.startzeit  # the model validator forbids this; the tab still guards the division
    assert point.duration_minutes == 0
    normal = mod("Methoden", "M2", "M2-1", start="08:00", end="10:00")
    pair = (point, normal) if zero_side == "left" else (normal, point)
    render([point, normal], conflicts=[pair])
    row = full_conflict_frame[0].iloc[0]
    assert row[c("overlap_min")] == 0
    assert row[c("overlap_pct_module_1")] == 0.0
    assert row[c("overlap_pct_module_2")] == 0.0
    assert ui.texts("error") == [t("conflicts.found", count=1)]


def test_chart_helper_labels_are_short_and_carry_the_zusatz_prefix_per_side(ui, full_conflict_frame):
    long_title = "Wissenschaftstheoretische und methodologische Grundlagen der Psychologie"
    z = mod(long_title, "Z1", "Z1-1", ist_zusatzmodul=True)
    a = mod("Statistik", "M1", "M1-1", start="09:00", end="11:00")
    render([z, a])
    row = full_conflict_frame[0].iloc[0]
    assert row["_module_1_chart_label"] == "🎓 " + tab_conflicts._module_legend_label(z)
    assert row["_module_2_chart_label"] == "M1-1 - Statistik"
    assert len(row["_module_1_chart_label"]) < len(row[c("module_1")])
    full_conflict_frame.clear()
    render([a, z])
    row = full_conflict_frame[0].iloc[0]
    assert row["_module_1_chart_label"] == "M1-1 - Statistik"
    assert row["_module_2_chart_label"] == "🎓 " + tab_conflicts._module_legend_label(z)


# ===================================================== Zusatzmodul decoration


def test_zusatzmodul_gets_the_graduation_cap_prefix_only_on_its_side(ui):
    a = mod("Statistik", "M1", "M1-1")
    z = mod("Einfuehrung", "Z1", "Z1-1", start="09:00", end="11:00", ist_zusatzmodul=True)
    render([a, z])
    row = conflict_table(ui).iloc[0]
    assert row[c("module_1")] == "M1 / M1-1 - Statistik"
    assert row[c("module_2")] == "🎓 Z1 / Z1-1 - Einfuehrung"


def test_zusatzmodul_prefix_on_the_left_side(ui):
    z = mod("Einfuehrung", "Z1", "Z1-1", ist_zusatzmodul=True)
    a = mod("Statistik", "M1", "M1-1", start="09:00", end="11:00")
    render([z, a])
    row = conflict_table(ui).iloc[0]
    assert row[c("module_1")] == "🎓 Z1 / Z1-1 - Einfuehrung"
    assert row[c("module_2")] == "M1 / M1-1 - Statistik"


@pytest.mark.parametrize(
    "left_zusatz,right_zusatz,origin_key",
    [
        (False, False, "conflicts.origin.master_master"),
        (True, False, "conflicts.origin.bachelor_master"),
        (False, True, "conflicts.origin.bachelor_master"),
        (True, True, "conflicts.origin.bachelor_bachelor"),
    ],
)
def test_conflict_type_column_classifies_the_origin(ui, left_zusatz, right_zusatz, origin_key):
    a = mod("Statistik", "M1", "M1-1", ist_zusatzmodul=left_zusatz)
    b = mod("Methoden", "M2", "M2-1", start="09:00", end="11:00", ist_zusatzmodul=right_zusatz)
    render([a, b])
    assert conflict_table(ui).iloc[0][c("conflict_type")] == t(origin_key)


def test_origin_breakdown_caption_only_appears_when_zusatzmodule_are_selected(ui):
    a, b = clash_pair()
    render([a, b])
    assert all("Bachelor" not in caption for caption in ui.texts("caption"))


def test_origin_breakdown_caption_counts_bachelor_master_conflicts(ui):
    z = mod("Einfuehrung", "Z1", "Z1-1", ist_zusatzmodul=True)
    a = mod("Statistik", "M1", "M1-1", start="09:00", end="11:00")
    m2 = mod("Methoden", "M2", "M2-1", start="09:30", end="10:30")
    render([z, a, m2])
    # pairs: z/a (B<->M), z/m2 (B<->M), a/m2 (M<->M)
    assert t("conflicts.origin_breakdown_caption", bachelor_master=2, total=3) in ui.texts("caption")


def test_origin_breakdown_caption_with_zero_bachelor_master_among_zusatz_selection(ui):
    z = mod("Einfuehrung", "Z1", "Z1-1", day=date(2027, 3, 9), ist_zusatzmodul=True)
    a, b = clash_pair()
    render([z, a, b])
    assert t("conflicts.origin_breakdown_caption", bachelor_master=0, total=1) in ui.texts("caption")


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_origin_breakdown_caption_is_localized(ui, lang):
    st.session_state["ui_language"] = lang
    z = mod("Einfuehrung", "Z1", "Z1-1", ist_zusatzmodul=True)
    a = mod("Statistik", "M1", "M1-1", start="09:00", end="11:00")
    render([z, a])
    assert get_text(lang, "conflicts.origin_breakdown_caption", bachelor_master=1, total=1) in ui.texts("caption")


# ====================================================== plain-language list


def test_plain_language_card_comes_with_title_caption_and_one_bullet_per_pair(ui):
    a, b = clash_pair()
    render([a, b])
    assert t("conflicts.plain_title") in ui.card_titles()
    assert t("conflicts.plain_caption") in ui.texts("caption")
    assert ui.bullets() == [
        "- " + t("conflicts.plain_line_one", a="M1-1 - Statistik", b="M2-1 - Methoden", dates="2027-03-01")
    ]


def test_plain_sentence_pluralizes_for_several_dates(ui):
    a1, b1 = clash_pair()
    a2 = mod("Statistik", "M1", "M1-1", day=MONDAY + timedelta(days=7))
    b2 = mod("Methoden", "M2", "M2-1", day=MONDAY + timedelta(days=7), start="09:00", end="11:00")
    render([a1, b1, a2, b2])
    (line,) = ui.bullets()
    assert line == "- " + t(
        "conflicts.plain_line", a="M1-1 - Statistik", b="M2-1 - Methoden", count=2, dates="2027-03-01, 2027-03-08"
    )


def _pairs(n):
    """n independent colliding pairs of courses (P<i> vs Q<i>), each on its own Monday."""
    rows = []
    for i in range(n):
        day = MONDAY + timedelta(days=7 * i)
        rows.append(mod(f"Pkurs {i:02d}", f"P{i:02d}", f"P{i:02d}-1", day=day))
        rows.append(mod(f"Qkurs {i:02d}", f"Q{i:02d}", f"Q{i:02d}-1", day=day, start="09:00", end="11:00"))
    return rows


def test_at_most_ten_pairs_are_listed_without_a_more_note(ui):
    render(_pairs(10))
    assert len(ui.bullets()) == 10
    assert not any(cap.startswith("… ") for cap in ui.texts("caption"))
    assert ui.texts("error") == [t("conflicts.found", count=10)]


def test_more_than_ten_pairs_are_truncated_with_a_count_of_the_rest(ui):
    render(_pairs(13))
    assert len(ui.bullets()) == 10
    assert t("conflicts.plain_more", count=3) in ui.texts("caption")
    # the full table still contains every conflicting session
    assert len(conflict_table(ui)) == 13
    assert ui.expander_labels()[0] == t("conflicts.details_expander", count=13)


def test_eleven_pairs_leave_exactly_one_more(ui):
    render(_pairs(11))
    assert len(ui.bullets()) == 10
    assert t("conflicts.plain_more", count=1) in ui.texts("caption")


def test_pair_with_most_dates_is_listed_first(ui):
    rows = _pairs(3)
    # make the LAST pair clash on a second date as well
    extra_day = MONDAY + timedelta(days=7 * 2 + 1)
    rows.append(mod("Pkurs 02", "P02", "P02-1", day=extra_day))
    rows.append(mod("Qkurs 02", "Q02", "Q02-1", day=extra_day, start="09:00", end="11:00"))
    render(rows)
    assert "P02-1 - Pkurs 02" in ui.bullets()[0]
    assert "2 Terminen" in ui.bullets()[0]


def test_exam_with_several_dates_gets_the_may_not_apply_note(ui):
    exam1 = mod("Statistik Pruefung", "M1", "M1-1", day=date(2027, 6, 28), start="08:00", end="12:00", ist_pruefung=True)
    exam2 = mod("Statistik Pruefung", "M1", "M1-1", day=date(2027, 6, 29), start="08:00", end="12:00", ist_pruefung=True)
    other = mod("Methoden", "M2", "M2-1", day=date(2027, 6, 28), start="09:00", end="11:00")
    render([exam1, exam2, other])
    (line,) = ui.bullets()
    assert line.endswith(t("conflicts.maybe_note"))


def test_exam_with_a_single_date_has_no_may_not_apply_note(ui):
    exam = mod("Statistik Pruefung", "M1", "M1-1", day=date(2027, 6, 28), start="08:00", end="12:00", ist_pruefung=True)
    other = mod("Methoden", "M2", "M2-1", day=date(2027, 6, 28), start="09:00", end="11:00")
    render([exam, other])
    (line,) = ui.bullets()
    assert t("conflicts.maybe_note") not in line


def test_plain_line_marks_zusatzmodul_with_the_cap_prefix(ui):
    z = mod("Einfuehrung", "Z1", "Z1-1", ist_zusatzmodul=True)
    a = mod("Statistik", "M1", "M1-1", start="09:00", end="11:00")
    render([z, a])
    (line,) = ui.bullets()
    assert "**🎓 Z1-1 - Einfuehrung**" in line


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_plain_line_is_localized(ui, lang):
    st.session_state["ui_language"] = lang
    a, b = clash_pair()
    render([a, b])
    assert ui.bullets() == [
        "- " + get_text(lang, "conflicts.plain_line_one", a="M1-1 - Statistik", b="M2-1 - Methoden", dates="2027-03-01")
    ]


# ============================================================ group overview


def _group_rows():
    ga = mod("Vertiefung Digitalisierung Gruppe A", "DIG1", "DIG1-2")
    gb = mod("Vertiefung Digitalisierung Gruppe B", "DIG1", "DIG1-2", day=date(2027, 3, 2))
    akp = mod("Decision-making Theory", "AKP10", "AKP10-1")
    return ga, gb, akp


def test_group_overview_card_is_rendered_for_courses_with_groups(ui):
    ga, gb, akp = _group_rows()
    render([ga, gb, akp])
    assert t("conflicts.groups_title") in ui.card_titles()
    group_table = next(f for f in ui.frames() if c("group") in f.columns)
    by_group = {row[c("group")]: row for _, row in group_table.iterrows()}
    assert by_group["Gruppe A"][c("status")] == t("conflicts.groups_status_conflict")
    assert by_group["Gruppe B"][c("status")] == t("conflicts.groups_status_free")
    hint = t("conflicts.groups_free_hint", course="DIG1-2 - Vertiefung Digitalisierung", groups="Gruppe B")
    assert hint in ui.texts("caption")


def test_group_overview_is_absent_without_multi_group_courses(ui):
    a, b = clash_pair()
    render([a, b])
    assert t("conflicts.groups_title") not in ui.card_titles()
    assert not any(c("group") in f.columns for f in ui.frames())


# ====================================================== Passerelle critical card


def _passerelle_state():
    st.session_state["processed_modules_zusatz"] = ["placeholder"]


def _zusatz_course(first_day, n=3, start="08:15", end="10:00"):
    return [
        mod(
            "Einfuehrung Psychologie",
            "Z1",
            "Z1-1",
            day=first_day + timedelta(days=7 * i),
            start=start,
            end=end,
            ist_zusatzmodul=True,
        )
        for i in range(n)
    ]


def _master_course(first_day, n=3, start="08:15", end="10:00"):
    return [
        mod("Methoden", "M2", "M2-1", day=first_day + timedelta(days=7 * i), start=start, end=end) for i in range(n)
    ]


def critical_table(ui_rec):
    return next(f for f in ui_rec.frames() if c("affected_early_session") in f.columns)


def test_passerelle_card_is_hidden_without_a_zusatzmodule_upload(ui):
    a, b = clash_pair(ist_zusatzmodul=True)
    render([a, b])
    assert t("conflicts.passerelle_critical_title").strip("*") not in ui.card_titles()
    assert t("passerelle_critical.why_expander_title") not in ui.expander_labels()


@pytest.mark.parametrize("value", [[], None, "", ()])
def test_passerelle_card_is_hidden_for_falsy_upload_state(ui, value):
    st.session_state["processed_modules_zusatz"] = value
    a, b = clash_pair(ist_zusatzmodul=True)
    render([a, b])
    assert t("conflicts.passerelle_critical_title").strip("*") not in ui.card_titles()


def test_passerelle_card_reports_none_when_no_critical_conflict(ui):
    _passerelle_state()
    a, b = clash_pair()
    render([a, b])
    assert t("conflicts.passerelle_critical_title").strip("*") in ui.card_titles()
    assert t("conflicts.passerelle_critical_caption") in ui.texts("caption")
    assert t("conflicts.passerelle_critical_none") in ui.texts("success")
    assert not any(c("affected_early_session") in f.columns for f in ui.frames())


def test_passerelle_card_ignores_a_master_vs_master_first_session_clash(ui):
    _passerelle_state()
    a, b = clash_pair()  # both Master, both on their first session
    render([a, b])
    assert t("conflicts.passerelle_critical_none") in ui.texts("success")


def test_passerelle_expander_is_shown_collapsed_when_conflicts_exist(ui):
    _passerelle_state()
    render(_zusatz_course(MONDAY) + _master_course(MONDAY))
    assert ui.expander_labels().count(t("passerelle_critical.why_expander_title")) == 1
    event = next(e for e in ui.kind("expander") if e[1] == t("passerelle_critical.why_expander_title"))
    assert event[2] is False
    assert t("passerelle_critical.why_body") in ui.texts("markdown")
    assert t("passerelle_critical.tips_body") in ui.texts("markdown")


def test_passerelle_expander_is_shown_even_when_there_is_no_critical_conflict(ui):
    _passerelle_state()
    render(_zusatz_course(MONDAY) + _master_course(MONDAY + timedelta(days=1)))
    assert t("conflicts.passerelle_critical_none") in ui.texts("success")
    assert t("passerelle_critical.why_expander_title") in ui.expander_labels()
    assert t("passerelle_critical.why_body") in ui.texts("markdown")


def test_first_session_clash_of_zusatz_and_master_is_listed_with_both_notes(ui):
    _passerelle_state()
    z_rows = _zusatz_course(MONDAY)
    m_rows = _master_course(MONDAY, start="09:00", end="11:00")
    render(z_rows + m_rows)
    table = critical_table(ui)
    # sessions 1 and 2 of both courses collide; the 3rd pair is not critical
    assert len(table) == 2
    first = table.iloc[0]
    assert first[c("date")] == "2027-03-01"
    assert first[c("weekday")] == "Montag"
    assert first[c("module_1")] == "🎓 Z1 / Z1-1 - Einfuehrung Psychologie"
    assert first[c("module_2")] == "M2 / M2-1 - Methoden"
    assert first[c("time_1")] == "08:15 - 10:00"
    assert first[c("time_2")] == "09:00 - 11:00"
    note_z = t("conflicts.passerelle_critical.session_note", position=1, module=_module_label(z_rows[0]))
    note_m = t("conflicts.passerelle_critical.session_note", position=1, module=_module_label(m_rows[0]))
    assert first[c("affected_early_session")] == f"{note_z}; {note_m}"
    second = table.iloc[1]
    assert second[c("date")] == "2027-03-08"
    note_z2 = t("conflicts.passerelle_critical.session_note", position=2, module=_module_label(z_rows[1]))
    note_m2 = t("conflicts.passerelle_critical.session_note", position=2, module=_module_label(m_rows[1]))
    assert second[c("affected_early_session")] == f"{note_z2}; {note_m2}"
    assert t("conflicts.passerelle_critical_none") not in ui.texts("success")


def test_clash_on_late_sessions_only_is_not_critical(ui):
    _passerelle_state()
    # zusatz: sessions 1+2 at a free hour, 3rd session Mon 03-15 08:15
    z_early = [
        mod(
            "Einfuehrung Psychologie",
            "Z1",
            "Z1-1",
            day=MONDAY + timedelta(days=7 * i),
            start="16:00",
            end="17:00",
            ist_zusatzmodul=True,
        )
        for i in range(2)
    ]
    z_late = mod("Einfuehrung Psychologie", "Z1", "Z1-1", day=MONDAY + timedelta(days=14), ist_zusatzmodul=True)
    # master: sessions 1-3 on 02-22, 03-01, 03-08 (none clashing); the 4th on 03-15 clashes with z_late (positions 3 / 4)
    m_rows = _master_course(MONDAY - timedelta(days=7), n=4)
    render(z_early + [z_late] + m_rows)
    assert ui.texts("error") == [t("conflicts.found", count=1)]
    assert t("conflicts.passerelle_critical_none") in ui.texts("success")


@pytest.mark.parametrize("zusatz_first", [True, False])
def test_only_one_protected_side_gives_a_single_note(ui, zusatz_first):
    _passerelle_state()
    z_rows = _zusatz_course(MONDAY, n=3)  # positions 1, 2, 3 on 03-01, 03-08, 03-15
    # the master course has a single session, on 03-15: its first, while that is only the zusatz course's 3rd
    m_row = [mod("Methoden", "M2", "M2-1", day=MONDAY + timedelta(days=14), start="09:00", end="11:00")]
    render(z_rows + m_row if zusatz_first else m_row + z_rows)
    table = critical_table(ui)
    assert len(table) == 1
    expected = t("conflicts.passerelle_critical.session_note", position=1, module=_module_label(m_row[0]))
    assert table.iloc[0][c("affected_early_session")] == expected


def test_critical_table_is_sorted_by_date(ui):
    _passerelle_state()
    z_rows = _zusatz_course(MONDAY, n=2)
    m_rows = _master_course(MONDAY, n=2, start="09:00", end="11:00")
    render(list(reversed(z_rows)) + list(reversed(m_rows)))
    assert list(critical_table(ui)[c("date")]) == ["2027-03-01", "2027-03-08"]


def test_critical_table_orders_rows_with_the_same_date_label_by_weekday_name(ui):
    _passerelle_state()
    # undated Master slots (left side, listed Monday first) clash with the dated first sessions of a Zusatzmodul:
    # both rows then carry the same "unknown date" label, so the weekday name breaks the tie, ascending
    m_mon = mod("Methoden", "M2", "M2-1", day=None, wochentag="montag", start="09:00", end="11:00")
    m_tue = mod("Methoden", "M2", "M2-1", day=None, wochentag="dienstag", start="09:00", end="11:00")
    z_mon = mod("Einfuehrung", "Z1", "Z1-1", day=MONDAY, ist_zusatzmodul=True)
    z_tue = mod("Einfuehrung", "Z1", "Z1-1", day=MONDAY + timedelta(days=1), ist_zusatzmodul=True)
    render([m_mon, m_tue, z_mon, z_tue])
    table = critical_table(ui)
    assert list(table[c("date")]) == [t("common.unknown_date")] * 2
    assert list(table[c("weekday")]) == ["Dienstag", "Montag"]


def test_critical_table_has_a_flat_danger_tint_on_every_cell(ui):
    _passerelle_state()
    render(_zusatz_course(MONDAY, n=2) + _master_course(MONDAY, n=2, start="09:00", end="11:00"))
    call = next(
        e for e in ui.dataframe_calls() if isinstance(e[1], Styler) and c("affected_early_session") in e[1].data.columns
    )
    styler = call[1]
    styler._compute()
    cells = len(styler.data) * len(styler.data.columns)
    assert len(styler.ctx) == cells
    assert all(("background-color", "var(--zp-danger-bg)") in props for props in styler.ctx.values())
    assert call[2]["hide_index"] is True


def test_card_titles_never_show_markdown_asterisks(ui):
    _passerelle_state()
    render(_zusatz_course(MONDAY, n=1) + _master_course(MONDAY, n=1))
    assert ui.card_titles()
    for title in ui.card_titles():
        assert "*" not in title


def test_exam_rows_never_count_as_protected_session_but_the_other_side_can(ui):
    _passerelle_state()
    z_exam = mod("Einfuehrung Pruefung", "Z1", "Z1-1", ist_zusatzmodul=True, ist_pruefung=True)
    m_row = mod("Methoden", "M2", "M2-1", start="09:00", end="11:00")
    render([z_exam, m_row])
    table = critical_table(ui)
    assert len(table) == 1
    expected = t("conflicts.passerelle_critical.session_note", position=1, module=_module_label(m_row))
    assert table.iloc[0][c("affected_early_session")] == expected


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_critical_card_texts_in_other_languages(ui, lang):
    st.session_state["ui_language"] = lang
    _passerelle_state()
    a, b = clash_pair()
    render([a, b])
    assert get_text(lang, "conflicts.passerelle_critical_none") in ui.texts("success")
    assert get_text(lang, "conflicts.passerelle_critical_title").strip("*") in ui.card_titles()
    assert get_text(lang, "passerelle_critical.why_expander_title") in ui.expander_labels()


# =============================================== absence + attendance section


def test_attendance_table_is_shown_even_without_any_absence_rule(ui):
    a = mod("Statistik", "M1", "M1-1")
    render([a])
    assert ui.texts("markdown")[-1] == t("conflicts.absence_course_title")
    (table,) = ui.frames()
    assert list(table[c("base_course")]) == ["M1"]
    assert list(table[c("attendable_pct")]) == [100.0]
    assert list(table[c("attendance_status")]) == [t("attendance.status.ok")]
    assert ui.texts("info") == [t("conflicts.absence_none")]


def test_attendance_table_shows_the_empty_hint_when_nothing_is_selected_but_absences_exist(ui):
    set_period_absence()
    inside = mod("Statistik", "M1", "M1-1")
    render([], all_modules=[inside])
    assert t("conflicts.absence_course_none") in ui.texts("info")
    assert not any(c("attendance_status") in f.columns for f in ui.frames())


def test_attendance_table_marks_conflicting_courses_critical(ui):
    a, b = clash_pair()
    render([a, b])
    table = next(f for f in ui.frames() if c("attendance_status") in f.columns)
    assert set(table[c("attendance_status")]) == {t("attendance.status.critical")}
    assert set(table[c("attendable_pct")]) == {0.0}
    assert list(table[c("base_course")]) == ["M1", "M2"]


def test_attendance_table_column_config_and_row_tint(ui):
    a = mod("Statistik", "M1", "M1-1")
    render([a])
    call = ui.dataframe_calls()[0]
    assert call[2]["column_config"][c("attendable_pct")]["type_config"]["format"] == "%.1f %%"
    assert call[2]["hide_index"] is True
    assert "var(--zp-success-bg)" in call[1].to_html()


def test_attendance_warning_tier_for_sixty_percent(ui):
    set_period_absence(MONDAY, MONDAY + timedelta(days=7))  # hits sessions 1 and 2 of 5
    rows = [mod("Statistik", "M1", "M1-1", day=MONDAY + timedelta(days=7 * i)) for i in range(5)]
    render(rows)
    call = next(e for e in ui.dataframe_calls() if c("attendance_status") in e[1].data.columns)
    table = call[1].data
    assert list(table[c("attendable_pct")]) == [60.0]
    assert list(table[c("attendance_status")]) == [t("attendance.status.warning")]
    assert "var(--zp-warning-bg)" in call[1].to_html()


def test_attendance_uses_the_stated_requirement_when_present(ui):
    set_period_absence(MONDAY, MONDAY)  # 1 of 4 sessions lost -> 75 %
    rows = [
        mod("Statistik", "M1", "M1-1", day=MONDAY + timedelta(days=7 * i), anwesenheitspflicht_prozent=80)
        for i in range(4)
    ]
    render(rows)
    table = next(f for f in ui.frames() if c("attendance_status") in f.columns)
    assert list(table[c("attendable_pct")]) == [75.0]
    assert list(table[c("attendance_req_pct")]) == ["80"]
    assert list(table[c("attendance_status")]) == [t("attendance.status.critical")]


def test_absence_in_selection_shows_warning_and_both_tables(ui):
    set_period_absence()
    inside = mod("Statistik", "M1", "M1-1")
    also_inside = mod("Methoden", "M2", "M2-1", day=MONDAY + timedelta(days=1))
    outside = mod("Klinik", "M3", "M3-1", day=date(2027, 4, 12))
    render([inside, outside], all_modules=[inside, also_inside, outside])
    assert t("conflicts.absence_selected_found", count=1) in ui.texts("warning")
    assert t("conflicts.absence_all_caption", count=2) in ui.texts("caption")
    selected_table, all_table = ui.frames()[1], ui.frames()[2]
    assert len(selected_table) == 1 and len(all_table) == 2
    assert selected_table.iloc[0][c("reason")] == t("absence.reason.period")
    assert selected_table.iloc[0][c("module")] == "M1 / M1-1 - Statistik"
    assert selected_table.iloc[0][c("time")] == "08:15 - 10:00"
    assert list(all_table[c("date")]) == ["2027-03-01", "2027-03-02"]
    assert t("conflicts.absence_none") not in ui.texts("info")


def test_absence_rules_set_but_nothing_in_selection_reports_selected_none(ui):
    set_period_absence()
    selected = mod("Klinik", "M3", "M3-1", day=date(2027, 4, 12))
    hit = mod("Statistik", "M1", "M1-1")
    render([selected], all_modules=[selected, hit])
    assert t("conflicts.absence_selected_none") in ui.texts("success")
    assert t("conflicts.absence_all_caption", count=1) in ui.texts("caption")
    assert ui.kind("warning") == []


def test_no_absence_rule_at_all_shows_the_none_info(ui):
    a = mod("Statistik", "M1", "M1-1")
    render([a])
    assert ui.texts("info") == [t("conflicts.absence_none")]
    assert ui.kind("warning") == []


def test_all_data_absence_table_is_capped_at_80_rows_but_caption_counts_all(ui):
    set_period_absence(MONDAY, MONDAY + timedelta(days=200))
    everything = [mod(f"Kurs {i:03d}", f"K{i:03d}", f"K{i:03d}-1", day=MONDAY + timedelta(days=i)) for i in range(100)]
    render([], all_modules=everything)
    assert t("conflicts.absence_all_caption", count=100) in ui.texts("caption")
    all_table = ui.frames()[-1]
    assert len(all_table) == 80
    assert list(all_table[c("date")])[0] == "2027-03-01"


def test_exactly_80_all_data_rows_are_all_shown(ui):
    set_period_absence(MONDAY, MONDAY + timedelta(days=200))
    everything = [mod(f"Kurs {i:03d}", f"K{i:03d}", f"K{i:03d}-1", day=MONDAY + timedelta(days=i)) for i in range(80)]
    render([], all_modules=everything)
    assert len(ui.frames()[-1]) == 80


def test_absence_via_single_date_rule(ui):
    st.session_state["absence_dates_enabled"] = True
    st.session_state["absence_dates_values"] = [date(2027, 3, 1)]
    hit = mod("Statistik", "M1", "M1-1")
    miss = mod("Methoden", "M2", "M2-1", day=date(2027, 3, 9))
    render([hit, miss])
    table = ui.frames()[1]
    assert list(table[c("reason")]) == [t("absence.reason.date")]
    assert t("conflicts.absence_selected_found", count=1) in ui.texts("warning")


def test_absence_via_blocked_weekday_halfday(ui):
    st.session_state["absence_blocked_enabled"] = True
    st.session_state["absence_blocked_days_values"] = ["montag"]
    st.session_state["absence_blocked_day_halfdays"] = {"montag": t("guided.afternoon")}
    morning = mod("Statistik", "M1", "M1-1", start="08:15", end="10:00")
    afternoon = mod("Methoden", "M2", "M2-1", start="14:00", end="16:00")
    render([morning, afternoon])
    table = ui.frames()[1]
    assert len(table) == 1
    assert table.iloc[0][c("module")] == "M2 / M2-1 - Methoden"
    assert table.iloc[0][c("reason")] == t("absence.reason.weekday_halfday", halfday=t("guided.afternoon"))


def test_absence_reasons_are_combined_in_one_cell(ui):
    set_period_absence()
    st.session_state["absence_dates_enabled"] = True
    st.session_state["absence_dates_values"] = [MONDAY]
    render([mod("Statistik", "M1", "M1-1")])
    reason = ui.frames()[1].iloc[0][c("reason")]
    assert reason == f"{t('absence.reason.period')}, {t('absence.reason.date')}"


def test_absence_tables_are_tinted_as_danger_rows(ui):
    set_period_absence()
    render([mod("Statistik", "M1", "M1-1")])
    styled = ui.dataframe_calls()[1][1]
    assert isinstance(styled, Styler)
    assert "var(--zp-danger-bg)" in styled.to_html()


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_absence_section_texts_in_other_languages(ui, lang):
    st.session_state["ui_language"] = lang
    set_period_absence()
    inside = mod("Statistik", "M1", "M1-1")
    render([inside])
    assert get_text(lang, "conflicts.absence_selected_found", count=1) in ui.texts("warning")
    assert get_text(lang, "conflicts.absence_title").strip("*") in ui.card_titles()
    assert get_text(lang, "conflicts.absence_course_title") in ui.texts("markdown")
    reason = ui.frames()[1].iloc[0][get_text(lang, "col.reason")]
    assert reason == get_text(lang, "absence.reason.period")


# ===================================================== order and robustness


def test_sections_appear_in_the_documented_order(ui):
    _passerelle_state()
    set_period_absence()
    z_rows = _zusatz_course(MONDAY, n=1)
    m_rows = _master_course(MONDAY, n=1, start="09:00", end="11:00")
    render(z_rows + m_rows)
    kinds = [e[0] for e in ui.events]
    assert kinds[0] == "subheader"
    assert kinds.index("error") < kinds.index("expander")
    titles = ui.card_titles()
    critical_title = t("conflicts.passerelle_critical_title").strip("*")
    absence_title = t("conflicts.absence_title").strip("*")
    assert titles.index(t("conflicts.plain_title")) < titles.index(critical_title) < titles.index(absence_title)


def test_render_does_not_mutate_its_inputs(ui):
    set_period_absence()
    a, b = clash_pair()
    selected, everything = [a, b], [a, b]
    conflicts = find_time_conflicts(selected)
    before = (list(selected), list(everything), list(conflicts), a.model_dump(), b.model_dump())
    tab_conflicts.render_conflict_analysis(conflicts, selected, everything)
    assert (selected, everything, conflicts, a.model_dump(), b.model_dump()) == before


def test_rendering_twice_gives_identical_output(ui):
    set_period_absence()
    a, b = clash_pair()
    render([a, b])
    first = ui.fingerprint()
    ui.events.clear()
    render([a, b])
    assert ui.fingerprint() == first
    assert any(kind == "dataframe" for kind, *_ in first)


def test_duplicate_rows_do_not_count_as_a_conflict(ui):
    a = mod("Statistik", "M1", "M1-1")
    twin = mod("Statistik", "M1", "M1-1")
    render([a, twin])
    assert ui.kind("error") == []


def test_same_course_groups_never_conflict_with_each_other_in_the_tab(ui):
    ga = mod("Seminar Gruppe A", "DIG1", "DIG1-2")
    gb = mod("Seminar Gruppe B", "DIG1", "DIG1-2")
    render([ga, gb])
    assert ui.kind("error") == []
    assert ui.texts("success")[0] == t("conflicts.none")


def test_modules_without_ids_still_render_a_conflict_row(ui):
    a = make_module(modulname="Alpha", datum=MONDAY)
    b = make_module(modulname="Beta", datum=MONDAY, startzeit="09:00", endzeit="11:00")
    render([a, b])
    row = conflict_table(ui).iloc[0]
    assert row[c("module_1")] == "Alpha" and row[c("module_2")] == "Beta"
    assert row[c("overlap_min")] == 60


def test_conflict_table_is_a_real_dataframe(ui):
    a, b = clash_pair()
    render([a, b])
    assert isinstance(conflict_table(ui), pd.DataFrame)


# ================================================================== AppTest


def _script() -> str:
    return (
        "import sys\n"
        f"sys.path.insert(0, r{SRC!r})\n"
        "import streamlit as st\n"
        "import tab_conflicts\n"
        "tab_conflicts.render_conflict_analysis(\n"
        "    st.session_state['_conf'], st.session_state['_sel'], st.session_state['_all']\n"
        ")\n"
    )


def run_tab(selected, all_modules=None, lang="de", zusatz=None):
    at = AppTest.from_string(_script(), default_timeout=30)
    at.session_state["_conf"] = find_time_conflicts(selected)
    at.session_state["_sel"] = selected
    at.session_state["_all"] = selected if all_modules is None else all_modules
    at.session_state["ui_language"] = lang
    if zusatz is not None:
        at.session_state["processed_modules_zusatz"] = zusatz
    at.run()
    assert not at.exception, at.exception
    return at


def test_apptest_conflict_run_shows_error_expander_and_table():
    a, b = clash_pair()
    at = run_tab([a, b])
    assert at.subheader[0].value == "Konfliktanalyse"
    assert [e.value for e in at.error] == [t("conflicts.found", count=1)]
    assert [e.label for e in at.expander] == [t("conflicts.details_expander", count=1)]
    assert any("M1-1 - Statistik" in md.value and "M2-1 - Methoden" in md.value for md in at.markdown)
    frame = at.dataframe[0].value
    assert frame.iloc[0][c("overlap_min")] == 60


def test_apptest_empty_selection_shows_hint():
    at = run_tab([])
    assert [i.value for i in at.info] == [t("conflicts.empty_hint")]
    assert len(at.dataframe) == 0


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_apptest_language_switch(lang):
    a, b = clash_pair()
    at = run_tab([a, b], lang=lang)
    assert at.subheader[0].value == get_text(lang, "conflicts.subheader")
    assert [e.value for e in at.error] == [get_text(lang, "conflicts.found", count=1)]


def test_apptest_passerelle_card_with_critical_conflict():
    z = mod("Einfuehrung", "Z1", "Z1-1", ist_zusatzmodul=True)
    m = mod("Methoden", "M2", "M2-1", start="09:00", end="11:00")
    at = run_tab([z, m], zusatz=[z])
    assert t("passerelle_critical.why_expander_title") in [e.label for e in at.expander]
    critical = next(d.value for d in at.dataframe if c("affected_early_session") in d.value.columns)
    assert len(critical) == 1
    assert t("conflicts.passerelle_critical_none") not in [s.value for s in at.success]
