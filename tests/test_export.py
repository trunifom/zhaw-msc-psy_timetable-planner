"""
Tests for src/export.py - the Excel (XLSX) and calendar (ICS) export
layer. These use small, hand-built ZHAWModule instances to isolate
individual behaviours; the full pipeline (real file -> loader -> export)
is covered by the fixture-based tests in tests/test_data_loader.py.
"""

import io
from datetime import date, datetime

import pandas as pd

from models import ZHAWModule
from export import (
    _escape_ics_text,
    _fold_ics_line,
    _zurich_to_utc,
    _uid_base,
    _event_summary,
    _event_description,
    generate_excel_download,
    generate_ics_download,
    prepare_timetable_for_export,
)


def make_module(**overrides):
    defaults = dict(
        modulname="Testmodul",
        wochentag="montag",
        startzeit="08:15",
        endzeit="10:00",
        ects=3,
    )
    defaults.update(overrides)
    return ZHAWModule(**defaults)


# --- ICS text escaping / line folding (RFC5545) -----------------------------

def test_escape_ics_text_escapes_special_characters():
    raw = "A, B; C\\D\nE"
    escaped = _escape_ics_text(raw)
    assert escaped == "A\\, B\\; C\\\\D\\nE"


def test_fold_ics_line_leaves_short_lines_untouched():
    line = "SUMMARY:Kurz"
    assert _fold_ics_line(line) == line


def test_fold_ics_line_wraps_long_lines_under_75_octets():
    line = "DESCRIPTION:" + ("x" * 200)
    folded = _fold_ics_line(line)
    physical_lines = folded.split("\r\n")
    assert len(physical_lines) > 1
    for i, physical in enumerate(physical_lines):
        assert len(physical.encode("utf-8")) <= 75
        if i > 0:
            assert physical.startswith(" ")  # continuation-line marker per RFC5545


def test_fold_ics_line_does_not_split_multibyte_utf8_sequences():
    # A run of umlauts/emoji means naive byte-offset slicing could land
    # inside a multi-byte UTF-8 sequence and corrupt it - decoding each
    # folded segment must not raise, and re-joining must reproduce the text.
    line = "DESCRIPTION:" + ("ä⚠️❓" * 40)
    folded = _fold_ics_line(line)
    physical_lines = folded.split("\r\n")
    rejoined = "".join(p[1:] if i > 0 else p for i, p in enumerate(physical_lines))
    assert rejoined == line
    for physical in physical_lines:
        physical.encode("utf-8")  # would raise if a char got split


# --- Europe/Zurich -> UTC conversion (DST-aware, no external tz dependency) --

def test_zurich_to_utc_in_summer_is_utc_plus_2():
    # 15 September is well within CEST (last Sunday of March - last Sunday
    # of October).
    local = datetime(2026, 9, 15, 8, 15)
    assert _zurich_to_utc(local) == datetime(2026, 9, 15, 6, 15)


def test_zurich_to_utc_in_winter_is_utc_plus_1():
    local = datetime(2026, 1, 15, 8, 15)
    assert _zurich_to_utc(local) == datetime(2026, 1, 15, 7, 15)


def test_zurich_to_utc_dst_start_boundary_2026():
    # DST 2026 starts last Sunday of March = 2026-03-29, 02:00 local.
    # Just before: still CET (+1). At/after: CEST (+2).
    before = datetime(2026, 3, 29, 1, 59)
    after = datetime(2026, 3, 29, 2, 0)
    assert _zurich_to_utc(before) == datetime(2026, 3, 29, 0, 59)
    assert _zurich_to_utc(after) == datetime(2026, 3, 29, 0, 0)


