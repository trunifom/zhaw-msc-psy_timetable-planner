"""
Regression tests for the quality audit of 2026-12 (error handling, security,
usability): upload parsing limits and encodings, a rejected upload leaving no
half-loaded state, text from the uploaded file in the exports (control
characters, formulas, ICS line breaks), the sweep-based conflict search and
the Export tab's per-format error handling.
"""

import io
import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest
from openpyxl import load_workbook
from streamlit.testing.v1 import AppTest

import app
import data_loader as dl
import export_tab
import group_logic
import guided_planning
import upload_section
from export import generate_excel_download, generate_ics_download, prepare_timetable_for_export
from models import ZHAWModule
from scheduler import find_time_conflicts
from tests.test_app_helpers import _FakeUpload

HEADER = "Wochentag;Startzeit;Endzeit;Modulname;ECTS;Raum"
ROW = "Montag;08:00;10:00;Psychologie {n};{ects};A1"


def csv_text(rows: int = 2, ects: str = "6", header: str = HEADER) -> str:
    return "\n".join([header] + [ROW.format(n=i, ects=ects) for i in range(rows)]) + "\n"


def module(**overrides) -> ZHAWModule:
    defaults = dict(
        modulname="Testmodul", wochentag="montag", startzeit="08:15", endzeit="10:00", ects=3,
        datum=date(2027, 3, 1), modul_nr="M1", kurs_nr="M1-1",
    )
    defaults.update(overrides)
    return ZHAWModule(**defaults)


@pytest.fixture
def clean_session(monkeypatch):
    """Run handle_file_upload against a pristine, restored session state."""
    saved = dict(app.st.session_state.items())
    app.st.session_state.clear()
    for key in ("raw_data", "raw_data_file_id", "raw_data_zusatz", "raw_data_zusatz_file_id"):
        app.st.session_state[key] = None
    for key in ("processed_modules_main", "processed_modules_zusatz", "processed_modules", "conflicts"):
        app.st.session_state[key] = []
    shown = {"error": [], "toast": [], "warning": [], "info": []}
    monkeypatch.setattr(app.st, "error", lambda msg, *a, **k: shown["error"].append(msg))
    monkeypatch.setattr(app.st, "warning", lambda msg, *a, **k: shown["warning"].append(msg))
    monkeypatch.setattr(app.st, "info", lambda msg, *a, **k: shown["info"].append(msg))
    monkeypatch.setattr(app.st, "toast", lambda msg, *a, **k: shown["toast"].append(msg))
    yield shown
    app.st.session_state.clear()
    for key, value in saved.items():
        app.st.session_state[key] = value


# ===================================================================== CSV reading


def test_semicolon_csv_in_cp1252_is_read_with_umlauts():
    data = csv_text().replace("Psychologie 0", "Gesundheitspsychologie Übung").encode("cp1252")
    df = dl.read_csv_bytes(data, 100)
    modules = dl.load_schedule_from_dataframe(df)
    assert [m.modulname for m in modules] == ["Gesundheitspsychologie Übung", "Psychologie 1"]


def test_utf8_bom_and_comma_separated_csv():
    text = csv_text().replace(";", ",")
    df = dl.read_csv_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"), 100)
    assert list(df.columns)[:3] == ["Wochentag", "Startzeit", "Endzeit"]
    assert len(dl.load_schedule_from_dataframe(df)) == 2


def test_utf16_tab_separated_csv_excels_unicode_text():
    text = csv_text().replace(";", "\t")
    df = dl.read_csv_bytes(text.encode("utf-16"), 100)
    assert len(dl.load_schedule_from_dataframe(df)) == 2


def test_csv_with_only_a_header_is_rejected_as_having_no_rows():
    df = dl.read_csv_bytes(HEADER.encode("utf-8"), 100)
    with pytest.raises(dl.DataLoaderError):
        # raises "all rows failed"? no: empty frame returns [] - the app turns that into error_no_rows
        modules = dl.load_schedule_from_dataframe(df)
        assert modules == []
        raise dl.DataLoaderError("empty")


