"""
Direct tests for src/charts.py: the Plotly figure builders (semester heat map,
semester grid, weekly grid, weekday bars), the data preparation behind them
(_semester_week_groups, _weekly_timeline_slots, _busiest_weekday) and the
headline / section-title helpers.

The builders only return figures, so everything is asserted on the figure data
a student would actually see: x / y / z / text / customdata, marker colours and
outlines, axis order and ranges, trace counts, legend entries, light vs. dark
theme and the de / en / fr texts. Dates are fixed (2027-03-01 is a Monday) so
nothing depends on the current date.
"""

import types
from datetime import date, time, timedelta

import plotly.graph_objects as go
import pytest
import streamlit as st

import app_settings
import charts
import course_logic
import ui_theme
from i18n import get_text

from .test_app_helpers import make_module

MONDAY = date(2027, 3, 1)  # a Monday
WEEKDAY_KEYS = ["montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag"]

_STATE_KEYS = (
    "ui_language",
    "ui_theme",
    "variant_overrides",
    "absence_period_enabled",
    "absence_period_start",
    "absence_period_end",
    "absence_dates_enabled",
    "absence_dates_values",
    "absence_blocked_enabled",
    "absence_blocked_days_values",
    "absence_blocked_day_halfdays",
)


@pytest.fixture(autouse=True)
def _clean_state():
    """Every test starts (and ends) with a pristine session state in German."""

    def _clear():
        for key in _STATE_KEYS:
            if key in st.session_state:
                del st.session_state[key]

    _clear()
    st.session_state["ui_language"] = "de"
    yield
    _clear()


def _tr(key, lang="de", **kwargs):
    return get_text(lang, key, **kwargs)


def day(offset):
    """MONDAY plus `offset` days."""
    return MONDAY + timedelta(days=offset)


def mod(on=None, **overrides):
    """A module on date `on` (weekday derived from the date, so the two never disagree)."""
    if on is not None:
        overrides.setdefault("datum", on)
        overrides.setdefault("wochentag", WEEKDAY_KEYS[on.weekday()])
    overrides.setdefault("modulname", "Testkurs")
    return make_module(**overrides)


def _line_colors(trace):
    colors = trace.marker.line.color
    return [colors] if isinstance(colors, str) else list(colors)


def _traces_by_name(fig):
    return {trace.name: trace for trace in fig.data}


# ---------------------------------------------------------------------------
# _apply_chart_theme
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_apply_chart_theme_uses_the_active_theme_colours(theme):
    st.session_state["ui_theme"] = theme
    tokens = ui_theme.THEME_TOKENS[theme]
    fig = charts._apply_chart_theme(go.Figure(go.Scatter(x=[1], y=[1])))
    assert fig.layout.font.color == tokens["text"]
    assert fig.layout.legend.font.color == tokens["text"]
    assert fig.layout.xaxis.gridcolor == tokens["border"]
    assert fig.layout.yaxis.gridcolor == tokens["border"]
    assert fig.layout.xaxis.zerolinecolor == tokens["border"]
    assert fig.layout.yaxis.linecolor == tokens["border"]
    assert fig.layout.hoverlabel.bgcolor == tokens["surface"]
    assert fig.layout.hoverlabel.font.color == tokens["text"]
    assert fig.layout.hoverlabel.bordercolor == tokens["border"]


def test_apply_chart_theme_light_and_dark_really_differ():
    st.session_state["ui_theme"] = "light"
    light = charts._apply_chart_theme(go.Figure())
    st.session_state["ui_theme"] = "dark"
    dark = charts._apply_chart_theme(go.Figure())
    assert light.layout.font.color != dark.layout.font.color
    assert light.layout.hoverlabel.bgcolor != dark.layout.hoverlabel.bgcolor


@pytest.mark.parametrize("theme_value", [None, "sepia", ""])
def test_apply_chart_theme_falls_back_to_light_for_missing_or_unknown_theme(theme_value):
    if theme_value is not None:
        st.session_state["ui_theme"] = theme_value
    fig = charts._apply_chart_theme(go.Figure())
    assert fig.layout.font.color == ui_theme.THEME_TOKENS["light"]["text"]


def test_apply_chart_theme_makes_backgrounds_transparent():
    fig = charts._apply_chart_theme(go.Figure())
    assert fig.layout.paper_bgcolor == "rgba(0,0,0,0)"
    assert fig.layout.plot_bgcolor == "rgba(0,0,0,0)"


def test_apply_chart_theme_sets_a_sans_serif_font_family():
    fig = charts._apply_chart_theme(go.Figure())
    assert "Helvetica" in fig.layout.font.family
    assert fig.layout.font.family.endswith("sans-serif")


def test_apply_chart_theme_returns_the_same_figure_object():
    fig = go.Figure()
    assert charts._apply_chart_theme(fig) is fig


def test_apply_chart_theme_is_idempotent():
    fig = go.Figure(go.Scatter(x=[1], y=[1]))
    once = charts._apply_chart_theme(fig).to_dict()
    twice = charts._apply_chart_theme(fig).to_dict()
    assert once == twice


def test_apply_chart_theme_keeps_data_untouched():
    fig = go.Figure(go.Bar(x=["a", "b"], y=[3, 4]))
    charts._apply_chart_theme(fig)
    assert list(fig.data[0].x) == ["a", "b"]
    assert list(fig.data[0].y) == [3, 4]


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_apply_chart_theme_colours_an_existing_title(theme):
    st.session_state["ui_theme"] = theme
    fig = go.Figure()
    fig.update_layout(title_text="Titel")
    charts._apply_chart_theme(fig)
    assert fig.layout.title.font.color == ui_theme.THEME_TOKENS[theme]["text"]
    assert fig.layout.title.text == "Titel"


def test_apply_chart_theme_leaves_an_empty_title_alone():
    fig = charts._apply_chart_theme(go.Figure())
    assert fig.layout.title.font.color is None


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_apply_chart_theme_replaces_internal_legend_title_with_module_heading(lang):
    st.session_state["ui_language"] = lang
    fig = go.Figure()
    fig.update_layout(legend_title_text="_legend_label")
    charts._apply_chart_theme(fig)
    assert fig.layout.legend.title.text == _tr("col.module", lang)


def test_apply_chart_theme_keeps_a_real_legend_title():
    fig = go.Figure()
    fig.update_layout(legend_title_text="Fach")
    charts._apply_chart_theme(fig)
    assert fig.layout.legend.title.text == "Fach"


def test_apply_chart_theme_without_any_legend_title_sets_none():
    fig = charts._apply_chart_theme(go.Figure())
    assert not fig.layout.legend.title.text


# ---------------------------------------------------------------------------
# _semester_heatmap_figure
# ---------------------------------------------------------------------------


def test_heatmap_empty_list_returns_none():
    assert charts._semester_heatmap_figure([]) is None


def test_heatmap_only_undated_modules_returns_none():
    assert charts._semester_heatmap_figure([mod(), mod(modulname="Zweiter")]) is None


def test_heatmap_ignores_undated_modules_among_dated_ones():
    fig = charts._semester_heatmap_figure([mod(), mod(on=MONDAY)])
    heat = fig.data[0]
    assert list(heat.x) == ["KW 9 (01.03.)"]
    assert list(heat.y) == [_tr("weekday.montag")]
    assert heat.z[0][0] == 1


def test_heatmap_counts_sessions_per_day_and_prints_them():
    mods = [
        mod(on=MONDAY, modulname="AA"),
        mod(on=MONDAY, modulname="BB", startzeit=time(12, 0), endzeit=time(13, 0)),
        mod(on=MONDAY, modulname="CC", startzeit=time(14, 0), endzeit=time(15, 0)),
        mod(on=day(1), modulname="DD"),
    ]
    heat = charts._semester_heatmap_figure(mods).data[0]
    assert list(heat.y) == [_tr("weekday.montag"), _tr("weekday.dienstag")]
    assert heat.z[0][0] == 3
    assert heat.z[1][0] == 1
    assert [list(row) for row in heat.text] == [["3"], ["1"]]


def test_heatmap_empty_cells_are_nan_with_blank_text():
    mods = [mod(on=MONDAY), mod(on=day(7), modulname="Naechste Woche")]
    mods.append(mod(on=day(1), modulname="Die"))
    heat = charts._semester_heatmap_figure(mods).data[0]
    # rows: Montag, Dienstag - columns: week 9, week 10
    assert heat.z[0][0] == 1 and heat.z[0][1] == 1
    assert heat.z[1][0] == 1
    assert heat.z[1][1] != heat.z[1][1]  # NaN, not 0
    assert heat.text[1][1] == ""


def test_heatmap_weeks_are_ordered_by_real_date_across_the_year_end():
    early = mod(on=date(2026, 12, 28))  # KW 53
    late = mod(on=date(2027, 1, 11), modulname="Spaet")  # KW 2 of next year
    middle = mod(on=date(2027, 1, 4), modulname="Mitte")  # KW 1
    heat = charts._semester_heatmap_figure([late, early, middle]).data[0]
    assert list(heat.x) == ["KW 53 (28.12.)", "KW 1 (04.01.)", "KW 2 (11.01.)"]


def test_heatmap_weekday_rows_are_monday_first_and_only_present_days():
    mods = [mod(on=day(4), modulname="Fre"), mod(on=day(2), modulname="Mit")]
    heat = charts._semester_heatmap_figure(mods).data[0]
    assert list(heat.y) == [_tr("weekday.mittwoch"), _tr("weekday.freitag")]


