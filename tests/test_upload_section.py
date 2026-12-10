"""
Direct tests for src/upload_section.py: the friendly error text, the per-slot
failure memory, clearing/replacing a slot, the warnings after an import
(dropped/duplicate rows, missing dates) and the upload card itself.

handle_file_upload() is driven with in-memory files (CSV and real .xlsx
workbooks built with openpyxl) and a recording stand-in for the st.* output
functions; _render_upload_section() runs with a stubbed st.file_uploader so
that every branch (new file, same file, removed file, remembered failure) can
be reached without a browser.
"""

import io
from contextlib import contextmanager
from datetime import date

import pandas as pd
import pytest
import streamlit as st
from openpyxl import Workbook
from pydantic import ValidationError

import app_settings as settings
import upload_section
from data_loader import DataLoaderError, MissingColumnError, UploadRejectedError
from i18n import get_text
from models import ZHAWModule
from ui_text import t

from .test_app_helpers import _FakeUpload, make_module

NL = chr(10)
HEADER = "Wochentag;Startzeit;Endzeit;Modulname;ECTS;Raum"
HEADER_DATED = "Datum;Wochentag;Startzeit;Endzeit;Modulname;ECTS;Raum"

SESSION_KEYS = (
    "raw_data",
    "raw_data_file_id",
    "raw_data_zusatz",
    "raw_data_zusatz_file_id",
    "processed_modules_main",
    "processed_modules_zusatz",
    "processed_modules",
    "conflicts",
    "variant_overrides",
    "selected_modules",
    "selected_module_keys",
    "excluded_module_components",
    "selected_course_bases",
    "selected_row_ids",
    "upload_failure_main",
    "upload_failure_zusatz",
    "zusatz_uploader_version",
    "ui_language",
)


class Upload(_FakeUpload):
    """_FakeUpload with a settable file_id (the shared helper always uses 'fake-id')."""

    def __init__(self, name: str, payload: bytes, file_id: str = "fid-1"):
        super().__init__(name, payload)
        self.file_id = file_id


def csv_bytes(rows, header=HEADER, encoding="utf-8") -> bytes:
    return (NL.join([header] + list(rows)) + NL).encode(encoding)


def plain_rows(count=2, start=8):
    """`count` undated Monday rows of distinct modules (no Datum column)."""
    return [f"Montag;{start + i:02d}:00;{start + i:02d}:45;Modul {i};6;A{i}" for i in range(count)]


def dated_row(day="2027-03-01", weekday="Montag", start="08:00", end="09:45", name="Psychologie", ects="6"):
    return f"{day};{weekday};{start};{end};{name};{ects};A1"


def xlsx_bytes(sheets: dict) -> bytes:
    """A real .xlsx workbook: {sheet name: list of rows (lists of cell values)}."""
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for row in rows:
            ws.append(row)
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


GOOD_HEADER = ["Wochentag", "Startzeit", "Endzeit", "Modulname", "ECTS", "Raum"]
GOOD_ROWS = [
    ["Montag", "08:00", "09:45", "Psychologie A", 6, "A1"],
    ["Dienstag", "10:00", "11:45", "Statistik B", 3, "B2"],
]


@pytest.fixture(autouse=True)
def session(monkeypatch):
    """Pristine upload-related session keys for every test; restored afterwards."""
    sentinel = object()
    saved = {key: st.session_state.get(key, sentinel) for key in SESSION_KEYS}
    for key in SESSION_KEYS:
        if key in st.session_state:
            del st.session_state[key]
    for key in ("raw_data", "raw_data_file_id", "raw_data_zusatz", "raw_data_zusatz_file_id"):
        st.session_state[key] = None
    for key in ("processed_modules_main", "processed_modules_zusatz", "processed_modules", "conflicts"):
        st.session_state[key] = []
    st.session_state["zusatz_uploader_version"] = 0
    st.session_state["ui_language"] = "de"
    yield
    for key, value in saved.items():
        if key in st.session_state:
            del st.session_state[key]
        if value is not sentinel:
            st.session_state[key] = value


@pytest.fixture
def shown(monkeypatch):
    """Record what the section shows; every st.* output function appends (message, kwargs)."""
    log = {name: [] for name in ("error", "warning", "info", "toast", "caption", "success", "markdown")}

    def recorder(name):
        def _record(message="", *args, **kwargs):
            log[name].append(message)
            if name == "toast":
                log.setdefault("toast_kwargs", []).append(kwargs)

        return _record

    for name in log:
        if name == "toast_kwargs":
            continue
        monkeypatch.setattr(st, name, recorder(name))
    return log


def fill_selection():
    st.session_state.selected_modules = ["x"]
    st.session_state.selected_module_keys = ["x"]
    st.session_state.excluded_module_components = ["x"]
    st.session_state.selected_course_bases = ["x"]
    st.session_state.selected_row_ids = ["x"]


def selection_is_empty() -> bool:
    return all(
        st.session_state[key] == []
        for key in (
            "selected_modules",
            "selected_module_keys",
            "excluded_module_components",
            "selected_course_bases",
            "selected_row_ids",
        )
    )


def pydantic_error() -> ValidationError:
    with pytest.raises(ValidationError) as info:
        ZHAWModule(modulname="", wochentag="Blubbtag", startzeit="25:99", endzeit="10:00", ects=3)
    return info.value


# ============================================================ _format_user_facing_error


class _WithErrors(Exception):
    """Exception exposing a pydantic-like errors() method."""

    def __init__(self, details=None, boom=False):
        super().__init__("raw text")
        self._details, self._boom = details, boom

    def errors(self):
        if self._boom:
            raise RuntimeError("errors() exploded")
        return self._details


@pytest.mark.parametrize("language", ["de", "en", "fr"])
def test_i18n_exception_is_shown_in_the_current_language(language):
    st.session_state["ui_language"] = language
    exc = DataLoaderError("English fallback", i18n_key="upload.error_too_many_rows", max_rows=77)
    text = upload_section._format_user_facing_error(exc)
    assert text == get_text(language, "upload.error_too_many_rows", max_rows=77)
    assert "77" in text and "English fallback" not in text


def test_i18n_exception_without_kwargs_attribute_still_translates():
    class Bare(Exception):
        i18n_key = "upload.no_sheet"

    assert upload_section._format_user_facing_error(Bare("x")) == t("upload.no_sheet")


def test_i18n_key_wins_over_an_errors_method():
    exc = _WithErrors([{"loc": ("a",), "msg": "m"}])
    exc.i18n_key = "upload.error_empty"
    exc.i18n_kwargs = {}
    assert upload_section._format_user_facing_error(exc) == t("upload.error_empty")


def test_missing_column_error_uses_translation_with_column_names():
    exc = MissingColumnError("english", i18n_key="upload.error_missing_columns", missing="endzeit", detected="a, b")
    text = upload_section._format_user_facing_error(exc)
    assert "endzeit" in text and "a, b" in text and "english" not in text


def test_data_loader_error_without_key_falls_back_to_its_message():
    assert upload_section._format_user_facing_error(DataLoaderError("Plain message")) == "Plain message"


def test_empty_string_key_is_treated_as_no_key():
    exc = DataLoaderError("fallback text", i18n_key="")
    assert upload_section._format_user_facing_error(exc) == "fallback text"


@pytest.mark.parametrize(
    "exc", [ValueError("kaputt"), RuntimeError("anders"), KeyError("k"), Exception(), OSError("disk")]
)
def test_plain_exceptions_use_str(exc):
    assert upload_section._format_user_facing_error(exc) == str(exc)


def test_pandas_parser_error_text_is_kept():
    exc = pd.errors.ParserError("Error tokenizing data. C error: Expected 3 fields")
    assert upload_section._format_user_facing_error(exc) == "Error tokenizing data. C error: Expected 3 fields"


def test_pydantic_validation_error_is_condensed_to_field_lines():
    exc = pydantic_error()
    text = upload_section._format_user_facing_error(exc)
    assert "errors.pydantic.dev" not in text
    assert NL not in text
    parts = text.split("; ")
    assert len(parts) == len(exc.errors())
    fields = {part.split(":")[0] for part in parts}
    assert {"modulname", "wochentag", "startzeit"} <= fields
    assert all(part.split(": ", 1)[1] for part in parts)  # every line carries a message