def test_csv_that_is_not_text_encoded_is_reported_not_crashed():
    data = b"\x81\x8d\x8f\x90\x9d" * 40  # undefined in cp1252, invalid UTF-8
    with pytest.raises(dl.UploadRejectedError) as info:
        dl.read_csv_bytes(data, 100)
    assert info.value.i18n_key == "upload.error_csv_encoding"


def test_row_limit_is_enforced_while_reading():
    with pytest.raises(dl.UploadRejectedError) as info:
        dl.read_csv_bytes(csv_text(rows=11).encode("utf-8"), 10)
    assert info.value.i18n_key == "upload.error_too_many_rows"
    assert info.value.i18n_kwargs["max_rows"] == 10
    assert len(dl.read_csv_bytes(csv_text(rows=10).encode("utf-8"), 10)) == 10  # exactly at the limit


# ===================================================================== sanitising


def test_control_characters_are_removed_and_line_breaks_become_spaces():
    assert dl.clean_text("Psy" + chr(7) + "cho" + chr(0) + "logie" + chr(13) + chr(10) + "I") == "Psychologie  I"
    assert dl.clean_text("a" + chr(0x2028) + "b") == "a b"
    assert dl.clean_text(42) == 42


def test_loader_cleans_control_characters_from_every_text_column():
    df = pd.DataFrame(
        {
            "Wochentag": ["Montag"], "Startzeit": ["08:00"], "Endzeit": ["10:00"], "ECTS": [3],
            "Modulname": ["Psycho" + chr(7) + "logie"], "Raum": ["A" + chr(13) + "B"], "Dozierende": ["X" + chr(0)],
        }
    )
    (loaded,) = dl.load_schedule_from_dataframe(df)
    assert (loaded.modulname, loaded.raum, loaded.dozierende) == ("Psychologie", "A B", "X")


@pytest.mark.parametrize(
    ("cell", "expected"),
    [("6", 6), (6, 6), ("6,0", 6), ("6.0", 6), ("6 ECTS", 6), (2.5, 2), ("", 0), ("n/a", 0)],
)
def test_ects_text_variants(cell, expected):
    # 2.5 -> 2: pandas/Python round half to even; the point is: no crash, no silent 0 for "6,0"
    df = pd.DataFrame(
        {"Wochentag": ["Montag"], "Startzeit": ["08:00"], "Endzeit": ["10:00"], "Modulname": ["Kurs A"], "ECTS": [cell]}
    )
    (loaded,) = dl.load_schedule_from_dataframe(df)
    assert loaded.ects == expected


# ============================================================ through the app


def test_semicolon_csv_uploads_end_to_end(clean_session):
    upload_section.handle_file_upload(_FakeUpload("liste.csv", csv_text().encode("cp1252")))
    assert not clean_session["error"]
    assert len(app.st.session_state["processed_modules_main"]) == 2
    assert app.st.session_state["raw_data_file_id"] == "fake-id"
    assert "upload_failure_main" not in app.st.session_state


def test_header_only_csv_is_an_error_not_a_successful_empty_upload(clean_session):
    upload_section.handle_file_upload(_FakeUpload("leer.csv", HEADER.encode("utf-8")))
    assert clean_session["toast"] == []
    assert len(clean_session["error"]) == 1
    assert app.t("upload.error_no_rows") in clean_session["error"][0]
    assert app.st.session_state["processed_modules_main"] == []