def test_heatmap_shows_weekend_rows_only_when_something_is_scheduled():
    mods = [mod(on=day(5), modulname="Samstagskurs")]
    heat = charts._semester_heatmap_figure(mods).data[0]
    assert list(heat.y) == [_tr("weekday.samstag")]


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_heatmap_weekday_labels_follow_the_ui_language(lang):
    st.session_state["ui_language"] = lang
    heat = charts._semester_heatmap_figure([mod(on=day(2))]).data[0]
    assert list(heat.y) == [_tr("weekday.mittwoch", lang)]


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_heatmap_axis_title_colorbar_and_hover_use_the_ui_language(lang):
    st.session_state["ui_language"] = lang
    fig = charts._semester_heatmap_figure([mod(on=MONDAY)])
    assert fig.layout.xaxis.title.text == _tr("chart.xaxis_semester", lang)
    assert fig.data[0].colorbar.title.text == _tr("chart.yaxis_items", lang)
    assert _tr("chart.yaxis_items", lang) in fig.data[0].hovertemplate


def test_heatmap_hover_customdata_holds_the_full_date():
    heat = charts._semester_heatmap_figure([mod(on=day(1)), mod(on=day(8), modulname="XX")]).data[0]
    # both sessions are Tuesdays, in week 9 and week 10
    assert list(heat.customdata[0]) == ["02.03.2027", "09.03.2027"]
    assert "%{customdata}" in heat.hovertemplate


def test_heatmap_scale_is_anchored_at_zero_and_max_is_the_busiest_day():
    mods = [mod(on=MONDAY, modulname=f"Kurs {i}") for i in range(4)]
    heat = charts._semester_heatmap_figure(mods).data[0]
    assert heat.zmin == 0
    assert heat.zmax == 4


def test_heatmap_single_session_still_gets_zmax_one():
    heat = charts._semester_heatmap_figure([mod(on=MONDAY)]).data[0]
    assert (heat.zmin, heat.zmax) == (0, 1)


@pytest.mark.parametrize("scale", ["Blues", "Greens", "Reds"])
def test_heatmap_uses_the_requested_colour_scale(scale):
    heat = charts._semester_heatmap_figure([mod(on=MONDAY)], color_scale=scale).data[0]
    expected = go.Heatmap(colorscale=scale).colorscale
    assert heat.colorscale == expected


def test_heatmap_default_colour_scale_is_blues():
    heat = charts._semester_heatmap_figure([mod(on=MONDAY)]).data[0]
    assert heat.colorscale == go.Heatmap(colorscale="Blues").colorscale


def test_heatmap_marks_conflict_days_with_a_warning_glyph_on_top_of_the_count():
    mods = [mod(on=MONDAY), mod(on=day(1), modulname="Die")]
    fig = charts._semester_heatmap_figure(mods, conflict_dates={MONDAY})
    assert len(fig.layout.annotations) == 1
    annotation = fig.layout.annotations[0]
    assert annotation.text == "⚠"
    assert annotation.x == "KW 9 (01.03.)"
    assert annotation.y == _tr("weekday.montag")
    assert annotation.font.color == course_logic._CONFLICT_MARKER_COLOR
    assert annotation.showarrow is False
    assert fig.data[0].text[0][0] == "1"  # the count is still printed


def test_heatmap_without_conflict_dates_has_no_annotations():
    fig = charts._semester_heatmap_figure([mod(on=MONDAY)])
    assert len(fig.layout.annotations) == 0


def test_heatmap_empty_conflict_set_equals_none():
    a = charts._semester_heatmap_figure([mod(on=MONDAY)], conflict_dates=set())
    b = charts._semester_heatmap_figure([mod(on=MONDAY)], conflict_dates=None)
    assert a.to_dict() == b.to_dict()


def test_heatmap_conflict_date_without_sessions_is_not_marked():
    fig = charts._semester_heatmap_figure([mod(on=MONDAY)], conflict_dates={day(3)})
    assert len(fig.layout.annotations) == 0


def test_heatmap_marks_every_conflict_day_once():
    mods = [mod(on=MONDAY), mod(on=day(2), modulname="Mit"), mod(on=day(8), modulname="Die der Folgewoche")]
    fig = charts._semester_heatmap_figure(mods, conflict_dates={MONDAY, day(2), day(8)})
    marked = {(a.x, a.y) for a in fig.layout.annotations}
    assert marked == {
        ("KW 9 (01.03.)", _tr("weekday.montag")),
        ("KW 9 (01.03.)", _tr("weekday.mittwoch")),
        ("KW 10 (08.03.)", _tr("weekday.dienstag")),
    }


def test_heatmap_two_sessions_on_one_conflict_day_give_one_marker():
    mods = [mod(on=MONDAY, modulname="AA"), mod(on=MONDAY, modulname="BB")]
    fig = charts._semester_heatmap_figure(mods, conflict_dates={MONDAY})
    assert len(fig.layout.annotations) == 1
    assert fig.data[0].text[0][0] == "2"


def test_heatmap_layout_axes_and_height():
    fig = charts._semester_heatmap_figure([mod(on=MONDAY)])
    assert fig.layout.yaxis.autorange == "reversed"
    assert fig.layout.xaxis.tickangle == -45
    assert fig.layout.height == 420


def test_heatmap_height_grows_with_the_number_of_weekdays():
    mods = [mod(on=day(i), modulname=f"Tag {i}") for i in range(7)]
    fig = charts._semester_heatmap_figure(mods)
    assert fig.layout.height == 60 * 7 + 160


def test_heatmap_is_themed_and_transparent():
    st.session_state["ui_theme"] = "dark"
    fig = charts._semester_heatmap_figure([mod(on=MONDAY)])
    assert fig.layout.paper_bgcolor == "rgba(0,0,0,0)"
    assert fig.layout.font.color == ui_theme.THEME_TOKENS["dark"]["text"]


def test_heatmap_does_not_mutate_the_modules_or_the_conflict_set():
    modules = [mod(on=MONDAY)]
    conflicts = {MONDAY}
    before = [m.model_copy() for m in modules]
    charts._semester_heatmap_figure(modules, conflict_dates=conflicts)
    assert conflicts == {MONDAY}
    assert modules == before


def test_heatmap_is_deterministic():
    modules = [mod(on=MONDAY), mod(on=day(2), modulname="Mit")]
    assert charts._semester_heatmap_figure(modules).to_json() == charts._semester_heatmap_figure(modules).to_json()


# ---------------------------------------------------------------------------
# _semester_week_groups
# ---------------------------------------------------------------------------


def test_week_groups_empty_input_gives_empty_list():
    assert charts._semester_week_groups([]) == []


def test_week_groups_skip_undated_rows():
    assert charts._semester_week_groups([mod()]) == []


def test_week_groups_label_spans_monday_to_sunday():
    groups = charts._semester_week_groups([mod(on=day(2))])
    assert groups[0]["label"] == "KW 9 (01.03. - 07.03.)"
    assert groups[0]["week_monday"] == MONDAY


def test_week_groups_sunday_belongs_to_the_week_that_started_on_monday():
    groups = charts._semester_week_groups([mod(on=day(6), modulname="Son")])
    assert groups[0]["week_monday"] == MONDAY
    assert groups[0]["label"].startswith("KW 9")


def test_week_groups_monday_starts_a_new_week():
    groups = charts._semester_week_groups([mod(on=day(6), modulname="Son"), mod(on=day(7), modulname="Mon")])
    assert [g["week_monday"] for g in groups] == [MONDAY, day(7)]


def test_week_groups_order_is_chronological_across_the_year_end():
    groups = charts._semester_week_groups(
        [
            mod(on=date(2027, 1, 18)),
            mod(on=date(2026, 12, 28), modulname="AA"),
            mod(on=date(2027, 1, 4), modulname="BB"),
        ]
    )
    assert [g["label"][:5] for g in groups] == ["KW 53", "KW 1 ", "KW 3 "]


def test_week_groups_counts_sessions_per_week():
    groups = charts._semester_week_groups(
        [mod(on=MONDAY), mod(on=day(1), modulname="BB"), mod(on=day(2), modulname="CC"), mod(on=day(8), modulname="DD")]
    )
    assert [g["session_count"] for g in groups] == [3, 1]


def test_week_groups_sessions_use_translated_column_names():
    st.session_state["ui_language"] = "en"
    row = charts._semester_week_groups([mod(on=MONDAY, modulname="Statistik", modul_nr="S1", raum="A.101")])[0][
        "sessions"
    ][0]
    assert set(row) == {
        _tr("col.date", "en"),
        _tr("col.weekday", "en"),
        _tr("col.start", "en"),
        _tr("col.end", "en"),
        _tr("col.module", "en"),
        _tr("col.room", "en"),
        _tr("col.exam", "en"),
        _tr("col.conflict", "en"),
    }


def test_week_groups_session_row_values():
    m = mod(on=day(2), modulname="Statistik", modul_nr="S1", raum="A.101", startzeit=time(9, 5), endzeit=time(10, 45))
    row = charts._semester_week_groups([m])[0]["sessions"][0]
    assert row[charts.c("date")] == day(2)
    assert row[charts.c("weekday")] == _tr("weekday.mittwoch")
    assert row[charts.c("start")] == "09:05"
    assert row[charts.c("end")] == "10:45"
    assert row[charts.c("module")] == "S1 - Statistik"
    assert row[charts.c("room")] == "A.101"


def test_week_groups_exam_column_is_yes_or_no_in_the_ui_language():
    exam = mod(on=MONDAY, modulname="Klausur", ist_pruefung=True)
    plain = mod(on=day(1), modulname="Vorlesung")
    rows = charts._semester_week_groups([exam, plain])[0]["sessions"]
    assert rows[0][charts.c("exam")] == _tr("guided.yes")
    assert rows[1][charts.c("exam")] == _tr("guided.no")


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_week_groups_conflict_marker_text_follows_the_language(lang):
    st.session_state["ui_language"] = lang
    groups = charts._semester_week_groups([mod(on=MONDAY)], conflict_dates={MONDAY})
    assert groups[0]["sessions"][0][charts.c("conflict")] == _tr("dashboard.week_list.conflict_marker", lang)


