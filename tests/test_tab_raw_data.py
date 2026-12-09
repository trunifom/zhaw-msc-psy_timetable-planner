"""
Direct tests for src/tab_raw_data.py (_module_to_ui_row, render_raw_data).

render_raw_data() is driven outside a running Streamlit app with recording
stand-ins for the st.* output functions (see `Ui`), so assertions can look at
the exact DataFrames, column configs and Styler tints a student would get. A
few AppTest runs at the end check the tab inside a real script run.
"""

from contextlib import nullcontext
from datetime import date, datetime, time, timedelta
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
import streamlit as st
from pandas.io.formats.style import Styler
from streamlit.testing.v1 import AppTest

import tab_raw_data
from i18n import get_text
from ui_text import c, t

from .test_app_helpers import make_module

SRC = str(Path(tab_raw_data.__file__).resolve().parent)

STATE_KEYS = ("ui_language", "raw_data", "selected_modules")
INFO_TINT = ("background-color", "var(--zp-info-bg)")


def _clear_state() -> None:
    for key in STATE_KEYS:
        if key in st.session_state:
            del st.session_state[key]


@pytest.fixture(autouse=True)
def clean_state():
    _clear_state()
    st.session_state["ui_language"] = "de"
    st.session_state["raw_data"] = None
    yield
    _clear_state()


class Ui:
    """Records what render_raw_data draws, in call order."""

    def __init__(self):
        self.events: list[tuple] = []

    def kind(self, name):
        return [e for e in self.events if e[0] == name]

    def texts(self, name):
        return [e[1] for e in self.kind(name)]

    def calls(self):
        return self.kind("dataframe")

    def frames(self):
        return [e[1].data if isinstance(e[1], Styler) else e[1] for e in self.calls()]

    def card_titles(self):
        marker = '<span class="zp-card-title">'
        return [b.split(marker, 1)[1].split("</span>", 1)[0] for b in self.texts("markdown") if marker in b]


@pytest.fixture
def ui(monkeypatch) -> Ui:
    rec = Ui()

    def text_fn(name):
        def fn(body="", *args, **kwargs):
            rec.events.append((name, body))

        return fn

    for name in ("subheader", "info", "caption", "markdown", "write"):
        monkeypatch.setattr(st, name, text_fn(name))
    monkeypatch.setattr(st, "dataframe", lambda data, *a, **k: rec.events.append(("dataframe", data, k)))
    monkeypatch.setattr(st, "container", lambda *a, **k: nullcontext())

    def columns(spec, *a, **k):
        rec.events.append(("columns", spec))
        return [nullcontext() for _ in spec]

    monkeypatch.setattr(st, "columns", columns)
    return rec


def mod(**overrides):
    defaults = dict(
        modulname="Statistik II",
        modul_nr="M1",
        kurs_nr="M1-1",
        datum=date(2027, 3, 1),
        startzeit="08:15",
        endzeit="10:00",
        ects=3,
        dozierende="Muster, Anna",
        raum="TL 3.01",
        modultyp="Vorlesung",
    )
    defaults.update(overrides)
    return make_module(**defaults)


def sample_raw(rows=3):
    return pd.DataFrame(
        {
            "Modul": [f"Kurs {i}" for i in range(rows)],
            "ECTS": list(range(rows)),
            "Datum": [date(2027, 3, 1) + timedelta(days=i) for i in range(rows)],
        }
    )


# ========================================================== _module_to_ui_row


def test_row_has_the_documented_columns_in_order():
    row = tab_raw_data._module_to_ui_row(mod())
    assert list(row) == [
        c("module_no"),
        c("course_no"),
        c("module"),
        c("weekday"),
        c("date"),
        c("time"),
        c("duration_min"),
        c("ects"),
        c("exam"),
        c("lecturers"),
        c("room"),
        c("type"),
        c("source"),
    ]


def test_row_values_for_a_regular_master_session():
    row = tab_raw_data._module_to_ui_row(mod())
    assert row[c("module_no")] == "M1"
    assert row[c("course_no")] == "M1-1"
    assert row[c("module")] == "Statistik II"
    assert row[c("weekday")] == "Montag"
    assert row[c("date")] == date(2027, 3, 1)
    assert row[c("time")] == "08:15 - 10:00"
    assert row[c("duration_min")] == 105
    assert row[c("ects")] == 3
    assert row[c("exam")] == t("guided.no")
    assert row[c("lecturers")] == "Muster, Anna"
    assert row[c("room")] == "TL 3.01"
    assert row[c("type")] == "Vorlesung"
    assert row[c("source")] == t("col.source.msc")


