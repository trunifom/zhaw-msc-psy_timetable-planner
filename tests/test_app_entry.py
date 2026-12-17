"""
Direct tests for the thin entry point src/app.py.

Three layers:

1. Pure helpers (`_main_tab_specs`, `_guided_flow_step_statuses`, `_sidebar_has_content`,
   `_follow_language_switch`, `_language_option_to_code`) are called directly.
2. Functions that draw widgets (`render_sidebar`, `_render_header_language_switcher`,
   `_render_step_progress_indicator`, the `main()` guard) run against a small recording stand-in for `st`
   (monkeypatched into `app.st`), so the exact widget calls and the session-state side effects can be asserted.
3. `main()` and the import-time bootstrap run end-to-end inside `streamlit.testing.v1.AppTest`. The script
   executes `src/app.py` via `runpy` as `__main__` (like `streamlit run`), so the page configuration, the early
   theme/language bootstrap and the backend-import guard run on every rerun - a plain `import app` would only run
   them once per process.

Everything that is switched on a settings flag is restored after each test (see `_isolate`).
"""

import sys
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import app
import app_settings
import plan_document
import ui_theme
import upload_section
from i18n import get_text
from language_state import CHOICE_WIDGETS
from models import ZHAWModule

SRC = str(Path(app.__file__).resolve().parent)
LANGS = ("de", "en", "fr")
UPLOAD_STUB_MARKER = "UPLOAD-STUB-MARKER"
BACKEND_MODULES = ("plan_document", "data_loader", "export", "models", "scheduler")

# session-state keys the direct (non-AppTest) tests touch; cleared around every test
_STATE_KEYS = (
    "ui_language",
    "ui_theme",
    "sidebar_theme_toggle",
    "header_language_selector",
    "_choice_state_language",
    "processed_modules",
    "selected_modules",
    "selection_mode",
    "q_absence_period",
    "q_blocked_days",
    "filter_weekdays",
    "main_tabs",
    "absence_blocked_day_halfdays",
    "unrelated_key",
)


@pytest.fixture(autouse=True)
def _isolate():
    """Clean session state before/after, and restore every setting / patched module attribute."""
    saved_settings = {name: getattr(app_settings, name) for name in dir(app_settings) if name.isupper()}
    saved_stub = upload_section._render_upload_section
    saved_modules = {name: sys.modules.get(name) for name in BACKEND_MODULES}
    for key in _STATE_KEYS:
        st.session_state.pop(key, None)
    yield
    for key in _STATE_KEYS:
        st.session_state.pop(key, None)
    for name, value in saved_settings.items():
        setattr(app_settings, name, value)
    upload_section._render_upload_section = saved_stub
    for name, module in saved_modules.items():
        if module is not None:
            sys.modules[name] = module


def label(lang: str, key: str, **kwargs) -> str:
    return get_text(lang, key, **kwargs)


# ============================================================ recording stand-in for `st`


class _Stopped(Exception):
    pass


class FakeSt:
    """Records the widget calls render_sidebar / the header switcher make on `app.st`."""

    def __init__(self, toggle_returns=None, selectbox_returns=None):
        self.session_state = st.session_state
        self.events: list[tuple] = []
        self._in_sidebar = False
        self.toggle_returns = toggle_returns
        self.selectbox_returns = selectbox_returns

    @property
    def sidebar(self):
        @contextmanager
        def ctx():
            self._in_sidebar = True
            self.events.append(("sidebar-enter",))
            try:
                yield
            finally:
                self._in_sidebar = False

        return ctx()

    def _rec(self, name, *args, **kwargs):
        self.events.append((name, args, kwargs, self._in_sidebar))

    def markdown(self, *args, **kwargs):
        self._rec("markdown", *args, **kwargs)

    def header(self, *args, **kwargs):
        self._rec("header", *args, **kwargs)

    def divider(self, *args, **kwargs):
        self._rec("divider", *args, **kwargs)

    def toggle(self, *args, **kwargs):
        self._rec("toggle", *args, **kwargs)
        return kwargs["value"] if self.toggle_returns is None else self.toggle_returns

    def selectbox(self, *args, **kwargs):
        self._rec("selectbox", *args, **kwargs)
        return kwargs["options"][0] if self.selectbox_returns is None else self.selectbox_returns

    def stop(self):
        self._rec("stop")
        raise _Stopped()

    def named(self, name):
        return [e for e in self.events if e[0] == name]


@pytest.fixture
def fake_st(monkeypatch):
    fake = FakeSt()
    monkeypatch.setattr(app, "st", fake)
    return fake


class FakeSlot:
    def __init__(self):
        self.calls: list[tuple] = []

    def markdown(self, body, **kwargs):
        self.calls.append((body, kwargs))


# ============================================================ _language_option_to_code


def test_language_option_mapping_is_endonym_to_code():
    assert app._language_option_to_code == {"Deutsch": "de", "English": "en", "Français": "fr"}


def test_language_option_mapping_order_matches_de_en_fr():
    assert list(app._language_option_to_code.values()) == ["de", "en", "fr"]


@pytest.mark.parametrize("lang", LANGS)
def test_language_option_labels_do_not_depend_on_the_active_language(lang):
    """Each language names itself by its endonym in every language block (the reverse lookup relies on it)."""
    for code in LANGS:
        assert label(lang, f"sidebar.language_option.{code}") in app._language_option_to_code


# ============================================================ _main_tab_specs


@pytest.mark.parametrize("raw", [True, False])
@pytest.mark.parametrize("placement", ["main", "sidebar"])
def test_main_tab_specs_keys_follow_the_two_flags(monkeypatch, raw, placement):
    monkeypatch.setattr(app.settings, "SHOW_RAW_DATA_TAB", raw)
    monkeypatch.setattr(app.settings, "EXPORT_SECTION_PLACEMENT", placement)
    expected = ["guided", "dashboard", "timetable", "conflicts"]
    if placement == "main":
        expected.append("export")
    if raw:
        expected.append("raw")
    assert [key for key, _label in app._main_tab_specs()] == expected


@pytest.mark.parametrize("lang", LANGS)
def test_main_tab_specs_labels_are_translated_per_language(monkeypatch, lang):
    monkeypatch.setattr(app.settings, "SHOW_RAW_DATA_TAB", True)
    monkeypatch.setattr(app.settings, "EXPORT_SECTION_PLACEMENT", "main")
    st.session_state["ui_language"] = lang
    specs = dict(app._main_tab_specs())
    assert specs == {
        "guided": label(lang, "app.tab.guided"),
        "dashboard": label(lang, "app.tab.dashboard"),
        "timetable": label(lang, "app.tab.timetable"),
        "conflicts": label(lang, "app.tab.conflicts"),
        "export": label(lang, "app.tab.export"),
        "raw": label(lang, "app.tab.raw"),
    }