def test_week_groups_non_conflict_rows_have_an_empty_marker():
    groups = charts._semester_week_groups([mod(on=MONDAY), mod(on=day(1), modulname="BB")], conflict_dates={MONDAY})
    rows = groups[0]["sessions"]
    assert rows[0][charts.c("conflict")] != ""
    assert rows[1][charts.c("conflict")] == ""


def test_week_groups_conflict_count_counts_days_not_sessions():
    mods = [mod(on=MONDAY, modulname="AA"), mod(on=MONDAY, modulname="BB"), mod(on=day(1), modulname="CC")]
    groups = charts._semester_week_groups(mods, conflict_dates={MONDAY, day(1)})
    assert groups[0]["conflict_count"] == 2
    assert groups[0]["session_count"] == 3


def test_week_groups_conflict_count_is_zero_without_conflicts():
    groups = charts._semester_week_groups([mod(on=MONDAY)])
    assert groups[0]["conflict_count"] == 0
    assert "_conflict_dates" not in groups[0]


def test_week_groups_conflict_dates_in_another_week_do_not_count():
    groups = charts._semester_week_groups([mod(on=MONDAY)], conflict_dates={day(30)})
    assert groups[0]["conflict_count"] == 0


def test_week_groups_sessions_sorted_by_date_then_start_time():
    late_monday = mod(on=MONDAY, modulname="Spaet", startzeit=time(14, 0), endzeit=time(15, 0))
    early_monday = mod(on=MONDAY, modulname="Frueh", startzeit=time(8, 0), endzeit=time(9, 0))
    tuesday = mod(on=day(1), modulname="Die", startzeit=time(7, 0), endzeit=time(8, 0))
    rows = charts._semester_week_groups([tuesday, late_monday, early_monday])[0]["sessions"]
    assert [r[charts.c("module")] for r in rows] == ["Frueh", "Spaet", "Die"]


def test_week_groups_exposes_exactly_the_documented_keys():
    group = charts._semester_week_groups([mod(on=MONDAY)])[0]
    assert set(group) == {"week_monday", "label", "sessions", "session_count", "conflict_count"}


def test_week_groups_do_not_mutate_modules():
    modules = [mod(on=MONDAY)]
    before = [m.model_copy() for m in modules]
    charts._semester_week_groups(modules, conflict_dates={MONDAY})
    assert modules == before


# ---------------------------------------------------------------------------
# _semester_tile_hover
# ---------------------------------------------------------------------------


def test_tile_hover_minimal_has_bold_label_and_time_line():
    html = charts._semester_tile_hover("A1 - Kurs", "Montag 01.03.2027", "08:15 - 10:00", None, [])
    assert html == "<b>A1 - Kurs</b><br>Montag 01.03.2027 · 08:15 - 10:00"


def test_tile_hover_adds_a_real_room_line():
    html = charts._semester_tile_hover("K", "Mo", "08:00 - 09:00", "A.101", [])
    assert html.split("<br>") == ["<b>K</b>", "Mo · 08:00 - 09:00", "A.101"]


@pytest.mark.parametrize("room", [None, "", "   ", "N/A", "n/a", " N/a ", 0])
def test_tile_hover_omits_missing_or_placeholder_rooms(room):
    html = charts._semester_tile_hover("K", "Mo", "08:00 - 09:00", room, [])
    assert html.count("<br>") == 1


def test_tile_hover_strips_the_room_text():
    html = charts._semester_tile_hover("K", "Mo", "08:00 - 09:00", "  B.2  ", [])
    assert html.endswith("<br>B.2")


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_tile_hover_names_the_colliding_courses_in_the_ui_language(lang):
    st.session_state["ui_language"] = lang
    html = charts._semester_tile_hover("K", "Mo", "08:00 - 09:00", "A.1", ["B1 - Beta", "C1 - Gamma"])
    assert html.split("<br>")[-1] == f"⚠ {_tr('col.conflict_partners', lang)}: B1 - Beta, C1 - Gamma"


def test_tile_hover_without_partners_has_no_warning_line():
    html = charts._semester_tile_hover("K", "Mo", "08:00 - 09:00", "A.1", [])
    assert "⚠" not in html


def test_tile_hover_line_order_is_name_time_room_conflict():
    parts = charts._semester_tile_hover("Name", "Tag", "Zeit", "Raum", ["X"]).split("<br>")
    assert parts[0] == "<b>Name</b>"
    assert parts[1] == "Tag · Zeit"
    assert parts[2] == "Raum"
    assert parts[3].startswith("⚠")


# ---------------------------------------------------------------------------
# _semester_grid_figure
# ---------------------------------------------------------------------------


def test_grid_empty_input_returns_none_and_zero_counts():
    assert charts._semester_grid_figure([], []) == (None, 0, 0)


def test_grid_counts_undated_and_pruefungseinsicht_separately():
    undated = mod(modulname="Ohne Datum")
    undated2 = mod(modulname="Auch ohne", modul_nr="U2")
    pe = mod(on=MONDAY, modulname="Statistik Prüfungseinsicht")
    pe_undated = mod(modulname="Pruefungseinsicht ohne Datum")
    normal = mod(on=MONDAY, modulname="Normal")
    fig, excluded_undated, excluded_pe = charts._semester_grid_figure(
        [undated, undated2, pe, pe_undated, normal], [normal]
    )
    assert fig is not None
    assert excluded_undated == 2
    assert excluded_pe == 2  # an undated Pruefungseinsicht counts as Pruefungseinsicht, not as undated


@pytest.mark.parametrize(
    "title", ["Pruefungseinsicht", "Prüfungseinsicht", "PRUEFUNGSEINSICHT", "Statistik pruefungseinsicht 2"]
)
def test_grid_excludes_every_spelling_of_pruefungseinsicht(title):
    fig, _, excluded_pe = charts._semester_grid_figure([mod(on=MONDAY, modulname=title)], [])
    assert fig is None
    assert excluded_pe == 1


def test_grid_only_pruefungseinsicht_returns_none():
    fig, excluded_undated, excluded_pe = charts._semester_grid_figure(
        [mod(on=MONDAY, modulname="Pruefungseinsicht")], []
    )
    assert (fig, excluded_undated, excluded_pe) == (None, 0, 1)


def test_grid_weeks_run_chronologically_from_top_to_bottom():
    modules = [
        mod(on=date(2027, 1, 18)),
        mod(on=date(2026, 12, 28), modulname="BB"),
        mod(on=date(2027, 1, 4), modulname="CC"),
    ]
    fig, _, _ = charts._semester_grid_figure(modules, modules)
    # category_orders are given earliest-first; Plotly stores them bottom-to-top
    assert list(fig.layout.yaxis.categoryarray) == ["KW 3 (18.01.)", "KW 1 (04.01.)", "KW 53 (28.12.)"]


def test_grid_weekday_columns_are_monday_first_and_only_present_days():
    modules = [mod(on=day(4), modulname="Fre"), mod(on=day(1), modulname="Die")]
    fig, _, _ = charts._semester_grid_figure(modules, modules)
    assert list(fig.layout.xaxis.categoryarray) == [_tr("weekday.dienstag"), _tr("weekday.freitag")]


def test_grid_selected_courses_get_their_code_unselected_stay_blank():
    sel = mod(on=MONDAY, modulname="Gewaehlt", modul_nr="G1", kurs_nr="G1-1")
    other = mod(on=day(1), modulname="Andere", modul_nr="X9")
    fig, _, _ = charts._semester_grid_figure([sel, other], [sel])
    traces = _traces_by_name(fig)
    assert list(traces["G1-1 - Gewaehlt"].text) == ["G1-1"]
    assert list(traces[_tr("guided.step3_preview_unselected_legend")].text) == [""]


def test_grid_unselected_trace_is_grey_first_and_last_in_the_legend():
    sel = mod(on=MONDAY, modulname="Gewaehlt", modul_nr="G1")
    other = mod(on=day(1), modulname="Andere", modul_nr="X9")
    fig, _, _ = charts._semester_grid_figure([other, sel], [sel])
    unselected = _tr("guided.step3_preview_unselected_legend")
    assert fig.data[0].name == unselected  # drawn first = at the bottom
    assert fig.data[0].marker.color == "#b5bac6"
    assert fig.data[0].legendrank == 2000
    assert fig.data[1].legendrank is None


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_grid_unselected_legend_text_follows_the_language(lang):
    st.session_state["ui_language"] = lang
    sel = mod(on=MONDAY, modulname="Gewaehlt", modul_nr="G1")
    other = mod(on=day(1), modulname="Andere", modul_nr="X9")
    fig, _, _ = charts._semester_grid_figure([sel, other], [sel])
    assert _tr("guided.step3_preview_unselected_legend", lang) in {trace.name for trace in fig.data}


def test_grid_without_selection_has_a_single_grey_trace():
    modules = [mod(on=MONDAY), mod(on=day(1), modulname="BB")]
    fig, _, _ = charts._semester_grid_figure(modules, [])
    assert len(fig.data) == 1
    assert fig.data[0].name == _tr("guided.step3_preview_unselected_legend")
    assert list(fig.data[0].text) == ["", ""]


def test_grid_one_trace_per_selected_course_plus_grey():
    a = mod(on=MONDAY, modulname="AA", modul_nr="A1")
    b = mod(on=day(1), modulname="BB", modul_nr="B1")
    c = mod(on=day(2), modulname="CC", modul_nr="C1")
    fig, _, _ = charts._semester_grid_figure([a, b, c], [a, b])
    assert len(fig.data) == 3


