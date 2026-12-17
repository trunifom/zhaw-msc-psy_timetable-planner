"""
Tests for the pure, Streamlit-independent helper functions added to/changed
in src/app.py during the 2026-10-12 UX-feedback round (short chart labels,
Kurs-Nr-aware tile codes, Pruefungseinsicht/exam/conflict chart markers,
and the "Quelle" column's BSc/MSc text), plus `_hidden_selected_count()`
from the same day's follow-up "filter quick wins" round - it does read
`st.session_state`, but only via `.get(...)`, which works fine outside a
real Streamlit session (confirmed empirically: it just returns the
provided default, with a harmless warning, not an exception) - so it's
tested here too by setting the relevant keys directly before calling it.

`src/app.py` itself is policy-documented as not having automated UI tests
(see docs/TESTING-README.md "What isn't covered" - manual/Playwright
browser testing covers the interactive Streamlit flow instead, notably the
guided-planning selection-persistence-across-filters fix and the
individual-item removal list, both verified live and documented in their
commit messages, NOT here). These functions are the exception: they are
plain Python (no `st.*` calls), take/return ordinary values or a Plotly
figure, and are cheap and meaningful to test in isolation - the same
reasoning tests/test_scheduler.py and tests/test_models.py already apply
to the rest of the backend.

Importing `app` directly (unlike every other test file, which imports
narrower backend modules) is intentional and new for this file - see the
module-level comment below for why it's safe.
"""

from datetime import date, time

import pandas as pd
import plotly.graph_objects as go
import pytest

from models import ZHAWModule

# Importing app.py itself is still needed for the few helpers that stay in it
# (main(), the tab specs, the step indicator) and for `app.st` / `app.settings`.
# app.py calls `st.set_page_config(...)` and sets up logging at import
# time - both are harmless outside a real `streamlit run` session (the
# former only emits a "missing ScriptRunContext" warning in bare mode,
# confirmed empirically; it does not raise). Importing it exactly once
# here (Python caches the module) does not execute `main()` - that only
# runs behind the `if __name__ == "__main__":` guard at the bottom of the
# file - so no UI is actually rendered and no upload/session state is
# touched by this import. Everything else is tested at the module that
# owns it (charts, filters, group_logic, ...).
import absence
import app
import app_state
import charts
import conflict_summary
import course_logic
import export_tab
import filters
import group_logic
import guided_review
import table_styles
import ui_components
import ui_labels
import ui_text
import ui_theme
import upload_section


def make_module(**overrides):
    """Build a minimal valid ZHAWModule, overriding only the fields under
    test - same helper pattern as tests/test_models.py and
    tests/test_scheduler.py, for consistency across the suite."""
    defaults = dict(
        modulname="Testmodul",
        wochentag="montag",
        startzeit="08:15",
        endzeit="10:00",
        ects=3,
    )
    defaults.update(overrides)
    return ZHAWModule(**defaults)


# --- _truncate_text ---------------------------------------------------

def test_truncate_text_leaves_short_text_unchanged():
    assert course_logic._truncate_text("Statistik II") == "Statistik II"


def test_truncate_text_cuts_long_text_and_appends_ellipsis():
    long_title = "Wissenschaftstheoretische und methodologische Grundlagen"
    result = course_logic._truncate_text(long_title, max_len=20)
    assert len(result) == 20
    assert result.endswith("…")
    assert long_title.startswith(result[:-1].rstrip())


def test_truncate_text_handles_none_and_empty_input():
    assert course_logic._truncate_text(None) == ""
    assert course_logic._truncate_text("") == ""


def test_truncate_text_exact_length_boundary_not_truncated():
    # Exactly max_len characters must NOT get an ellipsis - only text
    # that's actually longer than the limit should be cut.
    exact = "A" * 28
    assert course_logic._truncate_text(exact, max_len=28) == exact


# --- _module_legend_label ----------------------------------------------

def test_module_legend_label_combines_modul_nr_and_truncated_title():
    long_title = "Wissenschaftstheoretische und methodologische Grundlagen der Psychologie"
    m = make_module(modulname=long_title, modul_nr="AS1")
    label = course_logic._module_legend_label(m, max_len=20)
    assert label.startswith("AS1 - ")
    assert label.endswith("…")
    assert len(label) <= len("AS1 - ") + 20


def test_module_legend_label_prefers_kurs_nr_over_modul_nr_when_different():
    m = make_module(modulname="Kurs", modul_nr="AKP10", kurs_nr="AKP10-1")
    assert course_logic._module_legend_label(m).startswith("AKP10-1 - ")


def test_module_legend_label_falls_back_to_title_only_without_identifiers():
    m = make_module(modulname="Kurs ohne Nummer")
    assert course_logic._module_legend_label(m) == "Kurs ohne Nummer"


# --- _module_short_code --------------------------------------------------

def test_module_short_code_distinguishes_course_components_via_kurs_nr():
    # The real-world case this was fixed for: a module made of two
    # mandatory course components (AKP10-1 / AKP10-2) must not render as
    # the same tile text "AKP10" for both - see guided.step3_preview_caption.
    m1 = make_module(modulname="Kurs 1", modul_nr="AKP10", kurs_nr="AKP10-1")
    m2 = make_module(modulname="Kurs 2", modul_nr="AKP10", kurs_nr="AKP10-2")
    assert course_logic._module_short_code(m1) == "AKP10-1"
    assert course_logic._module_short_code(m2) == "AKP10-2"
    assert course_logic._module_short_code(m1) != course_logic._module_short_code(m2)


def test_module_short_code_uses_modul_nr_when_kurs_nr_matches_or_missing():
    m = make_module(modulname="Kurs", modul_nr="AS1")
    assert course_logic._module_short_code(m) == "AS1"


def test_module_short_code_falls_back_to_title_prefix():
    m = make_module(modulname="Ganz ohne jede Nummer")
    assert course_logic._module_short_code(m) == "Ganz ohne "[:10] or course_logic._module_short_code(m) == "Ganz ohne "


# --- _is_pruefungseinsicht -----------------------------------------------

@pytest.mark.parametrize(
    "title,expected",
    [
        ("Statistik - Pruefungseinsicht", True),
        ("Statistik - Prüfungseinsicht", True),
        ("Statistik/PRUEFUNGSEINSICHT", True),
        ("Statistik - Pruefung", False),
        ("Normale Vorlesung", False),
    ],
)
def test_is_pruefungseinsicht_detects_real_spelling_variants(title, expected):
    m = make_module(modulname=title)
    assert course_logic._is_pruefungseinsicht(m) is expected


# --- _zusatzmodul_marker / _style_source_rows ----------------------------

def test_zusatzmodul_marker_returns_bsc_for_zusatzmodul_row():
    m = make_module(ist_zusatzmodul=True)
    assert ui_labels._zusatzmodul_marker(m) == app.t("col.source.bsc") == "BSc"


def test_zusatzmodul_marker_returns_msc_for_main_list_row_not_blank():
    # Regression guard: this used to return "" for the common case - see
    # the commit that changed it, the user explicitly asked for an always-
    # filled column instead of a blank cell for Master rows.
    m = make_module(ist_zusatzmodul=False)
    assert ui_labels._zusatzmodul_marker(m) == app.t("col.source.msc") == "MSc"
    assert ui_labels._zusatzmodul_marker(m) != ""


def test_style_source_rows_only_tints_bsc_rows_not_every_non_empty_cell():
    # Regression guard for the bug _style_source_rows's own docstring
    # describes: once "Quelle" is always filled, a "cell is non-empty"
    # check would incorrectly tint every row, not just BSc ones.
    df = pd.DataFrame(
        {
            "Modul": ["A", "B"],
            "Quelle": [app.t("col.source.bsc"), app.t("col.source.msc")],
        }
    )
    html = table_styles._style_source_rows(df, "Quelle").to_html()
    info_color = table_styles._ROW_TONE_COLORS["info"]
    # Exactly one styled <tr> should carry the info background color.
    assert html.count(f"background-color: {info_color}") == 1


# --- _semester_grid_figure: sort order, Pruefungseinsicht exclusion ------

def _grid_week_order(fig) -> list[str]:
    """Extract the y-axis category order _semester_grid_figure() actually
    used, from its `category_orders` - the chart-building code under test
    documents this must run earliest-week-first/top-to-bottom."""
    return list(fig.layout.yaxis.categoryarray)


def test_semester_grid_figure_orders_weeks_ascending_by_real_date():
    # HS (autumn semester) year-boundary case: KW38 (September, this year)
    # must sort before KW3 (January, NEXT year) despite the raw ISO week
    # number being smaller - this is the exact bug reported ("KW3 shows
    # above KW51").
    early = make_module(modulname="Fruehes Modul", datum=date(2026, 9, 14))  # KW38
    late = make_module(modulname="Spaetes Modul", datum=date(2027, 1, 18))  # KW3, next year
    fig, excluded_undated, excluded_pe = charts._semester_grid_figure([early, late], [early, late])
    assert excluded_undated == 0
    assert excluded_pe == 0
    weeks = _grid_week_order(fig)
    assert len(weeks) == 2
    # Plotly stores a y-axis's resolved `categoryarray` in BOTTOM-to-TOP
    # order internally - i.e. reversed relative to the `category_orders`
    # list the chart-building code passes in - specifically so that the
    # FIRST element of the list given to `category_orders` ends up
    # visually at the TOP. Empirically confirmed twice: once with a
    # standalone kaleido-rendered PNG comparison during development, once
    # live via Playwright against the running app (screenshot showed
    # "KW 38 (14.09.)" - the semester's actual first week - at the top of
    # the real chart). So the LAST entry of `categoryarray`, not the
    # first, is the one that renders at the top - assert against that.
    assert "38" in weeks[-1]
    assert weeks[0].startswith("KW 3 ")
    # No explicit axis reversal - reversing it would put the chart's LAST
    # category_orders entry at the top instead, which is the exact bug
    # this was fixed for (see _semester_grid_figure()'s own docstring).
    assert fig.layout.yaxis.autorange != "reversed"