def test_error_details_with_nested_location_and_empty_location():
    exc = _WithErrors(
        [
            {"loc": ("rows", 3, "startzeit"), "msg": "bad time"},
            {"loc": (), "msg": "no location"},
            {"msg": "no loc key at all"},
            {"loc": ("x",)},
        ]
    )
    assert upload_section._format_user_facing_error(exc) == (
        "rows.3.startzeit: bad time; ?: no location; ?: no loc key at all; x: "
    )


@pytest.mark.parametrize("details", [[], None])
def test_errors_method_returning_nothing_falls_back_to_str(details):
    assert upload_section._format_user_facing_error(_WithErrors(details)) == "raw text"


def test_failing_errors_method_falls_back_to_str():
    assert upload_section._format_user_facing_error(_WithErrors(boom=True)) == "raw text"


def test_non_callable_errors_attribute_is_ignored():
    exc = ValueError("v")
    exc.errors = ["not", "callable"]
    assert upload_section._format_user_facing_error(exc) == "v"


def test_unicode_in_error_messages_survives():
    assert upload_section._format_user_facing_error(ValueError("Übung ≥ 3 – ö")) == "Übung ≥ 3 – ö"


# ============================================================ _upload_failure_key


def test_failure_keys_are_distinct_per_slot():
    assert upload_section._upload_failure_key(False) == "upload_failure_main"
    assert upload_section._upload_failure_key(True) == "upload_failure_zusatz"


# ============================================================ _reset_selection_state


def test_reset_selection_state_empties_all_five_selection_keys():
    fill_selection()
    upload_section._reset_selection_state()
    assert selection_is_empty()


def test_reset_selection_state_does_not_touch_other_keys():
    fill_selection()
    st.session_state.processed_modules_main = ["keep"]
    st.session_state.ui_language = "fr"
    upload_section._reset_selection_state()
    assert st.session_state.processed_modules_main == ["keep"]
    assert st.session_state.ui_language == "fr"


def test_reset_selection_state_creates_independent_lists():
    upload_section._reset_selection_state()
    st.session_state.selected_modules.append("x")
    assert st.session_state.selected_module_keys == []
    upload_section._reset_selection_state()
    assert st.session_state.selected_modules == []


def test_reset_selection_state_works_when_keys_were_never_set():
    for key in ("selected_modules", "selected_row_ids"):
        st.session_state.pop(key, None)
    upload_section._reset_selection_state()
    assert st.session_state.selected_row_ids == []


# ============================================================ _recompute_combined_modules


def test_recompute_concatenates_main_then_zusatz():
    main = [make_module(modulname="Haupt", ects=3)]
    zusatz = [make_module(modulname="Zusatz", ects=2, ist_zusatzmodul=True)]
    st.session_state.processed_modules_main = main
    st.session_state.processed_modules_zusatz = zusatz
    upload_section._recompute_combined_modules()
    assert [m.modulname for m in st.session_state.processed_modules] == ["Haupt", "Zusatz"]


def test_recompute_returns_a_new_list_and_leaves_sources_untouched():
    main = [make_module(modulname="AA")]
    st.session_state.processed_modules_main = main
    upload_section._recompute_combined_modules()
    combined = st.session_state.processed_modules
    assert combined == main and combined is not main
    combined.append(make_module(modulname="BB"))
    assert len(st.session_state.processed_modules_main) == 1


@pytest.mark.parametrize("main,zusatz", [(None, None), ([], []), (None, []), ([], None)])
def test_recompute_with_empty_or_none_sources(main, zusatz):
    st.session_state.processed_modules_main = main
    st.session_state.processed_modules_zusatz = zusatz
    upload_section._recompute_combined_modules()
    assert st.session_state.processed_modules == []
    assert st.session_state.conflicts == []
    assert st.session_state.variant_overrides == {}


def test_recompute_with_missing_source_keys():
    del st.session_state["processed_modules_main"]
    del st.session_state["processed_modules_zusatz"]
    upload_section._recompute_combined_modules()
    assert st.session_state.processed_modules == []


def test_recompute_only_zusatz_present():
    st.session_state.processed_modules_main = []
    st.session_state.processed_modules_zusatz = [make_module(modulname="Nur Zusatz", ist_zusatzmodul=True)]
    upload_section._recompute_combined_modules()
    assert [m.modulname for m in st.session_state.processed_modules] == ["Nur Zusatz"]


def test_recompute_finds_conflicts_between_main_and_zusatz():
    day = date(2027, 3, 1)
    main = [make_module(modulname="Haupt", modul_nr="M1", kurs_nr="M1-1", datum=day)]
    zusatz = [make_module(modulname="Zusatz", modul_nr="Z1", kurs_nr="Z1-1", datum=day, ist_zusatzmodul=True)]
    st.session_state.processed_modules_main = main
    st.session_state.processed_modules_zusatz = zusatz
    upload_section._recompute_combined_modules()
    assert len(st.session_state.conflicts) == 1
    names = {m.modulname for m in st.session_state.conflicts[0]}
    assert names == {"Haupt", "Zusatz"}


def test_recompute_no_conflict_for_different_days():
    st.session_state.processed_modules_main = [make_module(modul_nr="M1", kurs_nr="M1-1", datum=date(2027, 3, 1))]
    st.session_state.processed_modules_zusatz = [
        make_module(modul_nr="Z1", kurs_nr="Z1-1", datum=date(2027, 3, 8), ist_zusatzmodul=True)
    ]
    upload_section._recompute_combined_modules()
    assert st.session_state.conflicts == []


def test_recompute_honours_the_conflict_pair_limit(monkeypatch):
    monkeypatch.setattr(settings, "MAX_CONFLICT_PAIRS", 2)
    day = date(2027, 3, 1)
    st.session_state.processed_modules_main = [
        make_module(modulname=f"K{i}", modul_nr=f"M{i}", kurs_nr=f"M{i}-1", datum=day) for i in range(5)
    ]
    upload_section._recompute_combined_modules()
    assert len(st.session_state.conflicts) == 2


def test_recompute_is_idempotent():
    st.session_state.processed_modules_main = [make_module(modul_nr="M1", kurs_nr="M1-1", datum=date(2027, 3, 1))]
    upload_section._recompute_combined_modules()
    first = list(st.session_state.processed_modules), list(st.session_state.conflicts)
    upload_section._recompute_combined_modules()
    assert (list(st.session_state.processed_modules), list(st.session_state.conflicts)) == first


def test_recompute_title_marker_creates_variant_overrides():
    """Two parallel offerings that differ only in the title suffix get their own variant label."""
    day = date(2027, 3, 1)
    st.session_state.processed_modules_main = [
        make_module(modulname="Forschungsplanung - Qualitativ (Mugier)", modul_nr="F1", kurs_nr="F1-1", datum=day),
        make_module(
            modulname="Forschungsplanung - Quantitativ (Ulrich)",
            modul_nr="F1",
            kurs_nr="F1-1",
            datum=date(2027, 3, 2),
            wochentag="dienstag",
        ),
    ]
    upload_section._recompute_combined_modules()
    assert len(set(st.session_state.variant_overrides.values())) == 2


# ============================================================ _clear_upload_slot


def loaded_state():
    main = [make_module(modulname="Haupt", modul_nr="M1", kurs_nr="M1-1")]
    zusatz = [make_module(modulname="Zusatz", modul_nr="Z1", kurs_nr="Z1-1", ist_zusatzmodul=True)]
    st.session_state.raw_data = pd.DataFrame({"a": [1]})
    st.session_state.raw_data_file_id = "main-id"
    st.session_state.processed_modules_main = main
    st.session_state.raw_data_zusatz = pd.DataFrame({"b": [1]})
    st.session_state.raw_data_zusatz_file_id = "zusatz-id"
    st.session_state.processed_modules_zusatz = zusatz
    upload_section._recompute_combined_modules()
    fill_selection()


