"""
Direct tests for src/selection_widgets.py: the row builder `_module_to_row`, the
"select all / deselect all" controls and the click-to-select dataframe wrapper
`_dataframe_row_selection`.

Widget-drawing functions are tested in two ways: with a small recording
stand-in for `st` (exact call arguments, out-of-range cases) and inside
`streamlit.testing.v1.AppTest` with the real widgets (button clicks, and a
simulated row click by writing the dataframe's selection state between runs).
"""

from datetime import date, time
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import selection_widgets as sw
from i18n import get_text
from ui_text import c, t

from .test_app_helpers import make_module

SRC = str(Path(sw.__file__).resolve().parent)
GRADUATION_CAP = chr(0x1F393)


@pytest.fixture(autouse=True)
def _clean_state():
    def wipe():
        for key in list(st.session_state.keys()):
            if key == "ui_language" or key.startswith(("tbl", "sel_", "mode_")):
                del st.session_state[key]

    wipe()
    st.session_state["ui_language"] = "de"
    yield
    wipe()


# --- _module_to_row ------------------------------------------------------


def _full_module(**overrides):
    defaults = dict(
        modulname="Statistik II/Gruppe A",
        modul_nr="KP10-1",
        kurs_nr="KP10-1-2",
        wochentag="dienstag",
        startzeit="08:15",
        endzeit="09:45",
        datum=date(2027, 3, 2),
        ects=4,
        modultyp="Pflicht",
        dozierende="Keller",
    )
    defaults.update(overrides)
    return make_module(**defaults)


def test_row_has_all_thirteen_columns_in_screen_order():
    row = sw._module_to_row(_full_module(), 7)
    assert list(row) == [
        c("id"),
        c("module_no"),
        c("course_no"),
        c("module"),
        c("weekday"),
        c("date"),
        c("start"),
        c("end"),
        c("exam"),
        c("type"),
        c("lecturers"),
        c("ects"),
        c("source"),
    ]


def test_row_values_of_a_typical_module():
    row = sw._module_to_row(_full_module(), 7)
    assert row[c("id")] == 7
    assert row[c("module_no")] == "KP10-1"
    assert row[c("course_no")] == "KP10-1-2"
    assert row[c("module")] == "Statistik II/Gruppe A"
    assert row[c("weekday")] == t("weekday.dienstag")
    assert row[c("date")] == "2027-03-02"
    assert row[c("start")] == "08:15"
    assert row[c("end")] == "09:45"
    assert row[c("exam")] == t("guided.no")
    assert row[c("type")] == "Pflicht"
    assert row[c("lecturers")] == "Keller"
    assert row[c("ects")] == 4
    assert row[c("source")] == t("col.source.msc")


@pytest.mark.parametrize("module_id", [0, 1, 99, 12345])
def test_row_keeps_the_given_position_as_id(module_id):
    assert sw._module_to_row(_full_module(), module_id)[c("id")] == module_id


def test_row_without_date_has_none_not_empty_string():
    row = sw._module_to_row(_full_module(datum=None), 0)
    assert row[c("date")] is None


def test_row_date_is_iso_formatted_with_zero_padding():
    row = sw._module_to_row(_full_module(datum=date(2027, 1, 5)), 0)
    assert row[c("date")] == "2027-01-05"


def test_row_times_are_zero_padded_hh_mm():
    row = sw._module_to_row(_full_module(startzeit="07:05", endzeit="09:00"), 0)
    assert (row[c("start")], row[c("end")]) == ("07:05", "09:00")


def test_row_missing_module_and_course_numbers_become_empty_strings():
    row = sw._module_to_row(_full_module(modul_nr=None, kurs_nr=None), 0)
    assert row[c("module_no")] == ""
    assert row[c("course_no")] == ""


def test_row_blank_module_number_string_stays_empty():
    row = sw._module_to_row(_full_module(modul_nr="", kurs_nr=""), 0)
    assert row[c("module_no")] == "" and row[c("course_no")] == ""