def test_semester_grid_figure_excludes_pruefungseinsicht_sessions():
    normal = make_module(modulname="Normale Vorlesung", datum=date(2026, 9, 14))
    pe = make_module(modulname="Statistik - Pruefungseinsicht", datum=date(2026, 8, 1))
    fig, excluded_undated, excluded_pe = charts._semester_grid_figure([normal, pe], [normal, pe])
    assert excluded_pe == 1
    assert excluded_undated == 0
    # Only the normal session should actually be plotted.
    assert fig.data[0].hovertext == ("Normale Vorlesung",) or "Normale Vorlesung" in str(fig.data[0].hovertext)


def test_semester_grid_figure_returns_none_when_everything_is_undated():
    undated = make_module(modulname="Ohne Datum")
    fig, excluded_undated, excluded_pe = charts._semester_grid_figure([undated], [undated])
    assert fig is None
    assert excluded_undated == 1
    assert excluded_pe == 0


# --- exam/conflict marker overlays on a Plotly figure --------------------

def test_mark_exam_sessions_gives_only_exam_points_the_red_outline():
    fig = go.Figure(
        go.Scatter(
            x=[1, 2],
            y=[1, 2],
            mode="markers",
            marker=dict(line=dict(color="white", width=1)),
            customdata=[[False], [True]],
        )
    )
    course_logic._mark_exam_sessions(fig)
    trace = fig.data[0]
    assert trace.marker.line.color == ("white", course_logic._EXAM_MARKER_COLOR)
    assert trace.marker.line.width == (1, 3)


def test_mark_exam_sessions_is_a_noop_when_no_session_is_an_exam():
    fig = go.Figure(
        go.Scatter(x=[1], y=[1], mode="markers", marker=dict(line=dict(color="white", width=1)), customdata=[[False]])
    )
    course_logic._mark_exam_sessions(fig)
    # Untouched: stays a plain scalar, not rewritten into a 1-element tuple.
    assert fig.data[0].marker.line.color == "white"


def test_mark_conflicted_sessions_overrides_exam_color_with_conflict_black():
    # A session that is BOTH an exam AND part of a time conflict must show
    # the conflict marking (run second, intentionally wins) - see
    # _mark_conflicted_sessions()'s own docstring for why this ordering is
    # load-bearing, not incidental.
    fig = go.Figure(
        go.Scatter(
            x=[1],
            y=[1],
            mode="markers",
            marker=dict(line=dict(color="white", width=1)),
            customdata=[[True, True]],  # is_exam=True, is_conflict=True
        )
    )
    course_logic._mark_exam_sessions(fig)
    course_logic._mark_conflicted_sessions(fig)
    trace = fig.data[0]
    assert trace.marker.line.color == (course_logic._CONFLICT_MARKER_COLOR,)
    assert trace.marker.line.width == (4,)


def test_semester_grid_figure_marks_real_time_conflict_with_black_outline():
    a = make_module(modulname="Kurs A", modul_nr="A1", datum=date(2026, 9, 14), startzeit=time(9, 0), endzeit=time(11, 0))
    b = make_module(modulname="Kurs B", modul_nr="B1", datum=date(2026, 9, 14), startzeit=time(10, 0), endzeit=time(12, 0))
    fig, _, _ = charts._semester_grid_figure([a, b], [a, b])
    for trace in fig.data:
        assert trace.marker.line.color == (course_logic._CONFLICT_MARKER_COLOR,)


def test_semester_grid_figure_hover_names_the_specific_conflict_partner():
    # Regression/clarity fix: two overlapping selected courses used to
    # overplot each other with only a black outline as a generic "something
    # collides here" signal, with no way to tell WHICH other course it was
    # without already knowing the full selection - reported after a live
    # walkthrough. Each conflicting tile's hover now names its actual
    # partner(s) by module label.
    a = make_module(modulname="Kurs A", modul_nr="A1", datum=date(2026, 9, 14), startzeit=time(9, 0), endzeit=time(11, 0))
    b = make_module(modulname="Kurs B", modul_nr="B1", datum=date(2026, 9, 14), startzeit=time(10, 0), endzeit=time(12, 0))
    fig, _, _ = charts._semester_grid_figure([a, b], [a, b])
    hover_by_name = {trace.name: trace for trace in fig.data}
    assert course_logic._module_label(b) in hover_by_name[course_logic._module_label(a)].customdata[0]
    assert course_logic._module_label(a) in hover_by_name[course_logic._module_label(b)].customdata[0]


def test_semester_grid_figure_non_conflicting_tile_has_no_conflict_partner():
    a = make_module(modulname="Kurs A", modul_nr="A1", datum=date(2026, 9, 14), startzeit=time(9, 0), endzeit=time(10, 0))
    c = make_module(modulname="Kurs C", modul_nr="C1", datum=date(2026, 9, 21), startzeit=time(9, 0), endzeit=time(10, 0))
    fig, _, _ = charts._semester_grid_figure([a, c], [a, c])
    for trace in fig.data:
        assert "" in trace.customdata[0]


def test_mark_exam_sessions_with_selected_index_mutes_unselected_exams():
    # Regression test: _semester_grid_figure() plots every offered session,
    # selected or not, on one grid - before `selected_index` existed, EVERY
    # exam got the same loud red ring regardless of whether the student had
    # actually selected it, which was reported as misleading.
    fig = go.Figure(
        go.Scatter(
            x=[1, 2, 3],
            y=[1, 2, 3],
            mode="markers",
            marker=dict(line=dict(color="white", width=1)),
            # (is_exam, is_conflict, is_selected)
            customdata=[[True, False, True], [True, False, False], [False, False, True]],
        )
    )
    course_logic._mark_exam_sessions(fig, selected_index=2)
    trace = fig.data[0]
    assert trace.marker.line.color == (course_logic._EXAM_MARKER_COLOR, course_logic._EXAM_MARKER_COLOR_UNSELECTED, "white")
    assert trace.marker.line.width == (3, 3, 1)


def test_semester_grid_figure_gives_unselected_exam_a_muted_outline_not_red():
    selected_exam = make_module(modulname="Kurs A/Prüfung", modul_nr="A1", datum=date(2026, 9, 14))
    unselected_exam = make_module(modulname="Kurs B/Prüfung", modul_nr="B1", datum=date(2026, 9, 21))
    fig, _, _ = charts._semester_grid_figure([selected_exam, unselected_exam], [selected_exam])
    colors = {color for trace in fig.data for color in trace.marker.line.color}
    assert course_logic._EXAM_MARKER_COLOR in colors
    assert course_logic._EXAM_MARKER_COLOR_UNSELECTED in colors


def test_semester_grid_figure_only_selected_tiles_get_a_short_code_label():
    # Regression test: an unselected (grey) tile used to still show its
    # short code in white text on top, reported as illegible clutter.
    selected = make_module(modulname="Kurs A", modul_nr="A1", datum=date(2026, 9, 14))
    unselected = make_module(modulname="Kurs B", modul_nr="B1", datum=date(2026, 9, 21))
    fig, _, _ = charts._semester_grid_figure([selected, unselected], [selected])
    # Note: `trace.text or ()` is NOT safe here - Plotly stores `text` as a
    # numpy array, and a single-element array's truthiness is that of its
    # one element, so an array holding just [""] evaluates as falsy and
    # would be silently skipped by an `or` fallback.
    all_texts = [text for trace in fig.data for text in (trace.text if trace.text is not None else ())]
    assert "A1" in all_texts
    assert "B1" not in all_texts
    assert "" in all_texts


# --- _hidden_selected_count (Schritt-2 filter quick wins) -----------------

@pytest.fixture(autouse=True)
def _clear_selection_state():
    """Every _hidden_selected_count test below sets selected_module_keys/
    selected_course_bases/selected_row_ids directly - reset all three before
    AND after each test so one test's fixture state can never leak into the
    next (st.session_state is just a process-wide dict in bare/test mode,
    not request-scoped)."""
    keys = ("selected_module_keys", "selected_course_bases", "selected_row_ids")
    for key in keys:
        app.st.session_state.pop(key, None)
    yield
    for key in keys:
        app.st.session_state.pop(key, None)


def test_hidden_selected_count_module_mode_counts_keys_outside_filtered():
    visible = make_module(modulname="Sichtbar", modul_nr="VIS1")
    hidden = make_module(modulname="Versteckt", modul_nr="HID1")
    app.st.session_state["selected_module_keys"] = ["VIS1", "HID1"]
    # `filtered` only contains the visible module - HID1's key is selected
    # but not part of the currently filtered/visible set.
    count = filters._hidden_selected_count([visible, hidden], [visible], app.t("guided.mode.module"))
    assert count == 1


def test_hidden_selected_count_is_zero_when_everything_selected_is_visible():
    visible = make_module(modulname="Sichtbar", modul_nr="VIS1")
    app.st.session_state["selected_module_keys"] = ["VIS1"]
    count = filters._hidden_selected_count([visible], [visible], app.t("guided.mode.module"))
    assert count == 0


def test_hidden_selected_count_module_and_course_mode_use_independent_keys():
    # Regression test for the shared-session-state-key bug: "module" mode
    # and "course" mode used to both read/write the SAME "selected_course_
    # bases" key despite drawing their keys from incompatible formats
    # (Modul-Nr/"BASIS::..." vs. raw base-course titles) - a module checked
    # in one mode became silently invisible (not actually lost, just
    # unmatched against the other mode's key format) the moment the student
    # switched the selection_mode radio. Setting ONLY selected_module_keys
    # (not selected_course_bases) must be reflected in "module" mode's count
    # and must NOT leak into "course" mode's count, and vice versa.
    visible = make_module(modulname="Sichtbar", modul_nr="VIS1")
    hidden = make_module(modulname="Versteckt", modul_nr="HID1")
    app.st.session_state["selected_module_keys"] = ["HID1"]
    app.st.session_state["selected_course_bases"] = []
    assert filters._hidden_selected_count([visible, hidden], [visible], app.t("guided.mode.module")) == 1
    assert filters._hidden_selected_count([visible, hidden], [visible], app.t("guided.mode.course")) == 0


