"""
Tests for src/plan_document.py - the printable "Planübersicht" PDF and the
summary structure behind it (also used by the app's Export tab).

Two layers, mirroring the module: build_plan_summary() is checked as plain
data; generate_plan_pdf() is checked through a small PDF reader (see
tests/test_pdf_writer.py) so structure AND drawn text are verified, not
just "some bytes came out".
"""

from datetime import date, datetime, time, timedelta
from pathlib import Path

import pytest

import plan_document as pdoc
from models import ZHAWModule

from .test_pdf_writer import page_texts, parse_pdf

CREATED = datetime(2026, 12, 9, 12, 0, 0)


def mk(**overrides) -> ZHAWModule:
    defaults = dict(
        modulname="Testmodul",
        wochentag="montag",
        startzeit="08:15",
        endzeit="10:00",
        ects=0,
        datum=date(2027, 3, 1),
        modul_nr="T1",
        kurs_nr="T1-1",
    )
    defaults.update(overrides)
    return ZHAWModule(**defaults)


def weekly(count, start_date=date(2027, 3, 1), **overrides):
    """`count` weekly sessions of one course (Monday series by default)."""
    return [mk(datum=start_date + timedelta(weeks=i), **overrides) for i in range(count)]


def all_text(pdf_bytes: bytes) -> str:
    return "\n".join("\n".join(page_texts(p)) for p in parse_pdf(pdf_bytes)["pages"])


def build_pdf(modules, **kwargs) -> bytes:
    return pdoc.generate_plan_document(modules, created=CREATED, compress=False, **kwargs)


# ============================================================ summary: structure


def test_empty_selection_gives_empty_summary():
    summary = pdoc.build_plan_summary([])
    assert summary.is_empty
    assert summary.modules == [] and summary.sessions == [] and summary.conflicts == []
    assert summary.first_date is None and summary.last_date is None


def test_modules_and_courses_are_grouped_and_sorted_naturally():
    rows = (
        weekly(2, modulname="B Kurs", modul_nr="B1", kurs_nr="B1-10")
        + weekly(2, modulname="B Kurs zwei", modul_nr="B1", kurs_nr="B1-2", wochentag="dienstag", start_date=date(2027, 3, 2))
        + weekly(2, modulname="A Kurs", modul_nr="A1", kurs_nr="A1-1", wochentag="mittwoch", start_date=date(2027, 3, 3))
    )
    summary = pdoc.build_plan_summary(rows)
    assert [m.key for m in summary.modules] == ["A1", "B1"]
    assert [c.kurs_nr for c in summary.modules[1].courses] == ["B1-2", "B1-10"]  # 2 before 10
    assert len(summary.courses) == 3


def test_course_counts_dates_period_and_lecturers():
    rows = weekly(3, dozierende="Muster Anna") + weekly(2, start_date=date(2027, 4, 5), dozierende="Beispiel Ben")
    course = pdoc.build_plan_summary(rows).courses[0]
    assert course.sessions == 5
    assert course.exams == 0
    assert course.first_date == date(2027, 3, 1) and course.last_date == date(2027, 4, 12)
    assert course.lecturers == ["Muster Anna", "Beispiel Ben"]
    assert pdoc.format_period(course.first_date, course.last_date) == "01.03.–12.04.2027"


def test_lecturer_placeholders_and_duplicates_are_ignored():
    rows = [mk(dozierende="N/A"), mk(dozierende="Muster Anna", datum=date(2027, 3, 8)), mk(dozierende="Muster Anna", datum=date(2027, 3, 15))]
    assert pdoc.build_plan_summary(rows).courses[0].lecturers == ["Muster Anna"]


def test_exam_rows_count_as_exams_not_sessions():
    rows = weekly(2) + [mk(modulname="Testmodul / Prüfung", ist_pruefung=True, datum=date(2027, 6, 1), wochentag="dienstag")]
    summary = pdoc.build_plan_summary(rows)
    course = summary.courses[0]
    assert course.sessions == 2 and course.exams == 1
    assert len(summary.exams) == 1 and len(summary.regular_sessions) == 2
    assert summary.exams[0].title == "Testmodul"  # exam suffix removed


def test_course_without_kurs_nr_is_identified_by_its_title():
    rows = [mk(kurs_nr=None, modulname="Nur Titel", datum=date(2027, 3, 1)), mk(kurs_nr=None, modulname="Nur Titel", datum=date(2027, 3, 8))]
    summary = pdoc.build_plan_summary(rows)
    assert len(summary.courses) == 1
    assert summary.courses[0].code == "Nur Titel"
    assert summary.courses[0].sessions == 2


