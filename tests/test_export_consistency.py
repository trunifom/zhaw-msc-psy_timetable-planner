"""
Excel, calendar (ICS) and PDF plan overview must tell the same story about
the same selection (2026-12 export review). The three are built by different
code paths, so drift between them is easy to introduce and hard to notice:
a student would see "22 Termine" in one place and a different number in the
next. Every module group of the fictional catalogues (and, when present, of
the real lists in data/real/) is exported all three ways and compared.
"""

from pathlib import Path

import pandas as pd
import pytest

import plan_document as pdoc
from course_logic import _module_group_key
from data_loader import load_schedule_from_dataframe
from export import generate_excel_download, generate_ics_download, prepare_timetable_for_export
from scheduler import find_time_conflicts

from .test_plan_document import all_text

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures"
CATALOGUES = sorted(FIXTURES.glob("vorlesungsverzeichnis_*_vollstaendig_fiktiv.xlsx")) + [
    FIXTURES / "vorlesungsverzeichnis_fiktiv.xlsx"
]
REAL = sorted((ROOT / "data" / "real").glob("*.xlsx"))  # git-ignored; absent on CI


def _load(path: Path):
    xls = pd.ExcelFile(path)
    for sheet in xls.sheet_names:
        try:
            return load_schedule_from_dataframe(pd.read_excel(xls, sheet_name=sheet, header=None))
        except Exception:
            continue
    pytest.skip(f"no readable sheet in {path.name}")


def _selections(path: Path):
    """Every module of a catalogue, selected as a whole (as the 'all courses' default does)."""
    groups: dict[str, list] = {}
    for module in _load(path):
        groups.setdefault(_module_group_key(module), []).append(module)
    return groups


def _ics_events(selection) -> list[str]:
    ics = generate_ics_download(selection, fallback_date=None).decode("utf-8")
    return [block for block in ics.split("BEGIN:VEVENT")[1:]]


def _check(selection):
    events = _ics_events(selection)
    frame = prepare_timetable_for_export(selection)
    summary = pdoc.build_plan_summary(selection, module_key=_module_group_key)

    # every selected row is one calendar entry and one Excel row, nothing silently dropped
    assert len(events) == len(selection)
    assert len(frame) == len(selection)

    # the plan overview folds identical exam rows into one entry; counted back, it is the same selection
    assert len(summary.sessions) + sum(s.merged - 1 for s in summary.sessions) == len(selection)

    # undated rows: same number everywhere
    undated = sum(1 for m in selection if not m.datum)
    assert summary.undated_count == undated
    assert int(frame["Datum"].isna().sum()) == undated
    assert sum(1 for e in events if "DTSTART;VALUE=DATE:" in e) == undated

    # dated exams get two reminders in the calendar, no other entry does
    dated_exams = sum(1 for m in selection if m.ist_pruefung and m.datum)
    assert sum(e.count("BEGIN:VALARM") for e in events) == 2 * dated_exams

    # every course shows up in the PDF text
    text = " ".join(all_text(pdoc.generate_plan_document(selection, module_key=_module_group_key, compress=False)).split())
    for code in {m.kurs_nr for m in selection if m.kurs_nr}:
        assert code in text, f"{code} missing in the PDF"

    # the plan overview reports the same clashing course pairs as the conflict search
    # (the PDF labels a course "CODE Title"; courses without a code are identified by title and skipped here)
    codes = {m.kurs_nr for m in selection if m.kurs_nr}
    expected = {
        frozenset((a.kurs_nr, b.kurs_nr))
        for a, b in find_time_conflicts(selection)
        if a.kurs_nr and b.kurs_nr and a.kurs_nr != b.kurs_nr
    }
    reported = {
        frozenset((c.a.split()[0], c.b.split()[0]))
        for c in summary.conflicts
        if c.a.split()[0] in codes and c.b.split()[0] in codes
    }
    assert reported == expected


@pytest.mark.parametrize("path", CATALOGUES, ids=lambda p: p.name)
def test_every_module_of_the_fictional_catalogues_exports_consistently(path):
    selections = _selections(path)
    assert selections
    for key, selection in selections.items():
        try:
            _check(selection)
        except AssertionError as exc:  # name the module so a failure is actionable
            raise AssertionError(f"{path.name} / {key}: {exc}") from exc


@pytest.mark.skipif(not REAL, reason="no real course lists in data/real/")
@pytest.mark.parametrize("path", REAL, ids=lambda p: p.name)
def test_every_module_of_the_real_lists_exports_consistently(path):
    for key, selection in _selections(path).items():
        try:
            _check(selection)
        except AssertionError as exc:
            raise AssertionError(f"{path.name} / {key}: {exc}") from exc


