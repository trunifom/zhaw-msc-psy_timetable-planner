"""
Direct tests for src/table_styles.py: the pandas Styler helpers and the
st.dataframe column configs. Every helper is applied to a small DataFrame and
the CSS of each single cell is asserted. The colour ramp is checked with
hand-computed values; Styler.background_gradient (needs matplotlib, which is
not installed) is never used.
"""

import re

import pandas as pd
import pytest
import streamlit as st

import table_styles
import ui_theme
from i18n import get_text
from ui_text import c, t

_SESSION_KEYS = ("ui_language",)

DANGER = "background-color: var(--zp-danger-bg)"
SUCCESS = "background-color: var(--zp-success-bg)"
WARNING = "background-color: var(--zp-warning-bg)"
INFO = "background-color: var(--zp-info-bg)"


@pytest.fixture(autouse=True)
def _clean_session_state():
    def clear():
        for key in _SESSION_KEYS:
            if key in st.session_state:
                del st.session_state[key]

    clear()
    yield
    clear()


def cell_styles(styled) -> dict:
    """(row, col) -> CSS declarations ("a: b; c: d") of every styled body cell, parsed from the Styler's HTML."""
    html = styled.to_html()
    result = {}
    for selectors, body in re.findall(r"((?:#T_\w+_row\d+_col\d+(?:, )?)+)\s*\{([^}]*)\}", html):
        declarations = "; ".join(part.strip().rstrip(";") for part in body.strip().split(chr(10)) if part.strip())
        for row, col in re.findall(r"_row(\d+)_col(\d+)", selectors):
            result[(int(row), int(col))] = declarations
    return result


def row_css(styled, row, n_cols):
    """CSS of every cell of one row (None where the cell is unstyled)."""
    css = cell_styles(styled)
    return [css.get((row, col)) for col in range(n_cols)]


# ===================================================== _ROW_TONE_COLORS


def test_row_tone_colors_define_exactly_the_four_semantic_tones():
    assert table_styles._ROW_TONE_COLORS == {
        "success": "var(--zp-success-bg)",
        "warning": "var(--zp-warning-bg)",
        "danger": "var(--zp-danger-bg)",
        "info": "var(--zp-info-bg)",
    }


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("tone", ["success", "warning", "danger", "info"])
def test_every_row_tone_variable_is_defined_in_both_themes(theme, tone):
    variable = table_styles._ROW_TONE_COLORS[tone]
    token = re.fullmatch(r"var\(--zp-([a-z-]+)\)", variable).group(1)
    assert ui_theme.THEME_TOKENS[theme][token]


# ===================================================== _style_status_column


def _status_df():
    return pd.DataFrame({"Modul": ["A", "B", "C", "D"], "Status": ["Frei", "Konflikt", "???", ""], "N": [1, 2, 3, 4]})


def test_status_column_tints_whole_row_by_tone():
    styled = table_styles._style_status_column(_status_df(), "Status", {"Frei": "success", "Konflikt": "warning"})
    assert row_css(styled, 0, 3) == [SUCCESS] * 3
    assert row_css(styled, 1, 3) == [WARNING] * 3


def test_status_column_unknown_and_empty_values_are_not_styled():
    styled = table_styles._style_status_column(_status_df(), "Status", {"Frei": "success"})
    assert row_css(styled, 2, 3) == [None] * 3
    assert row_css(styled, 3, 3) == [None] * 3


@pytest.mark.parametrize("tone", ["success", "warning", "danger", "info"])
def test_status_column_supports_every_tone(tone):
    df = pd.DataFrame({"S": ["x"]})
    styled = table_styles._style_status_column(df, "S", {"x": tone})
    assert cell_styles(styled)[(0, 0)] == f"background-color: {table_styles._ROW_TONE_COLORS[tone]}"


def test_status_column_unknown_tone_name_gets_no_style_instead_of_raising():
    df = pd.DataFrame({"S": ["x"]})
    assert cell_styles(table_styles._style_status_column(df, "S", {"x": "purple"})) == {}


def test_status_column_empty_tone_map_styles_nothing():
    assert cell_styles(table_styles._style_status_column(_status_df(), "Status", {})) == {}