def test_main_tab_specs_labels_are_distinct_so_tabs_can_be_told_apart(monkeypatch):
    monkeypatch.setattr(app.settings, "SHOW_RAW_DATA_TAB", True)
    for lang in LANGS:
        st.session_state["ui_language"] = lang
        labels = [lbl for _key, lbl in app._main_tab_specs()]
        assert len(set(labels)) == len(labels)


def test_main_tab_specs_defaults_without_language_are_german():
    assert [lbl for _key, lbl in app._main_tab_specs()][0] == label("de", "app.tab.guided")


def test_main_tab_specs_returns_a_fresh_list_each_call():
    first = app._main_tab_specs()
    first.append(("bogus", "x"))
    first.clear()
    assert [key for key, _ in app._main_tab_specs()][:4] == ["guided", "dashboard", "timetable", "conflicts"]


def test_main_tab_specs_guided_is_always_first_and_conflicts_precede_export(monkeypatch):
    monkeypatch.setattr(app.settings, "EXPORT_SECTION_PLACEMENT", "main")
    keys = [key for key, _ in app._main_tab_specs()]
    assert keys[0] == "guided"
    assert keys.index("conflicts") < keys.index("export")


def test_main_tab_specs_raw_tab_is_last_even_with_export_tab(monkeypatch):
    monkeypatch.setattr(app.settings, "SHOW_RAW_DATA_TAB", True)
    monkeypatch.setattr(app.settings, "EXPORT_SECTION_PLACEMENT", "main")
    assert [key for key, _ in app._main_tab_specs()][-2:] == ["export", "raw"]


def test_main_tab_specs_shipped_defaults_hide_raw_and_show_export():
    keys = [key for key, _ in app._main_tab_specs()]
    assert "raw" not in keys and "export" in keys


# ============================================================ _guided_flow_step_statuses


@pytest.mark.parametrize(
    ("has_file", "has_selection", "expected"),
    [
        (False, False, ["current", "upcoming", "upcoming", "upcoming"]),
        (False, True, ["current", "upcoming", "upcoming", "upcoming"]),  # a selection without a file cannot exist
        (True, False, ["done", "current", "upcoming", "upcoming"]),
        (True, True, ["done", "done", "current", "current"]),
    ],
)
def test_step_statuses_truth_table(has_file, has_selection, expected):
    assert [status for _label, status in app._guided_flow_step_statuses(has_file, has_selection)] == expected


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("flags", [(False, False), (True, False), (True, True)])
def test_step_labels_are_translated_and_stay_in_flow_order(lang, flags):
    st.session_state["ui_language"] = lang
    labels = [lbl for lbl, _s in app._guided_flow_step_statuses(*flags)]
    assert labels == [label(lang, f"app.step_progress.{k}") for k in ("upload", "select", "review", "export")]


def test_step_statuses_return_four_label_status_tuples():
    result = app._guided_flow_step_statuses(True, False)
    assert isinstance(result, list) and len(result) == 4
    assert all(isinstance(item, tuple) and len(item) == 2 for item in result)


def test_step_statuses_have_one_or_two_current_and_never_a_done_after_an_open_step():
    for has_file in (False, True):
        for has_selection in (False, True):
            statuses = [s for _l, s in app._guided_flow_step_statuses(has_file, has_selection)]
            assert statuses.count("current") in (1, 2)
            first_open = next(i for i, s in enumerate(statuses) if s != "done")
            assert "done" not in statuses[first_open:]


def test_step_statuses_use_only_the_three_known_values():
    seen = {s for f in (False, True) for sel in (False, True) for _l, s in app._guided_flow_step_statuses(f, sel)}
    assert seen == {"done", "current", "upcoming"}


def test_step_statuses_are_idempotent():
    assert app._guided_flow_step_statuses(True, True) == app._guided_flow_step_statuses(True, True)


def test_step_statuses_do_not_read_session_state_for_the_flags():
    st.session_state["processed_modules"] = ["something"]
    st.session_state["selected_modules"] = ["something"]
    assert [s for _l, s in app._guided_flow_step_statuses(False, False)][0] == "current"
    assert [s for _l, s in app._guided_flow_step_statuses(False, False)][1] == "upcoming"


# ============================================================ _render_step_progress_indicator

BADGE_DONE = 'class="zp-badge zp-badge-success"'
BADGE_CURRENT = 'class="zp-badge zp-badge-info"'
MUTED = '<span style="color: var(--zp-text-muted);">{}</span>'


def render_indicator(has_file, has_selection, lang="de"):
    st.session_state["ui_language"] = lang
    slot = FakeSlot()
    app._render_step_progress_indicator(slot, has_file, has_selection)
    assert len(slot.calls) == 1
    body, kwargs = slot.calls[0]
    assert kwargs == {"unsafe_allow_html": True}
    return body


def test_indicator_without_file_marks_only_the_first_step_current():
    body = render_indicator(False, False)
    assert body.count(BADGE_CURRENT) == 1 and BADGE_DONE not in body
    assert f"▶ {label('de', 'app.step_progress.upload')}" in body
    for key in ("select", "review", "export"):
        assert MUTED.format(label("de", f"app.step_progress.{key}")) in body


def test_indicator_after_upload_marks_upload_done_and_select_current():
    body = render_indicator(True, False)
    assert body.count(BADGE_DONE) == 1 and body.count(BADGE_CURRENT) == 1
    assert f"✓ {label('de', 'app.step_progress.upload')}" in body
    assert f"▶ {label('de', 'app.step_progress.select')}" in body
    assert MUTED.format(label("de", "app.step_progress.review")) in body


def test_indicator_with_selection_has_review_and_export_current_together():
    body = render_indicator(True, True)
    assert body.count(BADGE_DONE) == 2 and body.count(BADGE_CURRENT) == 2
    assert f"▶ {label('de', 'app.step_progress.review')}" in body
    assert f"▶ {label('de', 'app.step_progress.export')}" in body
    assert "color: var(--zp-text-muted)" not in body


@pytest.mark.parametrize("flags", [(False, False), (True, False), (True, True)])
def test_indicator_separates_the_four_steps_with_three_arrows(flags):
    body = render_indicator(*flags)
    assert body.count("&nbsp;→&nbsp;") == 3


@pytest.mark.parametrize("lang", LANGS)
def test_indicator_lists_the_steps_in_order_in_every_language(lang):
    body = render_indicator(True, False, lang)
    positions = [body.index(label(lang, f"app.step_progress.{k}")) for k in ("upload", "select", "review", "export")]
    assert positions == sorted(positions)