def test_whole_catalogue_in_one_selection_stays_consistent_and_within_the_size_limit():
    """The worst case a student could export: everything at once."""
    selection = _load(FIXTURES / "vorlesungsverzeichnis_bsc_vollstaendig_fiktiv.xlsx")
    assert len(_ics_events(selection)) == len(selection)
    assert len(prepare_timetable_for_export(selection)) == len(selection)
    assert len(generate_excel_download(prepare_timetable_for_export(selection))) < 10 * 1024 * 1024


# ================================================== hostile text in every format

NASTY_TEXTS = [
    "=HYPERLINK(\"http://evil.example\",\"x\")",
    "+cmd|' /C calc'!A0",
    "@SUM(1+1)",
    "Zeile1\r\nBEGIN:VEVENT\r\nSUMMARY:Eingeschleust",
    "Klammer ) ( und \ Backslash \) (",
    "Tab\tund Nullbyte\x00 und Steuerzeichen\x07\x1b",
    "Umlaute äöüÄÖÜ éèà ß – „Anführung“ … ✓",
    "RTL \u202eevil\u202c und Zeilentrenner\u2028 und \u2029",
    "Emoji 🎓⚠️ ausserhalb des Basisalphabets 𝔘𝔫𝔦𝔠𝔬𝔡𝔢",
    "x" * 290,
]


def _hostile_selection():
    from datetime import date

    from models import ZHAWModule

    rows = []
    for i, text in enumerate(NASTY_TEXTS):
        rows.append(
            ZHAWModule(
                modulname=text[:300] or "leer",
                datum=date(2027, 3, 1 + i),
                modul_nr=f"H{i}",
                kurs_nr=f"H{i}-1",
                wochentag=["montag", "dienstag", "mittwoch", "donnerstag", "freitag"][i % 5],
                startzeit="08:15",
                endzeit="10:00",
                ects=3,
                dozierende=text[:200],
                raum=text[:50],
            )
        )
    return rows


CRLF = chr(13) + chr(10)


def _unfold(ics: str) -> list[str]:
    lines: list[str] = []
    for raw in ics.split("\r\n"):
        if raw.startswith((" ", "\t")) and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    return lines


def test_hostile_text_stays_data_in_the_calendar_file():
    rows = _hostile_selection()
    raw = generate_ics_download(rows, fallback_date=None)
    ics = raw.decode("utf-8")
    assert "\n" not in ics.replace("\r\n", "")  # only proper CRLF line ends
    assert max(len(line.encode("utf-8")) for line in ics.split("\r\n")) <= 75  # folded per RFC 5545
    lines = _unfold(ics)
    assert lines.count("BEGIN:VEVENT") == len(rows) == lines.count("END:VEVENT")
    assert lines.count("BEGIN:VCALENDAR") == 1 and lines.count("END:VCALENDAR") == 1
    assert not any(line.startswith("SUMMARY:Eingeschleust") for line in lines)  # injected line break stayed text
    assert not any(ch in ics for ch in "\x00\x07\x1b\u2028\u2029")


def test_hostile_text_is_never_a_formula_in_the_excel_file():
    from io import BytesIO

    import openpyxl

    rows = _hostile_selection()
    data = generate_excel_download(prepare_timetable_for_export(rows))
    book = openpyxl.load_workbook(BytesIO(data))
    for sheet in book.worksheets:
        for row in sheet.iter_rows():
            for cell in row:
                assert cell.data_type != "f", f"{sheet.title}!{cell.coordinate}: {cell.value!r}"
                if isinstance(cell.value, str):
                    assert not any(ch in cell.value for ch in "\x00\x07\x1b")
    assert book.worksheets[0].max_row == len(rows) + 1  # header + one row each


def test_hostile_text_gives_a_valid_pdf_with_every_course():
    rows = _hostile_selection()
    pdf_bytes = pdoc.generate_plan_document(rows, compress=False)
    text = " ".join(all_text(pdf_bytes).split())
    for row in rows:
        assert row.kurs_nr in text
    assert "\x00" not in text


# ================================================== time zone conversion