def test_date_is_a_real_date_object_not_a_preformatted_string():
    value = tab_raw_data._module_to_ui_row(mod())[c("date")]
    assert type(value) is date


def test_missing_date_stays_none():
    row = tab_raw_data._module_to_ui_row(mod(datum=None))
    assert row[c("date")] is None


@pytest.mark.parametrize("flag,key", [(True, "guided.yes"), (False, "guided.no")])
def test_exam_column_is_yes_or_no(flag, key):
    row = tab_raw_data._module_to_ui_row(mod(ist_pruefung=flag))
    assert row[c("exam")] == t(key)


def test_exam_detected_from_title_is_shown_as_yes():
    row = tab_raw_data._module_to_ui_row(mod(modulname="Statistik II Pruefung"))
    assert row[c("exam")] == t("guided.yes")


@pytest.mark.parametrize("zusatz,key", [(True, "col.source.bsc"), (False, "col.source.msc")])
def test_source_column_marks_zusatzmodule_as_bsc(zusatz, key):
    assert tab_raw_data._module_to_ui_row(mod(ist_zusatzmodul=zusatz))[c("source")] == t(key)


def test_missing_identifiers_become_empty_strings_not_none():
    row = tab_raw_data._module_to_ui_row(mod(modul_nr=None, kurs_nr=None))
    assert row[c("module_no")] == "" and row[c("course_no")] == ""


def test_empty_string_identifiers_stay_empty():
    row = tab_raw_data._module_to_ui_row(mod(modul_nr="", kurs_nr=""))
    assert row[c("module_no")] == "" and row[c("course_no")] == ""


def test_defaults_of_optional_fields_pass_through():
    row = tab_raw_data._module_to_ui_row(make_module())
    assert row[c("lecturers")] == "N/A" and row[c("room")] == "N/A" and row[c("type")] == "N/A"


@pytest.mark.parametrize(
    "start,end,minutes,label",
    [
        ("08:00", "08:45", 45, "08:00 - 08:45"),
        ("13:30", "17:00", 210, "13:30 - 17:00"),
        ("00:00", "23:59", 1439, "00:00 - 23:59"),
    ],
)
def test_time_and_duration_columns(start, end, minutes, label):
    row = tab_raw_data._module_to_ui_row(mod(startzeit=start, endzeit=end))
    assert row[c("time")] == label
    assert row[c("duration_min")] == minutes


@pytest.mark.parametrize(
    "weekday,lang,expected",
    [
        ("montag", "de", "Montag"),
        ("freitag", "en", "Friday"),
        ("mittwoch", "fr", "Mercredi"),
        ("samstag", "de", "Samstag"),
    ],
)
def test_weekday_follows_the_ui_language(weekday, lang, expected):
    st.session_state["ui_language"] = lang
    assert tab_raw_data._module_to_ui_row(mod(wochentag=weekday))[get_text(lang, "col.weekday")] == expected


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_column_labels_and_flags_follow_the_ui_language(lang):
    st.session_state["ui_language"] = lang
    row = tab_raw_data._module_to_ui_row(mod(ist_pruefung=True, ist_zusatzmodul=True))
    assert row[get_text(lang, "col.exam")] == get_text(lang, "guided.yes")
    assert row[get_text(lang, "col.source")] == get_text(lang, "col.source.bsc")
    assert get_text(lang, "col.module_no") in row


def test_column_labels_differ_between_languages():
    headers = {}
    for lang in ("de", "en", "fr"):
        st.session_state["ui_language"] = lang
        headers[lang] = tuple(tab_raw_data._module_to_ui_row(mod()))
    assert len(set(headers.values())) == 3


def test_unicode_and_long_text_are_kept_verbatim():
    name = ("Évaluation psychologique - Prävention und Übung (très long) " * 3).strip()
    row = tab_raw_data._module_to_ui_row(mod(modulname=name, dozierende="Müller-Zürcher, Zoë"))
    assert row[c("module")] == name
    assert row[c("lecturers")] == "Müller-Zürcher, Zoë"


def test_does_not_modify_the_module():
    module = mod()
    before = module.model_dump()
    tab_raw_data._module_to_ui_row(module)
    assert module.model_dump() == before


def test_same_input_gives_equal_rows():
    module = mod()
    assert tab_raw_data._module_to_ui_row(module) == tab_raw_data._module_to_ui_row(module)