@pytest.mark.parametrize("flags", [(False, False), (True, False), (True, True)])
def test_indicator_never_relies_on_colour_alone_every_pill_has_a_glyph(flags):
    body = render_indicator(*flags)
    pills = body.count("zp-badge-success") + body.count("zp-badge-info")
    assert pills == body.count("✓ ") + body.count("▶ ")


def test_indicator_does_not_touch_session_state():
    st.session_state["unrelated_key"] = "keep"
    render_indicator(True, True)
    assert st.session_state["unrelated_key"] == "keep"


def test_indicator_is_deterministic_for_the_same_input():
    assert render_indicator(True, False) == render_indicator(True, False)


# ============================================================ _sidebar_has_content


@pytest.mark.parametrize("theme", [True, False])
@pytest.mark.parametrize("placement", ["main", "sidebar"])
def test_sidebar_has_content_truth_table(monkeypatch, theme, placement):
    monkeypatch.setattr(app.settings, "SHOW_THEME_SWITCHER", theme)
    monkeypatch.setattr(app.settings, "EXPORT_SECTION_PLACEMENT", placement)
    assert app._sidebar_has_content() is (theme or placement == "sidebar")


def test_sidebar_has_content_returns_a_real_bool(monkeypatch):
    monkeypatch.setattr(app.settings, "SHOW_THEME_SWITCHER", 1)
    assert app._sidebar_has_content() is True
    monkeypatch.setattr(app.settings, "SHOW_THEME_SWITCHER", 0)
    monkeypatch.setattr(app.settings, "EXPORT_SECTION_PLACEMENT", "main")
    assert app._sidebar_has_content() is False


def test_sidebar_is_empty_with_the_shipped_defaults():
    assert app._sidebar_has_content() is False


def test_unknown_export_placement_does_not_count_as_sidebar(monkeypatch):
    monkeypatch.setattr(app.settings, "SHOW_THEME_SWITCHER", False)
    monkeypatch.setattr(app.settings, "EXPORT_SECTION_PLACEMENT", "elsewhere")
    assert app._sidebar_has_content() is False


# ============================================================ render_sidebar (stubbed st)


@pytest.fixture
def export_calls(monkeypatch):
    calls = []
    monkeypatch.setattr(app, "render_export_section", lambda modules: calls.append(modules))
    return calls


def test_empty_sidebar_is_hidden_with_css_and_renders_nothing_else(monkeypatch, fake_st, export_calls):
    monkeypatch.setattr(app.settings, "SHOW_THEME_SWITCHER", False)
    monkeypatch.setattr(app.settings, "EXPORT_SECTION_PLACEMENT", "main")
    app.render_sidebar()
    assert [e[0] for e in fake_st.events] == ["markdown"]
    _name, args, kwargs, in_sidebar = fake_st.events[0]
    assert kwargs == {"unsafe_allow_html": True} and not in_sidebar
    css = args[0]
    for selector in (
        '[data-testid="stSidebar"]',
        '[data-testid="stSidebarCollapsedControl"]',
        '[data-testid="collapsedControl"]',
    ):
        assert selector in css
    assert "display: none !important" in css
    assert export_calls == []


def test_empty_sidebar_does_not_set_ui_theme(monkeypatch, fake_st):
    monkeypatch.setattr(app.settings, "SHOW_THEME_SWITCHER", False)
    app.render_sidebar()
    assert "ui_theme" not in st.session_state


def test_sidebar_with_theme_switcher_shows_header_and_toggle(monkeypatch, fake_st, export_calls):
    monkeypatch.setattr(app.settings, "SHOW_THEME_SWITCHER", True)
    monkeypatch.setattr(app.settings, "EXPORT_SECTION_PLACEMENT", "main")
    st.session_state["ui_theme"] = "light"
    app.render_sidebar()
    (header,) = fake_st.named("header")
    assert header[1] == (label("de", "sidebar.header"),) and header[3] is True
    (toggle,) = fake_st.named("toggle")
    assert toggle[1] == (label("de", "sidebar.theme_dark_toggle"),)
    assert toggle[2]["key"] == "sidebar_theme_toggle"
    assert toggle[2]["help"] == label("de", "sidebar.theme_help")
    assert toggle[2]["value"] is False
    assert fake_st.named("divider") == [] and export_calls == []


@pytest.mark.parametrize(("theme", "expected_value"), [("dark", True), ("light", False), ("sepia", False)])
def test_theme_toggle_starts_in_the_state_of_ui_theme(monkeypatch, fake_st, theme, expected_value):
    monkeypatch.setattr(app.settings, "SHOW_THEME_SWITCHER", True)
    st.session_state["ui_theme"] = theme
    app.render_sidebar()
    assert fake_st.named("toggle")[0][2]["value"] is expected_value


def test_theme_toggle_defaults_to_light_when_ui_theme_is_missing(monkeypatch, fake_st):
    monkeypatch.setattr(app.settings, "SHOW_THEME_SWITCHER", True)
    app.render_sidebar()
    assert fake_st.named("toggle")[0][2]["value"] is False
    assert st.session_state["ui_theme"] == "light"


@pytest.mark.parametrize(("toggled", "expected"), [(True, "dark"), (False, "light")])
def test_toggle_result_is_written_to_ui_theme(monkeypatch, toggled, expected):
    monkeypatch.setattr(app, "st", FakeSt(toggle_returns=toggled))
    monkeypatch.setattr(app.settings, "SHOW_THEME_SWITCHER", True)
    st.session_state["ui_theme"] = "light" if toggled else "dark"
    app.render_sidebar()
    assert st.session_state["ui_theme"] == expected


def test_toggle_repairs_an_invalid_ui_theme_value(monkeypatch):
    monkeypatch.setattr(app, "st", FakeSt())
    monkeypatch.setattr(app.settings, "SHOW_THEME_SWITCHER", True)
    st.session_state["ui_theme"] = "sepia"
    app.render_sidebar()
    assert st.session_state["ui_theme"] == "light"


@pytest.mark.parametrize("lang", LANGS)
def test_sidebar_texts_follow_the_ui_language(monkeypatch, fake_st, lang):
    monkeypatch.setattr(app.settings, "SHOW_THEME_SWITCHER", True)
    st.session_state["ui_language"] = lang
    app.render_sidebar()
    assert fake_st.named("header")[0][1] == (label(lang, "sidebar.header"),)
    assert fake_st.named("toggle")[0][1] == (label(lang, "sidebar.theme_dark_toggle"),)
    assert fake_st.named("toggle")[0][2]["help"] == label(lang, "sidebar.theme_help")