def test_hidden_selected_count_row_mode_uses_positions_not_identity():
    a = make_module(modulname="Kurs A")
    b = make_module(modulname="Kurs B")
    all_modules = [a, b]
    # Position 1 (Kurs B) is selected but filtered out (`filtered` only has
    # Kurs A) - row mode stores POSITIONS in selected_row_ids, not id()s.
    app.st.session_state["selected_row_ids"] = [1]
    count = filters._hidden_selected_count(all_modules, [a], app.t("guided.mode.row"))
    assert count == 1


def test_hidden_selected_count_no_selection_at_all_is_zero():
    m = make_module(modulname="Kurs")
    count = filters._hidden_selected_count([m], [], app.t("guided.mode.module"))
    assert count == 0


# --- _weekly_timeline_slots: on-bar text must be short, not the raw title --

def test_weekly_timeline_slots_short_label_is_module_short_code_not_full_title():
    # Regression guard: an earlier version set "short_label" to the raw,
    # untruncated `modulname` despite the name - reported by a user as
    # making the Wochenplan Gantt chart's on-bar text unreadable with real
    # (60+ character) ZHAW course titles. It must be the same short code
    # _module_short_code() already uses for the Schritt-3 preview tiles.
    long_title = "Wissenschaftstheoretische und methodologische Grundlagen der Psychologie"
    m = make_module(modulname=long_title, modul_nr="AS1", kurs_nr="AS1-1")
    slots = charts._weekly_timeline_slots([m])
    assert len(slots) == 1
    assert slots[0]["short_label"] == course_logic._module_short_code(m) == "AS1-1"
    assert slots[0]["short_label"] != long_title
    # The full name must still be available somewhere on the slot (used for
    # hover_name by the chart that consumes this) - not lost, just not the
    # permanently-visible on-bar text anymore.
    assert long_title in slots[0]["label"]


def test_weekly_timeline_slots_distinguishes_same_module_different_kurs_nr():
    # Two course components of the same module (see _module_short_code()'s
    # own test for the identical AKP10-1/-2 scenario) must still render
    # distinguishable short codes on the Gantt chart, not both "AKP10".
    m1 = make_module(modulname="Kurs 1", modul_nr="AKP10", kurs_nr="AKP10-1")
    m2 = make_module(modulname="Kurs 2", modul_nr="AKP10", kurs_nr="AKP10-2", startzeit=time(14, 0), endzeit=time(16, 0))
    slots = {slot["short_label"] for slot in charts._weekly_timeline_slots([m1, m2])}
    assert slots == {"AKP10-1", "AKP10-2"}


# --- _calculate_module_overlap_summary: chart column must stay short -----

# --- _chart_section_title / *_headline: settings.CHART_TITLE_STYLE -------
#
# Implements docs/UX-OPTIMIERUNGEN-README.md's Zusatzempfehlung C. Only the
# pure headline-computation helpers and the style switch itself are tested
# here; the st.markdown() render call sites in render_dashboard() are UI,
# not covered per this module's own docstring/policy.

def test_chart_section_title_label_mode_ignores_headline(monkeypatch):
    monkeypatch.setattr(app.settings, "CHART_TITLE_STYLE", "label")
    assert charts._chart_section_title("dashboard.chart.weekday_title", "Some headline") == app.t(
        "dashboard.chart.weekday_title"
    )


def test_chart_section_title_headline_mode_uses_headline_when_present(monkeypatch):
    monkeypatch.setattr(app.settings, "CHART_TITLE_STYLE", "headline")
    assert charts._chart_section_title("dashboard.chart.weekday_title", "**Some headline**") == "**Some headline**"


def test_chart_section_title_headline_mode_falls_back_without_headline(monkeypatch):
    # No data to summarize yet (headline is None) - must never go blank.
    monkeypatch.setattr(app.settings, "CHART_TITLE_STYLE", "headline")
    assert charts._chart_section_title("dashboard.chart.weekday_title", None) == app.t("dashboard.chart.weekday_title")


def test_weekday_distribution_headline_matches_busiest_weekday():
    m1 = make_module(modulname="Kurs A", wochentag="dienstag")
    m2 = make_module(modulname="Kurs B", wochentag="dienstag", startzeit=time(14, 0), endzeit=time(16, 0))
    m3 = make_module(modulname="Kurs C", wochentag="montag")
    headline = charts._weekday_distribution_headline([m1, m2, m3])
    assert headline == app.t("dashboard.chart.weekday_headline", day=app.t("weekday.dienstag"), count=2)


def test_weekday_distribution_headline_none_for_empty_list():
    assert charts._weekday_distribution_headline([]) is None


def test_semester_timeline_headline_names_busiest_week():
    tue = make_module(modulname="Dienstag-Kurs", datum=date(2026, 9, 15), wochentag="dienstag")
    wed = make_module(modulname="Mittwoch-Kurs", datum=date(2026, 9, 16), wochentag="mittwoch")
    other_wed = make_module(
        modulname="Noch ein Mittwoch-Kurs", datum=date(2026, 9, 16), wochentag="mittwoch", startzeit=time(14, 0), endzeit=time(16, 0)
    )
    headline = charts._semester_timeline_headline([tue, wed, other_wed])
    weeks = charts._semester_week_groups([tue, wed, other_wed])
    busiest = max(weeks, key=lambda week: week["session_count"])
    assert headline == app.t("dashboard.chart.semester_headline", label=busiest["label"], count=busiest["session_count"])


def test_semester_timeline_headline_none_without_dated_rows():
    undated = make_module(modulname="Ohne Datum", datum=None)
    assert charts._semester_timeline_headline([undated]) is None


# --- _guided_flow_step_statuses: compact step-progress indicator ---------
#
# Implements docs/UX-OPTIMIERUNGEN-README.md's Hauptpunkt 4. Only the pure
# status logic is tested here; the rendering half
# (_render_step_progress_indicator) is st.markdown-based UI and, per this
# module's own docstring, is verified manually/via Playwright instead.
# The function takes plain booleans (not st.session_state) by design - see
# its own docstring for why - so no monkeypatching of session_state is
# needed here at all.

def test_guided_flow_step_statuses_before_any_upload():
    statuses = [status for _label, status in app._guided_flow_step_statuses(False, False)]
    assert statuses == ["current", "upcoming", "upcoming", "upcoming"]


def test_guided_flow_step_statuses_after_upload_before_selection():
    statuses = [status for _label, status in app._guided_flow_step_statuses(True, False)]
    assert statuses == ["done", "current", "upcoming", "upcoming"]


def test_guided_flow_step_statuses_after_selection_review_and_export_are_both_open():
    # Export is not locked behind a confirmation any more: with a selection,
    # "Plan prüfen" and "Exportieren" are both available at once.
    statuses = [status for _label, status in app._guided_flow_step_statuses(True, True)]
    assert statuses == ["done", "done", "current", "current"]


def test_guided_flow_step_statuses_labels_are_translated_and_ordered():
    labels = [label for label, _status in app._guided_flow_step_statuses(True, True)]
    assert labels == [
        app.t("app.step_progress.upload"),
        app.t("app.step_progress.select"),
        app.t("app.step_progress.review"),
        app.t("app.step_progress.export"),
    ]


# --- _semester_week_groups: the "list (by week)" drill-down's data -------
#
# The rendering half (_render_semester_week_list) is st.*-based UI and,
# per this project's policy (see module docstring), is verified manually/
# via Playwright instead - these tests cover only the pure data-shaping
# function behind it (docs/UX-OPTIMIERUNGEN-README.md Punkt 3's second,
# originally-still-open sub-point).

def test_semester_week_groups_orders_weeks_by_actual_monday_date_not_raw_iso_week():
    # Same year-boundary-wraparound bug class _semester_grid_figure() was
    # already fixed for (see that function's own test) - a semester
    # spanning a calendar-year boundary has an early session in ISO week
    # 38 of 2026 and a later one in ISO week 1 of 2027; naive sorting by
    # raw week number alone would put "week 1" before "week 38".
    early = make_module(modulname="Fruehes Modul", datum=date(2026, 9, 14), wochentag="montag")
    late = make_module(modulname="Spaetes Modul", datum=date(2027, 1, 4), wochentag="montag")
    weeks = charts._semester_week_groups([late, early])
    assert [w["week_monday"] for w in weeks] == [date(2026, 9, 14), date(2027, 1, 4)]


def test_semester_week_groups_skips_undated_rows():
    dated = make_module(modulname="Mit Datum", datum=date(2026, 9, 14))
    undated = make_module(modulname="Ohne Datum", datum=None)
    weeks = charts._semester_week_groups([dated, undated])
    assert len(weeks) == 1
    assert weeks[0]["session_count"] == 1


def test_semester_week_groups_returns_empty_list_when_everything_is_undated():
    undated = make_module(modulname="Ohne Datum", datum=None)
    assert charts._semester_week_groups([undated]) == []


def test_semester_week_groups_counts_sessions_and_distinct_conflict_dates():
    # Two sessions in the same week, only one of their two distinct dates
    # is in `conflict_dates` - conflict_count must reflect DISTINCT
    # conflicting dates in the week (matching how the heatmap view counts/
    # marks conflict days), not the number of sessions.
    tue = make_module(modulname="Dienstag-Kurs", datum=date(2026, 9, 15), wochentag="dienstag")
    wed = make_module(modulname="Mittwoch-Kurs", datum=date(2026, 9, 16), wochentag="mittwoch")
    weeks = charts._semester_week_groups([tue, wed], conflict_dates={date(2026, 9, 15)})
    assert len(weeks) == 1
    week = weeks[0]
    assert week["session_count"] == 2
    assert week["conflict_count"] == 1

    sessions_by_module = {row[ui_text.c("module")]: row for row in week["sessions"]}
    tue_row = next(row for name, row in sessions_by_module.items() if "Dienstag" in name)
    wed_row = next(row for name, row in sessions_by_module.items() if "Mittwoch" in name)
    assert tue_row[ui_text.c("conflict")] != ""
    assert wed_row[ui_text.c("conflict")] == ""