def test_duck_typed_object_without_optional_attributes_uses_defaults():
    plain = SimpleNamespace(
        modulname="Duck",
        wochentag="dienstag",
        startzeit=time(9, 0),
        endzeit=time(10, 30),
        duration_minutes=90,
        ects=2,
        dozierende="X",
        raum="Y",
        modultyp="Z",
    )
    row = tab_raw_data._module_to_ui_row(plain)
    assert row[c("module_no")] == "" and row[c("course_no")] == ""
    assert row[c("date")] is None
    assert row[c("exam")] == t("guided.no")
    assert row[c("source")] == t("col.source.msc")
    assert row[c("weekday")] == "Dienstag"
    assert row[c("time")] == "09:00 - 10:30"
    assert row[c("duration_min")] == 90


# ============================================================ render: no data


def test_without_raw_data_only_subheader_and_hint_are_shown(ui):
    tab_raw_data.render_raw_data()
    assert ui.texts("subheader") == [t("raw.subheader")] == ["Rohdaten"]
    assert ui.texts("info") == [t("raw.no_data")]
    assert ui.kind("dataframe") == [] and ui.kind("caption") == [] and ui.kind("columns") == []


def test_no_data_hint_ignores_a_stale_selection(ui):
    st.session_state["selected_modules"] = [mod()]
    tab_raw_data.render_raw_data()
    assert ui.texts("info") == [t("raw.no_data")]
    assert ui.kind("dataframe") == []


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_no_data_texts_follow_the_language(ui, lang):
    st.session_state["ui_language"] = lang
    tab_raw_data.render_raw_data()
    assert ui.texts("subheader") == [get_text(lang, "raw.subheader")]
    assert ui.texts("info") == [get_text(lang, "raw.no_data")]


def test_texts_differ_between_languages():
    assert len({get_text(lang, "raw.no_data") for lang in ("de", "en", "fr")}) == 3


# ======================================================= render: original data


def test_original_data_card_shows_row_count_and_the_full_table(ui):
    st.session_state["raw_data"] = sample_raw(3)
    tab_raw_data.render_raw_data()
    assert t("raw.original").strip("*") in ui.card_titles()
    assert ui.texts("caption") == [t("raw.row_count", count=3)]
    (frame,) = ui.frames()
    assert list(frame.columns) == ["Modul", "ECTS", "Datum"]
    assert len(frame) == 3


def test_table_is_shown_without_index_and_stretched(ui):
    st.session_state["raw_data"] = sample_raw()
    tab_raw_data.render_raw_data()
    kwargs = ui.calls()[0][2]
    assert kwargs["hide_index"] is True
    assert kwargs["width"] == "stretch"


def test_large_uploads_are_not_truncated(ui):
    st.session_state["raw_data"] = sample_raw(1200)
    tab_raw_data.render_raw_data()
    assert len(ui.frames()[0]) == 1200
    assert ui.texts("caption") == [t("raw.row_count", count=1200)]


def test_empty_dataframe_still_renders_with_zero_rows(ui):
    st.session_state["raw_data"] = pd.DataFrame(columns=["A", "B"])
    tab_raw_data.render_raw_data()
    assert ui.texts("caption") == [t("raw.row_count", count=0)]
    assert list(ui.frames()[0].columns) == ["A", "B"] and ui.frames()[0].empty


def test_non_string_column_labels_are_stringified(ui):
    raw = pd.DataFrame([[1, 2, 3]], columns=[0, 1.5, datetime(2027, 3, 1)])
    st.session_state["raw_data"] = raw
    tab_raw_data.render_raw_data()
    assert list(ui.frames()[0].columns) == ["0", "1.5", "2027-03-01 00:00:00"]


def test_headerless_excel_import_keeps_integer_positions_as_text(ui):
    st.session_state["raw_data"] = pd.DataFrame([["Modul", "Tag"], ["Statistik", "Montag"]])
    tab_raw_data.render_raw_data()
    frame = ui.frames()[0]
    assert list(frame.columns) == ["0", "1"]
    assert frame.iloc[1].tolist() == ["Statistik", "Montag"]


