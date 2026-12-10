"""
Direct tests for src/app_state.py: the initial theme choice
(_context_theme_type, _resolve_default_theme) and init_session_state(), which
creates every documented session-state key exactly once and never overwrites a
value that is already there.
"""

from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import app_state

SRC = str(Path(app_state.__file__).resolve().parent)

DEFAULTS = {
    "raw_data": None,
    "raw_data_file_id": None,
    "processed_modules_main": [],
    "raw_data_zusatz": None,
    "raw_data_zusatz_file_id": None,
    "processed_modules_zusatz": [],
    "zusatz_uploader_version": 0,
    "processed_modules": [],
    "conflicts": [],
    "selected_modules": [],
    "filters_initialized": False,
    "selected_module_keys": [],
    "excluded_module_components": [],
    "selected_course_bases": [],
    "selected_row_ids": [],
    "ui_language": "de",
    "ui_theme": "light",
}


@pytest.fixture(autouse=True)
def clean_state(monkeypatch):
    """No documented key survives from or into another test; the theme setting is the shipped default."""

    def clear():
        for key in DEFAULTS:
            if key in st.session_state:
                del st.session_state[key]

    clear()
    monkeypatch.setattr(app_state.settings, "DEFAULT_THEME", "light")
    yield
    clear()


# --------------------------------------------------------------------------
# _context_theme_type
# --------------------------------------------------------------------------


class _Theme:
    def __init__(self, value):
        self.type = value


class _Context:
    def __init__(self, value):
        self.theme = _Theme(value)


@pytest.mark.parametrize("value", ["light", "dark"])
def test_context_theme_type_returns_the_browser_theme(monkeypatch, value):
    monkeypatch.setattr(st, "context", _Context(value))
    assert app_state._context_theme_type() == value


def test_context_theme_type_returns_none_while_streamlit_has_no_signal_yet(monkeypatch):
    monkeypatch.setattr(st, "context", _Context(None))
    assert app_state._context_theme_type() is None


def test_context_theme_type_passes_unexpected_values_through_unchanged(monkeypatch):
    # Validation is _resolve_default_theme's job, not this function's.
    monkeypatch.setattr(st, "context", _Context("sepia"))
    assert app_state._context_theme_type() == "sepia"


def test_context_theme_type_returns_none_on_old_streamlit_without_context(monkeypatch):
    class OldContext:
        @property
        def theme(self):
            raise AttributeError("module 'streamlit' has no attribute 'theme'")

    monkeypatch.setattr(st, "context", OldContext())
    assert app_state._context_theme_type() is None


def test_context_theme_type_returns_none_when_context_attribute_is_missing(monkeypatch):
    monkeypatch.delattr(st, "context")
    assert app_state._context_theme_type() is None


@pytest.mark.parametrize("error", [RuntimeError("no session"), KeyError("theme"), ValueError("x"), TypeError("y")])
def test_context_theme_type_swallows_any_error(monkeypatch, error):
    class Broken:
        @property
        def theme(self):
            raise error

    monkeypatch.setattr(st, "context", Broken())
    assert app_state._context_theme_type() is None


def test_context_theme_type_outside_a_running_app_never_raises():
    assert app_state._context_theme_type() in (None, "light", "dark")


# --------------------------------------------------------------------------
# _resolve_default_theme
# --------------------------------------------------------------------------

SIGNALS = [None, "light", "dark", "", "Dark", "system", "auto", 1]


@pytest.mark.parametrize("signal", SIGNALS)
@pytest.mark.parametrize("fixed", ["light", "dark"])
def test_resolve_default_theme_fixed_setting_wins_over_any_signal(monkeypatch, fixed, signal):
    monkeypatch.setattr(app_state.settings, "DEFAULT_THEME", fixed)
    assert app_state._resolve_default_theme(signal) == fixed


@pytest.mark.parametrize(
    "signal,expected",
    [("light", "light"), ("dark", "dark"), (None, "light"), ("", "light"), ("Dark", "light"), ("system", "light"),
     ("auto", "light"), (1, "light")],
)
def test_resolve_default_theme_auto_follows_only_valid_signals(monkeypatch, signal, expected):
    monkeypatch.setattr(app_state.settings, "DEFAULT_THEME", "auto")
    assert app_state._resolve_default_theme(signal) == expected