def test_grid_sessions_of_one_course_share_a_trace_and_colour():
    a1 = mod(on=MONDAY, modulname="AA", modul_nr="A1")
    a2 = mod(on=day(8), modulname="AA", modul_nr="A1")
    fig, _, _ = charts._semester_grid_figure([a1, a2], [a1, a2])
    assert len(fig.data) == 1
    assert list(fig.data[0].y) == ["KW 9 (01.03.)", "KW 10 (08.03.)"]


def test_grid_uses_the_given_colour_sequence():
    a = mod(on=MONDAY, modulname="AA", modul_nr="A1")
    b = mod(on=day(1), modulname="BB", modul_nr="B1")
    fig, _, _ = charts._semester_grid_figure([a, b], [a, b], color_sequence=["#123456", "#abcdef"])
    assert {trace.marker.color for trace in fig.data} == {"#123456", "#abcdef"}


def test_grid_markers_are_large_tiles_with_centered_text():
    sel = mod(on=MONDAY, modulname="AA", modul_nr="A1")
    fig, _, _ = charts._semester_grid_figure([sel], [sel])
    trace = fig.data[0]
    assert trace.marker.size == 34
    assert trace.textposition == "middle center"
    assert trace.textfont.color == "white"


def test_grid_hover_uses_only_the_prepared_tooltip_text():
    sel = mod(on=MONDAY, modulname="AA", modul_nr="A1")
    fig, _, _ = charts._semester_grid_figure([sel], [sel])
    assert fig.data[0].hovertemplate == "%{customdata[4]}<extra></extra>"
    assert fig.data[0].customdata[0][4] == "<b>A1 - AA</b><br>Montag 01.03.2027 · 08:15 - 10:00"


def test_grid_hover_contains_a_real_room():
    sel = mod(on=MONDAY, modulname="AA", modul_nr="A1", raum="B.12")
    fig, _, _ = charts._semester_grid_figure([sel], [sel])
    assert fig.data[0].customdata[0][4].endswith("<br>B.12")


def test_grid_hover_name_is_the_full_module_label():
    sel = mod(on=MONDAY, modulname="Wissenschaftstheoretische und methodologische Grundlagen", modul_nr="W1")
    fig, _, _ = charts._semester_grid_figure([sel], [sel])
    assert fig.data[0].hovertext[0] == "W1 - Wissenschaftstheoretische und methodologische Grundlagen"


def test_grid_legend_name_is_the_truncated_label():
    long = "Wissenschaftstheoretische und methodologische Grundlagen"
    sel = mod(on=MONDAY, modulname=long, modul_nr="W1")
    fig, _, _ = charts._semester_grid_figure([sel], [sel])
    assert fig.data[0].name == course_logic._module_legend_label(sel)
    assert fig.data[0].name.endswith("…")


def test_grid_selected_exam_gets_the_loud_red_ring():
    exam = mod(on=MONDAY, modulname="Klausur", modul_nr="K1", ist_pruefung=True)
    fig, _, _ = charts._semester_grid_figure([exam], [exam])
    assert _line_colors(fig.data[0]) == [course_logic._EXAM_MARKER_COLOR]
    assert list(fig.data[0].marker.line.width) == [3]


def test_grid_unselected_exam_gets_a_muted_ring_not_red():
    exam = mod(on=MONDAY, modulname="Klausur", modul_nr="K1", ist_pruefung=True)
    fig, _, _ = charts._semester_grid_figure([exam], [])
    assert _line_colors(fig.data[0]) == [course_logic._EXAM_MARKER_COLOR_UNSELECTED]
    assert course_logic._EXAM_MARKER_COLOR_UNSELECTED != course_logic._EXAM_MARKER_COLOR


def test_grid_normal_sessions_keep_the_thin_white_outline():
    sel = mod(on=MONDAY, modulname="AA", modul_nr="A1")
    fig, _, _ = charts._semester_grid_figure([sel], [sel])
    assert fig.data[0].marker.line.color == "rgba(255,255,255,0.6)"
    assert fig.data[0].marker.line.width == 1


def test_grid_overlapping_selected_courses_are_outlined_as_conflict_and_name_each_other():
    a = mod(on=MONDAY, modulname="Alpha", modul_nr="A1")
    b = mod(on=MONDAY, modulname="Beta", modul_nr="B1", startzeit=time(9, 0), endzeit=time(11, 0))
    fig, _, _ = charts._semester_grid_figure([a, b], [a, b])
    traces = _traces_by_name(fig)
    for name, partner in (("A1 - Alpha", "B1 - Beta"), ("B1 - Beta", "A1 - Alpha")):
        trace = traces[name]
        assert _line_colors(trace) == [course_logic._CONFLICT_MARKER_COLOR]
        assert list(trace.marker.line.width) == [4]
        assert bool(trace.customdata[0][1])
        assert trace.customdata[0][3] == partner
        assert f"{_tr('col.conflict_partners')}: {partner}" in trace.customdata[0][4]


def test_grid_back_to_back_sessions_are_not_conflicts():
    a = mod(on=MONDAY, modulname="Alpha", modul_nr="A1", startzeit=time(8, 0), endzeit=time(10, 0))
    b = mod(on=MONDAY, modulname="Beta", modul_nr="B1", startzeit=time(10, 0), endzeit=time(12, 0))
    fig, _, _ = charts._semester_grid_figure([a, b], [a, b])
    for trace in fig.data:
        assert trace.marker.line.color == "rgba(255,255,255,0.6)"
        assert "⚠" not in trace.customdata[0][4]


def test_grid_overlap_on_different_dates_is_not_a_conflict():
    a = mod(on=MONDAY, modulname="Alpha", modul_nr="A1")
    b = mod(on=day(7), modulname="Beta", modul_nr="B1")  # a week later, same weekday and time
    fig, _, _ = charts._semester_grid_figure([a, b], [a, b])
    for trace in fig.data:
        assert trace.marker.line.color == "rgba(255,255,255,0.6)"


def test_grid_unselected_overlap_is_not_flagged_as_conflict():
    sel = mod(on=MONDAY, modulname="Alpha", modul_nr="A1")
    other = mod(on=MONDAY, modulname="Beta", modul_nr="B1")
    fig, _, _ = charts._semester_grid_figure([sel, other], [sel])
    for trace in fig.data:
        assert trace.marker.line.color == "rgba(255,255,255,0.6)"
        assert "⚠" not in trace.customdata[0][4]


def test_grid_same_course_rows_never_conflict_with_each_other():
    a = mod(on=MONDAY, modulname="Alpha", modul_nr="A1", kurs_nr="A1-1")
    b = mod(on=MONDAY, modulname="Alpha Gruppe B", modul_nr="A1", kurs_nr="A1-1")
    fig, _, _ = charts._semester_grid_figure([a, b], [a, b])
    for trace in fig.data:
        assert "⚠" not in trace.customdata[0][4]


def test_grid_conflicting_exam_shows_the_conflict_outline_not_red():
    exam = mod(on=MONDAY, modulname="Klausur", modul_nr="K1", ist_pruefung=True)
    other = mod(on=MONDAY, modulname="Vorlesung", modul_nr="V1")
    fig, _, _ = charts._semester_grid_figure([exam, other], [exam, other])
    assert _line_colors(_traces_by_name(fig)["K1 - Klausur"]) == [course_logic._CONFLICT_MARKER_COLOR]


def test_grid_three_way_conflict_lists_both_partners():
    a = mod(on=MONDAY, modulname="Alpha", modul_nr="A1")
    b = mod(on=MONDAY, modulname="Beta", modul_nr="B1")
    c = mod(on=MONDAY, modulname="Gamma", modul_nr="C1")
    fig, _, _ = charts._semester_grid_figure([a, b, c], [a, b, c])
    partners = _traces_by_name(fig)["A1 - Alpha"].customdata[0][3]
    assert set(partners.split(", ")) == {"B1 - Beta", "C1 - Gamma"}


def test_grid_customdata_flags_exam_conflict_and_selection():
    exam = mod(on=MONDAY, modulname="Klausur", modul_nr="K1", ist_pruefung=True)
    other = mod(on=day(1), modulname="Vorlesung", modul_nr="V1")
    fig, _, _ = charts._semester_grid_figure([exam, other], [exam])
    selected_row = _traces_by_name(fig)["K1 - Klausur"].customdata[0]
    unselected_row = _traces_by_name(fig)[_tr("guided.step3_preview_unselected_legend")].customdata[0]
    assert [bool(selected_row[0]), bool(selected_row[1]), bool(selected_row[2])] == [True, False, True]
    assert [bool(unselected_row[0]), bool(unselected_row[1]), bool(unselected_row[2])] == [False, False, False]


def test_grid_height_has_a_minimum_and_grows_with_the_weeks():
    one = mod(on=MONDAY)
    fig, _, _ = charts._semester_grid_figure([one], [one])
    assert fig.layout.height == 420
    many = [mod(on=day(7 * i), modulname=f"Kurs {i}", modul_nr=f"K{i}") for i in range(14)]
    fig, _, _ = charts._semester_grid_figure(many, many)
    assert fig.layout.height == 42 * 14 + 120


def test_grid_axis_titles_and_legend_title_are_blank():
    sel = mod(on=MONDAY)
    fig, _, _ = charts._semester_grid_figure([sel], [sel])
    assert fig.layout.xaxis.title.text in ("", None)
    assert fig.layout.yaxis.title.text in ("", None)
    assert fig.layout.legend.title.text in ("", None)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_grid_is_themed(theme):
    st.session_state["ui_theme"] = theme
    sel = mod(on=MONDAY)
    fig, _, _ = charts._semester_grid_figure([sel], [sel])
    assert fig.layout.font.color == ui_theme.THEME_TOKENS[theme]["text"]
    assert fig.layout.paper_bgcolor == "rgba(0,0,0,0)"