def test_row_zusatzmodul_gets_marker_prefix_and_bsc_source():
    row = sw._module_to_row(_full_module(ist_zusatzmodul=True), 0)
    assert row[c("module")] == f"{GRADUATION_CAP} Statistik II/Gruppe A"
    assert row[c("source")] == t("col.source.bsc")


def test_row_regular_module_has_no_marker():
    row = sw._module_to_row(_full_module(ist_zusatzmodul=False), 0)
    assert GRADUATION_CAP not in row[c("module")]


def test_row_exam_flag_yields_yes_text():
    row = sw._module_to_row(_full_module(modulname="Statistik II/Prüfung", ist_pruefung=True), 0)
    assert row[c("exam")] == t("guided.yes")


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_row_columns_and_texts_follow_language(lang):
    st.session_state["ui_language"] = lang
    row = sw._module_to_row(_full_module(modulname="Prüfung Stat/Prüfung", ist_pruefung=True), 3)
    assert get_text(lang, "col.id") in row
    assert row[get_text(lang, "col.exam")] == get_text(lang, "guided.yes")
    assert row[get_text(lang, "col.weekday")] == get_text(lang, "weekday.dienstag")


def test_row_column_names_differ_between_languages():
    de = set(sw._module_to_row(_full_module(), 0))
    st.session_state["ui_language"] = "en"
    en = set(sw._module_to_row(_full_module(), 0))
    assert de != en


def test_row_works_with_a_minimal_duck_typed_object():
    duck = SimpleNamespace(
        modulname="Duck",
        wochentag="freitag",
        startzeit=time(10, 0),
        endzeit=time(11, 30),
        modultyp=None,
        dozierende=None,
        ects=0,
    )
    row = sw._module_to_row(duck, 2)
    assert row[c("date")] is None
    assert row[c("module_no")] == "" and row[c("course_no")] == ""
    assert row[c("module")] == "Duck"
    assert row[c("exam")] == t("guided.no")
    assert row[c("source")] == t("col.source.msc")
    assert row[c("end")] == "11:30"


def test_row_does_not_mutate_the_module():
    module = _full_module(ist_zusatzmodul=True)
    before = module.model_dump()
    sw._module_to_row(module, 0)
    assert module.model_dump() == before
    assert module.modulname == "Statistik II/Gruppe A"


def test_row_is_idempotent_no_double_prefix():
    module = _full_module(ist_zusatzmodul=True)
    assert sw._module_to_row(module, 0) == sw._module_to_row(module, 0)


def test_row_unicode_names_are_preserved():
    row = sw._module_to_row(_full_module(modulname="Écoute & Überblick", dozierende="Zoë Müller"), 0)
    assert row[c("module")] == "Écoute & Überblick"
    assert row[c("lecturers")] == "Zoë Müller"


def test_rows_build_a_consistent_dataframe():
    modules = [_full_module(), _full_module(datum=None, ist_zusatzmodul=True), _full_module(modul_nr=None)]
    df = pd.DataFrame([sw._module_to_row(m, i) for i, m in enumerate(modules)])
    assert list(df[c("id")]) == [0, 1, 2]
    assert df.shape == (3, 13)
    assert df[c("date")].isna().tolist() == [False, True, False]


# --- _select_all_controls: recording stand-in ---------------------------------


class _FakeStreamlit:
    def __init__(self, clicked=()):
        self.session_state = st.session_state
        self.clicked = set(clicked)
        self.buttons = []
        self.dataframes = []
        self.column_counts = []

    def columns(self, n):
        self.column_counts.append(n)
        return [_NullContext() for _ in range(n)]

    def button(self, label, **kwargs):
        self.buttons.append((label, kwargs))
        return kwargs["key"] in self.clicked

    def dataframe(self, df, **kwargs):
        self.dataframes.append((df, kwargs))
        state = st.session_state[kwargs["key"]]
        return SimpleNamespace(selection=SimpleNamespace(rows=list(state["selection"]["rows"])))


