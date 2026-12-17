"""
End-to-end walk through the whole app with real course lists (2026-12-17).

Why: the server crash of 2026-12-17 (pyarrow ImportError in the half-day
table of step 2a) was only visible once a student actually opened that
table with a real file. The existing tests drive the guided planning with
small synthetic modules, so this file runs every step a student takes -
upload, absences (weekdays, half days, period, single dates), all three
selection modes, every course and group choice, filters, the four result
tabs, export and the language switch - with every course list available:

- by default only the small fictional list (a few minutes),
- with E2E_ALL=1 the three fictional catalogues in tests/fixtures/ and
  every real list in data/real/ (git-ignored; about an hour).

It found two bugs on its first runs: the Excel export failed with pandas 3
as soon as one cell was empty, and changing a blocked half day twice in a
row dropped the second change.

The upload is NOT stubbed out here: the AppTest script replaces only the
file-uploader widget and hands the file bytes to the real
`upload_section.handle_file_upload`, so parsing, sheet detection and the
session reset run exactly as on the server.
"""

from __future__ import annotations

import io
import os
import zipfile
from datetime import date, timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import absence
import app
from course_logic import _module_group_key, _semester_date_bounds
from export import generate_excel_download, generate_ics_download, prepare_timetable_for_export
from ui_text import c

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
FIXTURES = ROOT / "tests" / "fixtures"
FICTIONAL = [
    FIXTURES / "vorlesungsverzeichnis_msc_vollstaendig_fiktiv.xlsx",
    FIXTURES / "vorlesungsverzeichnis_bsc_vollstaendig_fiktiv.xlsx",
    FIXTURES / "vorlesungsverzeichnis_fiktiv.xlsx",
]
SMALL = FIXTURES / "vorlesungsverzeichnis_fiktiv.xlsx"

# The full matrix (3 fictional + every real list) takes about an hour, so a
# normal `pytest` runs it with the small fictional list only (a few minutes).
# Set E2E_ALL=1 for the whole walk, e.g. before a release or when a new
# semester's lists arrive:  E2E_ALL=1 python -m pytest tests/test_real_data_end_to_end.py
FULL = os.environ.get("E2E_ALL") == "1"
REAL = sorted((ROOT / "data" / "real").glob("*.xlsx")) if FULL else []  # git-ignored; absent on CI
ALL_FILES = FICTIONAL + REAL if FULL else [SMALL]
REAL_MSC = [p for p in REAL if "MSc" in p.name]
REAL_BSC = [p for p in REAL if "BSc" in p.name]

# The uploader is replaced by a function that feeds the given files once
# through the real upload handler, as if the student had dropped them in.
SCRIPT = """
import sys
sys.path.insert(0, r"{src}")
from pathlib import Path
import streamlit as st
import app, upload_section

class _Upload:
    def __init__(self, path):
        self.name = Path(path).name
        self._data = Path(path).read_bytes()
        self.file_id = "e2e-" + self.name
    def getvalue(self):
        return self._data

def _upload():
    wanted = st.session_state.get("_e2e_files") or {{}}
    for slot, path in wanted.items():
        done_key = "_e2e_done_" + slot + "_" + str(path)
        if not st.session_state.get(done_key):
            st.session_state[done_key] = True
            upload_section.handle_file_upload(_Upload(path), ist_zusatzmodul=(slot == "zusatz"))

app._render_upload_section = _upload
app.main()
"""


def _ids(path: Path) -> str:
    return path.name.replace(" ", "_")


def start(main: Path, zusatz: Path | None = None) -> AppTest:
    at = AppTest.from_string(SCRIPT.format(src=SRC), default_timeout=600)
    files = {"main": str(main)}
    if zusatz is not None:
        files["zusatz"] = str(zusatz)
    at.session_state["_e2e_files"] = files
    at.run()
    return ok(at)


def ok(at: AppTest) -> AppTest:
    """No exception, and no red box other than the (intended) time-conflict notices."""
    assert not at.exception, [e.value for e in at.exception]
    conflict_words = ("Konflikt", "überschneiden", "conflict", "overlap", "conflit", "chevauch")
    errors = [str(e.value) for e in at.error if not any(w in str(e.value) for w in conflict_words)]
    assert not errors, errors
    return at


def rerun(at: AppTest) -> AppTest:
    at.run()
    return ok(at)


def modules(at: AppTest) -> list:
    return list(at.session_state["processed_modules"])


def selected(at: AppTest) -> list:
    return list(at.session_state["selected_modules"])