def test_resolve_default_theme_signal_defaults_to_none(monkeypatch):
    monkeypatch.setattr(app_state.settings, "DEFAULT_THEME", "auto")
    assert app_state._resolve_default_theme() == "light"


@pytest.mark.parametrize("setting", ["", "Dark", "browser", None])
def test_resolve_default_theme_unrecognised_setting_behaves_like_auto(monkeypatch, setting):
    monkeypatch.setattr(app_state.settings, "DEFAULT_THEME", setting)
    assert app_state._resolve_default_theme("dark") == "dark"
    assert app_state._resolve_default_theme(None) == "light"


def test_resolve_default_theme_reads_the_setting_at_call_time(monkeypatch):
    monkeypatch.setattr(app_state.settings, "DEFAULT_THEME", "light")
    assert app_state._resolve_default_theme("dark") == "light"
    monkeypatch.setattr(app_state.settings, "DEFAULT_THEME", "dark")
    assert app_state._resolve_default_theme("light") == "dark"


def test_resolve_default_theme_only_returns_light_or_dark(monkeypatch):
    for setting in ("auto", "light", "dark", "weird"):
        monkeypatch.setattr(app_state.settings, "DEFAULT_THEME", setting)
        for signal in SIGNALS:
            assert app_state._resolve_default_theme(signal) in ("light", "dark")


def test_shipped_default_theme_is_one_of_the_documented_values():
    import app_settings

    assert app_settings.DEFAULT_THEME in ("auto", "light", "dark")


# --------------------------------------------------------------------------
# init_session_state
# --------------------------------------------------------------------------


def test_init_creates_every_documented_key_with_its_default():
    app_state.init_session_state()
    for key, expected in DEFAULTS.items():
        assert key in st.session_state, key
        assert st.session_state[key] == expected, key


def test_init_defaults_have_the_expected_types():
    app_state.init_session_state()
    assert st.session_state["raw_data"] is None
    assert st.session_state["zusatz_uploader_version"] == 0
    assert isinstance(st.session_state["zusatz_uploader_version"], int)
    assert st.session_state["filters_initialized"] is False
    assert st.session_state["ui_language"] == "de"
    for key in ("processed_modules_main", "processed_modules_zusatz", "processed_modules", "conflicts",
                "selected_modules", "selected_module_keys", "excluded_module_components",
                "selected_course_bases", "selected_row_ids"):
        assert isinstance(st.session_state[key], list), key


def test_init_does_not_create_keys_beyond_the_documented_ones():
    before = set(st.session_state.keys())
    app_state.init_session_state()
    created = set(st.session_state.keys()) - before
    assert created == set(DEFAULTS)


def test_init_is_idempotent():
    app_state.init_session_state()
    snapshot = {key: st.session_state[key] for key in DEFAULTS}
    app_state.init_session_state()
    app_state.init_session_state()
    assert {key: st.session_state[key] for key in DEFAULTS} == snapshot


@pytest.mark.parametrize("key", sorted(DEFAULTS))
def test_init_never_overwrites_an_existing_value(key):
    sentinel = object()
    st.session_state[key] = sentinel
    app_state.init_session_state()
    assert st.session_state[key] is sentinel
    # all the other keys were still created
    for other, expected in DEFAULTS.items():
        if other != key:
            assert st.session_state[other] == expected, other


@pytest.mark.parametrize(
    "key,value",
    [
        ("raw_data", 0),
        ("raw_data_file_id", ""),
        ("processed_modules_main", ["x"]),
        ("zusatz_uploader_version", 7),
        ("filters_initialized", True),
        ("selected_module_keys", ["A1", "B1"]),
        ("excluded_module_components", ["A1::fam"]),
        ("selected_course_bases", ["Statistik II"]),
        ("selected_row_ids", [3, 1]),
        ("ui_language", "fr"),
        ("ui_theme", "dark"),
        ("conflicts", None),
    ],
)
def test_init_keeps_realistic_existing_values_even_when_falsy_or_non_default(key, value):
    st.session_state[key] = value
    app_state.init_session_state()
    assert st.session_state[key] == value


