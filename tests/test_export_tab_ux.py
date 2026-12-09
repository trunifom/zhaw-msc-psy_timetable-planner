"""
The Export tab screen (2026-12 review): what a student sees before and next to
the downloads - warnings above the buttons, an "all set" line when nothing is
wrong, the import how-to, semester-based file names, language note.
"""

from datetime import date, timedelta

import pytest

import app
from course_logic import semester_label
from i18n import TEXTS, get_text

from .test_export_tab_and_big_modules import SCRIPT, big_module, course_rows, run_app, small_module, texts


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
    assert app._export_file_stem(date(2027, 3, 1)) == "ZHAW_Stundenplan_FS27"
    assert app._export_file_stem(None) == "ZHAW_Stundenplan"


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