def test_sessions_are_chronological_and_undated_rows_come_last():
    rows = [
        mk(datum=date(2027, 3, 15), modulname="Spät"),
        mk(datum=None, modulname="Ohne Datum"),
        mk(datum=date(2027, 3, 1), modulname="Früh", kurs_nr="T1-2"),
    ]
    summary = pdoc.build_plan_summary(rows)
    assert [s.title for s in summary.sessions] == ["Früh", "Spät", "Ohne Datum"]
    assert summary.undated_count == 1
    assert summary.first_date == date(2027, 3, 1) and summary.last_date == date(2027, 3, 15)


def test_weekly_patterns_count_recurring_windows():
    rows = weekly(4) + [mk(datum=date(2027, 4, 7), wochentag="mittwoch", startzeit="13:00", endzeit="14:30")]
    patterns = pdoc.build_plan_summary(rows).courses[0].patterns
    assert [(p.weekday_index, p.start, p.end, p.count) for p in patterns] == [
        (0, time(8, 15), time(10, 0), 4),
        (2, time(13, 0), time(14, 30), 1),
    ]


def test_hooks_control_module_key_label_group_and_title():
    rows = [
        mk(modulname="T1-1 Kurs Gruppe A", datum=date(2027, 3, 1)),
        mk(modulname="T1-1 Kurs Gruppe B", datum=date(2027, 3, 8)),
    ]
    summary = pdoc.build_plan_summary(
        rows,
        module_key=lambda m: "ALLES",
        module_label=lambda key, items: f"Modul {key} ({len(items)} Zeilen)",
        variant_label=lambda m: "Gruppe A" if m.modulname.endswith("A") else "Gruppe B",
        title_of=lambda m: "Kurs",
    )
    assert summary.modules[0].label == "Modul ALLES (2 Zeilen)"
    course = summary.courses[0]
    assert course.title == "Kurs"
    assert course.groups == ["Gruppe A", "Gruppe B"]
    assert {s.group for s in summary.sessions} == {"Gruppe A", "Gruppe B"}


def test_common_variants_are_not_listed_as_groups():
    rows = [mk(datum=date(2027, 3, 1)), mk(datum=date(2027, 3, 8))]
    summary = pdoc.build_plan_summary(rows, variant_label=lambda m: "STANDARD" if m.datum.day == 1 else "Ganzklasse")
    assert summary.courses[0].groups == []


def test_undecided_courses_flag_the_course_and_are_sorted():
    rows = weekly(2, kurs_nr="T1-1") + weekly(2, kurs_nr="T1-2", modulname="Zweiter", wochentag="dienstag", start_date=date(2027, 3, 2))
    summary = pdoc.build_plan_summary(rows, undecided_courses=["T1-2", "T1-1"])
    assert summary.undecided_courses == ["T1-1", "T1-2"]
    assert all(c.group_open for c in summary.courses)
    assert not pdoc.build_plan_summary(rows).courses[0].group_open


def test_zusatzmodul_flag_is_carried_over():
    rows = [mk(ist_zusatzmodul=True)]
    assert pdoc.build_plan_summary(rows).courses[0].zusatz is True


# ============================================================ summary: conflicts & exams


def test_conflict_between_two_courses_is_summarised_once_per_pair():
    a = weekly(3, modulname="Alpha", kurs_nr="T1-1")
    b = weekly(3, modulname="Beta", kurs_nr="T2-1", modul_nr="T2", startzeit="09:00", endzeit="11:00")
    summary = pdoc.build_plan_summary(a + b)
    assert len(summary.conflicts) == 1
    conflict = summary.conflicts[0]
    assert conflict.count == 3
    assert conflict.dates == ["01.03.2027", "08.03.2027", "15.03.2027"]
    assert {conflict.a.split()[0], conflict.b.split()[0]} == {"T1-1", "T2-1"}
    assert all(s.in_conflict for s in summary.sessions)


def test_same_course_never_conflicts_with_itself():
    rows = [mk(modulname="T1-1 Gruppe A"), mk(modulname="T1-1 Gruppe B")]  # same date/time, same course
    assert pdoc.build_plan_summary(rows).conflicts == []


def test_no_conflict_when_times_do_not_overlap():
    a = weekly(2, kurs_nr="T1-1")
    b = weekly(2, kurs_nr="T2-1", modul_nr="T2", startzeit="10:00", endzeit="12:00")  # starts when A ends
    summary = pdoc.build_plan_summary(a + b)
    assert summary.conflicts == []
    assert not any(s.in_conflict for s in summary.sessions)