def test_object_cells_are_converted_to_text(ui):
    raw = pd.DataFrame(
        {
            "mixed": [1, "a", None, 2.5],
            "dates": [date(2027, 3, 1), None, date(2027, 3, 3), date(2027, 3, 4)],
            "lists": [[1, 2], {"k": "v"}, (3,), set()],
        }
    )
    st.session_state["raw_data"] = raw
    tab_raw_data.render_raw_data()
    frame = ui.frames()[0]
    assert frame["mixed"].tolist() == ["1", "a", "None", "2.5"]
    assert frame["dates"].tolist() == ["2027-03-01", "None", "2027-03-03", "2027-03-04"]
    assert frame["lists"].tolist() == ["[1, 2]", "{'k': 'v'}", "(3,)", "set()"]
    assert all(isinstance(v, str) for col in frame.columns for v in frame[col])


def test_numeric_columns_keep_their_dtype(ui):
    raw = pd.DataFrame({"i": [1, 2], "f": [0.5, float("nan")], "b": [True, False]})
    st.session_state["raw_data"] = raw
    tab_raw_data.render_raw_data()
    frame = ui.frames()[0]
    assert frame["i"].dtype == "int64"
    assert frame["f"].dtype == "float64" and pd.isna(frame["f"].iloc[1])
    assert frame["b"].dtype == "bool"


def test_datetime_column_is_not_stringified(ui):
    raw = pd.DataFrame({"when": pd.to_datetime(["2027-03-01", "2027-03-02"])})
    st.session_state["raw_data"] = raw
    tab_raw_data.render_raw_data()
    assert str(ui.frames()[0]["when"].dtype).startswith("datetime64")


def test_unicode_cells_and_headers_are_preserved(ui):
    st.session_state["raw_data"] = pd.DataFrame({"Prüfung/Évaluation": ["Übung", "Prävention"], "n": [1, 2]})
    tab_raw_data.render_raw_data()
    frame = ui.frames()[0]
    assert list(frame.columns) == ["Prüfung/Évaluation", "n"]
    assert frame["Prüfung/Évaluation"].tolist() == ["Übung", "Prävention"]


def test_session_raw_data_is_not_modified(ui):
    raw = pd.DataFrame([[1, None, date(2027, 3, 1)], ["x", 2, None]], columns=[0, 1, 2])
    before = raw.copy(deep=True)
    st.session_state["raw_data"] = raw
    tab_raw_data.render_raw_data()
    assert list(raw.columns) == [0, 1, 2]  # still the original (non-string) labels
    pd.testing.assert_frame_equal(raw, before)
    assert raw[0].tolist() == [1, "x"] and raw[2].iloc[1] is None
    assert st.session_state["raw_data"] is raw


def test_rendering_twice_gives_the_same_table(ui):
    st.session_state["raw_data"] = sample_raw(4)
    tab_raw_data.render_raw_data()
    tab_raw_data.render_raw_data()
    first, second = ui.frames()
    pd.testing.assert_frame_equal(first, second)


def test_two_column_layout_is_requested(ui):
    st.session_state["raw_data"] = sample_raw()
    tab_raw_data.render_raw_data()
    assert ui.kind("columns") == [("columns", [1.1, 0.9])]


def test_help_card_explains_the_tab(ui):
    st.session_state["raw_data"] = sample_raw()
    tab_raw_data.render_raw_data()
    assert t("raw.help_title").strip("*") in ui.card_titles()
    assert ui.texts("write") == [t("raw.help_text")]
    assert all("*" not in title for title in ui.card_titles())


def test_event_order_is_subheader_original_then_help(ui):
    st.session_state["raw_data"] = sample_raw()
    tab_raw_data.render_raw_data()
    kinds = [e[0] for e in ui.events]
    assert kinds[0] == "subheader"
    assert kinds.index("dataframe") < kinds.index("write")
    assert ui.card_titles() == [t("raw.original").strip("*"), t("raw.help_title").strip("*")]


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_original_data_texts_in_other_languages(ui, lang):
    st.session_state["ui_language"] = lang
    st.session_state["raw_data"] = sample_raw(2)
    tab_raw_data.render_raw_data()
    assert ui.texts("subheader") == [get_text(lang, "raw.subheader")]
    assert ui.texts("caption") == [get_text(lang, "raw.row_count", count=2)]
    assert ui.texts("write") == [get_text(lang, "raw.help_text")]
    assert get_text(lang, "raw.original").strip("*") in ui.card_titles()


# ======================================================== render: selected rows


def test_selected_card_is_hidden_when_nothing_is_selected(ui):
    st.session_state["raw_data"] = sample_raw()
    tab_raw_data.render_raw_data()
    assert t("raw.selected").strip("*") not in ui.card_titles()
    assert len(ui.calls()) == 1