def test_semester_week_groups_sessions_sorted_by_date_then_start_time():
    later_day = make_module(
        modulname="Spaeter im Verlauf", datum=date(2026, 9, 16), wochentag="mittwoch", startzeit=time(8, 0), endzeit=time(10, 0)
    )
    earlier_day_later_time = make_module(
        modulname="Fruehere im Verlauf, spaeter am Tag",
        datum=date(2026, 9, 15),
        wochentag="dienstag",
        startzeit=time(14, 0),
        endzeit=time(16, 0),
    )
    earlier_day_earlier_time = make_module(
        modulname="Fruehester Termin der Woche",
        datum=date(2026, 9, 15),
        wochentag="dienstag",
        startzeit=time(8, 15),
        endzeit=time(10, 0),
    )
    weeks = charts._semester_week_groups([later_day, earlier_day_later_time, earlier_day_earlier_time])
    assert len(weeks) == 1
    ordered_names = [row[ui_text.c("module")] for row in weeks[0]["sessions"]]
    assert ordered_names == [
        "Fruehester Termin der Woche",
        "Fruehere im Verlauf, spaeter am Tag",
        "Spaeter im Verlauf",
    ]


def test_semester_week_groups_label_contains_iso_week_and_date_range():
    m = make_module(modulname="Kurs", datum=date(2026, 9, 15), wochentag="dienstag")
    week = charts._semester_week_groups([m])[0]
    assert "KW 38" in week["label"]
    assert "14.09." in week["label"]  # the week's Monday
    assert "20.09." in week["label"]  # the week's Sunday


# --- _main_tab_specs: settings.SHOW_RAW_DATA_TAB toggle ------------------
#
# The rest of main() (actually rendering st.tabs()) is UI and, per this
# module's own docstring, not covered here - only the pure "which tabs are
# visible, in which order" decision this helper makes is tested.

def test_main_tab_specs_includes_raw_tab_by_default(monkeypatch):
    monkeypatch.setattr(app.settings, "SHOW_RAW_DATA_TAB", True)
    keys = [key for key, _label in app._main_tab_specs()]
    assert keys == ["guided", "dashboard", "timetable", "conflicts", "export", "raw"]


def test_main_tab_specs_drops_raw_tab_when_disabled(monkeypatch):
    monkeypatch.setattr(app.settings, "SHOW_RAW_DATA_TAB", False)
    keys = [key for key, _label in app._main_tab_specs()]
    assert keys == ["guided", "dashboard", "timetable", "conflicts", "export"]
    assert "raw" not in keys


def test_main_tab_specs_has_no_export_tab_when_export_lives_in_the_sidebar(monkeypatch):
    monkeypatch.setattr(app.settings, "SHOW_RAW_DATA_TAB", False)
    monkeypatch.setattr(app.settings, "EXPORT_SECTION_PLACEMENT", "sidebar")
    keys = [key for key, _label in app._main_tab_specs()]
    assert "export" not in keys


# --- _resolve_default_theme: settings.DEFAULT_THEME ("auto"/"light"/"dark") --

def test_resolve_default_theme_fixed_light_ignores_context(monkeypatch):
    monkeypatch.setattr(app.settings, "DEFAULT_THEME", "light")
    assert app_state._resolve_default_theme("dark") == "light"
    assert app_state._resolve_default_theme(None) == "light"


def test_resolve_default_theme_fixed_dark_ignores_context(monkeypatch):
    monkeypatch.setattr(app.settings, "DEFAULT_THEME", "dark")
    assert app_state._resolve_default_theme("light") == "dark"
    assert app_state._resolve_default_theme(None) == "dark"


def test_resolve_default_theme_auto_follows_context_signal(monkeypatch):
    monkeypatch.setattr(app.settings, "DEFAULT_THEME", "auto")
    assert app_state._resolve_default_theme("dark") == "dark"
    assert app_state._resolve_default_theme("light") == "light"


def test_resolve_default_theme_auto_falls_back_to_light_without_signal(monkeypatch):
    # Streamlit's st.context.theme.type is None before a real browser
    # background-color signal is known (typically the very first script run
    # of a brand-new session) - must not crash and must fall back to the
    # app's original fixed default.
    monkeypatch.setattr(app.settings, "DEFAULT_THEME", "auto")
    assert app_state._resolve_default_theme(None) == "light"
    assert app_state._resolve_default_theme("something_unexpected") == "light"


# --- _split_course_variant: title-suffix parsing (group/run/exam detection) -

def test_split_course_variant_recognizes_halbklasse_suffix():
    # Real-data bug fix: "Halbklasse <n>" (half-class split) used to fall
    # through unrecognized, normalizing to the empty/"STANDARD" variant for
    # every half-class - indistinguishable from each other. Confirmed
    # against the real ZHAW Bachelor catalog (module "IN1", see the fix's
    # commit message) that two half-class rows share the same Kurs-Nr and
    # are told apart only by this title suffix (and by lecturer).
    base, variant, is_exam = course_logic._split_course_variant(
        "Grundlagen der Intervention - Halbklasse 1"
    )
    assert base == "Grundlagen der Intervention"
    assert variant == "HALBKLASSE 1"
    assert is_exam is False


def test_split_course_variant_halbklasse_1_and_2_share_base_but_differ_in_variant():
    # The two half-classes of the same course must normalize to the SAME
    # base title (so they group into one "family"/component) but to TWO
    # DIFFERENT variant labels (so guided planning's "module" mode treats
    # them as a mutually-exclusive either/or choice, not as one mandatory
    # component that silently includes both).
    base_1, variant_1, _ = course_logic._split_course_variant("Kurs X - Halbklasse 1")
    base_2, variant_2, _ = course_logic._split_course_variant("Kurs X - Halbklasse 2")
    assert base_1 == base_2 == "Kurs X"
    assert variant_1 != variant_2


def test_split_course_variant_ganzklasse_suffix_unaffected_by_halbklasse_fix():
    base, variant, is_exam = course_logic._split_course_variant("Kurs Y/Ganzklasse")
    assert base == "Kurs Y"
    assert variant == "GANZKLASSE"
    assert is_exam is False


def test_split_course_variant_plain_title_has_no_variant():
    base, variant, is_exam = course_logic._split_course_variant("Statistik II")
    assert base == "Statistik II"
    assert variant == ""
    assert is_exam is False


def test_split_course_variant_exam_suffix_sets_is_exam_and_variant_marker():
    base, variant, is_exam = course_logic._split_course_variant("Statistik II/Prüfung")
    assert base == "Statistik II"
    assert variant == "PRUEFUNG"
    assert is_exam is True


def test_split_course_variant_stacked_group_and_exam_suffixes():
    # A title can carry more than one suffix at once; exam detection must
    # run first (see the function's own docstring) so it doesn't get stuck
    # attached to the group suffix.
    base, variant, is_exam = course_logic._split_course_variant("Statistik II/Gruppe A/Prüfung")
    assert base == "Statistik II"
    assert variant == "GRUPPE A | PRUEFUNG"
    assert is_exam is True


# --- _is_exam_row: shared exam detection for all three selection modes ----

def test_is_exam_row_true_from_title_suffix_only():
    # Note: models.py's own "belt-and-braces" exam inference (ZHAWModule.
    # validate_time_logic) already force-sets ist_pruefung=True whenever the
    # title contains "pruefung"/"prüfung" as a substring, so a real,
    # fully-validated module with this title will have BOTH signals true in
    # practice. This test exercises _is_exam_row() in isolation regardless,
    # since it must not rely on that model-level backfill to get the right
    # answer from the title-suffix signal alone.
    module = make_module(modulname="Statistik II/Prüfung")
    assert course_logic._is_exam_row(module) is True


def test_is_exam_row_true_from_structured_flag_with_non_exam_sounding_title():
    # The actually load-bearing case this helper fixes: a row flagged as an
    # exam via a structured source column/field (ist_pruefung=True) whose
    # title does NOT mention "Prüfung" at all. Before _is_exam_row()
    # existed, guided planning's "row" selection mode checked ONLY the
    # title-suffix signal (via _split_course_variant), so a row like this
    # would have slipped past the "Prüfungstermine einschliessen" checkbox
    # in "row" mode while being correctly excluded in "module"/"course"
    # mode - depending purely on which tab was used to select it.
    module = make_module(modulname="Statistik II", ist_pruefung=True)
    assert course_logic._is_exam_row(module) is True


def test_is_exam_row_false_when_neither_signal_is_set():
    module = make_module(modulname="Statistik II", ist_pruefung=False)
    assert course_logic._is_exam_row(module) is False


# --- _assign_weekday_lanes: greedy overlap-packing for the Wochenplan "lanes"
# layout (previously untested despite being a pure, Streamlit-independent
# helper in the same profile as the other pure helpers in this file) -------

def test_assign_weekday_lanes_non_overlapping_slots_all_get_lane_zero():
    slots = [
        {"start": "08:00:00", "end": "09:00:00"},
        {"start": "09:00:00", "end": "10:00:00"},  # starts exactly when the first ends - not an overlap
        {"start": "10:30:00", "end": "11:00:00"},
    ]
    lane_count = course_logic._assign_weekday_lanes(slots)
    assert lane_count == 1
    assert [s["lane"] for s in slots] == [0, 0, 0]


def test_assign_weekday_lanes_two_overlapping_slots_get_separate_lanes():
    slots = [
        {"start": "08:00:00", "end": "10:00:00"},
        {"start": "09:00:00", "end": "11:00:00"},  # overlaps the first
    ]
    lane_count = course_logic._assign_weekday_lanes(slots)
    assert lane_count == 2
    assert {s["lane"] for s in slots} == {0, 1}