def test_sidebar_export_only_when_placement_is_sidebar_and_data_loaded(monkeypatch, fake_st, export_calls):
    monkeypatch.setattr(app.settings, "SHOW_THEME_SWITCHER", False)
    monkeypatch.setattr(app.settings, "EXPORT_SECTION_PLACEMENT", "sidebar")
    st.session_state["processed_modules"] = ["m1"]
    st.session_state["selected_modules"] = ["m1"]
    app.render_sidebar()
    assert export_calls == [["m1"]]
    assert len(fake_st.named("divider")) == 1
    assert fake_st.named("toggle") == []
    assert fake_st.named("header")[0][1] == (label("de", "sidebar.header"),)


def test_sidebar_export_is_skipped_without_processed_modules(monkeypatch, fake_st, export_calls):
    monkeypatch.setattr(app.settings, "EXPORT_SECTION_PLACEMENT", "sidebar")
    st.session_state["processed_modules"] = []
    app.render_sidebar()
    assert export_calls == [] and fake_st.named("divider") == []
    assert len(fake_st.named("header")) == 1


@pytest.mark.parametrize("selected", [None, []])
def test_sidebar_export_gets_an_empty_list_when_nothing_is_selected(monkeypatch, fake_st, export_calls, selected):
    monkeypatch.setattr(app.settings, "EXPORT_SECTION_PLACEMENT", "sidebar")
    st.session_state["processed_modules"] = ["m1"]
    st.session_state["selected_modules"] = selected
    app.render_sidebar()
    assert export_calls == [[]]


def test_sidebar_export_is_not_rendered_in_the_sidebar_when_placement_is_main(monkeypatch, fake_st, export_calls):
    monkeypatch.setattr(app.settings, "SHOW_THEME_SWITCHER", True)
    monkeypatch.setattr(app.settings, "EXPORT_SECTION_PLACEMENT", "main")
    st.session_state["processed_modules"] = ["m1"]
    app.render_sidebar()
    assert export_calls == []


def test_sidebar_with_both_theme_and_export_orders_header_toggle_divider(monkeypatch, fake_st, export_calls):
    monkeypatch.setattr(app.settings, "SHOW_THEME_SWITCHER", True)
    monkeypatch.setattr(app.settings, "EXPORT_SECTION_PLACEMENT", "sidebar")
    st.session_state["processed_modules"] = ["m1"]
    app.render_sidebar()
    names = [e[0] for e in fake_st.events if e[0] in ("sidebar-enter", "header", "toggle", "divider")]
    assert names == ["sidebar-enter", "header", "toggle", "divider"]
    assert len(export_calls) == 1


def test_sidebar_does_not_mutate_the_selection(monkeypatch, fake_st, export_calls):
    monkeypatch.setattr(app.settings, "EXPORT_SECTION_PLACEMENT", "sidebar")
    selection = ["a", "b"]
    st.session_state["processed_modules"] = ["a", "b"]
    st.session_state["selected_modules"] = selection
    app.render_sidebar()
    assert selection == ["a", "b"]


# ============================================================ _render_header_language_switcher (stubbed st)


@pytest.mark.parametrize(("lang", "index"), [("de", 0), ("en", 1), ("fr", 2)])
def test_header_switcher_preselects_the_active_language(fake_st, lang, index):
    st.session_state["ui_language"] = lang
    fake_st.selectbox_returns = ["Deutsch", "English", "Français"][index]
    app._render_header_language_switcher()
    (call,) = fake_st.named("selectbox")
    assert call[2]["index"] == index


def test_header_switcher_offers_the_three_endonyms_in_order(fake_st):
    app._render_header_language_switcher()
    assert fake_st.named("selectbox")[0][2]["options"] == ["Deutsch", "English", "Français"]


@pytest.mark.parametrize("lang", LANGS)
def test_header_switcher_label_and_help_follow_the_language(fake_st, lang):
    st.session_state["ui_language"] = lang
    app._render_header_language_switcher()
    (call,) = fake_st.named("selectbox")
    assert call[1] == (label(lang, "sidebar.language"),)
    assert call[2]["help"] == label(lang, "sidebar.language_help")
    assert call[2]["label_visibility"] == "collapsed"
    assert call[2]["key"] == "header_language_selector"


@pytest.mark.parametrize(("choice", "code"), [("Deutsch", "de"), ("English", "en"), ("Français", "fr")])
def test_header_switcher_writes_the_chosen_code_to_ui_language(monkeypatch, choice, code):
    monkeypatch.setattr(app, "st", FakeSt(selectbox_returns=choice))
    st.session_state["ui_language"] = "en" if code != "en" else "fr"
    app._render_header_language_switcher()
    assert st.session_state["ui_language"] == code


def test_header_switcher_defaults_to_german_without_state(fake_st):
    app._render_header_language_switcher()
    assert fake_st.named("selectbox")[0][2]["index"] == 0
    assert st.session_state["ui_language"] == "de"


def test_header_switcher_unknown_choice_raises_instead_of_silently_switching(monkeypatch):
    """The widget can only return one of its options; anything else is a programming error, not user input."""
    monkeypatch.setattr(app, "st", FakeSt(selectbox_returns="Klingon"))
    with pytest.raises(KeyError):
        app._render_header_language_switcher()


# ============================================================ _follow_language_switch


def test_first_run_only_records_the_current_language():
    st.session_state["ui_language"] = "en"
    st.session_state["q_absence_period"] = "Ja"
    app._follow_language_switch()
    assert st.session_state["_choice_state_language"] == "en"
    assert st.session_state["q_absence_period"] == "Ja"


def test_first_run_without_any_language_records_german():
    app._follow_language_switch()
    assert st.session_state["_choice_state_language"] == "de"


def test_language_change_translates_stored_choice_labels_once():
    st.session_state["ui_language"] = "de"
    app._follow_language_switch()
    st.session_state["q_absence_period"] = label("de", "guided.yes")
    st.session_state["selection_mode"] = label("de", "guided.mode.course")
    st.session_state["ui_language"] = "en"
    app._follow_language_switch()
    assert st.session_state["q_absence_period"] == label("en", "guided.yes")
    assert st.session_state["selection_mode"] == label("en", "guided.mode.course")
    assert st.session_state["_choice_state_language"] == "en"


def test_second_call_in_the_same_language_does_not_translate_again():
    st.session_state["ui_language"] = "de"
    app._follow_language_switch()
    st.session_state["ui_language"] = "en"
    app._follow_language_switch()
    # a value written back in German after the switch has been handled stays untouched by a repeated call
    st.session_state["q_absence_period"] = label("de", "guided.yes")
    app._follow_language_switch()
    app._follow_language_switch()
    assert st.session_state["q_absence_period"] == label("de", "guided.yes")