def module_keys(at: AppTest) -> list[str]:
    return sorted({_module_group_key(m) for m in modules(at)})


def select_modules(at: AppTest, keys) -> AppTest:
    at.session_state["selected_module_keys"] = list(keys)
    return rerun(at)


# A student picks a handful of modules, not all 65 of a Bachelor list: with
# every module of "BSc FS27" ticked one click takes about 40 s in AppTest.
# Flows that are not about the module table itself therefore run with a
# realistic plan; the course-choice test below still walks every module,
# CHUNK modules at a time.
PLAN_SIZE = 10
CHUNK = 8


def select_plan(at: AppTest) -> AppTest:
    """A realistic plan: every module of a small list, otherwise PLAN_SIZE modules spread over the list."""
    keys = module_keys(at)
    if len(keys) > PLAN_SIZE:
        step = len(keys) / PLAN_SIZE
        keys = [keys[int(i * step)] for i in range(PLAN_SIZE)]
    return select_modules(at, keys)


def semester_bounds(mods) -> tuple[date, date]:
    """The semester as the app sees it (stand-alone events such as a graduation day do not count)."""
    return _semester_date_bounds(mods)


def weekday_keys(mods) -> list[str]:
    order = ["montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag"]
    present = {str(m.wochentag.value if hasattr(m.wochentag, "value") else m.wochentag).lower() for m in mods}
    return [d for d in order if d in present]


def assert_selection_is_part_of_the_file(at: AppTest) -> None:
    ids = {id(m) for m in modules(at)}
    sel = selected(at)
    assert all(id(m) in ids for m in sel), "selected rows that are not in the uploaded file"
    assert len({id(m) for m in sel}) == len(sel), "a row is selected twice"


# =================================================================== upload


@pytest.mark.parametrize("path", ALL_FILES, ids=_ids)
def test_upload_parses_every_row_into_a_dated_session(path):
    at = start(path)
    mods = modules(at)
    assert mods, "upload produced no rows"
    assert at.session_state["raw_data_file_id"] == "e2e-" + path.name
    for m in mods:
        assert m.startzeit < m.endzeit, m
        assert m.modulname.strip(), m
    dated = [m for m in mods if m.datum]
    assert len(dated) >= 0.9 * len(mods), "most rows of a real list carry a date"
    for m in dated:  # the weekday column agrees with the date (data_loader aligns it)
        assert weekday_keys([m]) == [["montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag"][m.datum.weekday()]]
    # a fresh upload starts without a selection
    assert selected(at) == []


# =================================================================== courses


def _component_boxes(at: AppTest):
    return [b for b in at.checkbox if (b.key or "").startswith("include_component_")]


def _option_value(option):
    return option.content if hasattr(option, "content") else option


@pytest.mark.parametrize("path", ALL_FILES, ids=_ids)
def test_every_module_course_and_group_choice(path):
    """Every module of the list, CHUNK at a time: all courses on, every group option tried, all off again."""
    at = start(path)
    keys = module_keys(at)
    for first in range(0, len(keys), CHUNK):
        chunk = keys[first:first + CHUNK]
        select_modules(at, chunk)
        assert_selection_is_part_of_the_file(at)
        assert {_module_group_key(m) for m in selected(at)} <= set(chunk)

        # every course switched on (big modules start unticked)
        for box in _component_boxes(at):
            if not box.value:
                box.check()
        rerun(at)
        all_on = len(selected(at))
        assert all_on > 0, chunk
        assert_selection_is_part_of_the_file(at)

        # every group / half-class / Durchfuehrung option: round r picks option r of every choice
        group_keys = [g.key for g in at.button_group if (g.key or "").startswith("variant_multi::")]
        rounds = max((len(at.button_group(key=k).options) for k in group_keys), default=0)
        for r in range(rounds):
            for key in group_keys:
                options = list(at.button_group(key=key).options)
                at.button_group(key=key).set_value([_option_value(options[r % len(options)])])
            rerun(at)
            assert_selection_is_part_of_the_file(at)
            assert len(selected(at)) <= all_on, (chunk, r)
        for key in group_keys:
            at.button_group(key=key).set_value([])
        rerun(at)

        # every course switched off again: nothing of these modules stays selected
        for box in _component_boxes(at):
            if box.value:
                box.uncheck()
        rerun(at)
        assert selected(at) == [], chunk