def test_clear_main_slot_keeps_zusatz_and_recombines():
    loaded_state()
    upload_section._clear_upload_slot(False)
    assert st.session_state.raw_data is None
    assert st.session_state.raw_data_file_id is None
    assert st.session_state.processed_modules_main == []
    assert st.session_state.raw_data_zusatz_file_id == "zusatz-id"
    assert [m.modulname for m in st.session_state.processed_modules] == ["Zusatz"]
    assert selection_is_empty()


def test_clear_zusatz_slot_keeps_main_and_recombines():
    loaded_state()
    upload_section._clear_upload_slot(True)
    assert st.session_state.raw_data_zusatz is None
    assert st.session_state.raw_data_zusatz_file_id is None
    assert st.session_state.processed_modules_zusatz == []
    assert st.session_state.raw_data_file_id == "main-id"
    assert isinstance(st.session_state.raw_data, pd.DataFrame)
    assert [m.modulname for m in st.session_state.processed_modules] == ["Haupt"]
    assert selection_is_empty()


@pytest.mark.parametrize("zusatz", [False, True])
def test_clear_empty_slot_is_harmless_and_idempotent(zusatz):
    upload_section._clear_upload_slot(zusatz)
    upload_section._clear_upload_slot(zusatz)
    assert st.session_state.processed_modules == []
    assert st.session_state.conflicts == []


def test_clear_slot_does_not_remember_or_delete_a_failure():
    st.session_state.upload_failure_main = ("id", ValueError("x"))
    upload_section._clear_upload_slot(False)
    assert st.session_state.upload_failure_main[0] == "id"


# ============================================================ _show_upload_error


@pytest.fixture
def log_calls(monkeypatch):
    calls = {"warning": [], "error": []}
    monkeypatch.setattr(upload_section.logger, "warning", lambda msg, *a, **k: calls["warning"].append(str(msg)))
    monkeypatch.setattr(upload_section.logger, "error", lambda msg, *a, **k: calls["error"].append((msg, k)))
    return calls


def test_rejected_upload_shows_only_the_translated_message(shown, log_calls):
    exc = UploadRejectedError("Too many rows", i18n_key="upload.error_too_many_rows", max_rows=5)
    upload_section._show_upload_error(exc)
    assert shown["error"] == [t("upload.error_too_many_rows", max_rows=5)]
    assert shown["info"] == []
    assert len(log_calls["warning"]) == 1 and "Upload rejected" in log_calls["warning"][0]
    assert log_calls["error"] == []


def test_data_loader_error_is_wrapped_in_known_error_sentence(shown, log_calls):
    exc = MissingColumnError("m", i18n_key="upload.error_missing_columns", missing="endzeit", detected="x")
    upload_section._show_upload_error(exc)
    inner = t("upload.error_missing_columns", missing="endzeit", detected="x")
    assert shown["error"] == [t("upload.known_error", error=inner)]
    assert shown["info"] == []
    assert log_calls["error"] == []


def test_value_error_shows_validation_message_plus_hint(shown, log_calls):
    upload_section._show_upload_error(ValueError("Spalte kaputt"))
    assert shown["error"] == [t("upload.validation_error", error="Spalte kaputt")]
    assert shown["info"] == [t("upload.validation_hint")]
    assert "data validation error" in log_calls["warning"][0]
    assert log_calls["error"] == []


def test_pandas_parser_error_is_treated_as_data_problem(shown, log_calls):
    upload_section._show_upload_error(pd.errors.ParserError("bad tokenizing"))
    assert shown["error"] == [t("upload.validation_error", error="bad tokenizing")]
    assert len(shown["info"]) == 1


def test_pydantic_error_is_shown_condensed(shown, log_calls):
    upload_section._show_upload_error(pydantic_error())
    assert len(shown["error"]) == 1
    assert "errors.pydantic.dev" not in shown["error"][0]
    assert "wochentag" in shown["error"][0]
    assert shown["info"] == [t("upload.validation_hint")]


@pytest.mark.parametrize("exc", [RuntimeError("secret internals"), KeyError("secret"), ZeroDivisionError("secret")])
def test_unexpected_error_is_generic_and_logged_as_error(exc, shown, log_calls):
    upload_section._show_upload_error(exc)
    assert shown["error"] == [t("upload.unexpected_error")]
    assert "secret" not in shown["error"][0]
    assert shown["info"] == []
    assert len(log_calls["error"]) == 1
    assert log_calls["error"][0][1]["exc_info"] is exc
    assert log_calls["warning"] == []


@pytest.mark.parametrize("language", ["de", "en", "fr"])
def test_messages_follow_the_ui_language(language, shown, log_calls):
    st.session_state["ui_language"] = language
    upload_section._show_upload_error(ValueError("x"))
    assert shown["error"] == [get_text(language, "upload.validation_error", error="x")]
    assert shown["info"] == [get_text(language, "upload.validation_hint")]


def test_languages_produce_different_texts(shown, log_calls):
    texts = set()
    for language in ("de", "en", "fr"):
        st.session_state["ui_language"] = language
        upload_section._show_upload_error(RuntimeError("x"))
        texts.add(shown["error"][-1])
    assert len(texts) == 3


# ============================================================ _warn_if_rows_dropped


def test_no_warnings_for_clean_stats(shown):
    upload_section._warn_if_rows_dropped({"dropped_rows": 0, "duplicate_rows": 0, "weekday_corrected": 0})
    upload_section._warn_if_rows_dropped({})
    assert shown["warning"] == [] and shown["caption"] == []


def test_dropped_rows_are_a_warning_with_the_count(shown):
    upload_section._warn_if_rows_dropped({"dropped_rows": 3})
    assert shown["warning"] == [t("upload.rows_dropped", count=3)]
    assert "3" in shown["warning"][0]
    assert shown["caption"] == []


def test_duplicates_and_weekday_corrections_are_captions(shown):
    upload_section._warn_if_rows_dropped({"duplicate_rows": 2, "weekday_corrected": 5})
    assert shown["caption"] == [t("upload.duplicates_removed", count=2), t("upload.weekday_corrected", count=5)]
    assert shown["warning"] == []


def test_all_three_notices_in_order(shown):
    upload_section._warn_if_rows_dropped({"dropped_rows": 1, "duplicate_rows": 1, "weekday_corrected": 1})
    assert len(shown["warning"]) == 1
    assert len(shown["caption"]) == 2


@pytest.mark.parametrize("value", [None, 0, "", "0"])
def test_falsy_or_zero_values_show_nothing(value, shown):
    upload_section._warn_if_rows_dropped({"dropped_rows": value, "duplicate_rows": value})
    assert shown["warning"] == [] and shown["caption"] == []


def test_numeric_strings_are_converted(shown):
    upload_section._warn_if_rows_dropped({"dropped_rows": "4"})
    assert shown["warning"] == [t("upload.rows_dropped", count=4)]


def test_warn_rows_dropped_does_not_mutate_stats(shown):
    stats = {"dropped_rows": 2, "duplicate_rows": 1}
    upload_section._warn_if_rows_dropped(stats)
    assert stats == {"dropped_rows": 2, "duplicate_rows": 1}


@pytest.mark.parametrize("language", ["de", "en", "fr"])
def test_dropped_rows_text_in_every_language(language, shown):
    st.session_state["ui_language"] = language
    upload_section._warn_if_rows_dropped({"dropped_rows": 12})
    assert shown["warning"] == [get_text(language, "upload.rows_dropped", count=12)]
    assert "12" in shown["warning"][0]


# ============================================================ _warn_if_dates_missing


def test_dates_missing_counts_only_undated_rows(shown):
    modules = [
        make_module(datum=date(2027, 3, 1)),
        make_module(datum=None),
        make_module(datum=None, modulname="Zwei"),
    ]
    upload_section._warn_if_dates_missing(modules)
    assert shown["warning"] == [t("upload.dates_missing", count=2)]


def test_no_warning_when_all_rows_have_dates(shown):
    upload_section._warn_if_dates_missing([make_module(datum=date(2027, 3, 1)), make_module(datum=date(2027, 3, 8))])
    assert shown["warning"] == []