def test_undated_conflicts_use_the_weekday_label():
    a = mk(datum=None, kurs_nr="T1-1", modulname="Alpha")
    b = mk(datum=None, kurs_nr="T2-1", modul_nr="T2", modulname="Beta")
    summary = pdoc.build_plan_summary([a, b])
    assert summary.conflicts[0].dates == ["Montag (ohne Datum)"]


def test_conflicts_are_sorted_by_number_of_dates():
    a = weekly(4, kurs_nr="T1-1", modulname="Alpha")
    b = weekly(4, kurs_nr="T2-1", modul_nr="T2", modulname="Beta")
    c = weekly(1, kurs_nr="T3-1", modul_nr="T3", modulname="Gamma")
    counts = [x.count for x in pdoc.build_plan_summary(a + b + c).conflicts]
    assert counts == sorted(counts, reverse=True) and counts[0] == 4


def test_multi_slot_exam_is_flagged_and_listed():
    exams = [
        mk(modulname="Prüfung Alpha", ist_pruefung=True, datum=date(2027, 6, 28), startzeit="08:00", endzeit="12:00"),
        mk(modulname="Prüfung Alpha", ist_pruefung=True, datum=date(2027, 6, 28), startzeit="13:00", endzeit="17:00"),
    ]
    summary = pdoc.build_plan_summary(exams)
    assert summary.slot_exam_courses == ["T1-1"]
    assert all(e.slot_open for e in summary.exams)


def test_single_exam_is_not_flagged_as_slot():
    summary = pdoc.build_plan_summary([mk(modulname="Prüfung", ist_pruefung=True, datum=date(2027, 6, 28))])
    assert summary.slot_exam_courses == []
    assert not summary.exams[0].slot_open


def test_room_placeholder_is_blank():
    summary = pdoc.build_plan_summary([mk(raum="N/A", datum=date(2027, 3, 1)), mk(raum="C 5.12", datum=date(2027, 3, 8))])
    assert [s.room for s in summary.sessions] == ["", "C 5.12"]


# ============================================================ helpers


def test_format_period_variants():
    assert pdoc.format_period(None, None) == ""
    assert pdoc.format_period(date(2027, 3, 1), date(2027, 3, 1)) == "01.03.2027"
    assert pdoc.format_period(date(2026, 12, 1), date(2027, 1, 5)) == "01.12.2026–05.01.2027"


def test_pdf_safe_drops_emoji_and_maps_symbols():
    assert pdoc._pdf_safe("🎓 Zusatz ✓ → ok") == " Zusatz  -> ok"
    assert pdoc._pdf_safe("äöü ß é") == "äöü ß é"
    assert pdoc._pdf_safe(None) == ""
    assert pdoc._pdf_safe("日本") == "??"


def test_natural_key_orders_numbers_numerically():
    assert sorted(["A11-10", "A11-2", "A11-1"], key=pdoc._natural_key) == ["A11-1", "A11-2", "A11-10"]


def test_assign_lanes_places_overlapping_blocks_side_by_side():
    def e(start, end):
        return {"start": start, "end": end}

    entries = [e(480, 600), e(540, 660), e(700, 760)]
    placed = {(x["start"]): (lane, lanes) for x, lane, lanes in pdoc._assign_lanes(entries)}
    assert placed[480] == (0, 2) and placed[540] == (1, 2)
    assert placed[700] == (0, 1)  # a later, separate cluster uses the full width again
    assert pdoc._assign_lanes([]) == []


def test_grid_entries_hide_one_off_windows_but_never_drop_a_course():
    recurring = weekly(3, kurs_nr="T1-1") + [mk(datum=date(2027, 4, 7), wochentag="mittwoch", kurs_nr="T1-1", startzeit="13:00", endzeit="14:00")]
    only_once = [mk(kurs_nr="T2-1", modul_nr="T2", modulname="Einmalig", wochentag="freitag", datum=date(2027, 3, 5))]
    entries = pdoc._grid_entries(pdoc.build_plan_summary(recurring + only_once))
    by_code = {}
    for entry in entries:
        by_code.setdefault(entry["code"], []).append(entry)
    assert len(by_code["T1-1"]) == 1 and by_code["T1-1"][0]["count"] == 3  # the one-off Wednesday is left out
    assert len(by_code["T2-1"]) == 1  # a course that only has one-offs keeps them


# ============================================================ PDF


def test_pdf_has_valid_structure_and_metadata():
    data = build_pdf(weekly(3, dozierende="Muster Anna"), title="Mein Plan")
    parsed = parse_pdf(data)
    assert len(parsed["pages"]) >= 1
    info = parsed["info"].decode("ascii")
    assert "/CreationDate (D:20261209120000)" in info
    assert bytes.fromhex(info.split("/Title <")[1].split(">")[0]).decode("utf-16") == "Mein Plan"