def test_zurich_to_utc_dst_end_boundary_2026():
    # DST 2026 ends last Sunday of October = 2026-10-25, 03:00 local.
    # (The 02:00-03:00 hour is inherently ambiguous in real Europe/Zurich
    # time - it occurs twice - so this checks clearly-before/clearly-after
    # values rather than the ambiguous instant itself.)
    before = datetime(2026, 10, 25, 1, 0)  # still CEST (+2)
    after = datetime(2026, 10, 25, 4, 0)  # already CET (+1)
    assert _zurich_to_utc(before) == datetime(2026, 10, 24, 23, 0)
    assert _zurich_to_utc(after) == datetime(2026, 10, 25, 3, 0)


# --- UID generation ----------------------------------------------------------

def test_uid_base_prefers_kurs_nr_over_modul_nr_and_name():
    m = make_module(modul_nr="ZF6", kurs_nr="ZF6-1", modulname="Something")
    assert _uid_base(m) == "zf6-1"


def test_uid_base_slugifies_special_characters():
    m = make_module(modul_nr=None, kurs_nr=None, modulname="Modul: äöü / Test!")
    slug = _uid_base(m)
    assert slug.isascii()
    assert " " not in slug and ":" not in slug and "/" not in slug


# --- Event title (SUMMARY) building ------------------------------------------

def test_summary_plain_module_has_no_marker():
    m = make_module(modulname="Forschungstheorien")
    assert _event_summary(m, has_date=True) == "Forschungstheorien"


def test_summary_exam_gets_warning_marker():
    m = make_module(modulname="Theorie", ist_pruefung=True)
    summary = _event_summary(m, has_date=True)
    assert summary.startswith("⚠ Prüfung")
    assert "Theorie" in summary


def test_summary_exam_suffix_in_source_name_is_not_duplicated():
    # Source titles often already end in "/ PRUEFUNG" (ZHAW convention);
    # the generated marker must not repeat that suffix a second time.
    m = make_module(modulname="Theorie / PRUEFUNG", ist_pruefung=True)
    summary = _event_summary(m, has_date=True)
    assert not summary.upper().rstrip().endswith("PRUEFUNG")


def test_summary_missing_date_gets_warning_marker():
    m = make_module(modulname="Kurs")
    summary = _event_summary(m, has_date=False)
    assert summary.startswith("⚠ Kein Datum")


def test_summary_exam_without_date_shows_both_conditions():
    m = make_module(modulname="Kurs", ist_pruefung=True)
    summary = _event_summary(m, has_date=False)
    assert "⚠" in summary and "Prüfung" in summary
    assert "unbekannt" in summary.lower()


# --- Excel export -------------------------------------------------------------

def test_prepare_timetable_for_export_from_modules():
    m = make_module(modulname="Kurs A", datum=date(2026, 9, 16), modul_nr="X1")
    df = prepare_timetable_for_export([m])
    assert list(df["Modul"]) == ["Kurs A"]
    assert list(df["Datum"]) == [date(2026, 9, 16)]
    assert list(df["Modul-Nr"]) == ["X1"]


def test_prepare_timetable_for_export_is_chronological_with_undated_last():
    late = make_module(modulname="Zeta", datum=date(2026, 10, 5))
    undated = make_module(modulname="Alpha", datum=None)
    early = make_module(modulname="Beta", datum=date(2026, 9, 14))
    df = prepare_timetable_for_export([late, undated, early])
    assert list(df["Modul"]) == ["Beta", "Zeta", "Alpha"]
    assert list(df.columns[:5]) == ["Datum", "Tag", "KW", "Von", "Bis"]


def test_excel_export_has_real_dates_and_second_sheet_by_module():
    from openpyxl import load_workbook

    a = make_module(modulname="Zeta", datum=date(2026, 9, 14))
    b = make_module(modulname="Alpha", datum=date(2026, 9, 21))
    xlsx = generate_excel_download(prepare_timetable_for_export([a, b]))
    wb = load_workbook(io.BytesIO(xlsx))
    assert wb.sheetnames == ["Stundenplan", "Nach Modul"]
    ws = wb["Stundenplan"]
    assert ws["A2"].value.date() == date(2026, 9, 14)  # real date, not text
    assert ws["F2"].value == "Zeta" and ws["F3"].value == "Alpha"
    assert wb["Nach Modul"]["F2"].value == "Alpha"
    assert ws.freeze_panes == "A2"