def test_status_column_missing_status_column_styles_nothing():
    styled = table_styles._style_status_column(_status_df(), "Nope", {"Frei": "success"})
    assert cell_styles(styled) == {}


def test_status_column_match_is_exact_and_case_sensitive():
    df = pd.DataFrame({"S": ["frei", "Frei ", "Frei"]})
    styled = table_styles._style_status_column(df, "S", {"Frei": "success"})
    assert set(cell_styles(styled)) == {(2, 0)}


def test_status_column_numeric_status_values_match_their_text_form():
    df = pd.DataFrame({"S": [1, 2]})
    styled = table_styles._style_status_column(df, "S", {"1": "danger"})
    assert cell_styles(styled) == {(0, 0): DANGER}


def test_status_column_none_and_nan_cells_do_not_crash():
    df = pd.DataFrame({"S": [None, float("nan"), "Frei"]})
    styled = table_styles._style_status_column(df, "S", {"Frei": "success"})
    assert cell_styles(styled) == {(2, 0): SUCCESS}


def test_status_column_status_column_itself_is_tinted_too():
    df = pd.DataFrame({"S": ["x"], "T": ["y"]})
    css = cell_styles(table_styles._style_status_column(df, "S", {"x": "info"}))
    assert set(css) == {(0, 0), (0, 1)}


def test_status_column_empty_frame_is_fine():
    df = pd.DataFrame({"S": pd.Series([], dtype=str)})
    styled = table_styles._style_status_column(df, "S", {"x": "info"})
    assert cell_styles(styled) == {}
    assert "<table" in styled.to_html()


def test_status_column_does_not_modify_the_dataframe():
    df = _status_df()
    snapshot = df.copy(deep=True)
    tone_map = {"Frei": "success"}
    table_styles._style_status_column(df, "Status", tone_map).to_html()
    pd.testing.assert_frame_equal(df, snapshot)
    assert tone_map == {"Frei": "success"}


def test_status_column_keeps_cell_text_in_html():
    html = table_styles._style_status_column(_status_df(), "Status", {"Frei": "success"}).to_html()
    assert ">Konflikt<" in html and ">Frei<" in html


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_status_column_works_with_localized_status_texts(lang):
    free = get_text(lang, "conflicts.groups_status_free")
    conflict = get_text(lang, "conflicts.groups_status_conflict")
    df = pd.DataFrame({"S": [free, conflict]})
    styled = table_styles._style_status_column(df, "S", {free: "success", conflict: "warning"})
    assert cell_styles(styled) == {(0, 0): SUCCESS, (1, 0): WARNING}


def test_status_column_duplicate_row_values_are_all_tinted():
    df = pd.DataFrame({"S": ["x", "x", "x"]})
    css = cell_styles(table_styles._style_status_column(df, "S", {"x": "success"}))
    assert set(css) == {(0, 0), (1, 0), (2, 0)}


def test_status_column_works_with_non_default_index():
    df = pd.DataFrame({"S": ["x", "y"]}, index=["first", "second"])
    css = cell_styles(table_styles._style_status_column(df, "S", {"y": "danger"}))
    assert css == {(1, 0): DANGER}


# ===================================================== _style_sequential_red


def red(df, col="v"):
    return cell_styles(table_styles._style_sequential_red(df, col))


def test_sequential_red_lowest_value_is_palest_with_dark_text():
    assert red(pd.DataFrame({"v": [10, 20, 30]}))[(0, 0)] == "background-color: rgb(255, 245, 240); color: black"


def test_sequential_red_highest_value_is_deep_red_with_white_text():
    assert red(pd.DataFrame({"v": [10, 20, 30]}))[(2, 0)] == "background-color: rgb(103, 0, 13); color: white"


def test_sequential_red_quarter_point_is_interpolated_linearly():
    css = red(pd.DataFrame({"v": [0, 1, 2, 3, 4]}))
    assert css[(1, 0)] == "background-color: rgb(217, 184, 183); color: black"
    assert css[(3, 0)] == "background-color: rgb(141, 61, 70); color: white"