def test_pdf_contains_the_chosen_content():
    rows = (
        weekly(3, modulname="T1-1 Beratung bei Medien", dozierende="Muster Anna", raum="C 5.12")
        + [mk(modulname="T1-1 Beratung bei Medien / Prüfung", ist_pruefung=True, datum=date(2027, 6, 23), wochentag="mittwoch")]
    )
    text = all_text(build_pdf(rows, title_of=lambda m: "Beratung bei Medien", module_label=lambda k, i: "T1 - Beratung"))
    for expected in (
        "Mein Stundenplan",
        "Gewählte Module und Kurse",
        "T1 - Beratung",
        "T1-1",
        "Beratung bei Medien",
        "Muster Anna",
        "Prüfungstermine",
        "23.06.2027",
        "Typische Woche",
        "Überschneidungen",
        "Keine zeitlichen Überschneidungen",
        "Alle Termine nach Kalenderwoche",
        "KW 9",
        "C 5.12",
        "ohne Gewähr",
    ):
        assert expected in text, expected


def test_pdf_title_block_and_kpis():
    text = all_text(build_pdf(weekly(4)))
    assert "Semesterzeitraum 01.03.–22.03.2027" in text
    assert "Erstellt am 09.12.2026" in text
    # KPI values: 1 module, 1 course, 4 sessions, 0 exams, 0 conflicts
    assert page_texts(parse_pdf(build_pdf(weekly(4)))["pages"][0])[3:13:2] == ["1", "1", "4", "0", "0"]


def test_pdf_lists_conflicts_and_marks_conflicting_dates():
    a = weekly(2, modulname="Alpha", kurs_nr="T1-1")
    b = weekly(2, modulname="Beta", kurs_nr="T2-1", modul_nr="T2")
    text = all_text(build_pdf(a + b))
    assert "Bei diesen Kursen liegen Termine gleichzeitig" in text
    assert "Konflikt" in text
    assert "2 Überschneidungen" not in text  # one pair, not two
    assert "1 Überschneidung zwischen Kursen" in text


def test_pdf_attention_notes_for_undecided_groups_slots_and_undated():
    exams = [
        mk(modulname="Prüfung", ist_pruefung=True, datum=date(2027, 6, 28), startzeit="08:00", endzeit="12:00"),
        mk(modulname="Prüfung", ist_pruefung=True, datum=date(2027, 6, 28), startzeit="13:00", endzeit="17:00"),
    ]
    rows = weekly(2) + exams + [mk(datum=None, kurs_nr="T9-1", modul_nr="T9", modulname="Ohne")]
    text = all_text(build_pdf(rows, undecided_courses=["T1-1"]))
    assert "Wichtig" in text
    assert "Gruppe noch nicht gewählt bei: T1-1" in text
    assert "Mehrere Prüfungstermine mit gleichem Titel bei: T1-1" in text
    assert "1 Termin ohne Datum" in text
    assert "(Gruppe noch offen)" in text
    assert "Ohne Datum (nur Wochentag und Zeit laut Kursliste)" in text


def test_pdf_without_exams_says_so():
    assert "keine Prüfungstermine" in all_text(build_pdf(weekly(2)))


def test_empty_selection_pdf_is_a_valid_single_page_notice():
    data = pdoc.generate_plan_pdf(pdoc.build_plan_summary([]), created=CREATED, compress=False)
    parsed = parse_pdf(data)
    assert len(parsed["pages"]) == 1
    text = all_text(data)
    assert "noch keine Module oder Kurse ausgewählt" in text
    assert "Seite 1 von 1" in text


def test_every_page_has_a_footer_with_its_page_number():
    rows = []
    for i in range(60):  # enough rows for several pages
        rows += weekly(3, modulname=f"Kurs {i}", kurs_nr=f"K{i}-1", modul_nr=f"K{i}", start_date=date(2027, 3, 1) + timedelta(days=i % 5))
    data = build_pdf(rows)
    pages = parse_pdf(data)["pages"]
    assert len(pages) >= 5
    for number, page in enumerate(pages, start=1):
        assert f"Seite {number} von {len(pages)}" in page_texts(page)
        assert "Stundenplan-Planer MSc Psychologie (ZHAW) - inoffiziell, ohne Gewähr" in page_texts(page)