# --- Zusatzmodule / Passerelle export tagging --------------------------------
# See docs/planung/KONZEPT-passerelle-zusatzmodule.md section 4.5.

def test_prepare_timetable_for_export_quelle_column_marks_zusatzmodul():
    main = make_module(modulname="A MSc-Modul", ist_zusatzmodul=False)
    zusatz = make_module(modulname="B BSc-Zusatzmodul", ist_zusatzmodul=True)
    df = prepare_timetable_for_export([main, zusatz])
    assert list(df["Quelle"]) == ["Hauptliste", "Zusatzmodul"]


def test_event_description_flags_zusatzmodul():
    m = make_module(modulname="Kurs", datum=date(2026, 9, 16), ist_zusatzmodul=True)
    description = _event_description(m, has_date=True)
    assert "Zusatzmodul (Passerelle)" in description


def test_event_description_omits_zusatzmodul_marker_for_main_list_rows():
    m = make_module(modulname="Kurs", datum=date(2026, 9, 16), ist_zusatzmodul=False)
    description = _event_description(m, has_date=True)
    assert "Zusatzmodul" not in description


def test_prepare_timetable_for_export_from_plain_dicts():
    df = prepare_timetable_for_export([{"Modul": "Kurs A", "ECTS": 3}])
    assert list(df["Modul"]) == ["Kurs A"]


def test_prepare_timetable_for_export_empty_input_returns_empty_dataframe():
    df = prepare_timetable_for_export([])
    assert df.empty


def test_generate_excel_download_produces_readable_xlsx():
    df = prepare_timetable_for_export([make_module(modulname="Kurs A")])
    xlsx_bytes = generate_excel_download(df)
    assert xlsx_bytes[:2] == b"PK"  # xlsx files are zip archives
    roundtrip = pd.read_excel(io.BytesIO(xlsx_bytes), sheet_name="Stundenplan")
    assert list(roundtrip["Modul"]) == ["Kurs A"]


# --- ICS export: structural edge cases ---------------------------------------

def test_generate_ics_download_with_no_modules_is_still_a_valid_empty_calendar():
    ics = generate_ics_download([], calendar_name="Leer")
    text = ics.decode("utf-8")
    assert text.startswith("BEGIN:VCALENDAR")
    assert text.rstrip().endswith("END:VCALENDAR")
    assert "BEGIN:VEVENT" not in text


def test_generate_ics_download_skips_rows_with_no_time_at_all():
    # startzeit/endzeit are required fields on ZHAWModule, so this can't
    # happen via the normal loader path - this only guards the function's
    # own defensive `continue` for a malformed/duck-typed input object.
    class FakeModuleWithoutTimes:
        modulname = "Ghost"
        startzeit = None
        endzeit = None
        datum = None
        ist_pruefung = False

    ics = generate_ics_download([FakeModuleWithoutTimes()], calendar_name="Test")
    assert b"BEGIN:VEVENT" not in ics


def test_dated_event_is_marked_opaque_and_placeholder_is_transparent():
    dated = make_module(modulname="Real", datum=date(2026, 9, 16))
    undated = make_module(modulname="Unbekannt")
    ics = generate_ics_download(
        [dated, undated], calendar_name="Test", fallback_date=date(2026, 9, 1)
    ).decode("utf-8")
    events = ics.split("BEGIN:VEVENT")[1:]
    real_event = next(e for e in events if "Real" in e)
    placeholder_event = next(e for e in events if "Unbekannt" in e)
    assert "TRANSP:OPAQUE" in real_event
    assert "TRANSP:TRANSPARENT" in placeholder_event
    assert "VALUE=DATE" not in real_event
    assert "VALUE=DATE" in placeholder_event