def test_grid_week_label_uses_the_monday_of_the_week():
    sel = mod(on=day(3))  # a Thursday
    fig, _, _ = charts._semester_grid_figure([sel], [sel])
    assert list(fig.data[0].y) == ["KW 9 (01.03.)"]


def test_grid_selection_is_by_identity_not_by_equality():
    original = mod(on=MONDAY, modulname="Alpha", modul_nr="A1")
    twin = original.model_copy()
    fig, _, _ = charts._semester_grid_figure([original], [twin])
    # the twin is an equal but different object: not part of the selection
    assert fig.data[0].name == _tr("guided.step3_preview_unselected_legend")


def test_grid_does_not_mutate_its_inputs():
    a = mod(on=MONDAY, modulname="Alpha", modul_nr="A1")
    b = mod(on=MONDAY, modulname="Beta", modul_nr="B1")
    all_modules, selected = [a, b], [a]
    before = [m.model_copy() for m in all_modules]
    charts._semester_grid_figure(all_modules, selected)
    assert all_modules == [a, b] and selected == [a]
    assert [m.model_copy() for m in all_modules] == before


def test_grid_is_deterministic():
    a = mod(on=MONDAY, modulname="Alpha", modul_nr="A1")
    b = mod(on=day(1), modulname="Beta", modul_nr="B1")
    first, _, _ = charts._semester_grid_figure([a, b], [a])
    second, _, _ = charts._semester_grid_figure([a, b], [a])
    assert first.to_json() == second.to_json()


def test_grid_unselected_key_constant_is_never_shown_to_the_student():
    sel = mod(on=MONDAY)
    other = mod(on=day(1), modulname="Zwei")
    fig, _, _ = charts._semester_grid_figure([sel, other], [sel])
    assert charts._SEMESTER_GRID_UNSELECTED_KEY not in {trace.name for trace in fig.data}


# ---------------------------------------------------------------------------
# _weekly_timeline_slots
# ---------------------------------------------------------------------------


def test_slots_empty_input():
    assert charts._weekly_timeline_slots([]) == []


def test_slots_single_module_fields():
    m = mod(on=MONDAY, modulname="Statistik", modul_nr="S1", kurs_nr="S1-1", modultyp="Vorlesung")
    slot = charts._weekly_timeline_slots([m])[0]
    assert slot == {
        "weekday": _tr("weekday.montag"),
        "label": "S1 / S1-1 - Statistik",
        "short_label": "S1-1",
        "start": "08:15:00",
        "end": "10:00:00",
        "duration_minutes": 105,
        "type": "Vorlesung",
        "exam": False,
        "dates": [MONDAY],
    }


def test_slots_merge_recurring_occurrences_and_collect_dates():
    mods = [mod(on=day(7 * i), modulname="Statistik", modul_nr="S1") for i in range(4)]
    slots = charts._weekly_timeline_slots(mods)
    assert len(slots) == 1
    assert slots[0]["dates"] == [day(0), day(7), day(14), day(21)]


def test_slots_different_times_are_different_slots():
    a = mod(on=MONDAY, modulname="Statistik", modul_nr="S1")
    b = mod(on=day(7), modulname="Statistik", modul_nr="S1", startzeit=time(10, 15), endzeit=time(12, 0))
    assert len(charts._weekly_timeline_slots([a, b])) == 2


def test_slots_different_weekdays_are_different_slots():
    a = mod(on=MONDAY, modulname="Statistik", modul_nr="S1")
    b = mod(on=day(1), modulname="Statistik", modul_nr="S1")
    slots = charts._weekly_timeline_slots([a, b])
    assert [s["weekday"] for s in slots] == [_tr("weekday.montag"), _tr("weekday.dienstag")]


def test_slots_different_courses_in_the_same_time_are_different_slots():
    a = mod(on=MONDAY, modulname="Statistik", modul_nr="S1")
    b = mod(on=MONDAY, modulname="Methoden", modul_nr="M1")
    assert len(charts._weekly_timeline_slots([a, b])) == 2


def test_slots_exam_flag_is_true_if_any_occurrence_is_an_exam():
    a = mod(on=MONDAY, modulname="Statistik", modul_nr="S1")
    b = mod(on=day(7), modulname="Statistik", modul_nr="S1", ist_pruefung=True)
    c = mod(on=day(14), modulname="Statistik", modul_nr="S1")
    slots = charts._weekly_timeline_slots([a, b, c])
    assert len(slots) == 1
    assert slots[0]["exam"] is True


def test_slots_exam_flag_stays_false_without_exam():
    assert charts._weekly_timeline_slots([mod(on=MONDAY)])[0]["exam"] is False


def test_slots_undated_modules_have_empty_date_lists():
    slot = charts._weekly_timeline_slots([mod(wochentag="mittwoch")])[0]
    assert slot["dates"] == []
    assert slot["weekday"] == _tr("weekday.mittwoch")


def test_slots_mixed_dated_and_undated_only_keep_the_dates():
    a = mod(on=MONDAY, modulname="Statistik", modul_nr="S1")
    b = mod(modulname="Statistik", modul_nr="S1", wochentag="montag")
    assert charts._weekly_timeline_slots([a, b])[0]["dates"] == [MONDAY]


@pytest.mark.parametrize(
    "start,end,expected",
    [
        (time(8, 0), time(9, 0), 60),
        (time(8, 15), time(10, 0), 105),
        (time(0, 0), time(23, 59), 1439),
        (time(10, 0), time(10, 0), 0),  # not constructible as a ZHAWModule, set after validation
        (time(12, 0), time(9, 0), 0),  # end before start is clamped, never negative
    ],
)
def test_slots_duration_in_minutes(start, end, expected):
    m = make_module().model_copy(update={"startzeit": start, "endzeit": end})  # model_copy skips validation
    assert charts._weekly_timeline_slots([m])[0]["duration_minutes"] == expected


def test_slots_duration_ignores_seconds():
    m = make_module(startzeit=time(8, 0, 59), endzeit=time(9, 0, 1))
    assert charts._weekly_timeline_slots([m])[0]["duration_minutes"] == 60


def test_slots_short_label_has_group_marker():
    m = mod(on=MONDAY, modulname="Digitalisierung Gruppe A", modul_nr="DIG1", kurs_nr="DIG1-2")
    assert charts._weekly_timeline_slots([m])[0]["short_label"] == "DIG1-2 A"


def test_slots_short_label_has_halfclass_marker():
    m = mod(on=MONDAY, modulname="Praktikum Halbklasse 2", modul_nr="PR1", kurs_nr="PR1-1")
    assert charts._weekly_timeline_slots([m])[0]["short_label"] == "PR1-1 HK2"


def test_slots_short_label_is_short_even_for_very_long_titles():
    m = mod(
        on=MONDAY, modulname="Wissenschaftstheoretische und methodologische Grundlagen der Psychologie", modul_nr="W1"
    )
    assert charts._weekly_timeline_slots([m])[0]["short_label"] == "W1"


def test_slots_short_label_falls_back_to_title_prefix_without_codes():
    m = mod(on=MONDAY, modulname="Statistik Vertiefung")
    assert charts._weekly_timeline_slots([m])[0]["short_label"] == "Statistik "[:10]


def test_slots_keep_first_seen_order():
    a = mod(on=day(2), modulname="Mit", modul_nr="M1")
    b = mod(on=MONDAY, modulname="Mon", modul_nr="M2")
    assert [s["label"] for s in charts._weekly_timeline_slots([a, b])] == ["M1 - Mit", "M2 - Mon"]


def test_slots_type_passes_through_default():
    assert charts._weekly_timeline_slots([mod(on=MONDAY)])[0]["type"] == "N/A"


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_slots_weekday_follows_the_language(lang):
    st.session_state["ui_language"] = lang
    assert charts._weekly_timeline_slots([mod(on=day(3))])[0]["weekday"] == _tr("weekday.donnerstag", lang)


def test_slots_do_not_mutate_modules():
    modules = [mod(on=MONDAY)]
    before = [m.model_copy() for m in modules]
    charts._weekly_timeline_slots(modules)
    assert modules == before


# ---------------------------------------------------------------------------
# _weekly_grid_figure
# ---------------------------------------------------------------------------


def test_weekly_grid_empty_input_returns_none():
    assert charts._weekly_grid_figure([]) is None


def test_weekly_grid_returns_none_when_no_slot_lands_on_a_shown_day(monkeypatch):
    """Defensive branch: a slot whose weekday label is unknown is dropped, nothing is left to draw."""
    monkeypatch.setattr(
        charts,
        "_weekly_timeline_slots",
        lambda modules: [
            {
                "weekday": "Funtag",
                "label": "X",
                "short_label": "X",
                "start": "08:00:00",
                "end": "09:00:00",
                "exam": False,
                "dates": [],
            }
        ],
    )
    assert charts._weekly_grid_figure([mod(on=MONDAY)]) is None


def test_weekly_grid_one_bar_per_slot_with_exact_time_geometry():
    fig = charts._weekly_grid_figure([mod(on=MONDAY, modulname="Statistik", modul_nr="S1")])
    assert len(fig.data) == 1
    bar = fig.data[0]
    assert list(bar.base) == [8 * 60 + 15]
    assert list(bar.y) == [105]  # 08:15 -> 10:00
    assert bar.x[0] == pytest.approx(0.0)  # centered in Monday's column
    assert bar.width[0] == pytest.approx(0.92 * 0.96)


def test_weekly_grid_recurring_course_is_a_single_bar_with_occurrence_count():
    mods = [mod(on=day(7 * i), modulname="Statistik", modul_nr="S1") for i in range(5)]
    fig = charts._weekly_grid_figure(mods)
    assert len(fig.data) == 1
    assert f"{_tr('col.occurrences')}: 5" in fig.data[0].hovertemplate