@pytest.mark.parametrize("path", ALL_FILES, ids=_ids)
def test_removing_each_module_again(path):
    at = select_plan(start(path))
    keys = list(at.session_state["selected_module_keys"])
    for key in keys[:6]:
        at.button(key=f"remove_module_{key}").click()
        rerun(at)
        assert key not in at.session_state["selected_module_keys"]
        assert all(_module_group_key(m) != key for m in selected(at))


@pytest.mark.parametrize("path", ALL_FILES, ids=_ids)
@pytest.mark.parametrize("mode_key", ["guided.mode.course", "guided.mode.row"])
def test_course_and_row_mode_with_real_tables(path, mode_key):
    at = start(path)
    at.radio(key="selection_mode").set_value(app.t(mode_key))
    rerun(at)
    assert selected(at) == []
    # "Alle auswählen" over the whole table, then "Alle abwählen"
    select_all = next(b for b in at.button if (b.key or "").endswith("_select_all_btn"))
    select_all.click()
    rerun(at)
    everything = selected(at)
    assert everything
    assert_selection_is_part_of_the_file(at)
    deselect = next(b for b in at.button if (b.key or "").endswith("_deselect_all_btn"))
    deselect.click()
    rerun(at)
    assert selected(at) == []


@pytest.mark.parametrize("path", ALL_FILES, ids=_ids)
def test_exams_can_be_left_out_of_the_selection(path):
    at = select_plan(start(path))
    with_exams = selected(at)
    at.checkbox(key="include_exams").set_value(not at.checkbox(key="include_exams").value)
    rerun(at)
    toggled = selected(at)
    exams_with = sum(1 for m in with_exams if m.ist_pruefung)
    exams_toggled = sum(1 for m in toggled if m.ist_pruefung)
    assert exams_with == 0 or exams_toggled == 0 or exams_with == exams_toggled
    assert_selection_is_part_of_the_file(at)


# =================================================================== filters


@pytest.mark.parametrize("path", ALL_FILES, ids=_ids)
def test_every_filter_and_sort_order_keeps_the_selection(path):
    at = select_plan(start(path))
    before = {id(m) for m in selected(at)}

    for key in ("filter_modul_nr", "filter_kurs_nr", "filter_base_search", "filter_module_types",
                "filter_weekdays", "filter_lecturers"):
        widget = at.multiselect(key=key)
        if widget.options:
            widget.set_value([widget.options[0]])
            rerun(at)
            # a filter narrows the table, never the selection made before
            assert {id(m) for m in selected(at)} == before, key
            at.multiselect(key=key).set_value([])
            rerun(at)

    search = next(w for w in at.text_input if (w.key or "").startswith("filter_search"))
    search.set_value("e")
    rerun(at)
    assert {id(m) for m in selected(at)} == before

    for option in at.selectbox(key="filter_sort_mode").options:
        at.selectbox(key="filter_sort_mode").set_value(option)
        rerun(at)
        assert {id(m) for m in selected(at)} == before

    at.button(key="reset_all_filters_btn").click()
    rerun(at)
    assert {id(m) for m in selected(at)} == before


# =================================================================== absences


def _expected_reasons(module, blocked: dict[str, str], period, dates) -> bool:
    hit = False
    if period and module.datum and period[0] <= module.datum <= period[1]:
        hit = True
    if module.datum in dates:
        hit = True
    day = weekday_keys([module])[0]
    if day in blocked:
        half = blocked[day]
        if half == "full" or (half == "morning" and module.startzeit.hour < 12) or (
            half == "afternoon" and module.startzeit.hour >= 12
        ):
            hit = True
    return hit


def _halfday_label(code: str) -> str:
    return {"full": app.t("guided.full_day"), "morning": app.t("guided.morning"), "afternoon": app.t("guided.afternoon")}[code]


def set_absences(at: AppTest, blocked: dict[str, str], period=None, dates=()) -> AppTest:
    """Fill in step 2a like a student: weekdays with half days, a period, single dates."""
    if blocked:
        at.radio(key="q_blocked_days").set_value(app.t("guided.yes"))
        rerun(at)
        order = ["montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag"]
        days = [d for d in order if d in blocked]  # the widget stores weekday keys, shown translated
        at.multiselect(key="blocked_days").set_value(days)
        rerun(at)
        editor_key = "blocked_day_halfday_editor_" + "_".join(days)
        edits = {i: {c("period"): _halfday_label(blocked[d])} for i, d in enumerate(days) if blocked[d] != "full"}
        if edits:
            at.session_state[editor_key] = {"edited_rows": edits, "added_rows": [], "deleted_rows": []}
            rerun(at)
    if period:
        at.radio(key="q_absence_period").set_value(app.t("guided.yes"))
        rerun(at)
        at.date_input(key="absence_start").set_value(period[0])
        rerun(at)
        at.date_input(key="absence_end").set_value(period[1])
        rerun(at)
    if dates:
        at.radio(key="q_absent_dates").set_value(app.t("guided.yes"))
        rerun(at)
        at.multiselect(key="absent_dates").set_value(list(dates))
        rerun(at)
    return at