def test_export_blanks_na_room_and_drops_ects_column_without_ects():
    modules = [make_module(modulname="A Kurs", raum="N/A", ects=0), make_module(modulname="B Kurs", raum="N/A", ects=0)]
    df = prepare_timetable_for_export(modules)
    assert "ECTS" not in df.columns
    assert list(df["Raum"]) == ["", ""]


def test_export_keeps_ects_column_when_any_ects_known():
    df = prepare_timetable_for_export([make_module(modulname="A Kurs", ects=3, raum="HAA 1.01"), make_module(modulname="B Kurs", ects=0)])
    assert "ECTS" in df.columns
    assert "HAA 1.01" in list(df["Raum"])


def test_ics_description_omits_ects_when_not_stated():
    ics = generate_ics_download([make_module(modulname="A Kurs", ects=0)]).decode("utf-8")
    assert "ECTS: 0" not in ics


# --- Unsichere Angaben: Prüfungs-Slots, unbekannte Gruppe, Disclaimer --------

def _unfold(ics_bytes):
    return ics_bytes.decode("utf-8").replace("\r\n ", "")


def _exam(title="A11-5 Praesentation", kurs="A11-5", d=date(2027, 1, 12), start="08:15", end="12:00"):
    return make_module(modulname=title, kurs_nr=kurs, modul_nr="A11", datum=d, startzeit=start, endzeit=end, pruefung_flag="Prüfung")


def test_multi_slot_exam_is_marked_open_in_calendar_with_soft_wording():
    ics = _unfold(generate_ics_download([_exam(start="08:15", end="12:00"), _exam(start="13:15", end="17:00")]))
    assert sum(1 for l in ics.splitlines() if l.startswith("SUMMARY:") and "Zeitfenster offen" in l) == 2
    assert "sollte in der Vorlesung" in ics and "myZHAW" in ics
    assert "Vermutlich" in ics  # hedged, no guarantee


def test_single_exam_gets_no_slot_note():
    ics = _unfold(generate_ics_download([_exam()]))
    assert "Zeitfenster offen" not in ics and "eigenem Zeitfenster" not in ics


def test_undecided_group_note_only_for_listed_courses_and_not_for_exams():
    lesson = make_module(modulname="A11-1 Sucht - Gruppe A", kurs_nr="A11-1", datum=date(2026, 9, 14))
    other = make_module(modulname="B1-1 Anderes", kurs_nr="B1-1", datum=date(2026, 9, 15))
    ics = _unfold(generate_ics_download([lesson, other], undecided_courses=["A11-1"]))
    assert ics.count("Gruppe noch nicht gewählt") == 1
    assert "könnte zu einer anderen Gruppe" in ics


def test_calendar_carries_a_no_guarantee_disclaimer():
    ics = _unfold(generate_ics_download([make_module()]))
    assert "ohne Gewähr" in ics


def test_excel_gets_hinweis_column_only_when_there_is_a_note():
    plain = prepare_timetable_for_export([make_module(modulname="X Kurs")])
    assert "Hinweis" not in plain.columns
    df = prepare_timetable_for_export([_exam(start="08:15", end="12:00"), _exam(start="13:15", end="17:00")])
    assert df["Hinweis"].str.contains("myZHAW").all()


# --- audit round 2 (2026-12): ICS details a calendar client cares about ----------

def test_ics_ends_with_a_final_crlf():
    assert generate_ics_download([make_module()]).endswith(b"END:VCALENDAR" + bytes([13, 10]))


def test_location_line_only_when_a_room_is_known():
    without = _unfold(generate_ics_download([make_module(raum="N/A")]))
    assert "LOCATION" not in without
    with_room = _unfold(generate_ics_download([make_module(raum="TN E0.12")]))
    assert "LOCATION:TN E0.12" in with_room