class _NullContext:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def fake_st(monkeypatch):
    def _install(clicked=()):
        fake = _FakeStreamlit(clicked)
        monkeypatch.setattr(sw, "st", fake)
        return fake

    return _install


def test_controls_draw_two_full_width_buttons_with_translated_labels(fake_st):
    fake = fake_st()
    sw._select_all_controls("sel_mod", ["a", "b"])
    assert fake.column_counts == [2]
    assert [label for label, _ in fake.buttons] == [t("guided.select_all"), t("guided.deselect_all")]
    assert [kw["key"] for _, kw in fake.buttons] == ["sel_mod_select_all_btn", "sel_mod_deselect_all_btn"]
    assert all(kw["width"] == "stretch" for _, kw in fake.buttons)


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_controls_labels_follow_language(fake_st, lang):
    fake = fake_st()
    st.session_state["ui_language"] = lang
    sw._select_all_controls("sel_mod", [])
    assert [label for label, _ in fake.buttons] == [
        get_text(lang, "guided.select_all"),
        get_text(lang, "guided.deselect_all"),
    ]


def test_controls_without_click_return_version_zero_and_no_forced_selection(fake_st):
    fake_st()
    assert sw._select_all_controls("sel_mod", ["a", "b"]) == (0, None)
    assert "sel_mod_version" not in st.session_state
    assert "sel_mod_pending" not in st.session_state


def test_controls_select_all_forces_all_keys_and_bumps_version(fake_st):
    fake_st(clicked=["sel_mod_select_all_btn"])
    assert sw._select_all_controls("sel_mod", ["a", "b", "c"]) == (1, ["a", "b", "c"])


def test_controls_deselect_all_forces_empty_list_not_none(fake_st):
    fake_st(clicked=["sel_mod_deselect_all_btn"])
    version, forced = sw._select_all_controls("sel_mod", ["a", "b"])
    assert version == 1
    assert forced == [] and forced is not None


def test_controls_pending_selection_is_consumed_in_the_same_call(fake_st):
    fake_st(clicked=["sel_mod_select_all_btn"])
    sw._select_all_controls("sel_mod", ["a"])
    assert "sel_mod_pending" not in st.session_state
    assert st.session_state["sel_mod_version"] == 1


def test_controls_version_continues_from_existing_counter(fake_st):
    fake_st(clicked=["sel_mod_select_all_btn"])
    st.session_state["sel_mod_version"] = 4
    assert sw._select_all_controls("sel_mod", ["a"])[0] == 5


def test_controls_return_a_copy_of_all_keys(fake_st):
    fake_st(clicked=["sel_mod_select_all_btn"])
    keys = ["a", "b"]
    _, forced = sw._select_all_controls("sel_mod", keys)
    forced.append("zzz")
    assert keys == ["a", "b"]


def test_controls_select_all_with_empty_key_list_forces_empty_list(fake_st):
    fake_st(clicked=["sel_mod_select_all_btn"])
    assert sw._select_all_controls("sel_mod", []) == (1, [])


def test_controls_both_buttons_in_one_run_deselect_wins_and_version_bumps_twice(fake_st):
    fake_st(clicked=["sel_mod_select_all_btn", "sel_mod_deselect_all_btn"])
    assert sw._select_all_controls("sel_mod", ["a"]) == (2, [])


def test_controls_stale_pending_value_is_returned_once_then_gone(fake_st):
    fake_st()
    st.session_state["sel_mod_pending"] = ["x"]
    assert sw._select_all_controls("sel_mod", ["a"]) == (0, ["x"])
    assert sw._select_all_controls("sel_mod", ["a"]) == (0, None)


def test_controls_state_keys_are_isolated_per_table(fake_st):
    fake_st(clicked=["sel_mod_select_all_btn"])
    sw._select_all_controls("sel_mod", ["a"])
    sw._select_all_controls("sel_course", ["b"])
    assert st.session_state["sel_mod_version"] == 1
    assert st.session_state.get("sel_course_version", 0) == 0