def test_sequential_red_midpoint_keeps_dark_text_but_just_above_switches_to_white():
    css = red(pd.DataFrame({"v": [0, 50, 51, 100]}))
    assert css[(1, 0)].endswith("color: black")
    assert css[(2, 0)].endswith("color: white")


def test_sequential_red_is_normalized_to_the_columns_own_range():
    small = red(pd.DataFrame({"v": [1, 2]}))
    large = red(pd.DataFrame({"v": [1000, 2000]}))
    assert small == large


def test_sequential_red_offset_does_not_change_the_colors():
    assert red(pd.DataFrame({"v": [5, 7, 9]})) == red(pd.DataFrame({"v": [105, 107, 109]}))


def test_sequential_red_negative_values_work():
    css = red(pd.DataFrame({"v": [-10, 0, 10]}))
    assert css[(0, 0)].startswith("background-color: rgb(255, 245, 240)")
    assert css[(2, 0)].startswith("background-color: rgb(103, 0, 13)")


def test_sequential_red_constant_column_is_uniformly_palest_no_division_by_zero():
    css = red(pd.DataFrame({"v": [7, 7, 7]}))
    assert set(css.values()) == {"background-color: rgb(255, 245, 240); color: black"}
    assert len(css) == 3


def test_sequential_red_single_row():
    css = red(pd.DataFrame({"v": [42]}))
    assert css == {(0, 0): "background-color: rgb(255, 245, 240); color: black"}


def test_sequential_red_all_zero_column():
    css = red(pd.DataFrame({"v": [0, 0]}))
    assert set(css.values()) == {"background-color: rgb(255, 245, 240); color: black"}


def test_sequential_red_only_the_value_column_is_styled():
    df = pd.DataFrame({"name": ["a", "b"], "v": [1, 2], "other": [5, 6]})
    css = red(df)
    assert set(css) == {(0, 1), (1, 1)}


def test_sequential_red_floats_and_ints_give_same_result():
    assert red(pd.DataFrame({"v": [1, 2, 3]})) == red(pd.DataFrame({"v": [1.0, 2.0, 3.0]}))


def test_sequential_red_numeric_text_is_converted():
    assert red(pd.DataFrame({"v": ["1", "3"]})) == red(pd.DataFrame({"v": [1, 3]}))


def test_sequential_red_is_monotonic_red_channel_decreases_with_value():
    values = [0, 5, 10, 15, 20, 25, 30]
    css = red(pd.DataFrame({"v": values}))
    reds = [int(re.search(r"rgb\((\d+),", css[(i, 0)]).group(1)) for i in range(len(values))]
    assert reds == sorted(reds, reverse=True)
    assert len(set(reds)) == len(values)


def test_sequential_red_channels_stay_inside_the_ramp_bounds():
    css = red(pd.DataFrame({"v": list(range(0, 101, 7))}))
    for style in css.values():
        r, g, b = map(int, re.search(r"rgb\((\d+), (\d+), (\d+)\)", style).groups())
        assert 103 <= r <= 255 and 0 <= g <= 245 and 13 <= b <= 240


def test_sequential_red_unsorted_input_colors_follow_values_not_positions():
    css = red(pd.DataFrame({"v": [30, 10, 20]}))
    assert css[(0, 0)].startswith("background-color: rgb(103, 0, 13)")
    assert css[(1, 0)].startswith("background-color: rgb(255, 245, 240)")


def test_sequential_red_does_not_use_matplotlib_and_does_not_modify_input():
    df = pd.DataFrame({"v": [1, 2, 3]})
    snapshot = df.copy(deep=True)
    html = table_styles._style_sequential_red(df, "v").to_html()  # would raise ImportError via background_gradient
    assert "rgb(" in html
    pd.testing.assert_frame_equal(df, snapshot)


def test_sequential_red_missing_column_raises_keyerror():
    with pytest.raises(KeyError):
        table_styles._style_sequential_red(pd.DataFrame({"v": [1]}), "nope")


def test_sequential_red_ramp_endpoints_are_the_documented_constants():
    assert table_styles._RED_RAMP_LOW == (255, 245, 240)
    assert table_styles._RED_RAMP_HIGH == (103, 0, 13)


