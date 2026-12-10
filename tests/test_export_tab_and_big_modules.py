"""
App-level tests (Streamlit AppTest, synthetic data) for two pilot-feedback
fixes of 2026-12:

1. "Big" modules (FS27 A11: seven courses, the student attends two): their
   courses start UNCHECKED, so a freshly ticked module no longer floods the
   preview and the conflict list with clashes between courses nobody attends.
2. The Export tab: always reachable, no confirmation checkbox, recap of the
   selection, calendar + Excel + PDF summary downloads (the PDF can be
   switched off with settings.SHOW_PLAN_DOCUMENT_EXPORT).

The AppTest scripts replace the file uploader (AppTest cannot upload files)
and inject already-parsed modules into session_state instead.
"""

from datetime import date, timedelta
from pathlib import Path

from streamlit.testing.v1 import AppTest

import app
import course_logic
import export_tab
import ui_labels
from export import generate_ics_download
from models import ZHAWModule
from scheduler import find_time_conflicts

SRC = str(Path(app.__file__).resolve().parent)

SCRIPT = f"""
import sys
sys.path.insert(0, r"{SRC}")
import app
app._render_upload_section = lambda: None
{{extra}}
app.main()
"""


def mk(**overrides) -> ZHAWModule:
    defaults = dict(
        modulname="Testmodul", wochentag="montag", startzeit="08:15", endzeit="10:00", ects=0,
        datum=date(2027, 3, 1), modul_nr="BIG1", kurs_nr="BIG1-1",
    )
    defaults.update(overrides)
    return ZHAWModule(**defaults)


def course_rows(number: int, module="BIG1", sessions=2, first=date(2027, 3, 1), **overrides):
    return [
        mk(
            modul_nr=module,
            kurs_nr=f"{module}-{number}",
            modulname=f"{module}-{number} Kurs {number}",
            datum=first + timedelta(weeks=i),
            **overrides,
        )
        for i in range(sessions)
    ]


def big_module() -> list[ZHAWModule]:
    """Six courses; BIG1-5 and BIG1-6 collide (same dates and times), the others are on different weekdays/times."""
    rows = []
    rows += course_rows(1, first=date(2027, 3, 1), startzeit="08:15", endzeit="10:00", wochentag="montag")
    rows += course_rows(2, first=date(2027, 3, 2), startzeit="08:15", endzeit="10:00", wochentag="dienstag")
    rows += course_rows(3, first=date(2027, 3, 3), startzeit="08:15", endzeit="10:00", wochentag="mittwoch")
    rows += course_rows(4, first=date(2027, 3, 4), startzeit="08:15", endzeit="10:00", wochentag="donnerstag")
    rows += course_rows(5, first=date(2027, 3, 5), startzeit="13:00", endzeit="15:00", wochentag="freitag")
    rows += course_rows(6, first=date(2027, 3, 5), startzeit="13:00", endzeit="15:00", wochentag="freitag")
    return rows


def small_module() -> list[ZHAWModule]:
    return course_rows(1, module="SM1", first=date(2027, 3, 8)) + course_rows(
        2, module="SM1", first=date(2027, 3, 9), wochentag="dienstag"
    )


def run_app(modules, selected_keys=(), extra="") -> AppTest:
    at = AppTest.from_string(SCRIPT.format(extra=extra), default_timeout=120)
    at.session_state["processed_modules_main"] = modules
    at.session_state["processed_modules"] = modules
    at.session_state["selected_module_keys"] = list(selected_keys)
    at.run()
    assert not at.exception, at.exception
    return at


def include_boxes(at: AppTest, module: str) -> dict[str, bool]:
    return {
        cb.key.split("::")[1]: cb.value
        for cb in at.checkbox
        if cb.key and cb.key.startswith(f"include_component_{module}::")
    }


def selected_courses(at: AppTest) -> set[str]:
    return {m.kurs_nr for m in at.session_state["selected_modules"]}


def texts(at: AppTest, kind: str) -> list[str]:
    return [str(e.value) for e in getattr(at, kind)]


# ============================================================ big modules


def test_threshold_helper():
    assert not course_logic._starts_without_components(course_logic.BIG_MODULE_MIN_COMPONENTS - 1)
    assert course_logic._starts_without_components(course_logic.BIG_MODULE_MIN_COMPONENTS)
    assert course_logic.BIG_MODULE_MIN_COMPONENTS == 5


def test_big_module_starts_with_no_course_selected_and_says_so():
    at = run_app(big_module(), ["BIG1"])
    boxes = include_boxes(at, "BIG1")
    assert len(boxes) == 6 and not any(boxes.values())
    assert at.session_state["selected_modules"] == []
    assert any(app.t("guided.no_component_selected") == w for w in texts(at, "warning"))
    # the module is reported as still open in the status table
    status = at.dataframe[-1].value if at.dataframe else None
    assert status is not None