# --- _select_all_controls: real widgets in an AppTest ---------------------

CONTROLS_SCRIPT = f"""
import sys
sys.path.insert(0, r"{SRC}")
import streamlit as st
import selection_widgets as sw
if "ui_language" not in st.session_state:
    st.session_state["ui_language"] = "de"
version, forced = sw._select_all_controls("sel_t", ["k1", "k2", "k3"])
st.write("version=" + str(version))
st.write("forced=" + repr(forced))
"""


def _controls_values(at):
    values = [m.value for m in at.markdown]
    version = next(v for v in values if v.startswith("version="))
    forced = next(v for v in values if v.startswith("forced="))
    return version, forced


def test_apptest_controls_initial_run():
    at = AppTest.from_string(CONTROLS_SCRIPT).run(timeout=20)
    assert not at.exception
    assert _controls_values(at) == ("version=0", "forced=None")
    assert [b.label for b in at.button] == [t("guided.select_all"), t("guided.deselect_all")]


def test_apptest_controls_select_all_click():
    at = AppTest.from_string(CONTROLS_SCRIPT).run(timeout=20)
    at.button(key="sel_t_select_all_btn").click().run(timeout=20)
    assert _controls_values(at) == ("version=1", "forced=['k1', 'k2', 'k3']")


def test_apptest_controls_deselect_all_click():
    at = AppTest.from_string(CONTROLS_SCRIPT).run(timeout=20)
    at.button(key="sel_t_deselect_all_btn").click().run(timeout=20)
    assert _controls_values(at) == ("version=1", "forced=[]")


def test_apptest_controls_forced_selection_is_one_shot_but_version_persists():
    at = AppTest.from_string(CONTROLS_SCRIPT).run(timeout=20)
    at.button(key="sel_t_select_all_btn").click().run(timeout=20)
    at.run(timeout=20)
    assert _controls_values(at) == ("version=1", "forced=None")


def test_apptest_controls_every_click_gets_a_fresh_version():
    at = AppTest.from_string(CONTROLS_SCRIPT).run(timeout=20)
    at.button(key="sel_t_select_all_btn").click().run(timeout=20)
    at.button(key="sel_t_deselect_all_btn").click().run(timeout=20)
    assert _controls_values(at) == ("version=2", "forced=[]")
    at.button(key="sel_t_select_all_btn").click().run(timeout=20)
    assert _controls_values(at) == ("version=3", "forced=['k1', 'k2', 'k3']")


def test_apptest_controls_labels_in_english():
    at = AppTest.from_string(CONTROLS_SCRIPT)
    at.session_state["ui_language"] = "en"
    at.run(timeout=20)
    assert [b.label for b in at.button] == ["Select all", "Deselect all"]


# --- _dataframe_row_selection: recording stand-in ------------------------

KEYS = ["k1", "k2", "k3"]


def _df(n=3):
    return pd.DataFrame({"x": list(range(n))})


def test_selection_first_render_seeds_widget_state_from_desired_keys(fake_st):
    fake_st()
    result = sw._dataframe_row_selection(_df(), KEYS, {"k1", "k3"}, "tbl_a")
    assert result == {"k1", "k3"}
    assert st.session_state["tbl_a"] == {"selection": {"rows": [0, 2]}}


def test_selection_records_signature_from_the_achieved_selection(fake_st):
    fake_st()
    sw._dataframe_row_selection(_df(), KEYS, {"k2"}, "tbl_a")
    assert st.session_state["tbl_a__rowset_sig"] == (("k1", "k2", "k3"), frozenset({"k2"}))