# ===================================================== _style_absence_rows


def _absence_df():
    return pd.DataFrame(
        {
            "Modul": ["A", "B", "C", "D"],
            "Grund": ["Ferien", "", "   ", "Ferien, Mittwoch"],
        }
    )


def test_absence_rows_tint_rows_with_a_reason():
    styled = table_styles._style_absence_rows(_absence_df(), "Grund")
    assert row_css(styled, 0, 2) == [DANGER] * 2
    assert row_css(styled, 3, 2) == [DANGER] * 2


def test_absence_rows_leave_empty_and_blank_reasons_untouched():
    styled = table_styles._style_absence_rows(_absence_df(), "Grund")
    assert row_css(styled, 1, 2) == [None] * 2
    assert row_css(styled, 2, 2) == [None] * 2  # whitespace only counts as empty


def test_absence_rows_missing_reason_column_styles_nothing():
    assert cell_styles(table_styles._style_absence_rows(_absence_df(), "Nope")) == {}


def test_absence_rows_all_empty_styles_nothing():
    df = pd.DataFrame({"Grund": ["", "", ""]})
    assert cell_styles(table_styles._style_absence_rows(df, "Grund")) == {}


def test_absence_rows_all_filled_styles_every_cell():
    df = pd.DataFrame({"Modul": ["A", "B"], "Grund": ["x", "y"]})
    assert len(cell_styles(table_styles._style_absence_rows(df, "Grund"))) == 4


def test_absence_rows_empty_frame_is_fine():
    df = pd.DataFrame({"Grund": pd.Series([], dtype=str)})
    assert cell_styles(table_styles._style_absence_rows(df, "Grund")) == {}


def test_absence_rows_unicode_reason():
    df = pd.DataFrame({"Grund": ["Abwesenheit Wochentag Mittwoch Nachmittag", "Prüfungsvorbereitung ü"]})
    assert len(cell_styles(table_styles._style_absence_rows(df, "Grund"))) == 2


def test_absence_rows_does_not_modify_the_dataframe():
    df = _absence_df()
    snapshot = df.copy(deep=True)
    table_styles._style_absence_rows(df, "Grund").to_html()
    pd.testing.assert_frame_equal(df, snapshot)


def test_absence_rows_same_tint_as_the_danger_status_tone():
    absence = cell_styles(table_styles._style_absence_rows(pd.DataFrame({"G": ["x"]}), "G"))
    status = cell_styles(table_styles._style_status_column(pd.DataFrame({"G": ["x"]}), "G", {"x": "danger"}))
    assert absence == status


@pytest.mark.parametrize("empty", [None, float("nan")])
def test_absence_rows_missing_values_count_as_empty(empty):
    df = pd.DataFrame({"Grund": [empty, "Ferien"]})
    css = cell_styles(table_styles._style_absence_rows(df, "Grund"))
    assert set(css) == {(1, 0)}


# ===================================================== _style_source_rows


def _source_df():
    return pd.DataFrame({"Modul": ["A", "B", "C"], "Quelle": [t("col.source.bsc"), t("col.source.msc"), ""]})


def test_source_rows_tint_only_bsc_rows_with_info_tone():
    styled = table_styles._style_source_rows(_source_df(), "Quelle")
    assert row_css(styled, 0, 2) == [INFO] * 2
    assert row_css(styled, 1, 2) == [None] * 2
    assert row_css(styled, 2, 2) == [None] * 2


def test_source_rows_surrounding_blanks_are_ignored():
    df = pd.DataFrame({"Quelle": ["  BSc  ", "BSc"]})
    assert set(cell_styles(table_styles._style_source_rows(df, "Quelle"))) == {(0, 0), (1, 0)}


@pytest.mark.parametrize("text", ["bsc", "BSC", "Bachelor", "BSc.", "BSc/MSc", "MSc", ""])
def test_source_rows_only_the_exact_marker_counts(text):
    df = pd.DataFrame({"Quelle": [text]})
    assert cell_styles(table_styles._style_source_rows(df, "Quelle")) == {}