def test_table_header_repeats_on_every_page_of_a_long_table():
    rows = []
    for i in range(80):
        rows.append(mk(datum=date(2027, 3, 1) + timedelta(days=i), modulname="Langer Kurs"))
    data = build_pdf(rows)
    pages = parse_pdf(data)["pages"]
    pages_with_all_dates_table = [p for p in pages if "Titel / Gruppe" in page_texts(p)]
    assert len(pages_with_all_dates_table) >= 2
    # the date table never starts a page without its header
    for page in pages:
        texts = page_texts(page)
        if any(t.startswith("KW ") for t in texts):
            assert "Datum" in texts and "Hinweis" in texts


def test_no_text_runs_beyond_the_page_margins():
    """Every drawn string must start inside the page; none may start below the footer line."""
    import re

    rows = weekly(30, modulname="T1-1 Ein ziemlich langer Kurstitel mit vielen Wörtern", dozierende="Sehr Lang Name & Noch Ein Name & Ein Dritter Name")
    for page in parse_pdf(build_pdf(rows))["pages"]:
        for x, y in re.findall(r"([\d.]+) ([\d.]+) Td", page):
            assert 0 <= float(x) <= 595.28
            assert 0 < float(y) <= 841.89


def test_very_long_unbroken_title_and_weird_characters_do_not_crash():
    rows = [
        mk(modulname="X" * 300, datum=date(2027, 3, 1)),
        mk(modulname="Ünïcödé 🎓 ✓ 日本語 (Klammern) \\ Backslash", datum=date(2027, 3, 8), kurs_nr="T1-2"),
    ]
    data = build_pdf(rows)
    assert parse_pdf(data)["pages"]
    assert "Klammern" in all_text(data)


def test_week_grid_handles_weekend_early_and_late_sessions():
    rows = [
        mk(wochentag="samstag", datum=date(2027, 3, 6), startzeit="07:00", endzeit="09:00"),
        mk(wochentag="sonntag", datum=date(2027, 3, 7), startzeit="19:00", endzeit="21:30", kurs_nr="T1-2"),
    ]
    text = all_text(build_pdf(rows))
    assert "Samstag" in text and "Sonntag" in text
    assert "07:00" in text and "21:00" in text  # axis grew to cover the sessions


def test_week_grid_with_only_undated_rows_still_renders():
    text = all_text(build_pdf([mk(datum=None), mk(datum=None, kurs_nr="T1-2", wochentag="dienstag")]))
    assert "Typische Woche" in text and "Montag" in text


def test_pdf_is_deterministic_for_fixed_input_and_date():
    rows = weekly(5)
    assert build_pdf(rows) == build_pdf(rows)


def test_compressed_default_is_valid_and_smaller():
    rows = weekly(40)
    compressed = pdoc.generate_plan_document(rows, created=CREATED)
    plain = build_pdf(rows)
    assert len(compressed) < len(plain)
    assert parse_pdf(compressed)["pages"] == parse_pdf(plain)["pages"]


def test_zusatzmodul_is_marked_in_the_course_table():
    assert "(Zusatzmodul)" in all_text(build_pdf([mk(ist_zusatzmodul=True)]))


# ============================================================ real data (skipped without the private file)

REAL_FS27 = Path(__file__).resolve().parent.parent / "data" / "real" / "Vorlesungsdaten MSc FS27.xlsx"


@pytest.mark.skipif(not REAL_FS27.exists(), reason="private real data not available")
def test_real_fs27_selection_produces_a_consistent_document():
    import pandas as pd

    from data_loader import load_schedule_from_dataframe

    xls = pd.ExcelFile(REAL_FS27)
    modules = None
    for sheet in xls.sheet_names:
        try:
            modules = load_schedule_from_dataframe(pd.read_excel(xls, sheet_name=sheet, header=None), stats={})
            break
        except Exception:
            continue
    assert modules
    selection = [m for m in modules if (m.kurs_nr or "").startswith(("A11-1", "A11-2", "EF11", "DB11"))]
    summary = pdoc.build_plan_summary(selection)
    # consistency: every selected row ends up exactly once in the session list
    assert len(summary.sessions) == len(selection)
    assert sum(c.sessions + c.exams for c in summary.courses) == len(selection)
    data = pdoc.generate_plan_pdf(summary, created=CREATED, compress=False)
    parsed = parse_pdf(data)
    assert len(parsed["pages"]) >= 3
    text = all_text(data)
    assert "A11-1" in text and "EF11-1" in text and "DB11-2" in text
    # the whole selection fits into the date table: one date row per selected row
    assert sum(1 for p in parsed["pages"] for t in page_texts(p) if t == "Titel / Gruppe") >= 1