def test_selection_passes_streamlit_arguments_and_extra_kwargs_through(fake_st):
    fake = fake_st()
    df = _df()
    sw._dataframe_row_selection(df, KEYS, set(), "tbl_a", hide_index=True, height=300)
    passed_df, kwargs = fake.dataframes[0]
    assert passed_df is df
    assert kwargs == {
        "key": "tbl_a",
        "on_select": "rerun",
        "selection_mode": "multi-row",
        "hide_index": True,
        "height": 300,
    }


def test_selection_unchanged_inputs_keep_the_students_click(fake_st):
    fake_st()
    sw._dataframe_row_selection(_df(), KEYS, {"k1"}, "tbl_a")
    # student clicks row 2 in the browser
    st.session_state["tbl_a"] = {"selection": {"rows": [0, 1]}}
    # the caller writes back k1+k2 -> next render hands the new desired set
    result = sw._dataframe_row_selection(_df(), KEYS, {"k1"}, "tbl_a")
    assert result == {"k1", "k2"}


def test_selection_consecutive_clicks_are_not_discarded(fake_st):
    # regression: the signature must come from the achieved selection, not from desired_keys
    fake_st()
    desired = {"k1"}
    sw._dataframe_row_selection(_df(), KEYS, desired, "tbl_a")
    st.session_state["tbl_a"] = {"selection": {"rows": [0, 1]}}  # click 1
    desired = sw._dataframe_row_selection(_df(), KEYS, desired, "tbl_a")  # caller writes back
    assert desired == {"k1", "k2"}
    st.session_state["tbl_a"] = {"selection": {"rows": [0, 1, 2]}}  # click 2
    desired = sw._dataframe_row_selection(_df(), KEYS, desired, "tbl_a")
    assert desired == {"k1", "k2", "k3"}
    st.session_state["tbl_a"] = {"selection": {"rows": [1, 2]}}  # click 3 (untick)
    desired = sw._dataframe_row_selection(_df(), KEYS, desired, "tbl_a")
    assert desired == {"k2", "k3"}


def test_selection_external_change_of_desired_keys_reseeds(fake_st):
    fake_st()
    sw._dataframe_row_selection(_df(), KEYS, {"k1"}, "tbl_a")
    # e.g. the "x" in the removal list: k1 is dropped from the persisted selection, k3 added
    result = sw._dataframe_row_selection(_df(), KEYS, {"k3"}, "tbl_a")
    assert result == {"k3"}
    assert st.session_state["tbl_a"] == {"selection": {"rows": [2]}}


def test_selection_external_clear_reseeds_to_empty(fake_st):
    fake_st()
    sw._dataframe_row_selection(_df(), KEYS, {"k1", "k2"}, "tbl_a")
    assert sw._dataframe_row_selection(_df(), KEYS, set(), "tbl_a") == set()


def test_selection_row_set_change_remaps_positions_by_key(fake_st):
    fake_st()
    sw._dataframe_row_selection(_df(3), KEYS, {"k3"}, "tbl_a")
    assert st.session_state["tbl_a"]["selection"]["rows"] == [2]
    # a filter narrows the table to k2,k3: k3 is now at position 1
    result = sw._dataframe_row_selection(_df(2), ["k2", "k3"], {"k3"}, "tbl_a")
    assert result == {"k3"}
    assert st.session_state["tbl_a"]["selection"]["rows"] == [1]


def test_selection_row_order_change_also_reseeds(fake_st):
    fake_st()
    sw._dataframe_row_selection(_df(), ["k1", "k2", "k3"], {"k1"}, "tbl_a")
    result = sw._dataframe_row_selection(_df(), ["k3", "k2", "k1"], {"k1"}, "tbl_a")
    assert result == {"k1"}
    assert st.session_state["tbl_a"]["selection"]["rows"] == [2]


def test_selection_desired_keys_not_visible_in_the_table_are_not_returned(fake_st):
    fake_st()
    result = sw._dataframe_row_selection(_df(2), ["k1", "k2"], {"k1", "hidden"}, "tbl_a")
    assert result == {"k1"}