def check_absences_flag_exactly_the_right_rows(at: AppTest, blocked, period, dates) -> None:
    with_state = {
        "period_enabled": bool(period), "period_start": period[0] if period else None,
        "period_end": period[1] if period else None, "dates_enabled": bool(dates), "dates": set(dates),
        "blocked_enabled": bool(blocked), "blocked_days": set(blocked),
        "blocked_day_halfdays": {d: _halfday_label(h) for d, h in blocked.items()},
    }
    # what the app stored is what the student entered
    s = at.session_state
    assert s["absence_blocked_enabled"] == bool(blocked)
    assert set(s["absence_blocked_days_values"]) == set(blocked)
    assert s["absence_blocked_day_halfdays"] == with_state["blocked_day_halfdays"]
    if period:
        assert (s["absence_period_start"], s["absence_period_end"]) == period
    assert set(s["absence_dates_values"] or []) == set(dates)

    for m in selected(at):
        flagged = bool(absence._absence_reasons_for_module(m, with_state))
        assert flagged == _expected_reasons(m, blocked, period, dates), m


def blockable_days(mods) -> list[str]:
    """Weekdays of the file a student can block (the selector offers Monday to Friday)."""
    return [d for d in weekday_keys(mods) if d not in ("samstag", "sonntag")]


def _absence_plan(mods):
    days = blockable_days(mods)
    start_d, end_d = semester_bounds(mods)
    blocked = {}
    for day, half in zip(days, ["full", "morning", "afternoon", "morning", "afternoon"]):
        blocked[day] = half
    blocked.pop(days[0], None) if len(days) > 3 else None  # leave one weekday free
    period = (start_d + timedelta(days=14), min(start_d + timedelta(days=27), end_d))
    single = sorted({m.datum for m in mods if m.datum})[-3:]
    return blocked, period, tuple(single)


@pytest.mark.parametrize("path", ALL_FILES, ids=_ids)
def test_absences_with_half_days_period_and_single_dates(path):
    at = select_plan(start(path))
    blocked, period, dates = _absence_plan(modules(at))
    set_absences(at, blocked, period, dates)
    check_absences_flag_exactly_the_right_rows(at, blocked, period, dates)


@pytest.mark.parametrize("path", REAL or [SMALL], ids=_ids)
def test_each_weekday_and_half_day_alone(path):
    """Every weekday of the file blocked on its own, as whole day, morning and afternoon."""
    at = select_plan(start(path))
    at.radio(key="q_blocked_days").set_value(app.t("guided.yes"))
    rerun(at)
    for day in blockable_days(modules(at)):
        at.multiselect(key="blocked_days").set_value([day])
        rerun(at)
        for half in ("morning", "afternoon", "full"):
            at.session_state[f"blocked_day_halfday_editor_{day}"] = {
                "edited_rows": {0: {c("period"): _halfday_label(half)}}, "added_rows": [], "deleted_rows": [],
            }
            rerun(at)
            check_absences_flag_exactly_the_right_rows(at, {day: half}, None, ())


@pytest.mark.parametrize("path", REAL or [SMALL], ids=_ids)
def test_absence_period_edges_and_reversed_order(path):
    at = select_plan(start(path))
    first, last = semester_bounds(modules(at))
    at.radio(key="q_absence_period").set_value(app.t("guided.yes"))
    rerun(at)
    # whole semester
    at.date_input(key="absence_start").set_value(first)
    rerun(at)
    at.date_input(key="absence_end").set_value(last)
    rerun(at)
    assert (at.session_state["absence_period_start"], at.session_state["absence_period_end"]) == (first, last)
    # moving the start behind the end moves the end along, no error box
    at.date_input(key="absence_start").set_value(last)
    rerun(at)
    s, e = at.session_state["absence_period_start"], at.session_state["absence_period_end"]
    assert s == last and e is not None and e >= s


# =================================================================== result tabs