def test_zurich_to_utc_matches_the_iana_database_for_every_teaching_slot():
    """
    The calendar file carries UTC times, converted by a hand-written DST rule
    (no tzdata needed on the server). A wrong hour here shifts every lesson in
    the student's Outlook, so the rule is checked against the IANA database
    for each quarter hour from 06:00 to 23:00 on every day of 2025-2030,
    including all spring/autumn switch days.
    """
    from datetime import datetime, time, timedelta, timezone

    try:
        from zoneinfo import ZoneInfo

        zurich = ZoneInfo("Europe/Zurich")
    except Exception:  # no tzdata on this machine
        pytest.skip("IANA time zone data not available")

    from export import _zurich_to_utc

    day = datetime(2025, 1, 1)
    checked = 0
    while day.year < 2031:
        for minutes in range(6 * 60, 23 * 60 + 1, 15):
            local = day + timedelta(minutes=minutes)
            expected = local.replace(tzinfo=zurich).astimezone(timezone.utc).replace(tzinfo=None)
            assert _zurich_to_utc(local) == expected, local
            checked += 1
        day += timedelta(days=1)
    assert checked > 100_000


# ================================================== calendar file structure (RFC 5545 / Outlook)

def _parse_ics(selection, **kwargs):
    """The calendar file as (calendar-level lines, [event as {NAME: value}, alarms as nested dicts])."""
    raw = generate_ics_download(selection, **kwargs).decode("utf-8")
    assert raw.endswith(CRLF)
    lines = _unfold(raw)[:-1]  # drop the empty piece after the final CRLF
    header, events, current, alarm = [], [], None, None
    for line in lines:
        name, _, value = line.partition(":")
        key = name.split(";")[0]
        if line == "BEGIN:VEVENT":
            current = {"_alarms": [], "_raw": {}}
        elif line == "END:VEVENT":
            events.append(current)
            current = None
        elif line == "BEGIN:VALARM":
            alarm = {}
        elif line == "END:VALARM":
            current["_alarms"].append(alarm)
            alarm = None
        elif alarm is not None:
            alarm[key] = value
        elif current is not None:
            current[key] = value
            current["_raw"][key] = line
        else:
            header.append(line)
    return header, events


def _check_ics_structure(selection):
    from datetime import datetime, timedelta

    header, events = _parse_ics(selection, fallback_date=None)
    assert header[0] == "BEGIN:VCALENDAR" and header[-1] == "END:VCALENDAR"
    assert "VERSION:2.0" in header and any(h.startswith("PRODID:") for h in header)

    uids = [e["UID"] for e in events]
    assert len(set(uids)) == len(uids), "UIDs must be unique, or Outlook merges entries"
    for event in events:
        for required in ("UID", "DTSTAMP", "DTSTART", "SUMMARY"):
            assert event.get(required), f"{required} missing in {event.get('SUMMARY')!r}"
        start_line = event["_raw"]["DTSTART"]
        if "VALUE=DATE" in start_line:  # all-day placeholder for a row without date
            assert event["_raw"]["DTEND"].startswith("DTEND;VALUE=DATE:")
            begin = datetime.strptime(event["DTSTART"], "%Y%m%d")
            assert datetime.strptime(event["DTEND"], "%Y%m%d") == begin + timedelta(days=1)  # exclusive end
        else:
            assert event["DTSTART"].endswith("Z") and event["DTEND"].endswith("Z")  # UTC, no TZID needed
            begin = datetime.strptime(event["DTSTART"], "%Y%m%dT%H%M%SZ")
            end = datetime.strptime(event["DTEND"], "%Y%m%dT%H%M%SZ")
            assert end > begin
            assert end - begin <= timedelta(hours=14)  # a lesson, not a data error
        for alarm in event["_alarms"]:  # Outlook rejects DISPLAY alarms without DESCRIPTION
            assert alarm.get("ACTION") == "DISPLAY" and alarm.get("TRIGGER") and alarm.get("DESCRIPTION")


@pytest.mark.parametrize("path", CATALOGUES, ids=lambda p: p.name)
def test_calendar_file_is_structurally_valid_for_every_module(path):
    for key, selection in _selections(path).items():
        try:
            _check_ics_structure(selection)
        except AssertionError as exc:
            raise AssertionError(f"{path.name} / {key}: {exc}") from exc


def test_all_day_placeholders_use_the_fallback_date_and_stay_valid():
    from datetime import date

    rows = [m for m in _load(FIXTURES / "vorlesungsverzeichnis_fiktiv.xlsx")][:5]
    undated = [m.model_copy(update={"datum": None}) for m in rows]
    header, events = _parse_ics(undated, fallback_date=date(2027, 2, 15))
    assert len(events) == len(undated)
    assert all(e["DTSTART"] == "20270215" and "VALUE=DATE" in e["_raw"]["DTSTART"] for e in events)
    assert all(e["TRANSP"] == "TRANSPARENT" for e in events)  # must not block the calendar day
    assert len({e["UID"] for e in events}) == len(events)