def test_no_warning_for_an_empty_list(shown):
    upload_section._warn_if_dates_missing([])
    assert shown["warning"] == []


def test_dates_missing_tolerates_objects_without_datum_attribute(shown):
    class Bare:
        pass

    upload_section._warn_if_dates_missing([Bare(), make_module(datum=date(2027, 3, 1))])
    assert shown["warning"] == [t("upload.dates_missing", count=1)]


def test_dates_missing_all_rows_undated(shown):
    upload_section._warn_if_dates_missing([make_module(datum=None) for _ in range(7)])
    assert "7" in shown["warning"][0]


# ============================================================ handle_file_upload: CSV


def upload_csv(rows, name="liste.csv", header=HEADER, zusatz=False, file_id="fid-1", **kw):
    upload = Upload(name, csv_bytes(rows, header=header, **kw), file_id)
    upload_section.handle_file_upload(upload, ist_zusatzmodul=zusatz)
    return upload


def test_csv_success_fills_the_main_slot(shown):
    upload = upload_csv(plain_rows(3))
    assert [m.modulname for m in st.session_state.processed_modules_main] == ["Modul 0", "Modul 1", "Modul 2"]
    assert not any(m.ist_zusatzmodul for m in st.session_state.processed_modules_main)
    assert isinstance(st.session_state.raw_data, pd.DataFrame) and len(st.session_state.raw_data) == 3
    assert st.session_state.raw_data_file_id == upload.file_id
    assert st.session_state.processed_modules == st.session_state.processed_modules_main
    assert st.session_state.raw_data_zusatz is None
    assert shown["error"] == []
    assert shown["toast"] == [t("upload.success")]
    assert shown["toast_kwargs"][0]["icon"] == ":material/check_circle:"


def test_csv_success_resets_the_selection(shown):
    fill_selection()
    upload_csv(plain_rows(1))
    assert selection_is_empty()


def test_csv_success_removes_an_old_failure_for_that_slot(shown):
    st.session_state.upload_failure_main = ("old", ValueError("x"))
    st.session_state.upload_failure_zusatz = ("old2", ValueError("y"))
    upload_csv(plain_rows(1))
    assert "upload_failure_main" not in st.session_state
    assert st.session_state.upload_failure_zusatz[0] == "old2"


def test_zusatz_csv_fills_only_the_zusatz_slot(shown):
    upload_csv(plain_rows(2), name="main.csv", file_id="m")
    upload_csv(plain_rows(1, start=14), name="zusatz.csv", zusatz=True, file_id="z")
    main = st.session_state.processed_modules_main
    zusatz = st.session_state.processed_modules_zusatz
    assert len(main) == 2 and len(zusatz) == 1
    assert zusatz[0].ist_zusatzmodul is True
    assert all(not m.ist_zusatzmodul for m in main)
    assert st.session_state.raw_data_file_id == "m"
    assert st.session_state.raw_data_zusatz_file_id == "z"
    assert len(st.session_state.processed_modules) == 3
    assert st.session_state.processed_modules[-1].ist_zusatzmodul is True


def test_zusatz_upload_resets_the_selection(shown):
    upload_csv(plain_rows(1), file_id="m")
    fill_selection()
    upload_csv(plain_rows(1, start=14), zusatz=True, file_id="z")
    assert selection_is_empty()


def test_zusatz_tag_is_never_read_from_the_file(shown):
    header = HEADER + ";ist_zusatzmodul"
    upload_csv([r + ";True" for r in plain_rows(1)], header=header)
    assert st.session_state.processed_modules_main[0].ist_zusatzmodul is False


def test_new_upload_replaces_the_previous_file_completely(shown):
    upload_csv(plain_rows(3), file_id="a")
    upload_csv(["Freitag;13:00;13:45;Nur Dieses;4;C3"], name="neu.csv", file_id="b")
    assert [m.modulname for m in st.session_state.processed_modules_main] == ["Nur Dieses"]
    assert st.session_state.raw_data_file_id == "b"
    assert len(st.session_state.raw_data) == 1
    assert [m.modulname for m in st.session_state.processed_modules] == ["Nur Dieses"]


def test_uppercase_csv_extension_is_accepted(shown):
    upload_csv(plain_rows(1), name="KURSLISTE.CSV")
    assert len(st.session_state.processed_modules_main) == 1
    assert shown["error"] == []


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1252", "utf-16"])
def test_csv_umlauts_survive_every_supported_encoding(encoding, shown):
    upload_csv(["Montag;08:00;09:45;Ärztliche Übung für Größe;6;Zürich"], encoding=encoding)
    (module,) = st.session_state.processed_modules_main
    assert module.modulname == "Ärztliche Übung für Größe"
    assert module.raum == "Zürich"


def test_csv_with_comma_and_tab_separators(shown):
    for sep, file_id in (("," , "c1"), (chr(9), "c2")):
        header = HEADER.replace(";", sep)
        row = "Montag;08:00;09:45;Modul X;6;A1".replace(";", sep)
        upload_csv([row], header=header, file_id=file_id)
        assert [m.modulname for m in st.session_state.processed_modules_main] == ["Modul X"]


def test_csv_without_ects_column_defaults_to_zero(shown):
    header = "Wochentag;Startzeit;Endzeit;Modulname"
    upload_csv(["Montag;08:00;09:45;Ohne ECTS"], header=header)
    assert st.session_state.processed_modules_main[0].ects == 0
    assert shown["error"] == []


def test_csv_header_only_is_a_no_rows_error(shown):
    upload_csv([])
    assert shown["error"] == [t("upload.known_error", error=t("upload.error_no_rows"))]
    assert shown["toast"] == []
    assert st.session_state.processed_modules_main == []
    assert st.session_state.upload_failure_main[0] == "fid-1"


def test_csv_with_wrong_columns_is_a_known_error_naming_the_missing_columns(shown):
    upload_csv(["1;2"], header="Spalte1;Spalte2")
    (message,) = shown["error"]
    assert message.startswith(t("upload.known_error", error="")[:20])
    assert "wochentag" in message.lower()
    assert shown["toast"] == []


def test_all_rows_invalid_is_reported(shown):
    upload_csv(["Montag;abc;def;Kaputt;6;A1", "Montag;xx;yy;Auch kaputt;6;A2"])
    assert shown["error"] == [t("upload.known_error", error=t("upload.error_all_rows_failed"))]
    assert st.session_state.processed_modules_main == []


def test_partially_invalid_rows_are_dropped_with_a_warning(shown):
    upload_csv(plain_rows(2) + ["Montag;abc;def;Kaputt;6;A1", "Montag;xx;yy;Auch kaputt;6;A2"])
    assert [m.modulname for m in st.session_state.processed_modules_main] == ["Modul 0", "Modul 1"]
    assert t("upload.rows_dropped", count=2) in shown["warning"]
    assert shown["error"] == []
    assert shown["toast"] == [t("upload.success")]


def test_duplicate_rows_are_imported_once_and_reported(shown):
    rows = plain_rows(2)
    upload_csv(rows + [rows[0], rows[0]])
    assert len(st.session_state.processed_modules_main) == 2
    assert shown["caption"] == [t("upload.duplicates_removed", count=2)]


def test_rows_differing_only_in_room_are_not_duplicates(shown):
    upload_csv(["Montag;08:00;09:45;Modul;6;A1", "Montag;08:00;09:45;Modul;6;B2"])
    assert len(st.session_state.processed_modules_main) == 2
    assert shown["caption"] == []


def test_missing_dates_trigger_the_dates_warning(shown):
    upload_csv(plain_rows(3))
    assert shown["warning"] == [t("upload.dates_missing", count=3)]


def test_dated_rows_trigger_no_dates_warning(shown):
    upload_csv([dated_row(), dated_row("2027-03-08", name="Zweite")], header=HEADER_DATED)
    assert shown["warning"] == []
    assert [m.datum for m in st.session_state.processed_modules_main] == [date(2027, 3, 1), date(2027, 3, 8)]


def test_unparseable_date_keeps_the_row_without_date_and_warns(shown):
    upload_csv([dated_row(), dated_row("kein Datum", name="Zweite")], header=HEADER_DATED)
    assert len(st.session_state.processed_modules_main) == 2
    assert st.session_state.processed_modules_main[1].datum is None
    assert shown["warning"] == [t("upload.dates_missing", count=1)]