@pytest.mark.parametrize("value", [[], None])
def test_selected_card_is_hidden_for_empty_selection_values(ui, value):
    st.session_state["raw_data"] = sample_raw()
    st.session_state["selected_modules"] = value
    tab_raw_data.render_raw_data()
    assert len(ui.calls()) == 1
    assert t("raw.selected").strip("*") not in ui.card_titles()


def test_selected_card_lists_one_row_per_selected_session(ui):
    st.session_state["raw_data"] = sample_raw()
    first = mod()
    second = mod(modulname="Methoden", modul_nr="M2", kurs_nr="M2-1", datum=date(2027, 3, 2), wochentag="dienstag")
    st.session_state["selected_modules"] = [first, second]
    tab_raw_data.render_raw_data()
    assert ui.card_titles()[-1] == t("raw.selected").strip("*")
    sel = ui.frames()[1]
    assert len(sel) == 2
    assert sel[c("module")].tolist() == ["Statistik II", "Methoden"]
    assert sel[c("weekday")].tolist() == ["Montag", "Dienstag"]
    assert sel[c("date")].tolist() == [date(2027, 3, 1), date(2027, 3, 2)]
    assert list(sel.columns) == list(tab_raw_data._module_to_ui_row(first))


def test_selected_rows_keep_the_selection_order(ui):
    st.session_state["raw_data"] = sample_raw()
    rows = [mod(modulname=f"Kurs {n}", datum=date(2027, 3, 10 - n)) for n in range(4)]
    st.session_state["selected_modules"] = rows
    tab_raw_data.render_raw_data()
    assert ui.frames()[1][c("module")].tolist() == ["Kurs 0", "Kurs 1", "Kurs 2", "Kurs 3"]


def test_selected_table_column_formats(ui):
    st.session_state["raw_data"] = sample_raw()
    st.session_state["selected_modules"] = [mod()]
    tab_raw_data.render_raw_data()
    call = ui.calls()[1]
    config = call[2]["column_config"]
    date_cfg = config[c("date")]
    assert date_cfg["label"] == c("date")
    assert date_cfg["width"] == "small"
    assert date_cfg["type_config"]["type"] == "date"
    assert date_cfg["type_config"]["format"] == "DD.MM.YYYY"
    duration_cfg = config[c("duration_min")]
    assert duration_cfg["type_config"]["format"] == "%d min"
    assert duration_cfg["label"] == c("duration_min")
    assert call[2]["hide_index"] is True and call[2]["width"] == "stretch"


def test_ects_column_is_shown_when_credits_exist(ui):
    st.session_state["raw_data"] = sample_raw()
    st.session_state["selected_modules"] = [mod(ects=4)]
    tab_raw_data.render_raw_data()
    ects_cfg = ui.calls()[1][2]["column_config"][c("ects")]
    assert ects_cfg["label"] == c("ects")
    assert ects_cfg["width"] == "small"


def test_ects_column_is_hidden_when_every_credit_is_zero(ui):
    """FS27 files carry no ECTS: the loader fills 0, which must not look like '0 credits'."""
    st.session_state["raw_data"] = sample_raw()
    st.session_state["selected_modules"] = [mod(ects=0), mod(ects=0, datum=date(2027, 3, 8))]
    tab_raw_data.render_raw_data()
    config = ui.calls()[1][2]["column_config"]
    assert c("ects") in config and config[c("ects")] is None


def test_ects_column_is_shown_if_at_least_one_session_has_credits(ui):
    st.session_state["raw_data"] = sample_raw()
    st.session_state["selected_modules"] = [mod(ects=0), mod(ects=2, datum=date(2027, 3, 8))]
    tab_raw_data.render_raw_data()
    assert ui.calls()[1][2]["column_config"][c("ects")] is not None


def test_zusatzmodul_rows_are_tinted_and_master_rows_are_not(ui):
    st.session_state["raw_data"] = sample_raw()
    master = mod()
    zusatz = mod(modulname="Einfuehrung", modul_nr="Z1", kurs_nr="Z1-1", ist_zusatzmodul=True, datum=date(2027, 3, 8))
    st.session_state["selected_modules"] = [master, zusatz]
    tab_raw_data.render_raw_data()
    styled = ui.calls()[1][1]
    assert isinstance(styled, Styler)
    styled._compute()
    width = len(styled.data.columns)
    zusatz_row = [props for (row, _col), props in styled.ctx.items() if row == 1]
    master_row = [props for (row, _col), props in styled.ctx.items() if row == 0]
    assert len(zusatz_row) == width and all(INFO_TINT in props for props in zusatz_row)
    assert not any(INFO_TINT in props for props in master_row)
    assert styled.data[c("source")].tolist() == [t("col.source.msc"), t("col.source.bsc")]