def test_assign_weekday_lanes_reuses_a_freed_lane_instead_of_opening_a_third():
    # Three slots where the first two overlap (need 2 lanes), but the third
    # starts only after the first has already ended - it should reuse lane
    # 0 rather than needlessly opening a third lane.
    slots = [
        {"start": "08:00:00", "end": "09:00:00"},
        {"start": "08:30:00", "end": "10:00:00"},
        {"start": "09:30:00", "end": "10:30:00"},
    ]
    lane_count = course_logic._assign_weekday_lanes(slots)
    assert lane_count == 2


def test_assign_weekday_lanes_triple_overlap_needs_three_lanes():
    slots = [
        {"start": "08:00:00", "end": "11:00:00"},
        {"start": "08:30:00", "end": "10:30:00"},
        {"start": "09:00:00", "end": "10:00:00"},
    ]
    lane_count = course_logic._assign_weekday_lanes(slots)
    assert lane_count == 3
    assert {s["lane"] for s in slots} == {0, 1, 2}


def test_assign_weekday_lanes_empty_input_returns_one_not_zero():
    # Documented minimum: "at least 1" even for an empty day, so a caller
    # can always use the return value directly as a row-height multiplier
    # without a special-case for "no sessions this day".
    assert course_logic._assign_weekday_lanes([]) == 1


# --- Schritt-2 filter reset/version-key helpers (previously untested) -----

@pytest.fixture(autouse=True)
def _clear_filter_state():
    """Reset every filter-related session_state key before AND after each
    test in this section, same reasoning as _clear_selection_state above -
    st.session_state is a process-wide dict in bare/test mode."""
    keys = list(filters._MULTI_VALUE_FILTER_KEYS) + [
        filters._TEXT_FILTER_KEY,
        filters._RADIO_FILTER_KEY,
        filters._TEXT_FILTER_VERSION_KEY,
        filters._text_filter_widget_key(),
    ]
    for key in keys:
        app.st.session_state.pop(key, None)
    yield
    for key in keys:
        app.st.session_state.pop(key, None)


def test_text_filter_widget_key_includes_the_version_counter():
    assert filters._text_filter_widget_key() == f"{filters._TEXT_FILTER_KEY}_0"
    app.st.session_state[filters._TEXT_FILTER_VERSION_KEY] = 3
    assert filters._text_filter_widget_key() == f"{filters._TEXT_FILTER_KEY}_3"


def test_reset_all_filters_clears_multiselect_and_radio_keys():
    app.st.session_state["filter_modul_nr"] = ["AS1"]
    app.st.session_state["filter_weekdays"] = ["Montag"]
    app.st.session_state[filters._RADIO_FILTER_KEY] = "Nur Bachelorkurse (Zusatzmodule)"
    filters._reset_all_filters()
    assert app.st.session_state.get("filter_modul_nr") is None
    assert app.st.session_state.get("filter_weekdays") is None
    assert app.st.session_state.get(filters._RADIO_FILTER_KEY) is None


def test_reset_all_filters_bumps_text_filter_version_instead_of_just_popping():
    # Regression test for the "Freitextsuche wird nach Reset nicht wirklich
    # geloescht" bug (commit c7cc15bb): a plain session_state.pop() on the
    # search box's key is not reliable (see _text_filter_widget_key()'s
    # docstring) - resetting must mint a NEW widget key by bumping the
    # version counter, not just clear the old one's value.
    old_key = filters._text_filter_widget_key()
    app.st.session_state[old_key] = "Statistik"
    filters._reset_all_filters()
    new_key = filters._text_filter_widget_key()
    assert new_key != old_key
    # The old, now-orphaned key must not linger in session_state either.
    assert old_key not in app.st.session_state


def test_active_filter_count_counts_each_active_filter_type_once():
    assert filters._active_filter_count() == 0
    app.st.session_state["filter_modul_nr"] = ["AS1"]
    app.st.session_state["filter_weekdays"] = ["Montag"]
    assert filters._active_filter_count() == 2
    app.st.session_state[filters._text_filter_widget_key()] = "Statistik"
    assert filters._active_filter_count() == 3
    app.st.session_state[filters._RADIO_FILTER_KEY] = "Nur Bachelorkurse (Zusatzmodule)"
    assert filters._active_filter_count() == 4


def test_active_filter_count_zero_after_reset():
    app.st.session_state["filter_modul_nr"] = ["AS1"]
    app.st.session_state[filters._text_filter_widget_key()] = "Statistik"
    assert filters._active_filter_count() == 2
    filters._reset_all_filters()
    assert filters._active_filter_count() == 0


# ---------------------------------------------------------------------------
# Upload error classification / export without selection
# ---------------------------------------------------------------------------


class _FakeUpload:
    def __init__(self, name: str, payload: bytes):
        import io

        self.name = name
        self.file_id = "fake-id"
        self._payload = payload
        self._buf = io.BytesIO(payload)

    def getvalue(self):
        return self._payload

    def read(self, *args):
        return self._buf.read(*args)

    def seek(self, *args):
        return self._buf.seek(*args)

    def tell(self):
        return self._buf.tell()


def test_missing_columns_upload_is_reported_as_known_error_not_unexpected(monkeypatch):
    """A file without the required columns is a user problem, not an app bug:
    it must use upload.known_error (not upload.unexpected_error)."""
    shown = []
    monkeypatch.setattr(app.st, "error", lambda msg, *a, **k: shown.append(msg))
    monkeypatch.setattr(app.st, "toast", lambda *a, **k: None)

    upload_section.handle_file_upload(_FakeUpload("x.csv", b"foo,bar\n1,2\n"))

    assert len(shown) == 1
    assert shown[0].startswith(app.t("upload.known_error", error="")[:15])
    assert app.t("upload.unexpected_error", error="")[:15] not in shown[0]


def test_export_section_without_selection_shows_info_and_never_exports_everything(monkeypatch):
    infos = []
    monkeypatch.setattr(app.st, "subheader", lambda *a, **k: None)
    monkeypatch.setattr(app.st, "info", lambda msg, *a, **k: infos.append(msg))

    def _boom(*a, **k):  # must never be reached for an empty selection
        raise AssertionError("export generated for empty selection")

    monkeypatch.setattr(export_tab, "prepare_timetable_for_export", _boom)

    app.render_export_section([])

    assert infos == [app.t("export.no_selection")]


def test_semester_grid_draws_unselected_grey_trace_first_so_selection_stays_visible():
    """Regression: a grey 'not selected' trace drawn AFTER the colored ones
    covered selected sessions that share its week/weekday cell."""
    other = make_module(modulname="Anderes Modul", modul_nr="X1", datum=date(2026, 9, 14))
    mine = make_module(modulname="Mein Modul", modul_nr="M1", datum=date(2026, 9, 14))
    # `other` deliberately listed FIRST in the data, `mine` second.
    fig, _, _ = charts._semester_grid_figure([other, mine], [mine])
    names = [trace.name for trace in fig.data]
    unselected = app.t("guided.step3_preview_unselected_legend")
    assert unselected in names
    assert names[0] == unselected
    assert len(names) == 2


def test_apply_chart_theme_colors_title_with_theme_text_color(monkeypatch):
    """Regression: chart titles were dark-on-dark in the dark theme."""
    import plotly.express as px

    for theme_name in ("dark", "light"):
        monkeypatch.setitem(app.st.session_state, "ui_theme", theme_name)
        fig = px.bar(x=[1, 2], y=[3, 4], title="Titel")
        themed = charts._apply_chart_theme(fig)
        assert themed.layout.title.font.color == ui_theme.THEME_TOKENS[theme_name]["text"]


def test_default_palette_has_enough_distinct_colors_for_many_courses():
    for palette in (ui_theme.CHART_PALETTES_LIGHT["default"], ui_theme.CHART_PALETTES_DARK["default"]):
        assert len(palette) >= 12
        assert len({color.lower() for color in palette}) == len(palette)
        assert "#b5bac6" not in {color.lower() for color in palette}  # grey = "not selected"


def test_apply_chart_theme_hides_internal_legend_title():
    import plotly.express as px
    import pandas as pd

    df = pd.DataFrame({"x": [1, 2], "y": [1, 2], "_legend_label": ["a", "b"]})
    fig = charts._apply_chart_theme(px.scatter(df, x="x", y="y", color="_legend_label"))
    assert not (fig.layout.legend.title.text or "").startswith("_")


def test_apply_chart_theme_does_not_create_a_title_for_untitled_figures():
    """Regression: setting title_font_color on an untitled figure made
    Plotly.js render a literal 'undefined' heading."""
    import plotly.express as px

    fig = charts._apply_chart_theme(px.scatter(x=[1, 2], y=[1, 2]))
    assert fig.layout.title.font.color is None
    assert not fig.layout.title.text


def test_split_course_variant_recognizes_space_separated_group_suffix():
    # Real ZHAW export: "... Digitalisierung Gruppe A" (no slash/hyphen).
    assert course_logic._split_course_variant("Vertiefung von Aspekten der Digitalisierung Gruppe A") == (
        "Vertiefung von Aspekten der Digitalisierung",
        "GRUPPE A",
        False,
    )
    assert course_logic._split_course_variant("Grundlagen Halbklasse 2")[1] == "HALBKLASSE 2"


def test_split_course_variant_keeps_titles_that_merely_contain_the_word_gruppe():
    for title in ("Gruppe der Primaten", "Arbeiten in Gruppen", "Psychologie der Gruppe"):
        assert course_logic._split_course_variant(title) == (title, "", False)


