"""
The Export tab screen (2026-12 review): what a student sees before and next to
the downloads - warnings above the buttons, an "all set" line when nothing is
wrong, the import how-to, semester-based file names, language note.
"""

from datetime import date

import pytest

import app
import export_tab
from course_logic import semester_label
from i18n import TEXTS, get_text

from .test_export_tab_and_big_modules import big_module, download_labels, run_app, small_module, texts


def success_texts(at):
    return [str(e.value) for e in at.success]


def expander_labels(at):
    return [e.label for e in at.expander]


# ---------------------------------------------------------------- semester label


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2027, 2, 22), "FS27"),
        (date(2027, 8, 31), "FS27"),
        (date(2026, 9, 14), "HS26"),
        (date(2026, 12, 21), "HS26"),
        (date(2027, 1, 11), "HS26"),  # January still belongs to the autumn semester that began in 2026
        (None, ""),
    ],
)
def test_semester_label(day, expected):
    assert semester_label(day) == expected


def test_export_file_names_carry_the_semester():
    assert export_tab._export_file_stem(date(2027, 3, 1)) == "ZHAW_Stundenplan_FS27"
    assert export_tab._export_file_stem(None) == "ZHAW_Stundenplan"


# ---------------------------------------------------------------- the screen


def test_all_set_line_when_nothing_needs_attention():
    at = run_app(small_module(), ["SM1"])
    assert app.t("export.all_ready") in success_texts(at)
    assert not at.warning or not any(app.t("export.groups_undecided_warning", courses="x")[:12] in w.value for w in at.warning)


def test_downloads_come_before_the_collapsed_recap():
    at = run_app(small_module(), ["SM1"])
    labels = expander_labels(at)
    assert app.t("export.details_heading") in labels and app.t("export.howto_title") in labels
    assert not any(e.proto.expanded for e in at.expander if e.label in (app.t("export.details_heading"), app.t("export.howto_title")))


def test_calendar_howto_explains_new_calendar_and_re_import():
    at = run_app(small_module(), ["SM1"])
    howto = next(e for e in at.expander if e.label == app.t("export.howto_title"))
    body = " ".join(str(m.value) for m in howto.markdown)
    assert "Outlook" in body and "Google" in body and "Apple" in body
    assert app.t("export.howto_new_calendar") in body and app.t("export.howto_update") in body


def test_clashes_are_announced_above_the_downloads():
    # BIG1-5 and BIG1-6 are identical slots -> a clash once both are ticked
    at = run_app(big_module(), ["BIG1"])
    for number in (5, 6):
        at.checkbox(key=f"include_component_BIG1::BIG1-{number}").check()
    at.run()
    assert not at.exception, at.exception
    warnings = [str(w.value) for w in at.warning]
    expected = app.t("export.conflicts_warning", count=1, tab=app.t("app.tab.conflicts"))
    assert expected in warnings
    assert app.t("export.all_ready") not in success_texts(at)


def test_calendar_summary_line_counts_all_entries():
    at = run_app(small_module(), ["SM1"])
    assert app.t("export.ics_summary", count=4) in texts(at, "caption")


def test_language_note_only_outside_german():
    de = run_app(small_module(), ["SM1"])
    assert app.t("export.language_note") not in texts(de, "caption")
    en = run_app(small_module(), ["SM1"], extra='app.st.session_state["ui_language"] = "en"')
    assert get_text("en", "export.language_note") in texts(en, "caption")


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_new_export_texts_exist_and_format_in_every_language(lang):
    for key, kwargs in {
        "export.conflicts_warning": {"count": 2, "tab": "X"},
        "export.ics_summary": {"count": 3},
        "export.groups_undecided_warning": {"courses": "A1-1"},
        "export.ics_missing_dates": {"count": 1},
    }.items():
        text = get_text(lang, key, **kwargs)
        assert "{" not in text and key not in text
    for key in ("export.howto_title", "export.howto_outlook", "export.howto_google", "export.howto_apple",
                "export.howto_new_calendar", "export.howto_update", "export.all_ready", "export.language_note",
                "export.details_heading", "export.downloads_note_excel", "export.downloads_note_pdf"):
        assert TEXTS[lang].get(key), (lang, key)


def test_no_ascii_transliteration_or_excel_wording_in_user_texts():
    for lang_pack in TEXTS.values():
        for key, text in lang_pack.items():
            if key.startswith(("export.", "upload.dates")):
                for bad in ("Excelliste", "Zeitslot", "Slot offen", "Pruefung", "Gewaehr"):
                    assert bad not in text, (key, bad)


# ---------------------------------------------------------------- sections by purpose, PDF, bridge