def test_ticking_two_courses_selects_exactly_those_and_no_phantom_conflicts():
    at = run_app(big_module(), ["BIG1"])
    for number in (1, 2):
        at.checkbox(key=f"include_component_BIG1::BIG1-{number}").check()
    at.run()
    assert not at.exception
    assert selected_courses(at) == {"BIG1-1", "BIG1-2"}
    assert find_time_conflicts(at.session_state["selected_modules"]) == []
    # nothing about the unticked courses leaks into the plan
    assert not any("BIG1-5" in w or "BIG1-6" in w for w in texts(at, "warning"))


def test_conflict_only_appears_once_both_colliding_courses_are_ticked():
    at = run_app(big_module(), ["BIG1"])
    at.checkbox(key="include_component_BIG1::BIG1-5").check()
    at.run()
    assert find_time_conflicts(at.session_state["selected_modules"]) == []
    at.checkbox(key="include_component_BIG1::BIG1-6").check()
    at.run()
    assert selected_courses(at) == {"BIG1-5", "BIG1-6"}
    # same course family cannot conflict with itself - but these are two courses
    assert len(find_time_conflicts(at.session_state["selected_modules"])) == 2


def test_unticking_a_course_again_removes_it():
    at = run_app(big_module(), ["BIG1"])
    at.checkbox(key="include_component_BIG1::BIG1-3").check()
    at.run()
    assert selected_courses(at) == {"BIG1-3"}
    at.checkbox(key="include_component_BIG1::BIG1-3").uncheck()
    at.run()
    assert selected_courses(at) == set()


def test_small_module_still_starts_fully_included():
    at = run_app(small_module(), ["SM1"])
    assert all(include_boxes(at, "SM1").values()) and len(include_boxes(at, "SM1")) == 2
    assert selected_courses(at) == {"SM1-1", "SM1-2"}


def test_reselecting_a_big_module_starts_from_the_empty_default_again():
    at = run_app(big_module() + small_module(), ["BIG1"])
    at.checkbox(key="include_component_BIG1::BIG1-1").check()
    at.run()
    assert selected_courses(at) == {"BIG1-1"}
    # deselect the big module (another module stays selected), then select it again
    at.session_state["selected_module_keys"] = ["SM1"]
    at.run()
    assert not at.exception
    at.session_state["selected_module_keys"] = ["SM1", "BIG1"]
    at.run()
    assert not at.exception
    assert not any(include_boxes(at, "BIG1").values())
    assert "BIG1-1" not in selected_courses(at)


def test_course_choice_and_default_survive_unrelated_reruns():
    at = run_app(big_module(), ["BIG1"])
    at.checkbox(key="include_component_BIG1::BIG1-2").check()
    at.run()
    at.checkbox(key="include_exams").uncheck()  # unrelated widget -> rerun
    at.run()
    assert selected_courses(at) == {"BIG1-2"}


def test_exam_slot_hint_ignores_courses_that_are_not_ticked():
    exams = [
        mk(kurs_nr="BIG1-5", modulname="BIG1-5 Kurs 5 / Prüfung", ist_pruefung=True, datum=date(2027, 6, 28), startzeit="08:00", endzeit="12:00"),
        mk(kurs_nr="BIG1-5", modulname="BIG1-5 Kurs 5 / Prüfung", ist_pruefung=True, datum=date(2027, 6, 28), startzeit="13:00", endzeit="17:00"),
    ]
    at = run_app(big_module() + exams, ["BIG1"])
    at.checkbox(key="include_component_BIG1::BIG1-1").check()
    at.run()
    hint = app.t("guided.exam_slots_hint", courses="BIG1-5")
    assert hint not in texts(at, "caption")
    assert all(m.kurs_nr != "BIG1-5" for m in at.session_state["selected_modules"])
    at.checkbox(key="include_component_BIG1::BIG1-5").check()
    at.run()
    assert hint in texts(at, "caption")
    assert sum(1 for m in at.session_state["selected_modules"] if m.ist_pruefung) == 2


# ============================================================ export tab


def tab_labels(at: AppTest) -> list[str]:
    return [t.label for t in at.tabs]


def download_labels(at: AppTest) -> list[str]:
    return [str(e.proto.label) for e in at.get("download_button")]


def test_export_tab_exists_right_after_the_conflict_tab():
    at = run_app(small_module(), ["SM1"])
    labels = tab_labels(at)
    assert app.t("app.tab.export") in labels
    assert labels.index(app.t("app.tab.export")) == labels.index(app.t("app.tab.conflicts")) + 1