def test_selection_hidden_keys_alone_give_empty_result(fake_st):
    fake_st()
    assert sw._dataframe_row_selection(_df(2), ["k1", "k2"], {"hidden"}, "tbl_a") == set()


def test_selection_empty_table(fake_st):
    fake_st()
    result = sw._dataframe_row_selection(_df(0), [], {"k1"}, "tbl_a")
    assert result == set()
    assert st.session_state["tbl_a__rowset_sig"] == ((), frozenset())


def test_selection_ignores_positions_beyond_the_row_keys(fake_st):
    fake_st()
    sw._dataframe_row_selection(_df(), KEYS, set(), "tbl_a")
    st.session_state["tbl_a"] = {"selection": {"rows": [1, 7, 42]}}
    assert sw._dataframe_row_selection(_df(), KEYS, set(), "tbl_a") == {"k2"}


def test_selection_new_df_key_always_seeds_even_with_equal_inputs(fake_st):
    fake_st()
    sw._dataframe_row_selection(_df(), KEYS, {"k1"}, "tbl_a")
    sw._dataframe_row_selection(_df(), KEYS, {"k1"}, "tbl_b")
    assert st.session_state["tbl_b"] == {"selection": {"rows": [0]}}
    # tables are independent
    assert st.session_state["tbl_a__rowset_sig"] == st.session_state["tbl_b__rowset_sig"]
    st.session_state["tbl_b"] = {"selection": {"rows": [2]}}
    assert st.session_state["tbl_a"] == {"selection": {"rows": [0]}}


def test_selection_version_bump_gives_a_fresh_key_that_reseeds_from_forced_selection(fake_st):
    fake_st()
    sw._dataframe_row_selection(_df(), KEYS, {"k1"}, "tbl_a_v0")
    # "select all": the caller hands over all keys under a new versioned key
    result = sw._dataframe_row_selection(_df(), KEYS, set(KEYS), "tbl_a_v1")
    assert result == set(KEYS)


def test_selection_missing_signature_with_existing_state_reseeds(fake_st):
    fake_st()
    st.session_state["tbl_a"] = {"selection": {"rows": [0, 1, 2]}}
    result = sw._dataframe_row_selection(_df(), KEYS, {"k2"}, "tbl_a")
    assert result == {"k2"}


def test_selection_missing_widget_state_with_existing_signature_reseeds(fake_st):
    fake_st()
    sw._dataframe_row_selection(_df(), KEYS, {"k1"}, "tbl_a")
    del st.session_state["tbl_a"]
    assert sw._dataframe_row_selection(_df(), KEYS, {"k1"}, "tbl_a") == {"k1"}
    assert st.session_state["tbl_a"] == {"selection": {"rows": [0]}}


def test_selection_accepts_tuple_row_keys_and_frozenset_desired(fake_st):
    fake_st()
    assert sw._dataframe_row_selection(_df(), tuple(KEYS), frozenset({"k2"}), "tbl_a") == {"k2"}


def test_selection_does_not_mutate_its_inputs(fake_st):
    fake_st()
    df = _df()
    keys = list(KEYS)
    desired = {"k1", "k2"}
    sw._dataframe_row_selection(df, keys, desired, "tbl_a")
    assert keys == KEYS and desired == {"k1", "k2"} and list(df["x"]) == [0, 1, 2]


def test_selection_returns_a_fresh_set_each_call(fake_st):
    fake_st()
    first = sw._dataframe_row_selection(_df(), KEYS, {"k1"}, "tbl_a")
    first.add("junk")
    assert sw._dataframe_row_selection(_df(), KEYS, {"k1"}, "tbl_a") == {"k1"}


def test_selection_keys_may_be_ints_and_tuples(fake_st):
    fake_st()
    keys = [10, (1, 2), "x"]
    result = sw._dataframe_row_selection(_df(), keys, {10, (1, 2)}, "tbl_a")
    assert result == {10, (1, 2)}


# --- _dataframe_row_selection: real st.dataframe in an AppTest ------------------