def test_chain_of_switches_keeps_the_meaning_de_en_fr_de():
    st.session_state["ui_language"] = "de"
    app._follow_language_switch()
    st.session_state["q_blocked_days"] = label("de", "guided.no")
    for lang in ("en", "fr", "de"):
        st.session_state["ui_language"] = lang
        app._follow_language_switch()
        assert st.session_state["q_blocked_days"] == label(lang, "guided.no")


def test_weekday_filter_list_is_translated_item_by_item():
    st.session_state["ui_language"] = "de"
    app._follow_language_switch()
    st.session_state["filter_weekdays"] = [label("de", "weekday.montag"), label("de", "weekday.freitag")]
    st.session_state["ui_language"] = "fr"
    app._follow_language_switch()
    assert st.session_state["filter_weekdays"] == [label("fr", "weekday.montag"), label("fr", "weekday.freitag")]


def test_active_main_tab_label_follows_the_language():
    st.session_state["ui_language"] = "de"
    app._follow_language_switch()
    st.session_state["main_tabs"] = label("de", "app.tab.conflicts")
    st.session_state["ui_language"] = "en"
    app._follow_language_switch()
    assert st.session_state["main_tabs"] == label("en", "app.tab.conflicts")


def test_blocked_day_halfday_dict_values_are_translated():
    st.session_state["ui_language"] = "de"
    app._follow_language_switch()
    st.session_state["absence_blocked_day_halfdays"] = {"montag": label("de", "guided.morning")}
    st.session_state["ui_language"] = "en"
    app._follow_language_switch()
    assert st.session_state["absence_blocked_day_halfdays"] == {"montag": label("en", "guided.morning")}


def test_unrelated_keys_and_unknown_values_pass_through_a_switch():
    st.session_state["ui_language"] = "de"
    app._follow_language_switch()
    st.session_state["unrelated_key"] = label("de", "guided.yes")
    st.session_state["selection_mode"] = "Freitext, kein Label"
    st.session_state["ui_language"] = "en"
    app._follow_language_switch()
    assert st.session_state["unrelated_key"] == label("de", "guided.yes")
    assert st.session_state["selection_mode"] == "Freitext, kein Label"


def test_unknown_previous_language_is_a_noop_but_still_records_the_new_one():
    st.session_state["_choice_state_language"] = "xx"
    st.session_state["ui_language"] = "en"
    st.session_state["q_absence_period"] = "Ja"
    app._follow_language_switch()
    assert st.session_state["q_absence_period"] == "Ja"
    assert st.session_state["_choice_state_language"] == "en"


def test_no_widget_key_present_means_nothing_to_translate_and_no_error():
    st.session_state["ui_language"] = "de"
    app._follow_language_switch()
    st.session_state["ui_language"] = "fr"
    app._follow_language_switch()
    assert st.session_state["_choice_state_language"] == "fr"
    assert all(key not in st.session_state for key in CHOICE_WIDGETS)


def test_follow_language_switch_returns_none():
    assert app._follow_language_switch() is None


# ============================================================ _keep_main_tab


def test_keep_main_tab_is_a_noop_callback():
    st.session_state["main_tabs"] = "x"
    assert app._keep_main_tab() is None
    assert st.session_state["main_tabs"] == "x"


# ============================================================ main(): backend guard (stubbed st)


def test_main_stops_before_rendering_anything_when_backend_modules_are_missing(monkeypatch):
    fake = FakeSt()
    monkeypatch.setattr(app, "st", fake)
    monkeypatch.setattr(app, "MODULES_AVAILABLE", False)

    def boom(*_a, **_k):
        raise AssertionError("must not render after the guard")

    for name in ("render_sidebar", "_render_upload_section", "_render_survey_widget", "_render_feedback_widget"):
        monkeypatch.setattr(app, name, boom)
    with pytest.raises(_Stopped):
        app.main()
    assert [e[0] for e in fake.events] == ["stop"]


def test_main_follows_a_language_switch_even_before_the_guard(monkeypatch):
    monkeypatch.setattr(app, "st", FakeSt())
    monkeypatch.setattr(app, "MODULES_AVAILABLE", False)
    st.session_state["_choice_state_language"] = "de"
    st.session_state["ui_language"] = "en"
    st.session_state["q_absence_period"] = label("de", "guided.yes")
    with pytest.raises(_Stopped):
        app.main()
    assert st.session_state["q_absence_period"] == label("en", "guided.yes")


def test_modules_available_is_true_when_the_import_succeeded():
    assert app.MODULES_AVAILABLE is True


# ============================================================ AppTest helpers


SCRIPT_TEMPLATE = """
import sys
import runpy
import streamlit as st
sys.path.insert(0, r"__SRC__")
import app_settings
import upload_section
__PRE__
_orig_page_config = st.set_page_config
def _record_page_config(*args, **kwargs):
    st.session_state["_page_config"] = kwargs
    return _orig_page_config(*args, **kwargs)
st.set_page_config = _record_page_config
try:
    runpy.run_path(r"__SRC__/app.py", run_name="__main__")
finally:
    st.set_page_config = _orig_page_config
"""

STUB_UPLOAD = f"""
upload_section._render_upload_section = lambda: st.markdown("{UPLOAD_STUB_MARKER}")
"""


def run_entry(pre="", state=None, stub_upload=True, timeout=90) -> AppTest:
    script = SCRIPT_TEMPLATE.replace("__SRC__", SRC).replace("__PRE__", (STUB_UPLOAD if stub_upload else "") + pre)
    at = AppTest.from_string(script, default_timeout=timeout)
    for key, value in (state or {}).items():
        at.session_state[key] = value
    at.run()
    return at


def mk(module="SM1", number=1, first=date(2027, 3, 1), weekday="montag", start="08:15", end="10:00", sessions=2):
    return [
        ZHAWModule(
            modulname=f"{module}-{number} Kurs",
            wochentag=weekday,
            startzeit=start,
            endzeit=end,
            ects=3,
            datum=first + timedelta(weeks=i),
            modul_nr=module,
            kurs_nr=f"{module}-{number}",
        )
        for i in range(sessions)
    ]


def loaded_state(modules, selected=()):
    return {
        "processed_modules_main": modules,
        "processed_modules": modules,
        "selected_module_keys": list(selected),
    }


def md_values(at):
    return [m.value for m in at.markdown]


def widget_markdown(at):
    """Markdown blocks without the design-system stylesheet (which mentions every widget class on purpose)."""
    return [v for v in md_values(at) if ":root {" not in v]


def tab_labels(at):
    return [tab.label for tab in at.tabs]


def step_markdown(at):
    for value in md_values(at):
        if "zp-badge" in value and "&nbsp;→&nbsp;" in value:
            return value
    return None


def sidebar_headers(at):
    return [h.value for h in at.sidebar.header]