def test_weekly_grid_hover_lines():
    fig = charts._weekly_grid_figure([mod(on=day(2), modulname="Statistik", modul_nr="S1")])
    assert fig.data[0].hovertemplate == (
        f"<b>S1 - Statistik</b><br>Mittwoch, 08:15-10:00<br>{_tr('col.occurrences')}: 1<extra></extra>"
    )


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_weekly_grid_texts_follow_the_ui_language(lang):
    st.session_state["ui_language"] = lang
    fig = charts._weekly_grid_figure([mod(on=MONDAY)])
    assert tuple(fig.layout.xaxis.ticktext) == tuple(_tr(f"weekday.{key}", lang) for key in WEEKDAY_KEYS[:5])
    assert fig.layout.legend.title.text == _tr("chart.legend_modules", lang)
    assert _tr("col.occurrences", lang) in fig.data[0].hovertemplate


def test_weekly_grid_bar_text_is_the_short_code():
    fig = charts._weekly_grid_figure(
        [mod(on=MONDAY, modulname="Digitalisierung Gruppe A", modul_nr="D1", kurs_nr="D1-1")]
    )
    assert fig.data[0].text == "D1-1 A"
    assert fig.data[0].textposition == "inside"
    assert fig.data[0].insidetextanchor == "start"


def test_weekly_grid_shows_monday_to_friday_by_default():
    fig = charts._weekly_grid_figure([mod(on=MONDAY)])
    assert list(fig.layout.xaxis.tickvals) == [0, 1, 2, 3, 4]
    assert tuple(fig.layout.xaxis.range) == (-0.5, 4.5)


def test_weekly_grid_adds_saturday_only_when_used():
    fig = charts._weekly_grid_figure([mod(on=day(5), modulname="Sam")])
    assert list(fig.layout.xaxis.ticktext)[-1] == _tr("weekday.samstag")
    assert len(fig.layout.xaxis.ticktext) == 6
    assert fig.data[0].x[0] == pytest.approx(5.0)


def test_weekly_grid_sunday_alone_adds_sunday_but_not_saturday():
    fig = charts._weekly_grid_figure([mod(on=day(6), modulname="Son")])
    assert list(fig.layout.xaxis.ticktext) == [_tr(f"weekday.{k}") for k in WEEKDAY_KEYS[:5]] + [_tr("weekday.sonntag")]
    assert fig.data[0].x[0] == pytest.approx(5.0)


def test_weekly_grid_weekend_both_days_gives_seven_columns():
    fig = charts._weekly_grid_figure([mod(on=day(5), modulname="Sam"), mod(on=day(6), modulname="Son")])
    assert len(fig.layout.xaxis.ticktext) == 7
    assert tuple(fig.layout.xaxis.range) == (-0.5, 6.5)


def test_weekly_grid_weekday_columns_sit_on_integer_positions():
    mods = [mod(on=day(i), modulname=f"Tag {i}", modul_nr=f"T{i}") for i in range(5)]
    fig = charts._weekly_grid_figure(mods)
    assert [round(bar.x[0], 3) for bar in fig.data] == [0.0, 1.0, 2.0, 3.0, 4.0]


def test_weekly_grid_overlapping_slots_share_the_column_in_equal_lanes():
    a = mod(on=MONDAY, modulname="Alpha", modul_nr="A1", startzeit=time(8, 0), endzeit=time(10, 0))
    b = mod(on=MONDAY, modulname="Beta", modul_nr="B1", startzeit=time(9, 0), endzeit=time(11, 0))
    fig = charts._weekly_grid_figure([a, b])
    traces = _traces_by_name(fig)
    lane_width = 0.92 / 2
    assert traces["A1 - Alpha"].x[0] == pytest.approx(0 - 0.46 + 0.5 * lane_width)
    assert traces["B1 - Beta"].x[0] == pytest.approx(0 - 0.46 + 1.5 * lane_width)
    assert traces["A1 - Alpha"].width[0] == pytest.approx(lane_width * 0.96)


def test_weekly_grid_three_way_overlap_uses_three_lanes():
    mods = [
        mod(on=MONDAY, modulname=f"K{i}", modul_nr=f"K{i}", startzeit=time(8, 0), endzeit=time(10, 0)) for i in range(3)
    ]
    fig = charts._weekly_grid_figure(mods)
    assert len({round(bar.x[0], 3) for bar in fig.data}) == 3
    assert fig.data[0].width[0] == pytest.approx(0.92 / 3 * 0.96)


def test_weekly_grid_consecutive_slots_reuse_one_lane():
    a = mod(on=MONDAY, modulname="Alpha", modul_nr="A1", startzeit=time(8, 0), endzeit=time(10, 0))
    b = mod(on=MONDAY, modulname="Beta", modul_nr="B1", startzeit=time(10, 0), endzeit=time(12, 0))
    fig = charts._weekly_grid_figure([a, b])
    assert fig.data[0].x[0] == pytest.approx(fig.data[1].x[0])
    assert fig.data[0].width[0] == pytest.approx(0.92 * 0.96)


def test_weekly_grid_exam_slots_are_hatched_others_are_solid():
    exam = mod(on=MONDAY, modulname="Klausur", modul_nr="K1", ist_pruefung=True)
    plain = mod(on=day(1), modulname="Vorlesung", modul_nr="V1")
    traces = _traces_by_name(charts._weekly_grid_figure([exam, plain]))
    assert traces["K1 - Klausur"].marker.pattern.shape == "/"
    assert traces["V1 - Vorlesung"].marker.pattern.shape == ""


def test_weekly_grid_each_course_gets_its_own_palette_colour_in_order():
    mods = [mod(on=day(i), modulname=f"Kurs {i}", modul_nr=f"K{i}") for i in range(3)]
    fig = charts._weekly_grid_figure(mods, color_sequence=["#111111", "#222222", "#333333"])
    assert [bar.marker.color for bar in fig.data] == ["#111111", "#222222", "#333333"]


def test_weekly_grid_palette_wraps_around_when_there_are_more_courses_than_colours():
    mods = [mod(on=day(i), modulname=f"Kurs {i}", modul_nr=f"K{i}") for i in range(3)]
    fig = charts._weekly_grid_figure(mods, color_sequence=["#111111", "#222222"])
    assert [bar.marker.color for bar in fig.data] == ["#111111", "#222222", "#111111"]


def test_weekly_grid_same_course_at_two_times_keeps_one_colour_and_one_legend_entry():
    a = mod(on=MONDAY, modulname="Statistik", modul_nr="S1")
    b = mod(on=day(2), modulname="Statistik", modul_nr="S1", startzeit=time(13, 0), endzeit=time(15, 0))
    fig = charts._weekly_grid_figure([a, b], color_sequence=["#111111", "#222222"])
    assert len(fig.data) == 2
    assert fig.data[0].marker.color == fig.data[1].marker.color == "#111111"
    assert [bar.showlegend for bar in fig.data] == [True, False]
    assert fig.data[0].legendgroup == fig.data[1].legendgroup


def test_weekly_grid_legend_name_is_truncated():
    long = "Wissenschaftstheoretische und methodologische Grundlagen"
    fig = charts._weekly_grid_figure([mod(on=MONDAY, modulname=long, modul_nr="W1")])
    assert fig.data[0].name.endswith("…")
    assert len(fig.data[0].name) == 28


def test_weekly_grid_default_palette_depends_on_the_theme():
    st.session_state["ui_theme"] = "light"
    light = charts._weekly_grid_figure([mod(on=MONDAY)]).data[0].marker.color
    st.session_state["ui_theme"] = "dark"
    dark = charts._weekly_grid_figure([mod(on=MONDAY)]).data[0].marker.color
    assert light == ui_theme.CHART_PALETTES_LIGHT["default"][0]
    assert dark == ui_theme.CHART_PALETTES_DARK["default"][0]
    assert light != dark


def test_weekly_grid_bar_outline_uses_the_surface_colour_of_the_theme():
    st.session_state["ui_theme"] = "dark"
    bar = charts._weekly_grid_figure([mod(on=MONDAY)]).data[0]
    assert bar.marker.line.color == ui_theme.THEME_TOKENS["dark"]["surface"]


def test_weekly_grid_time_axis_runs_downwards_with_hour_ticks():
    fig = charts._weekly_grid_figure([mod(on=MONDAY, startzeit=time(8, 15), endzeit=time(10, 0))])
    assert list(fig.layout.yaxis.tickvals) == [480, 540, 600]
    assert list(fig.layout.yaxis.ticktext) == ["08:00", "09:00", "10:00"]
    assert tuple(fig.layout.yaxis.range) == (615, 465)  # reversed: earliest on top


def test_weekly_grid_time_axis_rounds_the_end_up_to_a_full_hour():
    fig = charts._weekly_grid_figure([mod(on=MONDAY, startzeit=time(8, 0), endzeit=time(10, 1))])
    assert list(fig.layout.yaxis.ticktext) == ["08:00", "09:00", "10:00", "11:00"]


def test_weekly_grid_time_axis_spans_all_days():
    a = mod(on=MONDAY, modulname="Frueh", modul_nr="F1", startzeit=time(7, 30), endzeit=time(9, 0))
    b = mod(on=day(3), modulname="Spaet", modul_nr="S1", startzeit=time(17, 0), endzeit=time(19, 45))
    fig = charts._weekly_grid_figure([a, b])
    assert fig.layout.yaxis.ticktext[0] == "07:00"
    assert fig.layout.yaxis.ticktext[-1] == "20:00"


def _legend_cells(fig) -> int:
    return sum(1 for trace in fig.data if trace.showlegend)