SELECTION_SCRIPT = f"""
import sys
sys.path.insert(0, r"{SRC}")
import pandas as pd
import streamlit as st
import selection_widgets as sw
keys = st.session_state.get("mode_keys", ["k1", "k2", "k3"])
desired = set(st.session_state.get("mode_desired", []))
df = pd.DataFrame({{"Name": [k.upper() for k in keys]}})
result = sw._dataframe_row_selection(df, keys, desired, "tbl_real", hide_index=True)
st.session_state["mode_desired"] = sorted(result)  # the caller's write-back
st.write("result=" + ",".join(sorted(result)))
"""


def _result(at) -> str:
    return next(m.value for m in at.markdown if m.value.startswith("result="))


def test_apptest_selection_initial_seed_from_persisted_selection():
    at = AppTest.from_string(SELECTION_SCRIPT)
    at.session_state["mode_desired"] = ["k2"]
    at.run(timeout=20)
    assert not at.exception
    assert _result(at) == "result=k2"
    assert at.session_state["tbl_real"]["selection"]["rows"] == [1]
    assert len(at.dataframe) == 1


def test_apptest_selection_no_persisted_selection_starts_empty():
    at = AppTest.from_string(SELECTION_SCRIPT).run(timeout=20)
    assert _result(at) == "result="


def test_apptest_selection_student_clicks_are_accumulated_across_reruns():
    at = AppTest.from_string(SELECTION_SCRIPT).run(timeout=20)
    at.session_state["tbl_real"] = {"selection": {"rows": [0]}}
    at.run(timeout=20)
    assert _result(at) == "result=k1"
    at.session_state["tbl_real"] = {"selection": {"rows": [0, 2]}}
    at.run(timeout=20)
    assert _result(at) == "result=k1,k3"
    at.run(timeout=20)  # unrelated rerun must keep the selection
    assert _result(at) == "result=k1,k3"
    assert at.session_state["mode_desired"] == ["k1", "k3"]


def test_apptest_selection_external_removal_wins_over_stale_widget_state():
    at = AppTest.from_string(SELECTION_SCRIPT).run(timeout=20)
    at.session_state["tbl_real"] = {"selection": {"rows": [0, 1]}}
    at.run(timeout=20)
    assert _result(at) == "result=k1,k2"
    at.session_state["mode_desired"] = ["k2"]  # removal list dropped k1
    at.run(timeout=20)
    assert _result(at) == "result=k2"
    assert at.session_state["tbl_real"]["selection"]["rows"] == [1]


def test_apptest_selection_narrowing_the_rows_keeps_the_same_keys_selected():
    at = AppTest.from_string(SELECTION_SCRIPT)
    at.session_state["mode_desired"] = ["k3"]
    at.run(timeout=20)
    assert _result(at) == "result=k3"
    at.session_state["mode_keys"] = ["k3"]
    at.run(timeout=20)
    assert _result(at) == "result=k3"
    assert at.session_state["tbl_real"]["selection"]["rows"] == [0]


def test_selection_position_equal_to_the_row_count_is_ignored(fake_st):
    # boundary: with 3 rows the valid positions are 0..2, so a stale position 3 must be dropped, not looked up
    fake_st()
    sw._dataframe_row_selection(_df(), KEYS, set(), "tbl_a")
    st.session_state["tbl_a"] = {"selection": {"rows": [0, 3]}}
    assert sw._dataframe_row_selection(_df(), KEYS, set(), "tbl_a") == {"k1"}
    assert st.session_state["tbl_a__rowset_sig"] == (("k1", "k2", "k3"), frozenset({"k1"}))


def test_selection_last_valid_position_is_kept(fake_st):
    fake_st()
    sw._dataframe_row_selection(_df(), KEYS, set(), "tbl_a")
    st.session_state["tbl_a"] = {"selection": {"rows": [2]}}
    assert sw._dataframe_row_selection(_df(), KEYS, set(), "tbl_a") == {"k3"}