def test_undated_exam_gets_no_reminders_but_a_dated_one_does():
    undated = _unfold(generate_ics_download([make_module(modulname="Kurs", pruefung_flag="Prüfung")]))
    assert "BEGIN:VALARM" not in undated and "PRIORITY" not in undated
    dated = _unfold(generate_ics_download([make_module(modulname="Kurs", pruefung_flag="Prüfung", datum=date(2027, 6, 1))]))
    assert dated.count("BEGIN:VALARM") == 2 and "PRIORITY:1" in dated


def test_undecided_group_sessions_are_labelled_in_the_title_and_do_not_block_the_calendar():
    rows = [
        make_module(modulname=f"KP11-1 Klinik - Gruppe {g}", kurs_nr="KP11-1", datum=date(2027, 5, 21)) for g in "AB"
    ]
    ics = _unfold(generate_ics_download(rows, undecided_courses=["KP11-1"]))
    assert ics.count("(Gruppe offen)") == 2
    assert ics.count("TRANSP:TRANSPARENT") == 2 and "TRANSP:OPAQUE" not in ics
    decided = _unfold(generate_ics_download(rows[:1]))
    assert "Gruppe offen" not in decided and "TRANSP:OPAQUE" in decided


def test_uids_depend_on_the_group_not_on_the_input_order():
    rows = [
        make_module(modulname=f"KP11-1 Klinik - Gruppe {g}", kurs_nr="KP11-1", datum=date(2027, 5, 21)) for g in "ABC"
    ]

    def uid_by_group(selection):
        text = _unfold(generate_ics_download(selection))
        result = {}
        for block in text.split("BEGIN:VEVENT")[1:]:
            uid = next(l for l in block.splitlines() if l.startswith("UID:"))
            summary = next(l for l in block.splitlines() if l.startswith("SUMMARY:"))
            result[summary[-1]] = uid
        return result

    forward = uid_by_group(rows)
    assert uid_by_group(list(reversed(rows))) == forward  # order does not matter
    assert uid_by_group(rows[1:2])["B"] == forward["B"]  # deciding on group B keeps B's UID
    assert len(set(forward.values())) == 3


def test_ics_text_uses_real_umlauts():
    ics = _unfold(generate_ics_download([make_module(modulname="Kurs", pruefung_flag="Prüfung", datum=date(2027, 6, 1))]))
    for ascii_spelling in ("Pruefung", "Persoenlicher", "Gewaehr", "Ankuendigungen"):
        assert ascii_spelling not in ics
    assert "Prüfung" in ics and "Persönlicher" in ics


# --- calendar appearance: categories, colours, status (researched 2026-12) --------


def _events(ics_bytes):
    """The VEVENT blocks of an ICS payload as lists of unfolded content lines."""
    text = _unfold(ics_bytes)
    return [block.split("END:VEVENT")[0].splitlines() for block in text.split("BEGIN:VEVENT")[1:]]


def _prop(event, name):
    return next((line.split(":", 1)[1] for line in event if line.startswith(name + ":")), None)


def test_categories_are_readable_and_name_type_and_course():
    lesson = make_module(modulname="A1-1 Statistik", kurs_nr="A1-1", datum=date(2027, 3, 1))
    exam = make_module(modulname="A1-1 Statistik / Prüfung", kurs_nr="A1-1", datum=date(2027, 6, 1), ist_pruefung=True)
    by_exam = {_prop(e, "CATEGORIES").startswith("ZHAW Prüfung"): e for e in _events(generate_ics_download([lesson, exam]))}
    assert _prop(by_exam[False], "CATEGORIES") == "ZHAW Unterricht,A1-1"
    assert _prop(by_exam[True], "CATEGORIES") == "ZHAW Prüfung,A1-1"