def default_tab_labels(lang):
    return [label(lang, f"app.tab.{k}") for k in ("guided", "dashboard", "timetable", "conflicts", "export")]


# ============================================================ main(): fresh visit


def test_fresh_visit_renders_without_exception_and_with_the_german_title():
    at = run_entry()
    assert not at.exception
    assert [t.value for t in at.title] == [label("de", "app.title")]
    assert label("de", "app.subtitle") in md_values(at)


def test_fresh_visit_shows_the_five_default_tabs_in_order():
    at = run_entry()
    assert tab_labels(at) == default_tab_labels("de")


def test_fresh_visit_shows_the_real_upload_card_without_stub():
    at = run_entry(stub_upload=False)
    assert not at.exception
    assert any(label("de", "upload.card_title") in v for v in md_values(at))
    assert at.session_state["processed_modules"] == []


def test_stubbed_upload_card_is_rendered_before_the_quickstart_text():
    at = run_entry()
    values = md_values(at)
    assert UPLOAD_STUB_MARKER in values
    assert values.index(UPLOAD_STUB_MARKER) < values.index(label("de", "app.quickstart_text"))


def test_fresh_visit_quickstart_is_expanded_and_step_one_is_current():
    at = run_entry()
    (quickstart,) = [e for e in at.expander if e.label == label("de", "app.quickstart_title")]
    assert quickstart.proto.expanded is True
    body = step_markdown(at)
    assert f"▶ {label('de', 'app.step_progress.upload')}" in body
    assert BADGE_DONE not in body


def test_fresh_visit_shows_the_survey_tab_and_the_bug_tab_below_it_by_default():
    at = run_entry()
    values = widget_markdown(at)
    assert any("zp-survey" in v for v in values)
    assert any('class="zp-feedback zp-bug zp-feedback-bug-below"' in v for v in values)


def test_feedback_widget_flag_off_removes_the_bug_tab():
    at = run_entry("app_settings.SHOW_FEEDBACK_WIDGET = False")
    assert not at.exception
    assert not any("zp-bug" in v for v in widget_markdown(at))


@pytest.mark.parametrize("feedback_on", [True, False])
def test_a_crash_shows_a_plain_hint_and_is_still_raised(feedback_on):
    at = run_entry(
        f"app_settings.SHOW_FEEDBACK_WIDGET = {feedback_on}\n"
        "upload_section._render_upload_section = lambda: 1 / 0\n",
        stub_upload=False,
    )
    assert at.exception, "the error still reaches Streamlit (server log, AppTest)"
    errors = [e.value for e in at.error]
    expected = label("de", "app.crash_hint") if feedback_on else label("de", "app.crash_hint_email", email=__import__("app_settings").FEEDBACK_EMAIL)
    assert expected in errors
    # the bug tab is drawn before the page content, so it is there when it is needed
    assert any("zp-bug" in v for v in widget_markdown(at)) is feedback_on


def test_feedback_widget_flag_adds_the_feedback_tab():
    at = run_entry("app_settings.SHOW_FEEDBACK_WIDGET = True")
    assert not at.exception
    feedback = [v for v in widget_markdown(at) if "zp-feedback" in v and "zp-survey" not in v]
    assert len(feedback) == 1


def test_survey_flag_off_removes_the_survey_tab():
    at = run_entry("app_settings.SHOW_SURVEY_WIDGET = False")
    assert not any("zp-survey" in v for v in widget_markdown(at))


def test_fresh_visit_hides_the_empty_sidebar_with_css():
    at = run_entry()
    css = [v for v in widget_markdown(at) if '[data-testid="stSidebar"]' in v]
    assert len(css) == 1 and "display: none !important" in css[0]
    assert sidebar_headers(at) == []
    assert len(at.sidebar.toggle) == 0


def test_language_selector_and_theme_toggle_are_off_by_default():
    at = run_entry()
    assert all(sb.key != "header_language_selector" for sb in at.selectbox)
    assert len(at.sidebar.toggle) == 0


def test_without_file_export_tab_explains_that_a_file_is_needed():
    at = run_entry()
    assert label("de", "export.subheader") in [s.value for s in at.subheader]
    assert label("de", "export.no_file") in [i.value for i in at.info]


def test_wochenplan_tab_always_has_its_subheader_even_without_selection():
    """Regression: the tab used to have no title at all until something was selected."""
    at = run_entry()
    assert label("de", "timetable.subheader") in [s.value for s in at.subheader]


def test_all_tab_subheaders_present_without_data():
    at = run_entry()
    subs = [s.value for s in at.subheader]
    for key in ("guided.subheader", "dashboard.subheader", "timetable.subheader", "conflicts.subheader"):
        assert label("de", key) in subs, key


def test_page_config_is_wide_graduation_cap_and_translated_title():
    at = run_entry()
    cfg = at.session_state["_page_config"]
    assert cfg["page_title"] == label("de", "app.page_title")
    assert cfg["layout"] == "wide"
    assert cfg["page_icon"] == "🎓"
    assert cfg["initial_sidebar_state"] == "auto"


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_page_title_follows_the_session_language(lang):
    at = run_entry(state={"ui_language": lang})
    assert at.session_state["_page_config"]["page_title"] == label(lang, "app.page_title")
    assert [t.value for t in at.title] == [label(lang, "app.title")]


@pytest.mark.parametrize("lang", LANGS)
def test_all_visible_entry_texts_exist_in_the_language(lang):
    at = run_entry(state={"ui_language": lang})
    assert not at.exception
    assert tab_labels(at) == default_tab_labels(lang)
    assert any(e.label == label(lang, "app.quickstart_title") for e in at.expander)
    assert label(lang, "app.quickstart_text") in md_values(at)


# ============================================================ main(): settings flags


def test_raw_data_flag_adds_the_raw_tab_last():
    at = run_entry("app_settings.SHOW_RAW_DATA_TAB = True")
    assert not at.exception
    assert tab_labels(at)[-1] == label("de", "app.tab.raw")
    assert len(tab_labels(at)) == 6


def test_sidebar_export_placement_removes_the_export_tab_and_shows_the_sidebar():
    at = run_entry('app_settings.EXPORT_SECTION_PLACEMENT = "sidebar"')
    assert not at.exception
    assert label("de", "app.tab.export") not in tab_labels(at)
    assert sidebar_headers(at) == [label("de", "sidebar.header")]
    assert not any('[data-testid="stSidebar"]' in v for v in widget_markdown(at))


def test_sidebar_export_placement_with_data_renders_the_export_section_in_the_sidebar():
    at = run_entry('app_settings.EXPORT_SECTION_PLACEMENT = "sidebar"', loaded_state(mk(), ["SM1"]))
    assert not at.exception
    assert label("de", "export.subheader") in [s.value for s in at.sidebar.subheader]