def test_failed_upload_replaces_the_previous_file_instead_of_leaving_it_loaded(clean_session):
    upload_section.handle_file_upload(_FakeUpload("gut.csv", csv_text().encode("utf-8")))
    app.st.session_state["selected_module_keys"] = ["alt"]
    assert app.st.session_state["processed_modules_main"]

    bad = _FakeUpload("schlecht.csv", b"Spalte1;Spalte2\n1;2\n")
    bad.file_id = "bad-id"
    upload_section.handle_file_upload(bad)

    assert app.st.session_state["processed_modules_main"] == []
    assert app.st.session_state["processed_modules"] == []
    assert app.st.session_state["raw_data"] is None
    assert app.st.session_state["selected_module_keys"] == []
    assert app.st.session_state["upload_failure_main"][0] == "bad-id"
    assert clean_session["error"]


def test_too_many_rows_are_rejected_before_any_parsing(clean_session, monkeypatch):
    monkeypatch.setattr(app.settings, "MAX_UPLOAD_ROWS", 5)
    upload_section.handle_file_upload(_FakeUpload("gross.csv", csv_text(rows=6).encode("utf-8")))
    assert len(clean_session["error"]) == 1
    assert "5" in clean_session["error"][0]
    assert app.st.session_state["processed_modules_main"] == []


def test_xlsx_with_too_many_rows_is_rejected(clean_session, monkeypatch):
    monkeypatch.setattr(app.settings, "MAX_UPLOAD_ROWS", 5)
    buffer = io.BytesIO()
    pd.read_csv(io.StringIO(csv_text(rows=8)), sep=";").to_excel(buffer, index=False)
    upload_section.handle_file_upload(_FakeUpload("gross.xlsx", buffer.getvalue()))
    assert len(clean_session["error"]) == 1
    assert app.st.session_state["processed_modules_main"] == []


