"""
Choices stored as translated labels must survive a UI-language switch
(src/language_state.py), instead of silently resetting to the default.
"""

from datetime import date, timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import app
import language_state as ls
from i18n import TEXTS, get_text
from models import ZHAWModule

SRC = str(Path(app.__file__).resolve().parent)
SCRIPT = f"""
import sys
sys.path.insert(0, r"{SRC}")
import app
app._render_upload_section = lambda: None
app.main()
"""


def test_every_registered_label_exists_in_every_language():
    keys = {k for group in ls.CHOICE_WIDGETS.values() for k in group} | {
        k for group in ls.CHOICE_DICT_STATE.values() for k in group
    }
    for lang in TEXTS:
        for key in keys:
            assert key in TEXTS[lang], f"{key} missing in {lang}"


def test_labels_of_a_registered_group_are_distinct_per_language():
    # otherwise the reverse lookup old-label -> key would be ambiguous
    for group in [*ls.CHOICE_WIDGETS.values(), *ls.CHOICE_DICT_STATE.values()]:
        for lang in TEXTS:
            labels = [get_text(lang, key) for key in group]
            assert len(set(labels)) == len(labels), (lang, group)


@pytest.mark.parametrize(("old", "new"), [("de", "en"), ("en", "fr"), ("fr", "de"), ("de", "fr")])
def test_single_and_list_choices_are_translated(old, new):
    state = {
        "q_absence_period": get_text(old, "guided.yes"),
        "selection_mode": get_text(old, "guided.mode.course"),
        "filter_weekdays": [get_text(old, "weekday.montag"), get_text(old, "weekday.freitag")],
        "absence_blocked_day_halfdays": {"mittwoch": get_text(old, "guided.afternoon")},
        "unrelated": "Ja",
    }
    ls.translate_choice_state(state, old, new)
    assert state["q_absence_period"] == get_text(new, "guided.yes")
    assert state["selection_mode"] == get_text(new, "guided.mode.course")
    assert state["filter_weekdays"] == [get_text(new, "weekday.montag"), get_text(new, "weekday.freitag")]
    assert state["absence_blocked_day_halfdays"] == {"mittwoch": get_text(new, "guided.afternoon")}
    assert state["unrelated"] == "Ja"


@pytest.mark.parametrize(("old", "new"), [("de", "en"), ("en", "fr"), ("fr", "de")])
def test_the_active_main_tab_follows_the_language(old, new):
    # The tab strip is tracked (the export button switches tabs), so the active
    # tab is stored as its translated label and must be translated with it.
    state = {"main_tabs": get_text(old, "app.tab.export")}
    ls.translate_choice_state(state, old, new)
    assert state["main_tabs"] == get_text(new, "app.tab.export")


def test_round_trip_restores_the_original_state():
    state = {"q_blocked_days": "Ja", "filter_sort_mode": get_text("de", "guided.sort.name")}
    original = dict(state)
    ls.translate_choice_state(state, "de", "fr")
    ls.translate_choice_state(state, "fr", "de")
    assert state == original


def test_missing_keys_unknown_values_and_same_language_are_left_alone():
    state = {"q_absence_period": "irgendwas"}
    ls.translate_choice_state(state, "de", "en")
    assert state == {"q_absence_period": "irgendwas"}
    state = {"q_absence_period": "Ja"}
    ls.translate_choice_state(state, "de", "de")
    assert state == {"q_absence_period": "Ja"}
    ls.translate_choice_state({}, "de", "en")
    ls.translate_choice_state(state, "de", "xx")  # unknown language: no crash, no change
    assert state == {"q_absence_period": "Ja"}


def test_stale_halfday_editor_state_is_dropped_so_it_reseeds():
    state = {"blocked_day_halfday_editor_montag_mittwoch": {"edited_rows": {0: {"x": "Vormittag"}}}, "keep": 1}
    ls.translate_choice_state(state, "de", "en")
    assert state == {"keep": 1}


def mk(n: int) -> ZHAWModule:
    return ZHAWModule(
        modulname="Kurs A", wochentag="montag", startzeit="08:15", endzeit="10:00", ects=3,
        datum=date(2027, 3, 1) + timedelta(weeks=n), modul_nr="K1", kurs_nr="K1-1",
    )


def test_absence_period_stays_on_after_switching_the_language_in_the_app():
    mods = [mk(i) for i in range(3)]
    at = AppTest.from_string(SCRIPT, default_timeout=120)
    at.session_state["processed_modules_main"] = mods
    at.session_state["processed_modules"] = mods
    at.session_state["selected_module_keys"] = ["K1"]
    at.run()
    at.radio(key="q_absence_period").set_value(get_text("de", "guided.yes")).run()
    at.radio(key="q_blocked_days").set_value(get_text("de", "guided.yes")).run()
    assert not at.exception, at.exception
    assert any(d.key == "absence_start" for d in at.date_input)

    at.session_state["ui_language"] = "en"
    at.run()
    assert not at.exception, at.exception
    assert at.radio(key="q_absence_period").value == get_text("en", "guided.yes")
    assert at.radio(key="q_blocked_days").value == get_text("en", "guided.yes")
    assert any(d.key == "absence_start" for d in at.date_input), "absence period fell back to 'No'"

    at.session_state["ui_language"] = "fr"
    at.run()
    assert not at.exception, at.exception
    assert at.radio(key="q_absence_period").value == get_text("fr", "guided.yes")


def test_export_tab_stays_open_after_switching_the_language_in_the_app():
    mods = [mk(i) for i in range(3)]
    at = AppTest.from_string(SCRIPT, default_timeout=120)
    at.session_state["processed_modules_main"] = mods
    at.session_state["processed_modules"] = mods
    at.session_state["selected_module_keys"] = ["K1"]
    at.run()
    at.button(key="goto_export").click().run()
    assert at.session_state["main_tabs"] == get_text("de", "app.tab.export")

    for lang in ("en", "fr", "de"):
        at.session_state["ui_language"] = lang
        at.run()
        assert not at.exception, at.exception
        assert at.session_state["main_tabs"] == get_text(lang, "app.tab.export")