def test_weekly_grid_height_has_a_minimum_and_grows_with_the_time_span():
    # The grid itself keeps its old sizing; the legend strip is added on top.
    short = charts._weekly_grid_figure([mod(on=MONDAY)])
    assert short.layout.height == 520 + charts._weekly_legend_strip_height(_legend_cells(short))
    long_day = charts._weekly_grid_figure([mod(on=MONDAY, startzeit=time(7, 0), endzeit=time(20, 0))])
    assert long_day.layout.height == int(13 * 62) + 120 + charts._weekly_legend_strip_height(_legend_cells(long_day))


@pytest.mark.parametrize(
    "entries, expected",
    [
        (0, 0),
        (1, 26 + 34),
        (5, 26 + 34),  # one full row
        (6, 26 + 2 * 34),  # the sixth cell opens a second row
        (10, 26 + 2 * 34),
        (11, 26 + 3 * 34),
        (42, 26 + 9 * 34),
    ],
)
def test_weekly_legend_strip_height_grows_by_one_row_per_five_entries(entries, expected):
    assert charts._weekly_legend_strip_height(entries) == expected


def test_weekly_legend_strip_height_never_shrinks_with_more_entries():
    heights = [charts._weekly_legend_strip_height(n) for n in range(0, 80)]
    assert heights == sorted(heights)


def test_weekly_grid_reserves_room_for_the_legend_below_the_grid():
    """The legend must never overlap the grid: it is pinned to the container
    and the bottom margin is reserved from the number of legend entries."""
    modules = [
        mod(on=day(i % 5), modulname=f"Kurs {i}", modul_nr=f"K{i}", startzeit=time(8, 0), endzeit=time(9, 0))
        for i in range(12)
    ]
    fig = charts._weekly_grid_figure(modules)
    strip = charts._weekly_legend_strip_height(_legend_cells(fig))
    assert strip > 0
    assert fig.layout.margin.b == 10 + strip
    assert fig.layout.margin.t == 40
    assert fig.layout.legend.yref == "container"
    assert fig.layout.legend.yanchor == "top"
    # The legend's top edge sits just under the grid, i.e. `strip + 4` pixels above the bottom.
    assert fig.layout.legend.y == pytest.approx((strip + 4) / fig.layout.height)
    # The grid area (height - margins) is independent of how many modules are shown.
    grid_area = fig.layout.height - fig.layout.margin.t - fig.layout.margin.b
    one = charts._weekly_grid_figure([modules[0]])
    assert one.layout.height - one.layout.margin.t - one.layout.margin.b == grid_area


def test_weekly_grid_legend_cells_match_distinct_courses():
    a = mod(on=MONDAY, modulname="Alpha", modul_nr="A1")
    b = mod(on=day(1), modulname="Alpha", modul_nr="A1")
    c = mod(on=day(2), modulname="Beta", modul_nr="B1")
    fig = charts._weekly_grid_figure([a, b, c])
    assert _legend_cells(fig) == 2


def test_weekly_grid_layout_flags():
    fig = charts._weekly_grid_figure([mod(on=MONDAY)])
    assert fig.layout.barmode == "overlay"
    assert fig.layout.xaxis.side == "top"
    assert fig.layout.legend.orientation == "h"


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_weekly_grid_is_themed(theme):
    st.session_state["ui_theme"] = theme
    fig = charts._weekly_grid_figure([mod(on=MONDAY)])
    assert fig.layout.font.color == ui_theme.THEME_TOKENS[theme]["text"]
    assert fig.layout.paper_bgcolor == "rgba(0,0,0,0)"


def test_weekly_grid_undated_modules_work_too():
    fig = charts._weekly_grid_figure([mod(wochentag="freitag", modulname="Ohne Datum", modul_nr="O1")])
    assert fig.data[0].x[0] == pytest.approx(4.0)
    assert f"{_tr('col.occurrences')}: 1" in fig.data[0].hovertemplate


def test_weekly_grid_absence_overlay_is_drawn_as_grey_area_with_its_own_legend_entry():
    st.session_state["absence_blocked_enabled"] = True
    st.session_state["absence_blocked_days_values"] = ["dienstag"]
    st.session_state["absence_blocked_day_halfdays"] = {"dienstag": _tr("guided.afternoon")}
    fig = charts._weekly_grid_figure([mod(on=MONDAY, modulname="Statistik", modul_nr="S1")])
    traces = _traces_by_name(fig)
    overlay = traces[_tr("timetable.absence_overlay_label")]
    assert overlay.marker.color == "rgba(128,128,128,0.35)"
    assert list(overlay.base) == [12 * 60]
    assert list(overlay.y) == [23 * 60 + 59 - 12 * 60]
    assert overlay.x[0] == pytest.approx(1.0)  # Tuesday column
    assert overlay.text == _tr("timetable.absence_overlay_label")
    assert overlay.showlegend is True
    # no "occurrences" line on a blocked area
    assert _tr("col.occurrences") not in overlay.hovertemplate
    assert overlay.hovertemplate == (
        f"<b>{_tr('timetable.absence_overlay_label')}</b><br>Dienstag, 12:00-23:59<extra></extra>"
    )


def test_weekly_grid_absence_morning_block_covers_midnight_to_noon():
    st.session_state["absence_blocked_enabled"] = True
    st.session_state["absence_blocked_days_values"] = ["montag"]
    st.session_state["absence_blocked_day_halfdays"] = {"montag": _tr("guided.morning")}
    fig = charts._weekly_grid_figure([mod(on=day(1), modulname="Dienstagskurs", modul_nr="D1")])
    overlay = _traces_by_name(fig)[_tr("timetable.absence_overlay_label")]
    assert (list(overlay.base), list(overlay.y)) == ([0], [720])


def test_weekly_grid_absence_overlay_text_uses_theme_text_colour_while_courses_use_white():
    st.session_state["ui_theme"] = "dark"
    st.session_state["absence_blocked_enabled"] = True
    st.session_state["absence_blocked_days_values"] = ["freitag"]
    fig = charts._weekly_grid_figure([mod(on=MONDAY, modulname="Statistik", modul_nr="S1")])
    traces = _traces_by_name(fig)
    assert traces[_tr("timetable.absence_overlay_label")].textfont.color == ui_theme.THEME_TOKENS["dark"]["text"]
    assert traces["S1 - Statistik"].textfont.color == "white"


def test_weekly_grid_absence_overlay_on_a_weekend_day_adds_that_column():
    st.session_state["absence_blocked_enabled"] = True
    st.session_state["absence_blocked_days_values"] = ["samstag"]
    fig = charts._weekly_grid_figure([mod(on=MONDAY)])
    assert len(fig.layout.xaxis.ticktext) == 6


def test_weekly_grid_absence_rule_disabled_draws_no_overlay():
    st.session_state["absence_blocked_enabled"] = False
    st.session_state["absence_blocked_days_values"] = ["montag"]
    fig = charts._weekly_grid_figure([mod(on=MONDAY)])
    assert _tr("timetable.absence_overlay_label") not in {trace.name for trace in fig.data}


def test_weekly_grid_overlay_and_course_in_the_same_column_do_not_overlap():
    st.session_state["absence_blocked_enabled"] = True
    st.session_state["absence_blocked_days_values"] = ["montag"]
    st.session_state["absence_blocked_day_halfdays"] = {"montag": _tr("guided.afternoon")}
    fig = charts._weekly_grid_figure([mod(on=MONDAY, modulname="Statistik", modul_nr="S1")])
    traces = _traces_by_name(fig)
    course, overlay = traces["S1 - Statistik"], traces[_tr("timetable.absence_overlay_label")]
    # the course (08:15-10:00) is before the afternoon block (12:00-), so they can share one lane
    assert course.x[0] == pytest.approx(overlay.x[0])


def test_weekly_grid_does_not_mutate_modules():
    modules = [mod(on=MONDAY), mod(on=MONDAY, modulname="Beta", modul_nr="B1")]
    before = [m.model_copy() for m in modules]
    charts._weekly_grid_figure(modules)
    assert modules == before


def test_weekly_grid_is_deterministic():
    modules = [mod(on=MONDAY), mod(on=day(1), modulname="Beta", modul_nr="B1")]
    assert charts._weekly_grid_figure(modules).to_json() == charts._weekly_grid_figure(modules).to_json()


# ---------------------------------------------------------------------------
# _weekday_bar_figure
# ---------------------------------------------------------------------------


def test_weekday_bar_empty_input_returns_none():
    assert charts._weekday_bar_figure([]) is None


def test_weekday_bar_counts_rows_per_weekday_monday_first():
    modules = [mod(on=day(2), modulname="AA"), mod(on=day(2), modulname="BB"), mod(on=MONDAY, modulname="CC")]
    fig = charts._weekday_bar_figure(modules)
    assert list(fig.data[0].x) == [_tr(f"weekday.{k}") for k in WEEKDAY_KEYS[:5]]
    assert list(fig.data[0].y) == [1, 0, 2, 0, 0]


def test_weekday_bar_single_trace_without_legend():
    fig = charts._weekday_bar_figure([mod(on=MONDAY)])
    assert len(fig.data) == 1
    assert fig.layout.showlegend is False


def test_weekday_bar_weekend_columns_only_when_used():
    weekday_only = charts._weekday_bar_figure([mod(on=MONDAY)])
    assert len(weekday_only.data[0].x) == 5
    with_sunday = charts._weekday_bar_figure([mod(on=MONDAY), mod(on=day(6), modulname="Son")])
    assert list(with_sunday.data[0].x) == [_tr(f"weekday.{k}") for k in WEEKDAY_KEYS[:5]] + [_tr("weekday.sonntag")]
    assert list(with_sunday.data[0].y) == [1, 0, 0, 0, 0, 1]