def test_weekday_not_matching_the_date_is_corrected_and_reported(shown):
    upload_csv([dated_row("2027-03-02", weekday="Montag")], header=HEADER_DATED)  # 2027-03-02 is a Tuesday
    assert st.session_state.processed_modules_main[0].wochentag.lower() == "dienstag"
    assert shown["caption"] == [t("upload.weekday_corrected", count=1)]


def test_failure_replaces_the_previous_main_file(shown):
    upload_csv(plain_rows(2), file_id="good")
    fill_selection()
    upload_csv(["1;2"], header="Spalte1;Spalte2", file_id="bad")
    assert st.session_state.processed_modules_main == []
    assert st.session_state.raw_data is None
    assert st.session_state.raw_data_file_id is None
    assert st.session_state.processed_modules == []
    assert selection_is_empty()
    file_id, exc = st.session_state.upload_failure_main
    assert file_id == "bad" and isinstance(exc, MissingColumnError)


def test_failed_main_upload_keeps_the_zusatz_file_loaded(shown):
    upload_csv(plain_rows(1), file_id="m")
    upload_csv(plain_rows(1, start=14), zusatz=True, file_id="z")
    upload_csv(["1;2"], header="Spalte1;Spalte2", file_id="bad")
    assert st.session_state.processed_modules_main == []
    assert len(st.session_state.processed_modules_zusatz) == 1
    assert st.session_state.raw_data_zusatz_file_id == "z"
    assert len(st.session_state.processed_modules) == 1
    assert st.session_state.processed_modules[0].ist_zusatzmodul is True


def test_failed_zusatz_upload_keeps_the_main_file_loaded(shown):
    upload_csv(plain_rows(2), file_id="m")
    upload_csv(["1;2"], header="Spalte1;Spalte2", zusatz=True, file_id="badz")
    assert len(st.session_state.processed_modules_main) == 2
    assert st.session_state.raw_data_file_id == "m"
    assert st.session_state.processed_modules_zusatz == []
    assert len(st.session_state.processed_modules) == 2
    assert st.session_state.upload_failure_zusatz[0] == "badz"
    assert "upload_failure_main" not in st.session_state


def test_success_after_failure_clears_the_remembered_failure(shown):
    upload_csv(["1;2"], header="Spalte1;Spalte2", file_id="bad")
    assert "upload_failure_main" in st.session_state
    upload_csv(plain_rows(1), file_id="good")
    assert "upload_failure_main" not in st.session_state
    assert len(st.session_state.processed_modules_main) == 1


@pytest.mark.parametrize(
    "name,payload,key",
    [
        ("liste.xls", b"irgendwas", "upload.error_file_type"),
        ("liste.txt", b"Wochentag;Startzeit", "upload.error_file_type"),
        ("liste", b"Wochentag;Startzeit", "upload.error_file_type"),
        ("liste.xlsx.exe", b"MZ", "upload.error_file_type"),
        ("leer.csv", b"", "upload.error_empty"),
        ("leer.xlsx", b"", "upload.error_empty"),
        ("binaer.csv", b"abc" + bytes([0, 1, 2]) + b"def", "upload.error_not_csv"),
        ("kaputt.xlsx", b"das ist kein excel", "upload.error_not_excel"),
    ],
)
def test_rejected_files_show_the_translated_reason_only(name, payload, key, shown):
    upload_csv_like = Upload(name, payload, "rej")
    upload_section.handle_file_upload(upload_csv_like)
    assert shown["error"] == [t(key)]
    assert shown["toast"] == []
    assert shown["info"] == []
    assert st.session_state.processed_modules_main == []
    assert isinstance(st.session_state.upload_failure_main[1], UploadRejectedError)


def test_oversized_file_message_mentions_limit_and_size(shown, monkeypatch):
    monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 1)
    upload = Upload("gross.csv", HEADER.encode() + b"x" * (1024 * 1024 + 10), "big")
    upload_section.handle_file_upload(upload)
    (message,) = shown["error"]
    assert "1" in message
    assert st.session_state.upload_failure_main[0] == "big"


def test_file_of_exactly_the_size_limit_is_not_rejected_for_size(shown, monkeypatch):
    monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 1)
    padding = " " * (1024 * 1024 - len(csv_bytes(plain_rows(1))))
    payload = csv_bytes(plain_rows(1)) + padding.encode()
    assert len(payload) == 1024 * 1024
    upload_section.handle_file_upload(Upload("grenze.csv", payload))
    assert t("upload.error_too_large", size_mb=1.0, max_mb=1) not in shown["error"]


@pytest.mark.parametrize("rows,ok", [(4, True), (5, True), (6, False)])
def test_csv_row_limit_boundary(rows, ok, shown, monkeypatch):
    monkeypatch.setattr(settings, "MAX_UPLOAD_ROWS", 5)
    upload_csv(plain_rows(rows, start=7))
    if ok:
        assert len(st.session_state.processed_modules_main) == rows
        assert shown["error"] == []
    else:
        assert shown["error"] == [t("upload.error_too_many_rows", max_rows=5)]
        assert st.session_state.processed_modules_main == []