def _group_scenario():
    """DIG1-2 has Gruppe A (Mon 5 Oct) and Gruppe B (Tue 6 Oct, other day);
    AKP10-1 sits on Mon 5 Oct, so only Gruppe A collides with it."""
    ga = make_module(modulname="Vertiefung Digitalisierung Gruppe A", modul_nr="DIG1", kurs_nr="DIG1-2", datum=date(2026, 10, 5))
    gb = make_module(modulname="Vertiefung Digitalisierung Gruppe B", modul_nr="DIG1", kurs_nr="DIG1-2", wochentag="dienstag", datum=date(2026, 10, 6))
    akp = make_module(modulname="Decision-making Theory", modul_nr="AKP10", kurs_nr="AKP10-1", datum=date(2026, 10, 5))
    return ga, gb, akp


def test_group_conflict_overview_shows_which_group_is_free():
    ga, gb, akp = _group_scenario()
    overview = conflict_summary._group_conflict_overview([ga, gb, akp], [ga, gb, akp])
    assert len(overview) == 2
    by_group = {row[ui_text.c("group")]: row for _, row in overview.iterrows()}
    assert by_group["Gruppe A"][ui_text.c("status")] == app.t("conflicts.groups_status_conflict")
    assert by_group["Gruppe A"][ui_text.c("group_conflicts")] == 1
    assert "AKP10-1" in by_group["Gruppe A"][ui_text.c("group_collides_with")]
    assert by_group["Gruppe B"][ui_text.c("status")] == app.t("conflicts.groups_status_free")


def test_group_conflict_overview_still_lists_a_group_the_student_unticked():
    ga, gb, akp = _group_scenario()
    overview = conflict_summary._group_conflict_overview([gb, akp], [ga, gb, akp])  # Gruppe A not selected
    by_group = {row[ui_text.c("group")]: row for _, row in overview.iterrows()}
    assert by_group["Gruppe A"][ui_text.c("group_selected")] == "–"
    assert by_group["Gruppe A"][ui_text.c("status")] == app.t("conflicts.groups_status_conflict")
    assert by_group["Gruppe B"][ui_text.c("group_selected")] == "✓"


def test_group_conflict_overview_is_empty_without_multi_group_courses():
    a = make_module(modulname="Einzelkurs", modul_nr="X1", kurs_nr="X1-1", datum=date(2026, 10, 5))
    b = make_module(modulname="Anderer Kurs", modul_nr="X2", kurs_nr="X2-1", datum=date(2026, 10, 5))
    assert conflict_summary._group_conflict_overview([a, b], [a, b]).empty


def test_selectable_group_names_drops_standard_only_next_to_two_real_groups():
    assert course_logic._selectable_group_names(["GRUPPE A", "GRUPPE B", "GRUPPE C", "STANDARD"]) == [
        "GRUPPE A",
        "GRUPPE B",
        "GRUPPE C",
    ]
    # one real group + STANDARD, or no STANDARD: unchanged behaviour
    assert course_logic._selectable_group_names(["GRUPPE A", "STANDARD"]) == ["GRUPPE A", "STANDARD"]
    assert course_logic._selectable_group_names(["GRUPPE A", "GRUPPE B"]) == ["GRUPPE A", "GRUPPE B"]


def test_group_overview_counts_common_sessions_in_every_group_and_hides_standard_row():
    ga, gb, akp = _group_scenario()
    # common session (no group suffix) of the same course, colliding with AKP10 on Mon 5 Oct
    common = make_module(modulname="Vertiefung Digitalisierung", modul_nr="DIG1", kurs_nr="DIG1-2", datum=date(2026, 10, 5))
    overview = conflict_summary._group_conflict_overview([ga, gb, common, akp], [ga, gb, common, akp])
    assert set(overview[ui_text.c("group")]) == {"Gruppe A", "Gruppe B"}  # no "Standard" row
    # the common session collides with AKP10 -> BOTH groups are in conflict now
    assert set(overview[ui_text.c("status")]) == {app.t("conflicts.groups_status_conflict")}


def test_group_overview_selected_column_ignores_sessions_common_to_all_groups():
    ga, gb, akp = _group_scenario()
    # a session without group suffix belongs to every group; it must not make the unticked group look chosen
    common = make_module(modulname="Vertiefung Digitalisierung", modul_nr="DIG1", kurs_nr="DIG1-2", datum=date(2026, 10, 12))
    overview = conflict_summary._group_conflict_overview([gb, common, akp], [ga, gb, common, akp])  # Gruppe A unticked
    by_group = {row[ui_text.c("group")]: row for _, row in overview.iterrows()}
    assert by_group["Gruppe A"][ui_text.c("group_selected")] == "–"
    assert by_group["Gruppe B"][ui_text.c("group_selected")] == "✓"


def test_undecided_group_courses_flags_only_courses_with_all_groups_selected():
    ga, gb, akp = _group_scenario()
    everything = [ga, gb, akp]
    assert group_logic._undecided_group_courses([ga, gb, akp], everything) == ["DIG1-2"]
    # student narrowed down to Gruppe B -> decided
    assert group_logic._undecided_group_courses([gb, akp], everything) == []
    # single-group course never counts as undecided
    assert group_logic._undecided_group_courses([akp], everything) == []


def test_short_code_with_group_marks_parallel_groups_on_chart_bars():
    ga, gb, akp = _group_scenario()
    assert group_logic._short_code_with_group(ga).endswith(" A")
    assert group_logic._short_code_with_group(gb).endswith(" B")
    assert " " not in group_logic._short_code_with_group(akp)
    half = make_module(modulname="Grundlagen Halbklasse 2", modul_nr="IN1", kurs_nr="IN1-1")
    assert group_logic._short_code_with_group(half).endswith(" HK2")


def test_conflict_pair_sentences_groups_dates_per_course_pair_and_keeps_groups_apart():
    a1 = make_module(modulname="Kurs Alpha Gruppe A", modul_nr="AL1", kurs_nr="AL1-1", datum=date(2026, 10, 5))
    a2 = make_module(modulname="Kurs Alpha Gruppe A", modul_nr="AL1", kurs_nr="AL1-1", datum=date(2026, 10, 12))
    b1 = make_module(modulname="Kurs Beta", modul_nr="BE1", kurs_nr="BE1-1", datum=date(2026, 10, 5))
    b2 = make_module(modulname="Kurs Beta", modul_nr="BE1", kurs_nr="BE1-1", datum=date(2026, 10, 12))
    sentences = conflict_summary._conflict_pair_sentences([(a1, b1), (a2, b2)])
    assert len(sentences) == 1
    assert sentences[0]["count"] == 2
    assert "Gruppe A" in sentences[0]["a"] + sentences[0]["b"]
    assert conflict_summary._conflict_pair_sentences([]) == []


def test_weekday_bar_figure_is_aggregated_one_bar_per_weekday():
    mods = [
        make_module(modulname="Kurs Eins", wochentag="montag"),
        make_module(modulname="Kurs Zwei", wochentag="montag", startzeit="12:00", endzeit="13:00"),
        make_module(modulname="Kurs Drei", wochentag="dienstag"),
    ]
    fig = charts._weekday_bar_figure(mods, color_sequence=["#0064A6"])
    assert len(fig.data) == 1
    assert list(fig.data[0].y) == [2, 1, 0, 0, 0]


def test_calendar_weeks_are_ordered_by_real_date_across_the_year_end():
    mods = [
        make_module(modulname="Spaet", datum=date(2027, 1, 18)),
        make_module(modulname="Frueh Eins", datum=date(2026, 9, 14)),
        make_module(modulname="Frueh Zwei", datum=date(2026, 9, 16)),
    ]
    weeks = course_logic._calendar_weeks(mods)
    assert [w[0] for w in weeks] == [date(2026, 9, 14), date(2027, 1, 18)]
    assert [w[2] for w in weeks] == [2, 1]
    assert weeks[0][1].startswith("KW 38")


def test_modules_in_week_keeps_undated_rows_and_drops_other_weeks():
    in_week = make_module(modulname="Diese Woche", datum=date(2026, 9, 16))
    other = make_module(modulname="Andere Woche", datum=date(2026, 9, 23))
    undated = make_module(modulname="Ohne Datum")
    result = course_logic._modules_in_week([in_week, other, undated], date(2026, 9, 14))
    assert in_week in result and undated in result and other not in result


def test_weekly_grid_figure_places_overlapping_blocks_side_by_side():
    a = make_module(modulname="Kurs Alpha", modul_nr="A1", kurs_nr="A1-1")
    b = make_module(modulname="Kurs Beta", modul_nr="B1", kurs_nr="B1-1", startzeit="09:00", endzeit="11:00")
    fig = charts._weekly_grid_figure([a, b], color_sequence=["#0064A6", "#E62154"])
    assert len(fig.data) == 2
    x_positions = {round(trace.x[0], 3) for trace in fig.data}
    assert len(x_positions) == 2  # two lanes, not stacked on the same x
    assert charts._weekly_grid_figure([], color_sequence=None) is None


def test_survey_widget_uses_configured_url_for_link_and_qr(monkeypatch):
    import base64
    import io
    from PIL import Image, ImageChops
    import qrcode

    url = "https://example.org/survey?id=first&round=2"
    monkeypatch.setattr(app.settings, "SURVEY_URL", url)
    rendered = []
    monkeypatch.setattr(app.st, "markdown", lambda text, **kwargs: rendered.append(text))
    app._render_survey_widget()

    assert 'href="https://example.org/survey?id=first&amp;round=2"' in rendered[0]
    qr_data = ui_components._qr_data_url(url)
    assert qr_data in rendered[0]
    actual_image = Image.open(io.BytesIO(base64.b64decode(qr_data.split(",", 1)[1]))).convert("RGB")
    expected_image = qrcode.make(url).get_image().convert("RGB")
    assert ImageChops.difference(actual_image, expected_image).getbbox() is None
    assert ui_components._qr_data_url(url) != ui_components._qr_data_url(url + "different")