def test_init_only_fills_the_missing_keys_of_a_partly_filled_state():
    st.session_state["ui_language"] = "en"
    st.session_state["selected_module_keys"] = ["A1"]
    app_state.init_session_state()
    assert st.session_state["ui_language"] == "en"
    assert st.session_state["selected_module_keys"] == ["A1"]
    assert st.session_state["selected_row_ids"] == []
    assert st.session_state["ui_theme"] == "light"


def test_init_list_defaults_are_independent_objects():
    app_state.init_session_state()
    list_keys = [k for k, v in DEFAULTS.items() if v == [] and isinstance(v, list)]
    ids = {id(st.session_state[k]) for k in list_keys}
    assert len(ids) == len(list_keys)


def test_init_mutating_a_default_list_does_not_leak_into_the_next_session():
    app_state.init_session_state()
    st.session_state["selected_module_keys"].append("A1")
    st.session_state["conflicts"].append("c")
    for key in DEFAULTS:
        del st.session_state[key]
    app_state.init_session_state()
    assert st.session_state["selected_module_keys"] == []
    assert st.session_state["conflicts"] == []


def test_init_appended_values_survive_a_second_call():
    app_state.init_session_state()
    st.session_state["selected_module_keys"].append("A1")
    app_state.init_session_state()
    assert st.session_state["selected_module_keys"] == ["A1"]


def test_init_returns_none():
    assert app_state.init_session_state() is None


@pytest.mark.parametrize(
    "setting,signal,expected",
    [
        ("light", "dark", "light"),
        ("dark", "light", "dark"),
        ("dark", None, "dark"),
        ("auto", "dark", "dark"),
        ("auto", "light", "light"),
        ("auto", None, "light"),
        ("auto", "sepia", "light"),
    ],
)
def test_init_theme_comes_from_setting_and_browser_signal(monkeypatch, setting, signal, expected):
    monkeypatch.setattr(app_state.settings, "DEFAULT_THEME", setting)
    monkeypatch.setattr(app_state, "_context_theme_type", lambda: signal)
    app_state.init_session_state()
    assert st.session_state["ui_theme"] == expected


def test_init_existing_theme_beats_setting_and_signal(monkeypatch):
    monkeypatch.setattr(app_state.settings, "DEFAULT_THEME", "dark")
    monkeypatch.setattr(app_state, "_context_theme_type", lambda: "dark")
    st.session_state["ui_theme"] = "light"
    app_state.init_session_state()
    assert st.session_state["ui_theme"] == "light"


def test_init_does_not_ask_the_browser_theme_when_a_theme_already_exists(monkeypatch):
    def boom():
        raise AssertionError("must not be consulted")

    monkeypatch.setattr(app_state, "_context_theme_type", boom)
    st.session_state["ui_theme"] = "dark"
    app_state.init_session_state()
    assert st.session_state["ui_theme"] == "dark"


def test_init_ui_language_default_is_german_regardless_of_theme_setting(monkeypatch):
    monkeypatch.setattr(app_state.settings, "DEFAULT_THEME", "dark")
    app_state.init_session_state()
    assert st.session_state["ui_language"] == "de"


STATE_APP = f"""
import sys
sys.path.insert(0, r"{SRC}")
import streamlit as st
import app_state

app_state.init_session_state()
if st.session_state.get("append"):
    st.session_state["selected_module_keys"].append("A1")
    st.session_state["append"] = False
st.session_state["runs"] = st.session_state.get("runs", 0) + 1
"""


def test_init_in_a_real_app_run_creates_the_state_and_keeps_it_across_reruns():
    at = AppTest.from_string(STATE_APP).run(timeout=20)
    assert not at.exception
    assert at.session_state["ui_language"] == "de"
    assert at.session_state["ui_theme"] in ("light", "dark")
    assert at.session_state["selected_module_keys"] == []
    assert at.session_state["zusatz_uploader_version"] == 0
    at.session_state["append"] = True
    at.run(timeout=20)
    at.run(timeout=20)
    assert not at.exception
    assert at.session_state["runs"] == 3
    assert at.session_state["selected_module_keys"] == ["A1"]
    assert at.session_state["ui_language"] == "de"