def test_selection_without_any_zusatzmodul_is_not_tinted(ui):
    st.session_state["raw_data"] = sample_raw()
    st.session_state["selected_modules"] = [mod(), mod(datum=date(2027, 3, 8))]
    tab_raw_data.render_raw_data()
    styled = ui.calls()[1][1]
    styled._compute()
    assert not any(INFO_TINT in props for props in styled.ctx.values())


def test_selected_sessions_do_not_change_the_selection_or_raw_table(ui):
    raw = sample_raw()
    st.session_state["raw_data"] = raw
    selection = [mod(), mod(datum=date(2027, 3, 8))]
    dumps = [m.model_dump() for m in selection]
    st.session_state["selected_modules"] = selection
    tab_raw_data.render_raw_data()
    assert [m.model_dump() for m in selection] == dumps
    assert st.session_state["selected_modules"] is selection
    pd.testing.assert_frame_equal(raw, sample_raw())


def test_exam_and_missing_date_rows_render_without_error(ui):
    st.session_state["raw_data"] = sample_raw()
    st.session_state["selected_modules"] = [mod(ist_pruefung=True), mod(datum=None, modulname="Ohne Datum")]
    tab_raw_data.render_raw_data()
    sel = ui.frames()[1]
    assert sel[c("exam")].tolist() == [t("guided.yes"), t("guided.no")]
    assert sel[c("date")].iloc[0] == date(2027, 3, 1)
    assert pd.isna(sel[c("date")].iloc[1])


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_selected_card_texts_and_columns_in_other_languages(ui, lang):
    st.session_state["ui_language"] = lang
    st.session_state["raw_data"] = sample_raw()
    st.session_state["selected_modules"] = [mod(ist_zusatzmodul=True)]
    tab_raw_data.render_raw_data()
    assert get_text(lang, "raw.selected").strip("*") in ui.card_titles()
    sel = ui.frames()[1]
    assert get_text(lang, "col.exam") in sel.columns
    assert sel.iloc[0][get_text(lang, "col.source")] == get_text(lang, "col.source.bsc")
    assert ui.calls()[1][2]["column_config"][get_text(lang, "col.date")]["label"] == get_text(lang, "col.date")


# ================================================================== AppTest


def _script() -> str:
    return (
        "import sys\n"
        f"sys.path.insert(0, r{SRC!r})\n"
        "import tab_raw_data\n"
        "tab_raw_data.render_raw_data()\n"
    )


def run_tab(raw, selected=None, lang="de"):
    at = AppTest.from_string(_script(), default_timeout=30)
    at.session_state["raw_data"] = raw
    at.session_state["ui_language"] = lang
    if selected is not None:
        at.session_state["selected_modules"] = selected
    at.run()
    assert not at.exception, at.exception
    return at


def test_apptest_without_data_shows_the_hint():
    at = run_tab(None)
    assert at.subheader[0].value == "Rohdaten"
    assert [i.value for i in at.info] == [t("raw.no_data")]
    assert len(at.dataframe) == 0


def test_apptest_with_data_and_selection_shows_both_tables():
    raw = pd.DataFrame([["Modul", "Tag"], ["Statistik", "Montag"]])
    at = run_tab(raw, [mod(), mod(datum=date(2027, 3, 8), ist_zusatzmodul=True)])
    assert [cap.value for cap in at.caption] == [t("raw.row_count", count=2)]
    original, selected = at.dataframe[0].value, at.dataframe[1].value
    assert list(original.columns) == ["0", "1"]
    assert original.iloc[1].tolist() == ["Statistik", "Montag"]
    assert len(selected) == 2
    assert selected[c("source")].tolist() == ["MSc", "BSc"]
    titles = [m.value for m in at.markdown]
    assert any(t("raw.selected").strip("*") in body for body in titles)


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_apptest_language_switch(lang):
    at = run_tab(pd.DataFrame({"A": [1]}), [mod()], lang=lang)
    assert at.subheader[0].value == get_text(lang, "raw.subheader")
    assert [cap.value for cap in at.caption] == [get_text(lang, "raw.row_count", count=1)]
    assert get_text(lang, "col.module_no") in at.dataframe[1].value.columns