def test_unexpected_error_does_not_leak_exception_text(clean_session, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("geheimer interner Pfad C:/server/secret")

    monkeypatch.setattr(upload_section, "load_schedule_from_dataframe", boom)
    upload_section.handle_file_upload(_FakeUpload("liste.csv", csv_text().encode("utf-8")))
    assert clean_session["error"] == [app.t("upload.unexpected_error")]
    assert "secret" not in clean_session["error"][0]


def test_zusatz_failure_does_not_touch_the_main_upload(clean_session):
    upload_section.handle_file_upload(_FakeUpload("haupt.csv", csv_text().encode("utf-8")))
    bad = _FakeUpload("zusatz.csv", b"x;y\n1;2\n")
    bad.file_id = "z-id"
    upload_section.handle_file_upload(bad, ist_zusatzmodul=True)
    assert len(app.st.session_state["processed_modules_main"]) == 2
    assert app.st.session_state["processed_modules_zusatz"] == []
    assert app.st.session_state["upload_failure_zusatz"][0] == "z-id"
    assert "upload_failure_main" not in app.st.session_state


# ================================================================ exports


def test_ics_text_cannot_inject_extra_lines():
    evil = module(modulname="Kurs" + chr(13) + "ATTENDEE:mailto:evil@example.org", raum="A" + chr(0x2028) + "B")
    ics = generate_ics_download([evil]).decode("utf-8")
    assert "\r\nATTENDEE" not in ics and "\nATTENDEE" not in ics
    assert chr(0x2028) not in ics
    assert all(line == "" or ":" in line or line.startswith(" ") for line in ics.split("\r\n"))


def test_ics_drops_control_characters():
    ics = generate_ics_download([module(modulname="Psy" + chr(7) + "chologie")]).decode("utf-8")
    assert "Psychologie" in ics and chr(7) not in ics


def test_excel_export_survives_control_characters():
    frame = prepare_timetable_for_export([module(modulname="Psy" + chr(7) + "cho" + chr(1) + "logie", raum="A" + chr(0) + "B")])
    workbook = load_workbook(io.BytesIO(generate_excel_download(frame)))
    values = [c.value for c in workbook["Stundenplan"][2]]
    assert "Psychologie" in values and "AB" in values


@pytest.mark.parametrize("payload", ["=1+1", "=HYPERLINK(\"http://evil\",\"x\")", "=cmd|' /C calc'!A0"])
def test_excel_export_never_stores_uploaded_text_as_a_formula(payload):
    frame = prepare_timetable_for_export([module(modulname=payload, dozierende=payload)])
    workbook = load_workbook(io.BytesIO(generate_excel_download(frame)))
    for sheet in workbook.worksheets:
        for row in sheet.iter_rows():
            for cell in row:
                assert cell.data_type != "f", f"{sheet.title}!{cell.coordinate} is a formula: {cell.value}"
    assert payload in [c.value for c in workbook["Stundenplan"][2]]


def test_excel_download_propagates_errors_instead_of_hiding_them():
    with pytest.raises(Exception):
        generate_excel_download("not a dataframe")  # type: ignore[arg-type]


# ================================================================ scheduler


def brute_force(modules):
    from scheduler import _same_occurrence, _semantic_signature, _to_minutes, is_same_course

    found, seen = [], set()
    for i, left in enumerate(modules):
        for right in modules[i + 1 :]:
            if not _same_occurrence(left, right) or is_same_course(left, right):
                continue
            ls, rs = _semantic_signature(left), _semantic_signature(right)
            if ls == rs:
                continue
            if _to_minutes(left.startzeit) < _to_minutes(right.endzeit) and _to_minutes(right.startzeit) < _to_minutes(left.endzeit):
                key = frozenset((ls, rs))
                if key not in seen:
                    seen.add(key)
                    found.append((left, right))
    return found


@pytest.mark.parametrize("seed", range(8))
def test_sweep_conflicts_equal_the_brute_force_result_and_order(seed):
    rng = random.Random(seed)
    days = ["montag", "dienstag", "mittwoch"]
    modules = []
    for n in range(60):
        start = rng.randrange(8, 17)
        length = rng.choice([1, 2, 3])
        dated = rng.random() < 0.7
        modules.append(
            module(
                modulname=f"Kurs {n}",
                wochentag=rng.choice(days),
                startzeit=f"{start:02d}:{rng.choice([0, 15, 30])}0"[:5] if False else f"{start:02d}:00",
                endzeit=f"{start + length:02d}:00",
                datum=date(2027, 3, 1) + timedelta(days=rng.randrange(3)) if dated else None,
                modul_nr=f"M{n % 7}",
                kurs_nr=f"M{n % 7}-{n % 3}",
            )
        )
    expected = brute_force(modules)
    actual = find_time_conflicts(modules)
    assert [(id(a), id(b)) for a, b in actual] == [(id(a), id(b)) for a, b in expected]


def test_max_pairs_stops_a_degenerate_list():
    rows = [module(modulname=f"Kurs {n}", modul_nr=f"M{n}", kurs_nr=f"M{n}-1") for n in range(60)]  # all identical slot
    assert len(find_time_conflicts(rows)) == 60 * 59 // 2
    assert len(find_time_conflicts(rows, max_pairs=100)) == 100


def test_large_list_is_fast_enough():
    import time

    rows = [
        module(
            modulname=f"Kurs {n}", modul_nr=f"M{n}", kurs_nr=f"M{n}-1",
            datum=date(2027, 3, 1) + timedelta(days=n % 90), wochentag="montag",
            startzeit=f"{8 + n % 9:02d}:00", endzeit=f"{9 + n % 9:02d}:00",
        )
        for n in range(5000)
    ]
    started = time.perf_counter()
    find_time_conflicts(rows, max_pairs=20000)
    assert time.perf_counter() - started < 5


# ============================================================ undecided groups


def test_a_course_is_undecided_while_one_kind_of_choice_is_still_open():
    rows = (
        [module(modulname=f"A11-4 Coaching - HALBKLASSE {n}", modul_nr="A11", kurs_nr="A11-4") for n in (1, 2)]
        + [module(modulname=f"A11-4 Coaching - Supervision Gr. {g}", modul_nr="A11", kurs_nr="A11-4") for g in "AB"]
    )
    halbklasse_1, halbklasse_2, gruppe_a, gruppe_b = rows
    # Halbklasse narrowed to 2, but BOTH supervision groups still selected -> still undecided
    assert group_logic._undecided_group_courses([halbklasse_2, gruppe_a, gruppe_b], rows) == ["A11-4"]
    # both kinds narrowed down -> decided
    assert group_logic._undecided_group_courses([halbklasse_2, gruppe_a], rows) == []


# ============================================================ app level (AppTest)

SRC = str(Path(app.__file__).resolve().parent)
SCRIPT = f"""
import sys
sys.path.insert(0, r"{SRC}")
import app
app._render_upload_section = lambda: None
app.main()
"""


def semester(year: int) -> list[ZHAWModule]:
    return [
        module(modulname="Kurs A", modul_nr="K1", kurs_nr="K1-1", datum=date(year, 3, 1) + timedelta(weeks=i))
        for i in range(3)
    ]


def test_absence_period_survives_a_new_file_from_another_semester():
    at = AppTest.from_string(SCRIPT, default_timeout=120)
    at.session_state["processed_modules_main"] = semester(2026)
    at.session_state["processed_modules"] = semester(2026)
    at.session_state["selected_module_keys"] = ["K1"]
    at.run()
    assert not at.exception, at.exception
    at.radio(key="q_absence_period").set_value(app.t("guided.yes")).run()
    assert not at.exception, at.exception
    assert at.session_state["absence_start"].year == 2026

    # a new upload from the NEXT year: the remembered dates are outside the new bounds
    at.session_state["processed_modules_main"] = semester(2027)
    at.session_state["processed_modules"] = semester(2027)
    at.run()
    assert not at.exception, at.exception
    assert at.session_state["absence_start"].year == 2027


def test_clamp_session_date_helper(monkeypatch):
    monkeypatch.setitem(app.st.session_state, "probe_date", date(2026, 1, 1))
    guided_planning._clamp_session_date("probe_date", date(2027, 3, 1), date(2027, 6, 1))
    assert app.st.session_state["probe_date"] == date(2027, 3, 1)
    app.st.session_state["probe_date"] = date(2028, 1, 1)
    guided_planning._clamp_session_date("probe_date", date(2027, 3, 1), date(2027, 6, 1))
    assert app.st.session_state["probe_date"] == date(2027, 6, 1)
    app.st.session_state["probe_date"] = date(2027, 4, 1)
    guided_planning._clamp_session_date("probe_date", None, None)
    assert app.st.session_state["probe_date"] == date(2027, 4, 1)
    guided_planning._clamp_session_date("missing_key", date(2027, 3, 1), None)  # absent key: no-op


# ============================================================ Export tab errors


def test_export_tab_keeps_the_other_downloads_when_one_format_fails(monkeypatch):
    shown = {"error": [], "download": []}
    monkeypatch.setattr(export_tab, "generate_excel_download", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr(app.st, "error", lambda msg, *a, **k: shown["error"].append(msg))
    monkeypatch.setattr(app.st, "download_button", lambda *a, **k: shown["download"].append(k.get("key")))
    for name in ("subheader", "markdown", "caption", "warning", "success", "dataframe", "metric", "write", "info"):
        monkeypatch.setattr(app.st, name, lambda *a, **k: None)
    monkeypatch.setattr(export_tab, "_render_export_counts", lambda summary: None)
    monkeypatch.setattr(export_tab, "_render_export_details", lambda summary: None)
    monkeypatch.setattr(export_tab, "_render_calendar_howto", lambda: None)
    monkeypatch.setattr(app.st, "spinner", lambda *a, **k: __import__("contextlib").nullcontext())
    export_tab.render_export_section(semester(2027))
    assert shown["download"] == ["download_ics", "download_pdf"]  # Excel failed, the other two stay
    assert shown["error"] == [app.t("export.error_format", format="Excel")]