# Snippets run inside the AppTest script (see run_app(extra=...)). They patch
# the module that builds the files (`export_tab`), so each test restores the original in `finally`.
RECORD_PDF = """
import builtins
import export_tab
_original_pdf = export_tab.generate_plan_pdf
def _recording(*a, **k):
    data = _original_pdf(*a, **k)
    builtins._captured_pdf = data
    return data
export_tab.generate_plan_pdf = _recording
"""
RECORD_NAMES = """
import builtins
import export_tab
builtins._captured_names = {}
_orig_pdf = export_tab.generate_plan_pdf
_orig_ics = export_tab.generate_ics_download
def _rec_pdf(*a, **k):
    builtins._captured_names["pdf"] = k.get("title")
    return _orig_pdf(*a, **k)
def _rec_ics(*a, **k):
    builtins._captured_names["ics"] = k.get("calendar_name")
    return _orig_ics(*a, **k)
export_tab.generate_plan_pdf = _rec_pdf
export_tab.generate_ics_download = _rec_ics
"""
BREAK_PDF = """
import export_tab
def _boom(*a, **k):
    raise RuntimeError("pdf exploded")
export_tab.generate_plan_pdf = _boom
"""
BREAK_ICS = """
import export_tab
def _boom(*a, **k):
    raise ValueError("ics exploded")
export_tab.generate_ics_download = _boom
"""


def bold_texts(at):
    return [str(m.value) for m in at.markdown if str(m.value).startswith("**")]


def test_downloads_are_grouped_by_purpose_in_this_order():
    at = run_app(small_module(), ["SM1"])
    headings = [h.strip("*") for h in bold_texts(at)]
    wanted = [app.t("export.section_calendar"), app.t("export.section_table"), app.t("export.section_summary")]
    positions = [headings.index(h) for h in wanted]
    assert positions == sorted(positions)
    assert download_labels(at) == [
        app.t("export.download_ics"),
        app.t("export.download_excel"),
        app.t("export.download_pdf"),
    ]


def test_semester_is_part_of_the_calendar_name_and_the_document_title():
    # A second semester imported later must not be mistaken for the first one.
    import builtins

    originals = (export_tab.generate_plan_pdf, export_tab.generate_ics_download)
    try:
        run_app(small_module(), ["SM1"], extra=RECORD_NAMES)  # small_module() starts in March 2027
        names = dict(builtins._captured_names)
    finally:
        export_tab.generate_plan_pdf, export_tab.generate_ics_download = originals
        if hasattr(builtins, "_captured_names"):
            del builtins._captured_names
    assert names["pdf"] == f"{app.t('export.pdf_title')} FS27"
    assert names["ics"] == f"{app.t('export.calendar_name')} FS27"


def test_summary_section_disappears_with_the_pdf_switch_off():
    at = run_app(small_module(), ["SM1"], extra="app.settings.SHOW_PLAN_DOCUMENT_EXPORT = False")
    assert app.t("export.section_summary") not in [h.strip("*") for h in bold_texts(at)]


def test_the_offered_pdf_is_a_valid_document_with_the_chosen_courses():
    import builtins

    from .test_pdf_writer import page_texts, parse_pdf

    original = export_tab.generate_plan_pdf
    try:
        at = run_app(small_module(), ["SM1"], extra=RECORD_PDF)
        assert not at.exception
        data = builtins._captured_pdf
    finally:
        export_tab.generate_plan_pdf = original
        if hasattr(builtins, "_captured_pdf"):
            del builtins._captured_pdf
    pages = parse_pdf(data)["pages"]
    text = " ".join(" ".join(page_texts(page)) for page in pages)
    assert "SM1-1" in text and "SM1-2" in text


def test_a_failing_pdf_build_only_loses_the_pdf():
    original = export_tab.generate_plan_pdf
    try:
        at = run_app(small_module(), ["SM1"], extra=BREAK_PDF)
    finally:
        export_tab.generate_plan_pdf = original
    assert not at.exception
    labels = download_labels(at)
    assert app.t("export.download_ics") in labels and app.t("export.download_excel") in labels
    assert app.t("export.download_pdf") not in labels
    assert app.t("export.error_format", format="PDF") in [str(e.value) for e in at.error]
    assert not any("pdf exploded" in str(e.value) for e in at.error)  # no technical message for students


def test_a_failing_calendar_build_keeps_excel_and_pdf():
    original = export_tab.generate_ics_download
    try:
        at = run_app(small_module(), ["SM1"], extra=BREAK_ICS)
    finally:
        export_tab.generate_ics_download = original
    assert not at.exception
    labels = download_labels(at)
    assert app.t("export.download_ics") not in labels
    assert app.t("export.download_excel") in labels and app.t("export.download_pdf") in labels
    assert app.t("export.error_format", format="ICS") in [str(e.value) for e in at.error]


def test_bridge_button_leads_from_the_planning_to_the_export_tab():
    at = run_app(small_module(), ["SM1"])
    assert app.t("guided.next_to_export_hint") in [str(c.value) for c in at.caption]
    at.button(key="goto_export").click()
    at.run()
    assert not at.exception, at.exception
    assert at.session_state["main_tabs"] == app.t("app.tab.export")


def test_no_bridge_without_selection_or_with_sidebar_export():
    at = run_app(small_module(), [])
    assert "goto_export" not in [b.key for b in at.button]
    at = run_app(small_module(), ["SM1"], extra='app.settings.EXPORT_SECTION_PLACEMENT = "sidebar"')
    assert "goto_export" not in [b.key for b in at.button]