def test_feedback_qr_is_generated_locally_without_a_third_party_service(monkeypatch):
    rendered = []
    monkeypatch.setattr(app.st, "markdown", lambda text, **kwargs: rendered.append(text))
    app._render_feedback_widget()
    html = rendered[0]
    assert "qrserver" not in html and "https://api." not in html
    assert 'src="data:image/png;base64,' in html


@pytest.mark.parametrize(
    "survey,feedback,language,theme",
    [(True, False, False, False), (False, True, True, True), (True, True, True, True)],
)
def test_pilot_visibility_settings_control_rendered_widgets(monkeypatch, survey, feedback, language, theme):
    from pathlib import Path
    from streamlit.testing.v1 import AppTest

    monkeypatch.setattr(app.settings, "SHOW_SURVEY_WIDGET", survey)
    monkeypatch.setattr(app.settings, "SHOW_FEEDBACK_WIDGET", feedback)
    monkeypatch.setattr(app.settings, "SHOW_LANGUAGE_SWITCHER", language)
    monkeypatch.setattr(app.settings, "SHOW_THEME_SWITCHER", theme)
    at = AppTest.from_file(str(Path(app.__file__)), default_timeout=30).run()
    assert not at.exception
    html = "\n".join(element.value for element in at.markdown)
    assert ('class="zp-feedback zp-survey"' in html) is survey
    assert ('class="zp-feedback zp-bug' in html) is feedback
    assert any(element.key == "header_language_selector" for element in at.selectbox) is language
    assert any(element.key == "sidebar_theme_toggle" for element in at.toggle) is theme
    if survey and feedback:
        assert 'class="zp-feedback zp-bug zp-feedback-bug-below"' in html
    if language and theme:
        at.selectbox(key="header_language_selector").select("English").run()
        assert not at.exception
        assert "Timetable" in at.title[0].value
        at.toggle(key="sidebar_theme_toggle").set_value(True).run()
        assert not at.exception
        assert at.session_state["ui_theme"] == "dark"


# --- _selection_summary (Pilot-Feedback F2) -----------------------------------

def test_selection_summary_counts_modules_sessions_ects_exams_once_per_module():
    # Two sessions of module A (ECTS must count once), one exam session of B.
    a1 = make_module(modulname="Alpha", modul_nr="A1", ects=4, datum=date(2026, 9, 14))
    a2 = make_module(modulname="Alpha", modul_nr="A1", ects=4, datum=date(2026, 9, 21))
    b = make_module(modulname="Beta", modul_nr="B1", ects=3, ist_pruefung=True, wochentag="dienstag", datum=date(2026, 9, 15))
    summary = guided_review._selection_summary([a1, a2, b])
    assert summary["modules"] == 2
    assert summary["sessions"] == 3
    assert summary["ects"] == 7
    assert summary["exams"] == 1
    assert summary["conflicts"] == 0


def test_selection_summary_counts_colliding_course_pairs_not_sessions():
    a = make_module(modulname="Alpha", modul_nr="A1", kurs_nr="A1-1", datum=date(2026, 9, 14))
    b = make_module(modulname="Beta", modul_nr="B1", kurs_nr="B1-1", datum=date(2026, 9, 14))
    assert guided_review._selection_summary([a, b])["conflicts"] == 1


def test_selection_summary_empty_selection_is_all_zero():
    assert guided_review._selection_summary([]) == {"modules": 0, "sessions": 0, "ects": 0, "exams": 0, "conflicts": 0}


# --- Komponenten eines Moduls (Pilot-Feedback F9: A11-1/-2 mit Gruppen, A11-3/-4 ohne) ---

def _a11_like_family(kurs_nr, title, groups):
    """One course component: either a single un-grouped title or one title per group."""
    if not groups:
        return [make_module(modulname=title, modul_nr="A11", kurs_nr=kurs_nr, datum=date(2026, 9, 14))]
    return [
        make_module(modulname=f"{title} - Gruppe {g}", modul_nr="A11", kurs_nr=kurs_nr, datum=date(2026, 9, 14))
        for g in groups
    ]


def test_component_selected_rows_single_variant_included_or_excluded():
    rows = _a11_like_family("A11-3", "Onlineberatung", [])
    assert group_logic._component_selected_rows(rows, True, {}) == rows
    assert group_logic._component_selected_rows(rows, False, {}) == []


def test_component_selected_rows_grouped_component_can_now_be_excluded():
    rows = _a11_like_family("A11-1", "Sucht", ["A", "B"])
    # Excluding a component WITH groups was impossible before F9.
    assert group_logic._component_selected_rows(rows, False, {"GRUPPE": ["GRUPPE A", "GRUPPE B"]}) == []


def test_component_selected_rows_grouped_component_follows_chosen_groups():
    rows = _a11_like_family("A11-1", "Sucht", ["A", "B"])
    dims = group_logic._component_group_dimensions(rows)
    assert dims == {"GRUPPE": ["GRUPPE A", "GRUPPE B"]}
    selected = group_logic._component_selected_rows(rows, True, {"GRUPPE": ["GRUPPE A"]})
    assert [m.modulname for m in selected] == ["Sucht - Gruppe A"]


def test_component_selected_rows_common_rows_belong_to_every_group():
    common = make_module(modulname="Sucht", modul_nr="A11", kurs_nr="A11-1", datum=date(2026, 9, 14))
    groups = _a11_like_family("A11-1", "Sucht", ["A", "B"])
    selected = group_logic._component_selected_rows([common] + groups, True, {"GRUPPE": ["GRUPPE A"]})
    assert common in selected and len(selected) == 2


# --- FS27-Sonderfälle (data/real "Vorlesungsdaten MSc FS27", Kurs-Nummern A11-x etc.) ---

@pytest.mark.parametrize(
    "title, base, variant, is_exam",
    [
        # "Gr." is a group, any separator; the group is NOT lost in "Supervision"
        ("A11-3 Digitale Beratungsmethoden - Supervision Gr. A", "A11-3 Digitale Beratungsmethoden - Supervision", "GRUPPE A", False),
        ("AFK-1 Masterarbeit Kolloquium Allgemein GR. B (ohne Nachweis)", "AFK-1 Masterarbeit Kolloquium Allgemein", "GRUPPE B", False),
        # trailing annotation behind a group belongs to the group
        ("KP13-1 Bindungsdiagnostik / Gruppe C (MCAST)", "KP13-1 Bindungsdiagnostik", "GRUPPE C", False),
        ("A11-4 Gesundheitscoaching - HALBKLASSE 1 (Präsentation Nachweise)", "A11-4 Gesundheitscoaching", "HALBKLASSE 1", False),
        # colon / underscore separators, Teilklasse
        ("A11-6 Suchtberatung: TEILKLASSE 2", "A11-6 Suchtberatung", "TEILKLASSE 2", False),
        ("A11-6 Suchtberatung: GANZKLASSE", "A11-6 Suchtberatung", "GANZKLASSE", False),
        ("KP11-1 Klinische Gesprächsführung _ Gruppe D", "KP11-1 Klinische Gesprächsführung", "GRUPPE D", False),
        # "Nachweis" is an assessment date; "(ohne Nachweis)" is not
        ("F13-1 Quantitative Methoden 4 / Nachweis", "F13-1 Quantitative Methoden 4", "PRUEFUNG", True),
        ("AFK-1 Masterarbeit Kolloquium Institut für Mental Health (ohne Nachweis)", "AFK-1 Masterarbeit Kolloquium Institut für Mental Health (ohne Nachweis)", "", False),
        # "Gruppen C" spelling (HS26 EF12-1), nested in a Durchführung
        ("Lösungsorientierte Haltung - DURCHFÜHRUNG 1 / Gruppen C", "Lösungsorientierte Haltung", "DURCHFÜHRUNG 1 | GRUPPE C", False),
    ],
)
def test_split_course_variant_fs27_special_cases(title, base, variant, is_exam):
    assert course_logic._split_course_variant(title) == (base, variant, is_exam)


def test_ganzklasse_is_common_not_a_choice():
    assert course_logic._selectable_group_names(["GANZKLASSE", "HALBKLASSE 1", "HALBKLASSE 2"]) == ["HALBKLASSE 1", "HALBKLASSE 2"]
    assert course_logic._selectable_group_names(["GANZKLASSE", "STANDARD"]) == []


def test_independent_kinds_of_choice_are_separate_dimensions():
    # A11-4: Halbklasse (2 values) AND Supervisionsgruppe (3 values) in ONE course
    rows = (
        [make_module(modulname=f"A11-4 Gesundheitscoaching - HALBKLASSE {n}", modul_nr="A11", kurs_nr="A11-4") for n in (1, 2)]
        + [make_module(modulname=f"A11-4 Gesundheitscoaching - Supervision Gr. {g}", modul_nr="A11", kurs_nr="A11-4") for g in "ABC"]
        + [make_module(modulname="A11-4 Gesundheitscoaching - GANZKLASSE", modul_nr="A11", kurs_nr="A11-4")]
    )
    dims = group_logic._component_group_dimensions(rows)
    assert dims == {"GRUPPE": ["GRUPPE A", "GRUPPE B", "GRUPPE C"], "HALBKLASSE": ["HALBKLASSE 1", "HALBKLASSE 2"]}
    chosen = {"GRUPPE": ["GRUPPE B"], "HALBKLASSE": ["HALBKLASSE 2"]}
    names = [m.modulname for m in group_logic._component_selected_rows(rows, True, chosen)]
    assert sorted(names) == sorted(
        ["A11-4 Gesundheitscoaching - HALBKLASSE 2", "A11-4 Gesundheitscoaching - Supervision Gr. B", "A11-4 Gesundheitscoaching - GANZKLASSE"]
    )