def test_export_is_available_immediately_without_a_confirmation_checkbox():
    at = run_app(small_module(), ["SM1"])
    assert "planning_finalized" not in at.session_state
    assert not any("abgeschlossen" in (cb.label or "") for cb in at.checkbox)
    labels = download_labels(at)
    assert app.t("export.download_ics") in labels
    assert app.t("export.download_excel") in labels


def test_plan_pdf_is_offered_by_default():
    assert app.settings.SHOW_PLAN_DOCUMENT_EXPORT is True
    at = run_app(small_module(), ["SM1"])
    assert app.t("export.download_pdf") in download_labels(at)


def test_plan_pdf_can_be_switched_off():
    at = run_app(small_module(), ["SM1"], extra="app.settings.SHOW_PLAN_DOCUMENT_EXPORT = False")
    labels = download_labels(at)
    assert app.t("export.download_pdf") not in labels
    assert app.t("export.download_ics") in labels and app.t("export.download_excel") in labels


def test_export_tab_shows_the_recap_of_the_selection():
    at = run_app(big_module(), ["BIG1"])
    at.checkbox(key="include_component_BIG1::BIG1-1").check()
    at.checkbox(key="include_component_BIG1::BIG1-2").check()
    at.run()
    assert not at.exception
    counts = app.t("export.overview_counts", modules=1, courses=2, sessions=4, exams=0)
    assert counts in texts(at, "caption")
    recap = [df.value for df in at.dataframe if app.t("export.col_course") in list(df.value.columns)]
    assert recap, "no recap table found"
    assert list(recap[0][app.t("export.col_course")]) == ["BIG1-1", "BIG1-2"]


def test_export_tab_without_selection_explains_what_to_do():
    at = run_app(small_module(), [])
    assert app.t("export.no_selection") in texts(at, "info")
    assert download_labels(at) == []


def test_export_tab_without_uploaded_file_asks_for_the_upload():
    # init_session_state() normally runs at import time of app.py; AppTest
    # re-runs the script in a fresh session, where the stubbed upload section
    # would otherwise leave the default keys (processed_modules, ...) missing.
    at = AppTest.from_string(SCRIPT.format(extra="app.init_session_state()"), default_timeout=120).run()
    assert not at.exception
    assert app.t("export.no_file") in texts(at, "info")


def test_export_files_contain_only_the_ticked_courses():
    at = run_app(big_module(), ["BIG1"])
    at.checkbox(key="include_component_BIG1::BIG1-4").check()
    at.run()
    selection = at.session_state["selected_modules"]
    ics = generate_ics_download(selection, calendar_name="x").decode("utf-8")
    assert ics.count("BEGIN:VEVENT") == 2
    assert "Kurs 4" in ics and "Kurs 5" not in ics and "Kurs 1" not in ics


def test_sidebar_placement_has_no_export_tab_but_still_exports():
    at = run_app(
        small_module(), ["SM1"], extra='app.settings.EXPORT_SECTION_PLACEMENT = "sidebar"'
    )
    assert app.t("app.tab.export") not in tab_labels(at)
    # The sidebar is rendered BEFORE the guided planning computes the
    # selection, so (as before this change) it shows it from the second run on.
    at.run()
    assert app.t("export.download_ics") in download_labels(at)


# ============================================================ app hooks for the plan document


def test_plan_variant_label_uses_display_names_and_skips_common_rows():
    group_a = mk(modulname="BIG1-1 Kurs Gruppe A")
    whole = mk(modulname="BIG1-1 Kurs Ganzklasse", datum=date(2027, 3, 8))
    plain = mk(modulname="BIG1-1 Kurs", datum=date(2027, 3, 15))
    assert ui_labels._plan_variant_label(group_a) == "Gruppe A"
    assert ui_labels._plan_variant_label(whole) == ""
    assert ui_labels._plan_variant_label(plain) == ""


def test_plan_course_title_has_no_code_group_or_exam_suffix():
    assert course_logic._plan_course_title(mk(modulname="BIG1-1 Beratung bei Medien Gruppe A")) == "Beratung bei Medien"
    assert course_logic._plan_course_title(mk(modulname="BIG1-1 Beratung bei Medien / Prüfung")) == "Beratung bei Medien"


def test_summary_for_selection_labels_modules_like_the_guided_planning():
    rows = course_rows(1) + course_rows(2, wochentag="dienstag", first=date(2027, 3, 2))
    summary = export_tab.build_plan_summary_for_selection(rows)
    assert summary.modules[0].label == course_logic._module_group_display("BIG1", rows)
    assert [c.title for c in summary.courses] == ["Kurs 1", "Kurs 2"]