def test_weekday_bar_saturday_only_adds_saturday():
    fig = charts._weekday_bar_figure([mod(on=day(5), modulname="Sam")])
    assert list(fig.data[0].x)[-1] == _tr("weekday.samstag")
    assert len(fig.data[0].x) == 6
    assert list(fig.data[0].y) == [0, 0, 0, 0, 0, 1]


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_weekday_bar_title_and_axis_follow_the_ui_language(lang):
    st.session_state["ui_language"] = lang
    fig = charts._weekday_bar_figure([mod(on=MONDAY)])
    assert fig.layout.title.text == _tr("chart.weekday_title", lang)
    assert fig.layout.yaxis.title.text == _tr("chart.yaxis_items", lang)
    assert fig.data[0].x[0] == _tr("weekday.montag", lang)


def test_weekday_bar_uses_the_first_palette_colour():
    fig = charts._weekday_bar_figure([mod(on=MONDAY)], color_sequence=["#0064A6", "#E62154"])
    assert fig.data[0].marker.color == "#0064A6"


def test_weekday_bar_fixed_height():
    assert charts._weekday_bar_figure([mod(on=MONDAY)]).layout.height == 420


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_weekday_bar_title_colour_follows_the_theme(theme):
    st.session_state["ui_theme"] = theme
    fig = charts._weekday_bar_figure([mod(on=MONDAY)])
    assert fig.layout.title.font.color == ui_theme.THEME_TOKENS[theme]["text"]


def test_weekday_bar_counts_repeated_rows_of_one_day():
    fig = charts._weekday_bar_figure([mod(on=MONDAY)] * 3)
    assert list(fig.data[0].y) == [3, 0, 0, 0, 0]


def test_weekday_bar_does_not_mutate_modules():
    modules = [mod(on=MONDAY)]
    before = [m.model_copy() for m in modules]
    charts._weekday_bar_figure(modules)
    assert modules == before


# ---------------------------------------------------------------------------
# _busiest_weekday
# ---------------------------------------------------------------------------


def test_busiest_weekday_empty():
    assert charts._busiest_weekday([]) == (None, 0)


def test_busiest_weekday_single_row():
    assert charts._busiest_weekday([mod(on=day(3))]) == (_tr("weekday.donnerstag"), 1)


def test_busiest_weekday_picks_the_day_with_most_rows():
    modules = [mod(on=MONDAY, modulname="AA"), mod(on=day(2), modulname="BB"), mod(on=day(2), modulname="CC")]
    assert charts._busiest_weekday(modules) == (_tr("weekday.mittwoch"), 2)


def test_busiest_weekday_tie_goes_to_the_earlier_weekday():
    modules = [mod(on=day(4), modulname="Fre"), mod(on=day(1), modulname="Die")]
    assert charts._busiest_weekday(modules) == (_tr("weekday.dienstag"), 1)


def test_busiest_weekday_tie_is_independent_of_input_order():
    a = mod(on=day(4), modulname="Fre")
    b = mod(on=day(1), modulname="Die")
    assert charts._busiest_weekday([a, b]) == charts._busiest_weekday([b, a])


def test_busiest_weekday_tie_between_weekend_and_weekday_prefers_weekday():
    modules = [mod(on=day(6), modulname="Son"), mod(on=day(4), modulname="Fre")]
    assert charts._busiest_weekday(modules)[0] == _tr("weekday.freitag")


def test_busiest_weekday_counts_rows_not_dates():
    modules = [mod(on=MONDAY, modulname="AA"), mod(on=MONDAY, modulname="BB"), mod(on=day(1), modulname="CC")]
    assert charts._busiest_weekday(modules) == (_tr("weekday.montag"), 2)


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_busiest_weekday_name_follows_the_language(lang):
    st.session_state["ui_language"] = lang
    assert charts._busiest_weekday([mod(on=day(1))]) == (_tr("weekday.dienstag", lang), 1)


def test_busiest_weekday_works_with_undated_rows():
    assert charts._busiest_weekday([mod(wochentag="freitag")]) == (_tr("weekday.freitag"), 1)


# ---------------------------------------------------------------------------
# _chart_section_title / headlines
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_section_title_label_mode_returns_the_translated_label(monkeypatch, lang):
    monkeypatch.setattr(app_settings, "CHART_TITLE_STYLE", "label")
    st.session_state["ui_language"] = lang
    assert charts._chart_section_title("dashboard.chart.weekday_title", "headline") == _tr(
        "dashboard.chart.weekday_title", lang
    )


def test_section_title_headline_mode_prefers_the_headline(monkeypatch):
    monkeypatch.setattr(app_settings, "CHART_TITLE_STYLE", "headline")
    assert charts._chart_section_title("dashboard.chart.weekday_title", "Dienstag ist voll") == "Dienstag ist voll"


@pytest.mark.parametrize("headline", [None, ""])
def test_section_title_headline_mode_falls_back_to_the_label(monkeypatch, headline):
    monkeypatch.setattr(app_settings, "CHART_TITLE_STYLE", "headline")
    assert charts._chart_section_title("dashboard.chart.weekday_title", headline) == _tr(
        "dashboard.chart.weekday_title"
    )


def test_section_title_unknown_style_behaves_like_label(monkeypatch):
    monkeypatch.setattr(app_settings, "CHART_TITLE_STYLE", "something-else")
    assert charts._chart_section_title("dashboard.chart.weekday_title", "headline") == _tr(
        "dashboard.chart.weekday_title"
    )


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_weekday_headline_text_per_language(lang):
    st.session_state["ui_language"] = lang
    modules = [mod(on=day(1), modulname="AA"), mod(on=day(1), modulname="BB"), mod(on=MONDAY, modulname="CC")]
    assert charts._weekday_distribution_headline(modules) == _tr(
        "dashboard.chart.weekday_headline", lang, day=_tr("weekday.dienstag", lang), count=2
    )


def test_weekday_headline_literal_german_text():
    modules = [mod(on=day(1), modulname="AA"), mod(on=day(1), modulname="BB")]
    assert charts._weekday_distribution_headline(modules) == "**Dienstag ist dein dichtester Tag (2 Termine)**"


def test_weekday_headline_none_for_empty():
    assert charts._weekday_distribution_headline([]) is None


def test_weekday_headline_tie_names_the_earlier_weekday():
    modules = [mod(on=day(4), modulname="Fre"), mod(on=MONDAY, modulname="Mon")]
    assert "Montag" in charts._weekday_distribution_headline(modules)


def test_semester_headline_names_the_busiest_week_and_count():
    modules = [
        mod(on=MONDAY, modulname="AA"),
        mod(on=day(8), modulname="BB"),
        mod(on=day(9), modulname="CC"),
        mod(on=day(10), modulname="DD"),
    ]
    assert charts._semester_timeline_headline(modules) == (
        "**KW 10 (08.03. - 14.03.) ist deine dichteste Woche (3 Termine)**"
    )


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_semester_headline_follows_the_language(lang):
    st.session_state["ui_language"] = lang
    headline = charts._semester_timeline_headline([mod(on=MONDAY)])
    assert headline == _tr("dashboard.chart.semester_headline", lang, label="KW 9 (01.03. - 07.03.)", count=1)


def test_semester_headline_tie_names_the_earliest_week():
    modules = [mod(on=day(8), modulname="Spaeter"), mod(on=MONDAY, modulname="Frueher")]
    assert "KW 9" in charts._semester_timeline_headline(modules)


def test_semester_headline_none_without_dated_rows():
    assert charts._semester_timeline_headline([]) is None
    assert charts._semester_timeline_headline([mod()]) is None


def test_semester_headline_ignores_undated_rows_in_the_count():
    modules = [mod(on=MONDAY), mod(), mod(modulname="Noch einer")]
    assert "(1 Termine)" in charts._semester_timeline_headline(modules)


def test_headlines_flow_through_the_section_title_in_headline_mode(monkeypatch):
    monkeypatch.setattr(app_settings, "CHART_TITLE_STYLE", "headline")
    modules = [mod(on=MONDAY)]
    headline = charts._weekday_distribution_headline(modules)
    assert charts._chart_section_title("dashboard.chart.weekday_title", headline) == headline


def test_weekly_grid_absence_overlay_is_never_hatched_like_an_exam():
    st.session_state["absence_blocked_enabled"] = True
    st.session_state["absence_blocked_days_values"] = ["dienstag"]
    st.session_state["absence_blocked_day_halfdays"] = {"dienstag": _tr("guided.afternoon")}
    exam = mod(on=MONDAY, modulname="Klausur", modul_nr="K1", ist_pruefung=True)
    traces = _traces_by_name(charts._weekly_grid_figure([exam]))
    assert traces[_tr("timetable.absence_overlay_label")].marker.pattern.shape == ""
    assert traces["K1 - Klausur"].marker.pattern.shape == "/"


def test_weekly_grid_labels_inside_the_blocks_are_horizontal():
    st.session_state["absence_blocked_enabled"] = True
    st.session_state["absence_blocked_days_values"] = ["dienstag"]
    st.session_state["absence_blocked_day_halfdays"] = {"dienstag": _tr("guided.afternoon")}
    fig = charts._weekly_grid_figure([mod(on=MONDAY, modulname="Statistik", modul_nr="S1")])
    assert len(fig.data) == 2  # the course and the absence overlay
    assert [trace.textangle for trace in fig.data] == [0, 0]


def test_busiest_weekday_unrecognised_weekday_does_not_beat_monday_on_a_tie():
    # a row whose weekday has no translation (shown as its raw name) must not outrank a real weekday
    odd = types.SimpleNamespace(wochentag="feiertag")
    monday = mod(on=MONDAY)
    assert charts._busiest_weekday([monday, odd]) == (_tr("weekday.montag"), 1)
    # but it still wins when it has more rows
    assert charts._busiest_weekday([monday, odd, odd]) == ("Feiertag", 2)