def test_nested_durchfuehrung_and_gruppe_select_only_own_rows():
    # HS26 EF12-1: Durchführung 1/2, plus single sessions per Gruppe inside each
    rows = [
        make_module(modulname="Haltung - DURCHFÜHRUNG 1", modul_nr="EF12", kurs_nr="EF12-1"),
        make_module(modulname="Haltung - DURCHFÜHRUNG 2", modul_nr="EF12", kurs_nr="EF12-1"),
        make_module(modulname="Haltung - DURCHFÜHRUNG 1 / Gruppen C", modul_nr="EF12", kurs_nr="EF12-1"),
        make_module(modulname="Haltung - DURCHFÜHRUNG 1 / Gruppen D", modul_nr="EF12", kurs_nr="EF12-1"),
        make_module(modulname="Haltung - DURCHFÜHRUNG 2 / Gruppen A", modul_nr="EF12", kurs_nr="EF12-1"),
    ]
    chosen = {"DURCHFÜHRUNG": ["DURCHFÜHRUNG 1"], "GRUPPE": ["GRUPPE C"]}
    names = [m.modulname for m in group_logic._component_selected_rows(rows, True, chosen)]
    assert names == ["Haltung - DURCHFÜHRUNG 1", "Haltung - DURCHFÜHRUNG 1 / Gruppen C"]


def test_family_variant_overrides_name_parallel_offerings_by_title():
    # A11-7 style: a common block plus parallel runs named by lecturer
    def mk(title):
        return make_module(modulname=title, modul_nr="A11", kurs_nr="A11-7")

    rows = [
        mk("A11-7 ZRM-Grundkurs: Theorie und Praxis"),
        mk("A11-7 ZRM-Grundkurs: Theorie und Praxis (Maike Vogel)"),
        mk("A11-7 ZRM-Grundkurs: Theorie und Praxis (Thomas Dyllick)"),
    ]
    overrides = course_logic._family_variant_overrides(rows)
    assert sorted(overrides.values()) == ["Maike Vogel", "Thomas Dyllick"]
    # a single extra title is just an extra session, not a group
    one_extra = [mk("A11-2 Beratung"), mk("A11-2 Beratung - Fragestunde freiwillig")]
    assert course_logic._family_variant_overrides(one_extra) == {}


def test_nachweis_flag_and_title_mark_an_exam():
    assert make_module(modulname="F13-1 Quant 4 / Nachweis").ist_pruefung is True
    assert make_module(modulname="F13-1 Quant 4", pruefung_flag="Nachweis").ist_pruefung is True
    assert make_module(modulname="AFK-1 Kolloquium (ohne Nachweis)").ist_pruefung is False


def test_module_group_display_does_not_repeat_the_code_and_shows_all_courses():
    single = [make_module(modulname="AF6-1 Wissenschaftstheorien", modul_nr="AF6", kurs_nr="AF6-1")]
    assert course_logic._module_group_display("AF6", single) == "AF6 - Wissenschaftstheorien"
    multi = [
        make_module(modulname="F13-1 Quantitative Methoden 4", modul_nr="F13", kurs_nr="F13-1"),
        make_module(modulname="F13-2 Qualitative Methoden 4", modul_nr="F13", kurs_nr="F13-2"),
    ]
    assert course_logic._module_group_display("F13", multi) == "F13 - Quantitative Methoden 4 · Qualitative Methoden 4"


def test_component_display_label_shows_kurs_nr_and_title_without_group_suffix():
    rows = _a11_like_family("A11-1", "Sucht", ["A", "B"])
    assert course_logic._component_display_label("A11-1", rows) == "A11-1 · Sucht"
    assert course_logic._component_display_label("BASIS::Sucht", rows) == "Sucht"


# --- Wochenplan: Tagesansicht und Tooltip (Pilot-Feedback F10) ----------------

def test_semester_tile_hover_has_conflict_line_only_for_conflicting_tiles():
    plain = charts._semester_tile_hover("Kurs A", "Montag 14.09.2026", "09:00 - 10:00", "HAA 1.01", [])
    assert "<b>Kurs A</b>" in plain and "HAA 1.01" in plain
    assert "⚠" not in plain
    clash = charts._semester_tile_hover("Kurs A", "Montag 14.09.2026", "09:00 - 10:00", None, ["Kurs B"])
    assert "Kurs B" in clash and "⚠" in clash


def test_semester_grid_figure_uses_short_custom_tooltip():
    a = make_module(modulname="Kurs A", modul_nr="A1", datum=date(2026, 9, 14))
    fig, _, _ = charts._semester_grid_figure([a], [a])
    assert fig.data[0].hovertemplate == "%{customdata[4]}<extra></extra>"
    assert "Kurs A" in fig.data[0].customdata[0][4]


def test_timetable_day_entries_are_chronological_and_carry_badges():
    late = make_module(modulname="Spaeter Kurs", datum=date(2026, 9, 14), startzeit=time(14, 0), endzeit=time(16, 0), ist_pruefung=True)
    early = make_module(modulname="Frueher Kurs", datum=date(2026, 9, 14), startzeit=time(8, 15), endzeit=time(10, 0), raum="HAA 1.01")
    settings = absence._absence_settings()  # nothing configured in a bare test session
    entries = absence._timetable_day_entries([late, early], settings, {id(early)})
    assert [e["title"].endswith(n) for e, n in zip(entries, ["Frueher Kurs", "Spaeter Kurs"])] == [True, True]
    assert entries[0]["time"] == "08:15–10:00" and entries[0]["room"] == "HAA 1.01"
    assert any("Konflikt" in b or "Conflict" in b for b in entries[0]["badges"])
    assert any(("Prüfung" in b or "Exam" in b) for b in entries[1]["badges"])


# --- FS27: Dozierende, Prüfungs-Zeitfenster, Legende, ECTS ----------------------

def test_lecturer_names_splits_combined_entries():
    mod = make_module(dozierende="Zirkler Michael & Vetter Ariane; Glatzel Katrin")
    assert course_logic._lecturer_names(mod) == ["Zirkler Michael", "Vetter Ariane", "Glatzel Katrin"]
    assert course_logic._lecturer_names(make_module(dozierende="N/A")) == []


def test_multi_slot_exam_courses_flags_same_title_exams_only():
    slots = [
        make_module(modulname="OEB11-1 Führungspsychologie / Prüfung", modul_nr="OEB11", kurs_nr="OEB11-1", datum=date(2027, 6, d))
        for d in (16, 17)
    ]
    single = [make_module(modulname="F13-2 Quali / Prüfung", modul_nr="F13", kurs_nr="F13-2")]
    assert course_logic._multi_slot_exam_courses(slots + single) == ["OEB11-1"]
    assert course_logic._multi_slot_exam_courses(single) == []


def test_module_label_does_not_repeat_the_course_code():
    mod = make_module(modulname="A11-1 Beratung bei Medienumgang", modul_nr="A11", kurs_nr="A11-1")
    assert course_logic._module_label(mod) == "A11 / A11-1 - Beratung bei Medienumgang"
    assert course_logic._module_legend_label(mod, 60) == "A11-1 - Beratung bei Medienumgang"


def test_ects_column_hidden_when_file_has_no_ects():
    assert table_styles._ects_column(pd.DataFrame({ui_text.c("ects"): [0, 0]})) is None
    assert table_styles._ects_column(pd.DataFrame({ui_text.c("ects"): [0, 3]})) is not None


def test_stand_alone_events_do_not_stretch_semester_or_module_count():
    regular = [
        make_module(modulname="AF6-1 Wissenschaftstheorien", modul_nr="AF6", kurs_nr="AF6-1", datum=date(2027, 2, 23)),
        make_module(modulname="UP2-1 Umwelt", modul_nr="UP2", kurs_nr="UP2-1", datum=date(2027, 6, 9)),
    ]
    feier = make_module(modulname="Diplomfeier Master", datum=date(2027, 9, 22))
    rows = regular + [feier]
    assert course_logic._semester_date_bounds(rows) == (date(2027, 2, 23), date(2027, 6, 9))
    assert course_logic._count_modules(rows) == 2
    # nothing but stand-alone events: they are all there is
    assert course_logic._semester_date_bounds([feier]) == (date(2027, 9, 22), date(2027, 9, 22))
    assert course_logic._count_modules([feier]) == 1


def test_gruppen_in_ordinary_titles_is_not_cut_off():
    assert course_logic._split_course_variant("Therapie - Gruppen und Teams")[1] == ""
    assert course_logic._split_course_variant("Haltung - Durchführung 1 / Gruppen C")[1] == "DURCHFÜHRUNG 1 | GRUPPE C"


def test_conflict_with_open_exam_slot_is_only_tentative():
    exam1 = make_module(modulname="A11-5 Praesentation", modul_nr="A11", kurs_nr="A11-5", datum=date(2027, 1, 12), pruefung_flag="Prüfung")
    exam2 = make_module(modulname="A11-5 Praesentation", modul_nr="A11", kurs_nr="A11-5", datum=date(2027, 1, 13), pruefung_flag="Prüfung")
    lesson = make_module(modulname="B1-1 Vorlesung", modul_nr="B1", kurs_nr="B1-1", datum=date(2027, 1, 12))
    pairs = conflict_summary._conflict_pair_sentences([(exam1, lesson)], [exam1, exam2, lesson])
    assert pairs[0]["tentative"] is True
    assert "Könnte sich erübrigen" in conflict_summary._conflict_pair_line(pairs[0])
    # a single-slot exam is a certain clash
    certain = conflict_summary._conflict_pair_sentences([(exam1, lesson)], [exam1, lesson])
    assert certain[0]["tentative"] is False
    assert "Könnte sich erübrigen" not in conflict_summary._conflict_pair_line(certain[0])


# --- primary button colours (2026-12): readable in both themes ------------


def _luminance(hex_color: str) -> float:
    channels = [int(hex_color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_primary_button_text_is_readable_on_the_accent_colour(theme):
    tokens = ui_theme.THEME_TOKENS[theme]
    a, b = _luminance(tokens["accent"]), _luminance(tokens["button-primary-text"])
    ratio = (max(a, b) + 0.05) / (min(a, b) + 0.05)
    assert ratio >= 4.5, f"{theme}: contrast {ratio:.1f}:1 is below WCAG AA"