def test_source_rows_missing_column_styles_nothing():
    assert cell_styles(table_styles._style_source_rows(_source_df(), "Nope")) == {}


def test_source_rows_empty_frame_is_fine():
    df = pd.DataFrame({"Quelle": pd.Series([], dtype=str)})
    assert cell_styles(table_styles._style_source_rows(df, "Quelle")) == {}


def test_source_rows_all_bsc_tints_everything_all_msc_nothing():
    n = 4
    bsc = pd.DataFrame({"Quelle": [t("col.source.bsc")] * n, "X": range(n)})
    msc = pd.DataFrame({"Quelle": [t("col.source.msc")] * n, "X": range(n)})
    assert len(cell_styles(table_styles._style_source_rows(bsc, "Quelle"))) == 2 * n
    assert cell_styles(table_styles._style_source_rows(msc, "Quelle")) == {}


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_source_rows_use_the_localized_bsc_marker(lang):
    st.session_state["ui_language"] = lang
    df = pd.DataFrame({"Quelle": [get_text(lang, "col.source.bsc"), get_text(lang, "col.source.msc")]})
    assert set(cell_styles(table_styles._style_source_rows(df, "Quelle"))) == {(0, 0)}


def test_source_rows_do_not_modify_the_dataframe():
    df = _source_df()
    snapshot = df.copy(deep=True)
    table_styles._style_source_rows(df, "Quelle").to_html()
    pd.testing.assert_frame_equal(df, snapshot)


# ===================================================== _attendance_column_config


def test_attendance_column_config_has_one_entry_for_the_percent_column():
    config = table_styles._attendance_column_config()
    assert list(config) == [c("attendable_pct")]


def test_attendance_column_config_formats_as_one_decimal_percent():
    column = table_styles._attendance_column_config()[c("attendable_pct")]
    assert column["label"] == c("attendable_pct")
    assert column["type_config"]["type"] == "number"
    assert column["type_config"]["format"] == "%.1f %%"


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_attendance_column_config_label_follows_language(lang):
    st.session_state["ui_language"] = lang
    config = table_styles._attendance_column_config()
    assert list(config) == [get_text(lang, "col.attendable_pct")]
    assert config[get_text(lang, "col.attendable_pct")]["label"] == get_text(lang, "col.attendable_pct")


def test_attendance_column_config_returns_fresh_dict_each_call():
    first = table_styles._attendance_column_config()
    first.clear()
    assert list(table_styles._attendance_column_config()) == [c("attendable_pct")]


def test_attendance_column_config_format_string_renders_expected_text():
    fmt = table_styles._attendance_column_config()[c("attendable_pct")]["type_config"]["format"]
    assert fmt.replace("%.1f", "75.0").replace("%%", "%") == "75.0 %"


# ===================================================== _style_attendance_rows


def _attendance_df(statuses):
    return pd.DataFrame({"Kurs": [f"K{i}" for i in range(len(statuses))], c("attendance_status"): statuses})


def test_attendance_rows_use_red_orange_green_tiers():
    df = _attendance_df([t("attendance.status.critical"), t("attendance.status.warning"), t("attendance.status.ok")])
    styled = table_styles._style_attendance_rows(df)
    assert row_css(styled, 0, 2) == [DANGER] * 2
    assert row_css(styled, 1, 2) == [WARNING] * 2
    assert row_css(styled, 2, 2) == [SUCCESS] * 2


def test_attendance_rows_unknown_status_falls_back_to_warning():
    styled = table_styles._style_attendance_rows(_attendance_df(["irgendwas", ""]))
    assert row_css(styled, 0, 2) == [WARNING] * 2
    assert row_css(styled, 1, 2) == [WARNING] * 2


def test_attendance_rows_every_row_gets_a_tint():
    statuses = [t("attendance.status.ok")] * 3 + [t("attendance.status.critical")] * 2
    css = cell_styles(table_styles._style_attendance_rows(_attendance_df(statuses)))
    assert len(css) == 5 * 2


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_attendance_rows_follow_language(lang):
    st.session_state["ui_language"] = lang
    df = pd.DataFrame(
        {
            get_text(lang, "col.attendance_status"): [
                get_text(lang, "attendance.status.critical"),
                get_text(lang, "attendance.status.ok"),
            ]
        }
    )
    css = cell_styles(table_styles._style_attendance_rows(df))
    assert css == {(0, 0): DANGER, (1, 0): SUCCESS}