def test_every_event_has_a_css3_colour_exams_are_red_and_courses_differ():
    from export import COURSE_COLOR_NAMES, EXAM_COLOR_NAME

    rows = [make_module(modulname=f"K{i} Kurs", kurs_nr=f"K{i}-1", datum=date(2027, 3, 1)) for i in (1, 2, 10)]
    rows.append(make_module(modulname="K1 Kurs / Prüfung", kurs_nr="K1-1", datum=date(2027, 6, 1), ist_pruefung=True))
    events = _events(generate_ics_download(rows))
    assert all(_prop(e, "COLOR") in COURSE_COLOR_NAMES + (EXAM_COLOR_NAME,) for e in events)
    exam_colours = {_prop(e, "COLOR") for e in events if _prop(e, "CATEGORIES").startswith("ZHAW Prüfung")}
    assert exam_colours == {EXAM_COLOR_NAME}
    lesson_colours = [_prop(e, "COLOR") for e in events if _prop(e, "CATEGORIES").startswith("ZHAW Unterricht")]
    assert len(set(lesson_colours)) == 3 and EXAM_COLOR_NAME not in lesson_colours


def test_course_colours_follow_the_natural_order_of_the_codes_not_the_input_order():
    from export import course_color_names

    rows = [make_module(modulname="Kurs", kurs_nr=code) for code in ("A11-10", "A11-2", "A11-1")]
    expected = course_color_names(rows)
    assert course_color_names(list(reversed(rows))) == expected
    assert expected["A11-1"] != expected["A11-2"] != expected["A11-10"]
    # natural order: A11-1 < A11-2 < A11-10 gets the first three palette colours in that order
    from export import COURSE_COLOR_NAMES

    assert [expected[c] for c in ("A11-1", "A11-2", "A11-10")] == list(COURSE_COLOR_NAMES[:3])


def test_unsure_events_are_tentative_and_certain_ones_confirmed():
    sure = make_module(modulname="Sicher", kurs_nr="S1-1", datum=date(2027, 3, 1))
    undated = make_module(modulname="Ohne Datum", kurs_nr="U1-1")
    open_group = make_module(modulname="G1-1 Kurs - Gruppe A", kurs_nr="G1-1", datum=date(2027, 3, 2))
    events = _events(generate_ics_download([sure, undated, open_group], undecided_courses=["G1-1"]))
    status = {_prop(e, "SUMMARY"): _prop(e, "STATUS") for e in events}
    assert status["Sicher"] == "CONFIRMED"
    assert status["⚠ Kein Datum: Ohne Datum"] == "TENTATIVE"
    assert status["G1-1 Kurs - Gruppe A (Gruppe offen)"] == "TENTATIVE"


def test_exam_with_several_slots_is_tentative():
    slots = [
        make_module(modulname="E1 Kurs / Prüfung", kurs_nr="E1-1", datum=date(2027, 6, d), ist_pruefung=True)
        for d in (21, 22)
    ]
    assert {_prop(e, "STATUS") for e in _events(generate_ics_download(slots))} == {"TENTATIVE"}


def test_calendar_carries_name_and_colour_hints_for_the_apps_that_read_them():
    text = _unfold(generate_ics_download([make_module(datum=date(2027, 3, 1))], calendar_name="Mein Plan"))
    header = text.split("BEGIN:VEVENT")[0]
    for line in ("NAME:Mein Plan", "X-WR-CALNAME:Mein Plan", "X-APPLE-CALENDAR-COLOR:#0064A6", "X-WR-CALCOLOR:#0064A6"):
        assert line in header


def test_outlook_reads_only_the_first_reminder_so_the_day_before_comes_first():
    exam = make_module(modulname="E Prüfung", datum=date(2027, 6, 1), ist_pruefung=True)
    text = _unfold(generate_ics_download([exam]))
    triggers = [line for line in text.splitlines() if line.startswith("TRIGGER:")]
    assert triggers == ["TRIGGER:-P1D", "TRIGGER:-PT2H"]