@pytest.mark.parametrize("path", ALL_FILES, ids=_ids)
def test_every_week_day_and_dashboard_view_renders(path):
    at = select_plan(start(path))
    blocked, period, dates = _absence_plan(modules(at))
    set_absences(at, blocked, period, dates)
    for option in at.radio(key="dash_semester_view").options:
        at.radio(key="dash_semester_view").set_value(option)
        rerun(at)
    weeks = list(at.selectbox(key="timetable_week").options)
    for week in weeks[:: max(1, len(weeks) // 6)] + weeks[-1:]:
        at.selectbox(key="timetable_week").set_value(week)
        rerun(at)
        for day in at.radio(key="timetable_day").options:
            at.radio(key="timetable_day").set_value(day)
            rerun(at)


# =================================================================== export


def _download(at: AppTest, key: str):
    return next((b for b in at.get("download_button") if getattr(b, "key", None) == key), None)


@pytest.mark.parametrize("path", ALL_FILES, ids=_ids)
def test_export_matches_the_selection(path):
    at = select_plan(start(path))
    sel = selected(at)
    assert sel
    for key in ("download_ics", "download_excel", "download_pdf"):
        assert _download(at, key) is not None, key

    ics = generate_ics_download(sel, fallback_date=None).decode("utf-8")
    assert ics.startswith("BEGIN:VCALENDAR") and ics.rstrip().endswith("END:VCALENDAR")
    assert ics.count("BEGIN:VEVENT") == len(sel)

    xlsx = generate_excel_download(prepare_timetable_for_export(sel))
    data = xlsx.getvalue() if hasattr(xlsx, "getvalue") else xlsx
    assert zipfile.is_zipfile(io.BytesIO(data))
    import openpyxl

    book = openpyxl.load_workbook(io.BytesIO(data))
    assert book.worksheets[0].max_row - 1 >= len(sel)


# =================================================================== language


@pytest.mark.parametrize("path", ALL_FILES, ids=_ids)
@pytest.mark.parametrize("lang", ["en", "fr"])
def test_whole_plan_in_other_languages(path, lang):
    at = select_plan(start(path))
    blocked, period, dates = _absence_plan(modules(at))
    set_absences(at, blocked, period, dates)
    at.session_state["ui_language"] = lang
    rerun(at)
    # no raw i18n keys leak into the page
    shown = " ".join(str(getattr(e, "value", "")) for kind in ("markdown", "caption", "warning", "info", "success")
                     for e in getattr(at, kind))
    import re

    leaked = set(re.findall(r"\b(?:guided|dashboard|upload|export|timetable|conflicts|absence)\.[a-z_]+\.[a-z_.]+\b", shown))
    assert not leaked, leaked


# =================================================================== combinations


@pytest.mark.skipif(not (REAL_MSC and REAL_BSC), reason="needs a real MSc and BSc list")
def test_msc_list_with_bsc_list_as_additional_modules():
    at = start(REAL_MSC[-1], zusatz=REAL_BSC[-1])
    mods = modules(at)
    assert any(m.ist_zusatzmodul for m in mods) and any(not m.ist_zusatzmodul for m in mods)
    main_keys = sorted({_module_group_key(m) for m in mods if not m.ist_zusatzmodul})
    extra_keys = sorted({_module_group_key(m) for m in mods if m.ist_zusatzmodul})
    at = select_modules(at, main_keys[:6] + extra_keys[:: max(1, len(extra_keys) // 4)][:4])
    assert any(m.ist_zusatzmodul for m in selected(at))
    assert any(not m.ist_zusatzmodul for m in selected(at))
    blocked, period, dates = _absence_plan(mods)
    set_absences(at, blocked, period, dates)
    check_absences_flag_exactly_the_right_rows(at, blocked, period, dates)


@pytest.mark.skipif(len(REAL) < 2, reason="needs two real lists")
def test_uploading_the_next_semester_after_planning_the_last_one():
    """Absences and selection from HS26 must not break FS27 (dates out of range)."""
    hs = next((p for p in REAL if "HS26" in p.name), REAL[0])
    fs = next((p for p in REAL if "FS27" in p.name and p != hs), REAL[-1])
    at = select_plan(start(hs))
    blocked, period, dates = _absence_plan(modules(at))
    set_absences(at, blocked, period, dates)
    at.session_state["_e2e_files"] = {"main": str(fs)}
    rerun(at)
    assert at.session_state["raw_data_file_id"] == "e2e-" + fs.name
    assert selected(at) == []
    at = select_plan(at)
    first, last = semester_bounds(modules(at))
    s, e = at.session_state["absence_period_start"], at.session_state["absence_period_end"]
    assert s is None or first <= s <= last
    assert e is None or first <= e <= last
    assert_selection_is_part_of_the_file(at)