def test_main_placement_with_data_renders_the_export_section_in_the_tab_not_the_info():
    at = run_entry(state=loaded_state(mk(), ["SM1"]))
    assert not at.exception
    assert label("de", "export.no_file") not in [i.value for i in at.info]
    assert label("de", "export.subheader") in [s.value for s in at.subheader]


def test_quickstart_default_collapsed_flag_collapses_a_fresh_session():
    at = run_entry("app_settings.QUICKSTART_DEFAULT_EXPANDED = False")
    (quickstart,) = [e for e in at.expander if e.label == label("de", "app.quickstart_title")]
    assert quickstart.proto.expanded is False


def test_quickstart_folds_away_once_a_file_is_loaded():
    at = run_entry(state=loaded_state(mk()))
    (quickstart,) = [e for e in at.expander if e.label == label("de", "app.quickstart_title")]
    assert quickstart.proto.expanded is False
    assert label("de", "app.purpose_short") in md_values(at)  # still there for whoever opens it


def test_extended_quickstart_captions_follow_the_flag():
    on = run_entry("app_settings.SHOW_EXTENDED_QUICKSTART = True")
    off = run_entry("app_settings.SHOW_EXTENDED_QUICKSTART = False")
    captions_on = [c.value for c in on.caption]
    captions_off = [c.value for c in off.caption]
    for key in ("app.quickstart_meta", "app.quickstart_disclaimer"):
        assert label("de", key) in captions_on
        assert label("de", key) not in captions_off


def test_step_progress_flag_off_removes_the_indicator():
    at = run_entry("app_settings.SHOW_STEP_PROGRESS_INDICATOR = False")
    assert not at.exception
    assert step_markdown(at) is None


def test_step_progress_flag_on_shows_exactly_one_indicator():
    at = run_entry()
    assert sum(1 for v in md_values(at) if "&nbsp;→&nbsp;" in v) == 1


# ============================================================ main(): with data / selection


def test_step_indicator_after_upload_without_selection():
    at = run_entry(state=loaded_state(mk()))
    body = step_markdown(at)
    assert f"✓ {label('de', 'app.step_progress.upload')}" in body
    assert f"▶ {label('de', 'app.step_progress.select')}" in body
    assert MUTED.format(label("de", "app.step_progress.review")) in body


def test_step_indicator_reflects_the_selection_made_in_the_same_rerun():
    at = run_entry(state=loaded_state(mk(), ["SM1"]))
    assert [m.kurs_nr for m in at.session_state["selected_modules"]] == ["SM1-1", "SM1-1"]
    body = step_markdown(at)
    assert body.count(BADGE_DONE) == 2 and body.count(BADGE_CURRENT) == 2
    assert f"▶ {label('de', 'app.step_progress.export')}" in body


def test_step_indicator_is_filled_into_the_slot_reserved_below_the_quickstart():
    at = run_entry(state=loaded_state(mk(), ["SM1"]))
    values = md_values(at)
    quickstart_index = values.index(label("de", "app.quickstart_text"))
    step_index = next(i for i, v in enumerate(values) if "&nbsp;→&nbsp;" in v)
    assert step_index > quickstart_index


def test_selection_flows_into_the_conflict_analysis():
    modules = mk("SM1", 1) + mk("SM2", 1)  # same weekday and time on the same dates -> clash
    at = run_entry(state=loaded_state(modules, ["SM1", "SM2"]))
    assert not at.exception
    assert len(at.session_state["selected_modules"]) == 4
    assert label("de", "conflicts.subheader") in [s.value for s in at.subheader]
    assert any("SM1-1" in v and "SM2-1" in v for v in md_values(at))


def test_selection_without_conflict_shows_no_conflict_pair_text():
    modules = mk("SM1", 1) + mk("SM2", 1, first=date(2027, 3, 2), weekday="dienstag")
    at = run_entry(state=loaded_state(modules, ["SM1", "SM2"]))
    assert not at.exception
    assert not any("SM1-1" in v and "SM2-1" in v and "überschneiden" in v for v in md_values(at))


def test_main_is_stable_across_reruns_and_keeps_the_selection():
    at = run_entry(state=loaded_state(mk(), ["SM1"]))
    first = [m.kurs_nr for m in at.session_state["selected_modules"]]
    at.run()
    assert not at.exception
    assert [m.kurs_nr for m in at.session_state["selected_modules"]] == first
    assert sum(1 for v in md_values(at) if "&nbsp;→&nbsp;" in v) == 1


def test_main_tab_state_key_exists_after_the_tabs_are_built():
    at = run_entry()
    assert "main_tabs" in at.session_state


# ============================================================ language switching (AppTest)

SWITCHER = "app_settings.SHOW_LANGUAGE_SWITCHER = True\napp_settings.SHOW_THEME_SWITCHER = True"


def test_language_selector_is_in_the_header_with_the_three_endonyms():
    at = run_entry(SWITCHER)
    box = at.selectbox(key="header_language_selector")
    assert box.options == ["Deutsch", "English", "Français"]
    assert box.value == "Deutsch"
    assert box.label == label("de", "sidebar.language")


@pytest.mark.parametrize(("choice", "code"), [("English", "en"), ("Français", "fr")])
def test_switching_language_updates_title_tabs_and_quickstart_in_the_same_run(choice, code):
    at = run_entry(SWITCHER)
    at.selectbox(key="header_language_selector").select(choice).run()
    assert not at.exception
    assert at.session_state["ui_language"] == code
    assert [t.value for t in at.title] == [label(code, "app.title")]
    assert tab_labels(at) == default_tab_labels(code)
    assert any(e.label == label(code, "app.quickstart_title") for e in at.expander)
    assert label(code, "app.subtitle") in md_values(at)


def test_sidebar_texts_switch_language_immediately_not_one_rerun_late():
    """Regression: the sidebar header/toggle labels (rendered above the language switcher) lagged one rerun."""
    at = run_entry(SWITCHER)
    assert sidebar_headers(at) == [label("de", "sidebar.header")]
    at.selectbox(key="header_language_selector").select("English").run()
    assert sidebar_headers(at) == [label("en", "sidebar.header")]
    assert at.sidebar.toggle[0].label == label("en", "sidebar.theme_dark_toggle")
    at.selectbox(key="header_language_selector").select("Français").run()
    assert sidebar_headers(at) == [label("fr", "sidebar.header")]
    assert at.sidebar.toggle[0].label == label("fr", "sidebar.theme_dark_toggle")