def test_unexpected_exception_is_generic_and_remembered(shown, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("secret internals")

    monkeypatch.setattr(upload_section, "read_csv_bytes", boom)
    upload_csv(plain_rows(1), file_id="boom")
    assert shown["error"] == [t("upload.unexpected_error")]
    assert isinstance(st.session_state.upload_failure_main[1], RuntimeError)
    assert shown["toast"] == []


def test_value_error_during_parsing_shows_hint(shown, monkeypatch):
    def boom(*args, **kwargs):
        raise ValueError("Spalte 3 kaputt")

    monkeypatch.setattr(upload_section, "load_schedule_from_dataframe", boom)
    upload_csv(plain_rows(1))
    assert shown["error"] == [t("upload.validation_error", error="Spalte 3 kaputt")]
    assert shown["info"] == [t("upload.validation_hint")]


def test_failure_in_the_middle_never_leaves_a_half_loaded_state(shown, monkeypatch):
    """Parsing succeeded but committing blows up late (after the toast text was prepared)."""
    upload_csv(plain_rows(2), file_id="old")

    def boom(*args, **kwargs):
        raise RuntimeError("late failure")

    monkeypatch.setattr(upload_section, "_warn_if_dates_missing", boom)
    upload_csv(plain_rows(1), file_id="new")
    assert st.session_state.processed_modules_main == []
    assert st.session_state.raw_data_file_id is None
    assert st.session_state.upload_failure_main[0] == "new"


def test_error_message_language_follows_the_ui(shown):
    st.session_state["ui_language"] = "fr"
    upload_section.handle_file_upload(Upload("leer.csv", b"", "e"))
    assert shown["error"] == [get_text("fr", "upload.error_empty")]


def test_upload_does_not_mutate_the_payload(shown):
    payload = csv_bytes(plain_rows(2))
    upload = Upload("liste.csv", payload)
    upload_section.handle_file_upload(upload)
    assert upload.getvalue() == payload
    assert upload.getvalue() == csv_bytes(plain_rows(2))


# ============================================================ handle_file_upload: Excel


def upload_xlsx(sheets, name="liste.xlsx", zusatz=False, file_id="x1"):
    upload = Upload(name, xlsx_bytes(sheets), file_id)
    upload_section.handle_file_upload(upload, ist_zusatzmodul=zusatz)
    return upload


def test_xlsx_single_sheet_success_names_the_sheet_in_the_toast(shown):
    upload_xlsx({"Stundenplan": [GOOD_HEADER] + GOOD_ROWS})
    assert [m.modulname for m in st.session_state.processed_modules_main] == ["Psychologie A", "Statistik B"]
    assert shown["toast"] == [t("upload.success_sheet", sheet_name="Stundenplan")]
    assert "Stundenplan" in shown["toast"][0]
    assert shown["error"] == []
    assert isinstance(st.session_state.raw_data, pd.DataFrame)


def test_xlsx_with_banner_rows_above_the_real_header(shown):
    banner = [["ZHAW Vorlesungsverzeichnis"], ["Export vom 01.12.2026"], [], GOOD_HEADER]
    upload_xlsx({"Plan": banner + GOOD_ROWS})
    assert [m.modulname for m in st.session_state.processed_modules_main] == ["Psychologie A", "Statistik B"]
    assert shown["error"] == []


def test_xlsx_picks_the_first_sheet_that_parses(shown):
    upload_xlsx(
        {
            "Legende": [["Hinweis"], ["Dies ist keine Kursliste"]],
            "Plan": [GOOD_HEADER] + GOOD_ROWS,
            "Zweiter Plan": [GOOD_HEADER, ["Freitag", "08:00", "09:45", "Anderes Modul", 3, "C1"]],
        }
    )
    assert [m.modulname for m in st.session_state.processed_modules_main] == ["Psychologie A", "Statistik B"]
    assert shown["toast"] == [t("upload.success_sheet", sheet_name="Plan")]
    assert shown["error"] == []


def test_xlsx_skipped_sheet_is_logged_at_info_level(shown, monkeypatch):
    messages = []
    monkeypatch.setattr(upload_section.logger, "info", lambda msg, *a, **k: messages.append(str(msg)))
    upload_xlsx({"Legende": [["nur Text"]], "Plan": [GOOD_HEADER] + GOOD_ROWS})
    assert any("Sheet 'Legende' did not contain a valid schedule" in m for m in messages)


def test_xlsx_empty_first_sheet_is_skipped(shown):
    upload_xlsx({"Leer": [], "Plan": [GOOD_HEADER] + GOOD_ROWS})
    assert len(st.session_state.processed_modules_main) == 2
    assert shown["toast"] == [t("upload.success_sheet", sheet_name="Plan")]


def test_xlsx_sheet_name_with_unicode_and_spaces(shown):
    upload_xlsx({"Übersicht FS27 äöü": [GOOD_HEADER] + GOOD_ROWS})
    assert shown["toast"] == [t("upload.success_sheet", sheet_name="Übersicht FS27 äöü")]


def test_xlsx_only_empty_sheets_gives_no_readable_sheet_error(shown):
    upload_xlsx({"Leer": [], "Auch leer": []})
    assert shown["error"] == [t("upload.known_error", error=t("upload.no_sheet"))]
    assert shown["toast"] == []
    assert st.session_state.processed_modules_main == []
    assert st.session_state.upload_failure_main[0] == "x1"


def test_xlsx_all_sheets_invalid_reports_the_last_sheets_error(shown):
    upload_xlsx({"Eins": [["Spalte A", "Spalte B"], [1, 2]], "Zwei": [["Name", "Wert", "Rest"], ["x", "y", "z"]]})
    (message,) = shown["error"]
    assert message.startswith(t("upload.known_error", error="")[:20])
    assert "0, 1, 2" in message  # the 3 columns of the LAST failing sheet, not the 2 of the first
    assert shown["toast"] == []


def test_xlsx_header_only_sheet_is_a_no_rows_error(shown):
    upload_xlsx({"Plan": [GOOD_HEADER]})
    assert shown["error"] == [t("upload.known_error", error=t("upload.error_no_rows"))]
    assert st.session_state.processed_modules_main == []


def test_xlsx_header_only_first_sheet_falls_through_to_next_sheet(shown):
    upload_xlsx({"Nur Kopf": [GOOD_HEADER], "Daten": [GOOD_HEADER] + GOOD_ROWS})
    assert len(st.session_state.processed_modules_main) == 2
    assert shown["toast"] == [t("upload.success_sheet", sheet_name="Daten")]


def test_xlsx_all_rows_invalid_is_a_known_error(shown):
    upload_xlsx({"Plan": [GOOD_HEADER, ["Montag", "abc", "def", "Kaputt", 6, "A1"]]})
    assert shown["error"] == [t("upload.known_error", error=t("upload.error_all_rows_failed"))]


def test_xlsx_rejected_error_inside_a_sheet_stops_the_search(shown, monkeypatch):
    calls = []

    def reject(df, **kwargs):
        calls.append(1)
        raise UploadRejectedError("nope", i18n_key="upload.error_suspicious")

    monkeypatch.setattr(upload_section, "load_schedule_from_dataframe", reject)
    upload_xlsx({"Eins": [GOOD_HEADER] + GOOD_ROWS, "Zwei": [GOOD_HEADER] + GOOD_ROWS})
    assert calls == [1]  # the second sheet was never tried
    assert shown["error"] == [t("upload.error_suspicious")]
    assert isinstance(st.session_state.upload_failure_main[1], UploadRejectedError)


def test_xlsx_uppercase_extension(shown):
    upload_xlsx({"Plan": [GOOD_HEADER] + GOOD_ROWS}, name="KURSLISTE.XLSX")
    assert len(st.session_state.processed_modules_main) == 2


@pytest.mark.parametrize("rows,ok", [(3, True), (4, True), (5, False), (6, False)])
def test_xlsx_row_limit_boundary(rows, ok, shown, monkeypatch):
    """The sheet is read with header=None, so its header row counts towards the limit (4 data rows + header = 5)."""
    monkeypatch.setattr(settings, "MAX_UPLOAD_ROWS", 5)
    data = [["Montag", f"{7 + i:02d}:00", f"{7 + i:02d}:45", f"Modul {i}", 3, "A1"] for i in range(rows)]
    upload_xlsx({"Plan": [GOOD_HEADER] + data})
    if ok:
        assert len(st.session_state.processed_modules_main) == rows
        assert shown["error"] == []
    else:
        assert shown["error"] == [t("upload.error_too_many_rows", max_rows=5)]
        assert st.session_state.processed_modules_main == []


def test_xlsx_far_over_the_row_limit_is_rejected_with_the_limit_in_the_text(shown, monkeypatch):
    monkeypatch.setattr(settings, "MAX_UPLOAD_ROWS", 3)
    data = [["Montag", "08:00", "09:00", f"Modul {i}", 3, "A1"] for i in range(20)]
    upload_xlsx({"Plan": [GOOD_HEADER] + data})
    assert shown["error"] == [t("upload.error_too_many_rows", max_rows=3)]
    assert "3" in shown["error"][0]


def test_xlsx_excel_dates_and_duplicates(shown):
    rows = [
        [date(2027, 3, 1), "Montag", "08:00", "09:45", "Psychologie A", 6, "A1"],
        [date(2027, 3, 1), "Montag", "08:00", "09:45", "Psychologie A", 6, "A1"],
        [date(2027, 3, 8), "Montag", "08:00", "09:45", "Psychologie A", 6, "A1"],
    ]
    upload_xlsx({"Plan": [["Datum"] + GOOD_HEADER] + rows})
    modules = st.session_state.processed_modules_main
    assert [m.datum for m in modules] == [date(2027, 3, 1), date(2027, 3, 8)]
    assert shown["caption"] == [t("upload.duplicates_removed", count=1)]
    assert shown["warning"] == []


def test_xlsx_missing_dates_warning(shown):
    upload_xlsx({"Plan": [GOOD_HEADER] + GOOD_ROWS})
    assert shown["warning"] == [t("upload.dates_missing", count=2)]


def test_xlsx_zusatz_upload_tags_rows_and_uses_zusatz_slot(shown):
    upload_xlsx({"Plan": [GOOD_HEADER] + GOOD_ROWS}, name="haupt.xlsx", file_id="m")
    upload_xlsx(
        {"Bachelor": [GOOD_HEADER, ["Mittwoch", "08:00", "09:45", "BSc Modul", 3, "Z1"]]},
        name="zusatz.xlsx",
        zusatz=True,
        file_id="z",
    )
    assert [m.modulname for m in st.session_state.processed_modules_zusatz] == ["BSc Modul"]
    assert st.session_state.processed_modules_zusatz[0].ist_zusatzmodul is True
    assert len(st.session_state.processed_modules_main) == 2
    assert st.session_state.raw_data_zusatz_file_id == "z"
    assert [m.modulname for m in st.session_state.processed_modules][-1] == "BSc Modul"
    assert t("upload.success_sheet", sheet_name="Bachelor") in shown["toast"]


def test_xlsx_numeric_ects_and_text_ects(shown):
    rows = [
        ["Montag", "08:00", "09:45", "Modul AA", "6 ECTS", "A1"],
        ["Montag", "10:00", "11:00", "Modul BB", 2.0, "A1"],
    ]
    upload_xlsx({"Plan": [GOOD_HEADER] + rows})
    assert [m.ects for m in st.session_state.processed_modules_main] == [6, 2]


def test_csv_content_in_an_xlsx_named_file_is_rejected(shown):
    upload_section.handle_file_upload(Upload("falsch.xlsx", csv_bytes(plain_rows(1)), "fake"))
    assert shown["error"] == [t("upload.error_not_excel")]


def test_real_passerelle_fixture_loads_as_zusatz(shown):
    from pathlib import Path

    fixture = Path(__file__).resolve().parent / "fixtures" / "vorlesungsverzeichnis_passerelle_fiktiv.xlsx"
    upload_section.handle_file_upload(Upload(fixture.name, fixture.read_bytes(), "p"), ist_zusatzmodul=True)
    assert shown["error"] == []
    assert st.session_state.processed_modules_zusatz
    assert all(m.ist_zusatzmodul for m in st.session_state.processed_modules_zusatz)
    assert st.session_state.processed_modules_main == []


# ============================================================ _render_upload_section


class Uploader:
    """Controls what the stubbed st.file_uploader returns per widget key."""

    def __init__(self):
        self.files = {}
        self.calls = []

    def __call__(self, label, type=None, help=None, key=None, **kwargs):
        self.calls.append({"label": label, "type": type, "help": help, "key": key})
        return self.files.get(key)


@pytest.fixture
def card_ui(monkeypatch, shown):
    uploader = Uploader()
    monkeypatch.setattr(st, "file_uploader", uploader)

    @contextmanager
    def spinner(text=""):
        shown.setdefault("spinner", []).append(text)
        yield

    monkeypatch.setattr(st, "spinner", spinner)
    expanders = []

    @contextmanager
    def expander(label, expanded=False, **kwargs):
        expanders.append((label, expanded))
        yield

    monkeypatch.setattr(st, "expander", expander)
    handled = []
    monkeypatch.setattr(
        upload_section, "handle_file_upload", lambda f, ist_zusatzmodul=False: handled.append((f, ist_zusatzmodul))
    )
    shown["handled"] = handled
    shown["expanders"] = expanders
    shown["uploader"] = uploader
    return shown


def test_card_without_files_resets_everything_and_bumps_the_uploader_version(card_ui):
    loaded_state()
    st.session_state.upload_failure_main = ("a", ValueError("x"))
    st.session_state.upload_failure_zusatz = ("b", ValueError("y"))
    upload_section._render_upload_section()
    for key in ("raw_data", "raw_data_file_id", "raw_data_zusatz", "raw_data_zusatz_file_id"):
        assert st.session_state[key] is None
    for key in ("processed_modules_main", "processed_modules_zusatz", "processed_modules", "conflicts"):
        assert st.session_state[key] == []
    assert "upload_failure_main" not in st.session_state and "upload_failure_zusatz" not in st.session_state
    assert selection_is_empty()
    assert st.session_state.zusatz_uploader_version == 1
    assert card_ui["handled"] == []
    assert card_ui["success"] == []


def test_card_version_counter_grows_with_every_run_without_a_main_file(card_ui):
    upload_section._render_upload_section()
    upload_section._render_upload_section()
    assert st.session_state.zusatz_uploader_version == 2


def test_card_uses_stable_uploader_keys_types_and_limit_in_help(card_ui):
    upload_section._render_upload_section()
    first, second = card_ui["uploader"].calls[0], card_ui["uploader"].calls[-1]
    assert first["key"] == "upload_main"
    assert first["type"] == ["csv", "xlsx"] and second["type"] == ["csv", "xlsx"]
    assert first["label"] == t("sidebar.upload_label")
    assert str(settings.MAX_UPLOAD_MB) in first["help"]
    assert second["key"] == "upload_zusatz_1"  # version was bumped by the reset BEFORE the Zusatz uploader is drawn
    assert second["label"] == t("sidebar.zusatzmodule.upload_label")


def test_card_zusatz_key_changes_with_the_version(card_ui):
    st.session_state.zusatz_uploader_version = 4
    card_ui["uploader"].files["upload_main"] = Upload("m.csv", b"x", "m")
    upload_section._render_upload_section()
    assert card_ui["uploader"].calls[-1]["key"] == "upload_zusatz_4"


def test_card_new_main_file_is_processed_inside_a_spinner(card_ui):
    upload = Upload("m.csv", b"x", "m1")
    card_ui["uploader"].files["upload_main"] = upload
    upload_section._render_upload_section()
    assert card_ui["handled"] == [(upload, False)]
    assert card_ui["spinner"] == [t("sidebar.parsing")]


def test_card_same_main_file_is_not_parsed_again(card_ui):
    st.session_state.raw_data_file_id = "m1"
    card_ui["uploader"].files["upload_main"] = Upload("m.csv", b"x", "m1")
    upload_section._render_upload_section()
    assert card_ui["handled"] == []


def test_card_main_file_with_a_different_id_is_parsed(card_ui):
    st.session_state.raw_data_file_id = "old"
    card_ui["uploader"].files["upload_main"] = Upload("m.csv", b"x", "new")
    upload_section._render_upload_section()
    assert len(card_ui["handled"]) == 1


def test_card_does_not_reset_when_a_main_file_is_present(card_ui):
    st.session_state.raw_data_file_id = "m1"
    st.session_state.processed_modules_main = [make_module()]
    fill_selection()
    card_ui["uploader"].files["upload_main"] = Upload("m.csv", b"x", "m1")
    upload_section._render_upload_section()
    assert len(st.session_state.processed_modules_main) == 1
    assert st.session_state.selected_modules == ["x"]
    assert st.session_state.zusatz_uploader_version == 0


def test_card_remembered_failure_is_shown_again_without_reparsing(card_ui):
    exc = MissingColumnError("m", i18n_key="upload.error_missing_columns", missing="endzeit", detected="a")
    st.session_state.upload_failure_main = ("bad", exc)
    card_ui["uploader"].files["upload_main"] = Upload("m.csv", b"x", "bad")
    upload_section._render_upload_section()
    assert card_ui["handled"] == []
    assert card_ui["error"] == [t("upload.known_error", error=upload_section._format_user_facing_error(exc))]


def test_card_failure_of_an_older_file_does_not_block_a_new_file(card_ui):
    st.session_state.upload_failure_main = ("bad", ValueError("x"))
    card_ui["uploader"].files["upload_main"] = Upload("m.csv", b"x", "other")
    upload_section._render_upload_section()
    assert len(card_ui["handled"]) == 1
    assert card_ui["error"] == []


def test_card_main_summary_counts_rows_and_modules(card_ui):
    st.session_state.raw_data_file_id = "m1"
    st.session_state.processed_modules_main = [
        make_module(modulname="AA", modul_nr="M1", kurs_nr="M1-1", datum=date(2027, 3, 1)),
        make_module(modulname="AA", modul_nr="M1", kurs_nr="M1-1", datum=date(2027, 3, 8)),
        make_module(modulname="BB", modul_nr="M2", kurs_nr="M2-1", datum=date(2027, 3, 1)),
    ]
    card_ui["uploader"].files["upload_main"] = Upload("m.csv", b"x", "m1")
    upload_section._render_upload_section()
    assert card_ui["success"] == [t("upload.summary", rows=3, modules=2)]


def test_card_no_summary_while_nothing_is_loaded(card_ui):
    st.session_state.raw_data_file_id = "m1"
    card_ui["uploader"].files["upload_main"] = Upload("m.csv", b"x", "m1")
    upload_section._render_upload_section()
    assert card_ui["success"] == []


def test_card_zusatz_summary_and_expander_state(card_ui):
    st.session_state.raw_data_file_id = "m1"
    st.session_state.raw_data_zusatz_file_id = "z1"
    st.session_state.processed_modules_main = [make_module(modul_nr="M1", kurs_nr="M1-1")]
    st.session_state.processed_modules_zusatz = [
        make_module(modulname="ZZ", modul_nr="Z1", kurs_nr="Z1-1", ist_zusatzmodul=True) for _ in range(2)
    ]
    card_ui["uploader"].files["upload_main"] = Upload("m.csv", b"x", "m1")
    card_ui["uploader"].files["upload_zusatz_0"] = Upload("z.csv", b"x", "z1")
    upload_section._render_upload_section()
    assert card_ui["success"] == [
        t("upload.summary", rows=1, modules=1),
        t("upload.summary_zusatz", rows=2, modules=1),
    ]
    assert card_ui["expanders"] == [(t("sidebar.section.zusatzmodule"), True)]


def test_card_zusatz_expander_is_collapsed_without_zusatz_data(card_ui):
    card_ui["uploader"].files["upload_main"] = Upload("m.csv", b"x", "m1")
    st.session_state.raw_data_file_id = "m1"
    upload_section._render_upload_section()
    assert card_ui["expanders"] == [(t("sidebar.section.zusatzmodule"), False)]


def test_card_new_zusatz_file_is_processed_as_zusatz(card_ui):
    st.session_state.raw_data_file_id = "m1"
    st.session_state.processed_modules_main = [make_module()]
    zusatz = Upload("z.csv", b"x", "z1")
    card_ui["uploader"].files["upload_main"] = Upload("m.csv", b"x", "m1")
    card_ui["uploader"].files["upload_zusatz_0"] = zusatz
    upload_section._render_upload_section()
    assert card_ui["handled"] == [(zusatz, True)]
    assert card_ui["spinner"] == [t("sidebar.parsing")]


def test_card_same_zusatz_file_is_not_parsed_again(card_ui):
    st.session_state.raw_data_file_id = "m1"
    st.session_state.raw_data_zusatz_file_id = "z1"
    card_ui["uploader"].files["upload_main"] = Upload("m.csv", b"x", "m1")
    card_ui["uploader"].files["upload_zusatz_0"] = Upload("z.csv", b"x", "z1")
    upload_section._render_upload_section()
    assert card_ui["handled"] == []


def test_card_remembered_zusatz_failure_is_shown_without_reparsing(card_ui):
    st.session_state.raw_data_file_id = "m1"
    st.session_state.upload_failure_zusatz = ("zbad", RuntimeError("x"))
    card_ui["uploader"].files["upload_main"] = Upload("m.csv", b"x", "m1")
    card_ui["uploader"].files["upload_zusatz_0"] = Upload("z.csv", b"x", "zbad")
    upload_section._render_upload_section()
    assert card_ui["handled"] == []
    assert card_ui["error"] == [t("upload.unexpected_error")]


def test_card_zusatz_failure_with_other_file_id_reparses(card_ui):
    st.session_state.raw_data_file_id = "m1"
    st.session_state.upload_failure_zusatz = ("zbad", RuntimeError("x"))
    card_ui["uploader"].files["upload_main"] = Upload("m.csv", b"x", "m1")
    card_ui["uploader"].files["upload_zusatz_0"] = Upload("z2.csv", b"x", "znew")
    upload_section._render_upload_section()
    assert len(card_ui["handled"]) == 1 and card_ui["error"] == []


def test_card_removing_only_the_zusatz_file_keeps_main_and_resets_selection(card_ui):
    loaded_state()
    st.session_state.upload_failure_zusatz = ("zbad", ValueError("x"))
    card_ui["uploader"].files["upload_main"] = Upload("m.csv", b"x", "main-id")
    upload_section._render_upload_section()
    assert st.session_state.processed_modules_zusatz == []
    assert st.session_state.raw_data_zusatz is None
    assert st.session_state.raw_data_zusatz_file_id is None
    assert [m.modulname for m in st.session_state.processed_modules_main] == ["Haupt"]
    assert [m.modulname for m in st.session_state.processed_modules] == ["Haupt"]
    assert "upload_failure_zusatz" not in st.session_state
    assert selection_is_empty()
    assert st.session_state.zusatz_uploader_version == 0
    assert card_ui["success"] == [t("upload.summary", rows=1, modules=1)]


def test_card_zusatz_removal_with_only_raw_data_left_still_clears(card_ui):
    st.session_state.raw_data_file_id = "m1"
    st.session_state.raw_data_zusatz = pd.DataFrame({"a": [1]})
    card_ui["uploader"].files["upload_main"] = Upload("m.csv", b"x", "m1")
    upload_section._render_upload_section()
    assert st.session_state.raw_data_zusatz is None


def test_card_no_zusatz_and_nothing_loaded_leaves_the_selection_alone(card_ui):
    st.session_state.raw_data_file_id = "m1"
    st.session_state.processed_modules_main = [make_module()]
    fill_selection()
    card_ui["uploader"].files["upload_main"] = Upload("m.csv", b"x", "m1")
    upload_section._render_upload_section()
    assert st.session_state.selected_modules == ["x"]


def test_card_shows_hint_and_requirements_texts(card_ui):
    upload_section._render_upload_section()
    assert t("upload.card_hint") in card_ui["caption"]
    assert t("app.quickstart_requirements") in card_ui["markdown"]
    assert t("sidebar.zusatzmodule.short") in card_ui["caption"]


@pytest.mark.parametrize("language", ["de", "en", "fr"])
def test_card_texts_follow_the_language(language, card_ui):
    st.session_state["ui_language"] = language
    upload_section._render_upload_section()
    assert get_text(language, "upload.card_hint") in card_ui["caption"]
    assert card_ui["uploader"].calls[0]["label"] == get_text(language, "sidebar.upload_label")
    assert card_ui["expanders"][0][0] == get_text(language, "sidebar.section.zusatzmodule")


# ------------------------------------------------ full flow: real parsing through the card


def test_card_end_to_end_main_then_zusatz_then_remove_zusatz_then_remove_main(card_ui, monkeypatch):
    monkeypatch.undo()  # use the real handle_file_upload again (but keep the recording st.* below)
    log = {"success": []}
    monkeypatch.setattr(st, "success", lambda msg, *a, **k: log["success"].append(msg))
    monkeypatch.setattr(st, "caption", lambda *a, **k: None)
    monkeypatch.setattr(st, "markdown", lambda *a, **k: None)
    monkeypatch.setattr(st, "toast", lambda *a, **k: None)
    monkeypatch.setattr(st, "warning", lambda *a, **k: None)
    monkeypatch.setattr(st, "error", lambda msg, *a, **k: pytest.fail(f"unexpected error: {msg}"))
    uploader = Uploader()
    monkeypatch.setattr(st, "file_uploader", uploader)

    @contextmanager
    def passthrough(*args, **kwargs):
        yield

    monkeypatch.setattr(st, "spinner", passthrough)
    monkeypatch.setattr(st, "expander", passthrough)

    uploader.files["upload_main"] = Upload("m.csv", csv_bytes(plain_rows(3)), "m1")
    upload_section._render_upload_section()
    assert len(st.session_state.processed_modules_main) == 3
    assert log["success"][-1] == t("upload.summary", rows=3, modules=3)

    uploader.files["upload_zusatz_0"] = Upload("z.csv", csv_bytes(plain_rows(1, start=14)), "z1")
    upload_section._render_upload_section()
    assert len(st.session_state.processed_modules) == 4
    assert log["success"][-1] == t("upload.summary_zusatz", rows=1, modules=1)

    # a rerun with the same files parses nothing again: the selection made meanwhile survives
    st.session_state.selected_module_keys = ["picked"]
    upload_section._render_upload_section()
    assert st.session_state.selected_module_keys == ["picked"]

    del uploader.files["upload_zusatz_0"]
    upload_section._render_upload_section()
    assert len(st.session_state.processed_modules) == 3
    assert st.session_state.selected_module_keys == []

    del uploader.files["upload_main"]
    upload_section._render_upload_section()
    assert st.session_state.processed_modules == []
    assert st.session_state.raw_data is None