def test_attendance_rows_status_text_of_other_language_is_not_recognised_as_critical():
    st.session_state["ui_language"] = "en"
    df = pd.DataFrame({c("attendance_status"): [get_text("de", "attendance.status.critical")]})
    assert cell_styles(table_styles._style_attendance_rows(df)) == {(0, 0): WARNING}


def test_attendance_rows_empty_frame_is_fine():
    df = pd.DataFrame({c("attendance_status"): pd.Series([], dtype=str)})
    assert cell_styles(table_styles._style_attendance_rows(df)) == {}


def test_attendance_rows_do_not_modify_the_dataframe():
    df = _attendance_df([t("attendance.status.ok")])
    snapshot = df.copy(deep=True)
    table_styles._style_attendance_rows(df).to_html()
    pd.testing.assert_frame_equal(df, snapshot)


def test_attendance_rows_match_the_status_column_helper_for_the_same_tones():
    ok, bad = t("attendance.status.ok"), t("attendance.status.critical")
    df = _attendance_df([ok, bad])
    expected = table_styles._style_status_column(df, c("attendance_status"), {ok: "success", bad: "danger"})
    assert cell_styles(table_styles._style_attendance_rows(df)) == cell_styles(expected)


# ===================================================== _ects_column


def ects_df(values):
    return pd.DataFrame({c("ects"): values})


def test_ects_column_is_shown_when_some_course_has_credits():
    config = table_styles._ects_column(ects_df([0, 3]))
    assert config is not None
    assert config["label"] == c("ects")
    assert config["width"] == "small"
    assert config["type_config"]["type"] == "number"


def test_ects_column_is_hidden_when_every_value_is_zero():
    assert table_styles._ects_column(ects_df([0, 0, 0])) is None


def test_ects_column_is_hidden_for_float_zeros():
    assert table_styles._ects_column(ects_df([0.0, 0.0])) is None


def test_ects_column_is_hidden_when_column_is_absent():
    assert table_styles._ects_column(pd.DataFrame({"X": [1, 2]})) is None


def test_ects_column_is_hidden_for_empty_frame_with_the_column():
    assert table_styles._ects_column(ects_df(pd.Series([], dtype=float))) is None


def test_ects_column_is_hidden_for_completely_empty_frame():
    assert table_styles._ects_column(pd.DataFrame()) is None


def test_ects_column_is_hidden_when_all_values_missing():
    assert table_styles._ects_column(ects_df([None, float("nan")])) is None


def test_ects_column_is_hidden_for_non_numeric_text():
    assert table_styles._ects_column(ects_df(["n/a", "-", ""])) is None


def test_ects_column_numeric_text_counts():
    assert table_styles._ects_column(ects_df(["0", "4"])) is not None


@pytest.mark.parametrize("values", [[3], [0.5], [-1], [0, 0, 6], [None, 3], ["x", "2.5"]])
def test_ects_column_shown_for_any_nonzero_value(values):
    assert table_styles._ects_column(ects_df(values)) is not None


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_ects_column_label_is_localized(lang):
    st.session_state["ui_language"] = lang
    df = pd.DataFrame({get_text(lang, "col.ects"): [3]})
    assert table_styles._ects_column(df)["label"] == get_text(lang, "col.ects")


def test_ects_column_does_not_modify_the_dataframe():
    df = ects_df(["0", "3"])
    snapshot = df.copy(deep=True)
    table_styles._ects_column(df)
    pd.testing.assert_frame_equal(df, snapshot)
    # not silently coerced to numbers in place (text dtype is object in pandas 2, str in pandas 3)
    assert not pd.api.types.is_numeric_dtype(df[c("ects")])


def test_ects_column_other_columns_do_not_influence_the_decision():
    df = pd.DataFrame({c("ects"): [0, 0], "Punkte": [5, 5]})
    assert table_styles._ects_column(df) is None