def test_full_cycle_de_en_fr_de_ends_up_in_german_again():
    at = run_entry(SWITCHER)
    for choice, code in (("English", "en"), ("Français", "fr"), ("Deutsch", "de")):
        at.selectbox(key="header_language_selector").select(choice).run()
        assert not at.exception
        assert [t.value for t in at.title] == [label(code, "app.title")]
    assert at.selectbox(key="header_language_selector").value == "Deutsch"


def test_step_indicator_is_translated_after_a_switch():
    at = run_entry(SWITCHER, loaded_state(mk(), ["SM1"]))
    at.selectbox(key="header_language_selector").select("English").run()
    body = step_markdown(at)
    assert f"▶ {label('en', 'app.step_progress.review')}" in body
    assert label("de", "app.step_progress.review") not in body


def test_stored_choice_labels_follow_the_language_switch_through_the_whole_app():
    at = run_entry(SWITCHER, {**loaded_state(mk(), ["SM1"]), "q_absence_period": label("de", "guided.yes")})
    assert not at.exception
    at.selectbox(key="header_language_selector").select("English").run()
    assert not at.exception
    assert at.session_state["q_absence_period"] == label("en", "guided.yes")
    assert at.session_state["_choice_state_language"] == "en"
    at.selectbox(key="header_language_selector").select("Français").run()
    assert at.session_state["q_absence_period"] == label("fr", "guided.yes")


def test_selection_survives_a_language_switch():
    at = run_entry(SWITCHER, loaded_state(mk(), ["SM1"]))
    at.selectbox(key="header_language_selector").select("English").run()
    assert [m.kurs_nr for m in at.session_state["selected_modules"]] == ["SM1-1", "SM1-1"]


def test_language_selector_keeps_the_session_language_on_a_plain_rerun():
    at = run_entry(SWITCHER, {"ui_language": "fr"})
    assert at.selectbox(key="header_language_selector").value == "Français"
    at.run()
    assert at.selectbox(key="header_language_selector").value == "Français"
    assert [t.value for t in at.title] == [label("fr", "app.title")]


# ============================================================ early bootstrap


def test_bootstrap_default_theme_dark_applies_to_a_new_session_css():
    at = run_entry('app_settings.DEFAULT_THEME = "dark"')
    assert at.session_state["ui_theme"] == "dark"
    assert f"--zp-bg: {ui_theme.THEME_TOKENS['dark']['bg']};" in md_values(at)[0]


def test_bootstrap_default_theme_light_is_the_shipped_default():
    at = run_entry()
    assert at.session_state["ui_theme"] == "light"
    assert f"--zp-bg: {ui_theme.THEME_TOKENS['light']['bg']};" in md_values(at)[0]


def test_bootstrap_auto_theme_without_browser_signal_falls_back_to_light():
    at = run_entry('app_settings.DEFAULT_THEME = "auto"')
    assert at.session_state["ui_theme"] == "light"


def test_bootstrap_keeps_an_existing_ui_theme():
    at = run_entry(state={"ui_theme": "dark"})
    assert at.session_state["ui_theme"] == "dark"
    assert f"--zp-bg: {ui_theme.THEME_TOKENS['dark']['bg']};" in md_values(at)[0]


def test_theme_toggle_in_sidebar_switches_the_css_in_the_same_rerun():
    at = run_entry(SWITCHER)
    toggle = at.sidebar.toggle(key="sidebar_theme_toggle")
    assert toggle.value is False and toggle.label == label("de", "sidebar.theme_dark_toggle")
    toggle.set_value(True).run()
    assert at.session_state["ui_theme"] == "dark"
    assert f"--zp-bg: {ui_theme.THEME_TOKENS['dark']['bg']};" in md_values(at)[0]
    at.sidebar.toggle(key="sidebar_theme_toggle").set_value(False).run()
    assert at.session_state["ui_theme"] == "light"
    assert f"--zp-bg: {ui_theme.THEME_TOKENS['light']['bg']};" in md_values(at)[0]


def test_theme_toggle_starts_checked_when_the_session_theme_is_dark():
    at = run_entry(SWITCHER, {"ui_theme": "dark"})
    assert at.sidebar.toggle(key="sidebar_theme_toggle").value is True


def test_sidebar_toggle_state_is_ignored_when_the_theme_switcher_is_disabled():
    at = run_entry("app_settings.SHOW_THEME_SWITCHER = False", {"sidebar_theme_toggle": True})
    assert at.session_state["ui_theme"] == "light"


def test_header_selector_state_is_ignored_when_the_language_switcher_is_disabled():
    at = run_entry("app_settings.SHOW_LANGUAGE_SWITCHER = False", {"header_language_selector": "English"})
    assert at.session_state["ui_language"] == "de"
    assert [t.value for t in at.title] == [label("de", "app.title")]


def test_unknown_header_selector_value_is_ignored_by_the_bootstrap():
    at = run_entry("app_settings.SHOW_LANGUAGE_SWITCHER = True", {"header_language_selector": "Klingon"})
    assert at.session_state["ui_language"] == "de"


def test_session_state_defaults_exist_after_the_first_run():
    at = run_entry()
    for key, expected in (
        ("processed_modules", []),
        ("selected_modules", []),
        ("selected_module_keys", []),
        ("ui_language", "de"),
        ("_choice_state_language", "de"),
    ):
        assert at.session_state[key] == expected, key


# ============================================================ import-failure path


@pytest.mark.parametrize("missing", BACKEND_MODULES)
def test_missing_backend_module_shows_the_friendly_error_and_stops(missing):
    at = run_entry(f'sys.modules["{missing}"] = None', stub_upload=False)
    assert not at.exception  # no traceback shown to the student
    assert len(at.error) == 1
    message = at.error[0].value
    assert message.startswith(label("de", "system.backend_missing", error="").strip())
    assert missing in message  # the underlying ImportError text is appended
    # the script stopped: nothing of the page was built
    assert len(at.title) == 0 and len(at.tabs) == 0 and len(at.expander) == 0


def test_import_failure_message_is_german_regardless_of_session_language():
    at = run_entry('sys.modules["plan_document"] = None', state={"ui_language": "en"}, stub_upload=False)
    assert at.error[0].value.startswith("Systemfehler: Backend-Module fehlen.")


def test_import_failure_does_not_render_the_survey_or_the_sidebar_css():
    at = run_entry('sys.modules["scheduler"] = None', stub_upload=False)
    assert md_values(at) == []


def test_app_recovers_once_the_missing_module_is_available_again():
    broken = run_entry('sys.modules["plan_document"] = None', stub_upload=False)
    assert len(broken.error) == 1
    sys.modules["plan_document"] = plan_document
    healthy = run_entry()
    assert len(healthy.error) == 0 and [t.value for t in healthy.title] == [label("de", "app.title")]
