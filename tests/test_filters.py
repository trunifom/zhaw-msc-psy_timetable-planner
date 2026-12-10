"""
Direct tests for src/filters.py: filter session-state keys, the versioned text
filter key, the active-filter counter, "reset all filters", the filter chips
(data and rendering incl. the per-chip remove handler) and the hidden-selection
counter.

Streamlit-dependent rendering (`_render_active_filter_chips`) is tested twice:
with a small recording stand-in for `st` (precise call assertions) and inside
`streamlit.testing.v1.AppTest` (a real click on a chip's remove button).
"""

from contextlib import contextmanager
from datetime import date
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import filters
from i18n import get_text
from ui_text import t

from .test_app_helpers import make_module

SRC = str(Path(filters.__file__).resolve().parent)

ALL_FILTER_STATE_KEYS = (
    *filters._MULTI_VALUE_FILTER_KEYS,
    filters._TEXT_FILTER_KEY,
    filters._RADIO_FILTER_KEY,
    filters._TEXT_FILTER_VERSION_KEY,
    "selected_module_keys",
    "selected_course_bases",
    "selected_row_ids",
    "ui_language",
)


def _wipe_state():
    for key in list(st.session_state.keys()):
        if (
            key in ALL_FILTER_STATE_KEYS
            or key.startswith(filters._TEXT_FILTER_KEY + "_")
            or key.startswith("filter_chip_remove_")
        ):
            del st.session_state[key]


@pytest.fixture(autouse=True)
def _clean_state():
    _wipe_state()
    st.session_state["ui_language"] = "de"
    yield
    _wipe_state()


# --- module constants ---------------------------------------------------


def test_multi_value_keys_are_unique_and_prefixed():
    keys = filters._MULTI_VALUE_FILTER_KEYS
    assert len(keys) == len(set(keys)) == 6
    assert all(key.startswith("filter_") for key in keys)


def test_text_and_radio_keys_are_not_part_of_the_multi_value_keys():
    assert filters._TEXT_FILTER_KEY not in filters._MULTI_VALUE_FILTER_KEYS
    assert filters._RADIO_FILTER_KEY not in filters._MULTI_VALUE_FILTER_KEYS
    assert filters._TEXT_FILTER_VERSION_KEY not in filters._MULTI_VALUE_FILTER_KEYS


# --- _text_filter_widget_key -------------------------------------------


def test_widget_key_defaults_to_version_zero():
    assert filters._text_filter_widget_key() == "filter_search_0"


@pytest.mark.parametrize("version", [1, 2, 17, 1000])
def test_widget_key_follows_version_counter(version):
    st.session_state[filters._TEXT_FILTER_VERSION_KEY] = version
    assert filters._text_filter_widget_key() == f"filter_search_{version}"


def test_widget_key_is_stable_without_state_changes():
    assert filters._text_filter_widget_key() == filters._text_filter_widget_key()


def test_widget_key_does_not_write_session_state():
    filters._text_filter_widget_key()
    assert filters._TEXT_FILTER_VERSION_KEY not in st.session_state


# --- _active_filter_count ----------------------------------------------


def test_count_is_zero_without_any_state():
    assert filters._active_filter_count() == 0


@pytest.mark.parametrize("key", filters._MULTI_VALUE_FILTER_KEYS)
def test_count_each_multi_value_filter_counts_once_regardless_of_value_count(key):
    st.session_state[key] = ["a", "b", "c"]
    assert filters._active_filter_count() == 1


@pytest.mark.parametrize("key", filters._MULTI_VALUE_FILTER_KEYS)
def test_count_ignores_empty_multi_value_filter(key):
    st.session_state[key] = []
    assert filters._active_filter_count() == 0


@pytest.mark.parametrize("text", ["", " ", "   ", chr(9), chr(10), " " + chr(10) + " "])
def test_count_whitespace_only_search_is_not_active(text):
    st.session_state[filters._text_filter_widget_key()] = text
    assert filters._active_filter_count() == 0


@pytest.mark.parametrize("text", ["Statistik", " Statistik ", "ü", "x", "Stat" + chr(10)])
def test_count_non_blank_search_is_active(text):
    st.session_state[filters._text_filter_widget_key()] = text
    assert filters._active_filter_count() == 1


def test_count_ignores_search_text_stored_under_an_old_version_key():
    st.session_state["filter_search_0"] = "alt"
    st.session_state[filters._TEXT_FILTER_VERSION_KEY] = 1
    assert filters._active_filter_count() == 0


def test_count_ignores_search_text_under_the_bare_logical_key():
    st.session_state[filters._TEXT_FILTER_KEY] = "Statistik"
    assert filters._active_filter_count() == 0


def test_count_radio_default_option_is_not_active():
    st.session_state[filters._RADIO_FILTER_KEY] = t("guided.filter.zusatzmodule_all")
    assert filters._active_filter_count() == 0


@pytest.mark.parametrize("option", ["guided.filter.zusatzmodule_only", "guided.filter.zusatzmodule_hide"])
def test_count_radio_non_default_options_are_active(option):
    st.session_state[filters._RADIO_FILTER_KEY] = t(option)
    assert filters._active_filter_count() == 1


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_count_radio_default_is_language_specific(lang):
    st.session_state["ui_language"] = lang
    st.session_state[filters._RADIO_FILTER_KEY] = get_text(lang, "guided.filter.zusatzmodule_all")
    assert filters._active_filter_count() == 0
    st.session_state[filters._RADIO_FILTER_KEY] = get_text(lang, "guided.filter.zusatzmodule_only")
    assert filters._active_filter_count() == 1


def test_count_all_filters_together():
    for key in filters._MULTI_VALUE_FILTER_KEYS:
        st.session_state[key] = ["x"]
    st.session_state[filters._text_filter_widget_key()] = "abc"
    st.session_state[filters._RADIO_FILTER_KEY] = t("guided.filter.zusatzmodule_hide")
    assert filters._active_filter_count() == len(filters._MULTI_VALUE_FILTER_KEYS) + 2


def test_count_accepts_none_value_in_multi_filter():
    st.session_state["filter_weekdays"] = None
    assert filters._active_filter_count() == 0


def test_count_is_idempotent():
    st.session_state["filter_lecturers"] = ["Keller"]
    assert filters._active_filter_count() == filters._active_filter_count() == 1


# --- _reset_all_filters -------------------------------------------------


def test_reset_on_empty_state_only_creates_the_version_counter():
    filters._reset_all_filters()
    assert st.session_state[filters._TEXT_FILTER_VERSION_KEY] == 1
    assert filters._active_filter_count() == 0


@pytest.mark.parametrize("key", filters._MULTI_VALUE_FILTER_KEYS)
def test_reset_removes_each_multi_value_key(key):
    st.session_state[key] = ["x"]
    filters._reset_all_filters()
    assert key not in st.session_state


def test_reset_removes_radio_key():
    st.session_state[filters._RADIO_FILTER_KEY] = t("guided.filter.zusatzmodule_only")
    filters._reset_all_filters()
    assert filters._RADIO_FILTER_KEY not in st.session_state


def test_reset_bumps_version_and_pops_old_text_key():
    old_key = filters._text_filter_widget_key()
    st.session_state[old_key] = "Statistik"
    filters._reset_all_filters()
    assert st.session_state[filters._TEXT_FILTER_VERSION_KEY] == 1
    assert old_key not in st.session_state
    assert filters._text_filter_widget_key() == "filter_search_1"


def test_reset_twice_bumps_twice():
    filters._reset_all_filters()
    filters._reset_all_filters()
    assert st.session_state[filters._TEXT_FILTER_VERSION_KEY] == 2
    assert filters._text_filter_widget_key() == "filter_search_2"


def test_reset_after_text_search_and_everything_else_gives_count_zero():
    for key in filters._MULTI_VALUE_FILTER_KEYS:
        st.session_state[key] = ["x"]
    st.session_state[filters._text_filter_widget_key()] = "abc"
    st.session_state[filters._RADIO_FILTER_KEY] = t("guided.filter.zusatzmodule_only")
    assert filters._active_filter_count() == 8
    filters._reset_all_filters()
    assert filters._active_filter_count() == 0
    assert filters._active_filter_chips() == []


def test_reset_keeps_selections_untouched():
    st.session_state["selected_module_keys"] = ["A1"]
    st.session_state["selected_course_bases"] = ["Kurs"]
    st.session_state["selected_row_ids"] = [3]
    filters._reset_all_filters()
    assert st.session_state["selected_module_keys"] == ["A1"]
    assert st.session_state["selected_course_bases"] == ["Kurs"]
    assert st.session_state["selected_row_ids"] == [3]


def test_reset_keeps_language():
    st.session_state["ui_language"] = "fr"
    filters._reset_all_filters()
    assert st.session_state["ui_language"] == "fr"


def test_reset_pops_only_the_current_text_key():
    st.session_state["filter_search_5"] = "stale"
    st.session_state[filters._TEXT_FILTER_VERSION_KEY] = 2
    st.session_state["filter_search_2"] = "current"
    filters._reset_all_filters()
    assert "filter_search_2" not in st.session_state
    # an unrelated older orphan is not this function's business
    assert st.session_state["filter_search_5"] == "stale"


# --- _filter_field_label -----------------------------------------------

_LABEL_KEYS = {
    "filter_modul_nr": "guided.search.modul_nr",
    "filter_kurs_nr": "guided.search.kurs_nr",
    "filter_base_search": "guided.search.base",
    "filter_module_types": "guided.filter.types",
    "filter_weekdays": "guided.filter.weekdays",
    "filter_lecturers": "guided.filter.lecturers",
    "filter_search": "guided.search.text",
    "filter_zusatzmodule_mode": "guided.filter.zusatzmodule",
}


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
@pytest.mark.parametrize("state_key,i18n_key", sorted(_LABEL_KEYS.items()))
def test_field_label_uses_the_widgets_own_translation(lang, state_key, i18n_key):
    st.session_state["ui_language"] = lang
    label = filters._filter_field_label(state_key)
    assert label == get_text(lang, i18n_key)
    assert label and label != i18n_key


def test_field_label_covers_every_filter_key():
    for key in (*filters._MULTI_VALUE_FILTER_KEYS, filters._TEXT_FILTER_KEY, filters._RADIO_FILTER_KEY):
        assert filters._filter_field_label(key)


def test_field_labels_are_distinct_per_filter_and_language():
    for lang in ("de", "en", "fr"):
        st.session_state["ui_language"] = lang
        labels = [filters._filter_field_label(key) for key in _LABEL_KEYS]
        assert len(set(labels)) == len(labels)


def test_field_label_unknown_key_raises_keyerror():
    with pytest.raises(KeyError):
        filters._filter_field_label("filter_does_not_exist")


def test_field_label_does_not_accept_the_versioned_widget_key():
    with pytest.raises(KeyError):
        filters._filter_field_label(filters._text_filter_widget_key())


# --- _active_filter_chips ----------------------------------------------


def test_chips_empty_without_state():
    assert filters._active_filter_chips() == []


def test_chips_one_per_field_with_joined_values():
    st.session_state["filter_weekdays"] = ["Montag", "Dienstag"]
    assert filters._active_filter_chips() == [
        ("filter_weekdays", t("guided.filter.weekdays"), "Montag, Dienstag"),
    ]


def test_chips_single_value_has_no_separator():
    st.session_state["filter_modul_nr"] = ["ZAS1"]
    assert filters._active_filter_chips() == [("filter_modul_nr", t("guided.search.modul_nr"), "ZAS1")]


def test_chips_follow_screen_order_then_text_then_radio():
    st.session_state[filters._RADIO_FILTER_KEY] = t("guided.filter.zusatzmodule_only")
    st.session_state[filters._text_filter_widget_key()] = "abc"
    st.session_state["filter_lecturers"] = ["Keller"]
    st.session_state["filter_modul_nr"] = ["A1"]
    keys = [chip[0] for chip in filters._active_filter_chips()]
    assert keys == ["filter_modul_nr", "filter_lecturers", "filter_search", "filter_zusatzmodule_mode"]


def test_chips_all_active_in_documented_order():
    for key in filters._MULTI_VALUE_FILTER_KEYS:
        st.session_state[key] = ["x"]
    st.session_state[filters._text_filter_widget_key()] = "q"
    st.session_state[filters._RADIO_FILTER_KEY] = t("guided.filter.zusatzmodule_hide")
    keys = [chip[0] for chip in filters._active_filter_chips()]
    assert keys == [*filters._MULTI_VALUE_FILTER_KEYS, "filter_search", "filter_zusatzmodule_mode"]


def test_chips_text_chip_uses_logical_key_and_stripped_value():
    st.session_state[filters._text_filter_widget_key()] = "  Statistik  "
    assert filters._active_filter_chips() == [("filter_search", t("guided.search.text"), "Statistik")]


def test_chips_text_chip_follows_current_version():
    st.session_state[filters._TEXT_FILTER_VERSION_KEY] = 4
    st.session_state["filter_search_4"] = "neu"
    st.session_state["filter_search_3"] = "alt"
    assert filters._active_filter_chips() == [("filter_search", t("guided.search.text"), "neu")]


def test_chips_blank_text_gives_no_chip():
    st.session_state[filters._text_filter_widget_key()] = "   "
    assert filters._active_filter_chips() == []


def test_chips_radio_default_gives_no_chip():
    st.session_state[filters._RADIO_FILTER_KEY] = t("guided.filter.zusatzmodule_all")
    assert filters._active_filter_chips() == []


@pytest.mark.parametrize("option", ["guided.filter.zusatzmodule_only", "guided.filter.zusatzmodule_hide"])
def test_chips_radio_chip_shows_the_chosen_option(option):
    st.session_state[filters._RADIO_FILTER_KEY] = t(option)
    assert filters._active_filter_chips() == [
        ("filter_zusatzmodule_mode", t("guided.filter.zusatzmodule"), t(option)),
    ]


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_chips_labels_follow_language(lang):
    st.session_state["ui_language"] = lang
    st.session_state["filter_kurs_nr"] = ["K1"]
    assert filters._active_filter_chips()[0][1] == get_text(lang, "guided.search.kurs_nr")


def test_chips_empty_multi_value_gives_no_chip():
    st.session_state["filter_module_types"] = []
    st.session_state["filter_base_search"] = None
    assert filters._active_filter_chips() == []


def test_chips_unicode_values_are_kept():
    st.session_state["filter_lecturers"] = ["Müller", "Zoë Çelik", "李"]
    assert filters._active_filter_chips()[0][2] == "Müller, Zoë Çelik, 李"


def test_chips_do_not_mutate_the_stored_lists():
    values = ["Montag", "Freitag"]
    st.session_state["filter_weekdays"] = values
    filters._active_filter_chips()
    assert st.session_state["filter_weekdays"] == ["Montag", "Freitag"]
    assert values == ["Montag", "Freitag"]


def test_chips_count_matches_active_filter_count():
    st.session_state["filter_weekdays"] = ["Montag"]
    st.session_state[filters._text_filter_widget_key()] = "x"
    st.session_state[filters._RADIO_FILTER_KEY] = t("guided.filter.zusatzmodule_only")
    assert len(filters._active_filter_chips()) == filters._active_filter_count() == 3


# --- _render_active_filter_chips with a recording stand-in for st ---------


class _Rerun(Exception):
    pass


class _FakeStreamlit:
    """Records caption/columns/button/rerun calls; `clicked` = button keys that return True."""

    def __init__(self, clicked=()):
        self.session_state = st.session_state
        self.clicked = set(clicked)
        self.captions = []
        self.column_counts = []
        self.buttons = []
        self.reruns = 0

    def caption(self, text):
        self.captions.append(text)

    def columns(self, n):
        self.column_counts.append(n)

        @contextmanager
        def _ctx():
            yield

        return [_ctx() for _ in range(n)]

    def button(self, label, **kwargs):
        self.buttons.append((label, kwargs))
        return kwargs["key"] in self.clicked

    def rerun(self):
        self.reruns += 1
        raise _Rerun()


@pytest.fixture
def fake_st(monkeypatch):
    def _install(clicked=()):
        fake = _FakeStreamlit(clicked)
        monkeypatch.setattr(filters, "st", fake)
        return fake

    return _install


def test_render_without_chips_draws_nothing(fake_st):
    fake = fake_st()
    filters._render_active_filter_chips()
    assert fake.captions == [] and fake.buttons == [] and fake.column_counts == []


def test_render_one_chip_draws_caption_and_one_button(fake_st):
    fake = fake_st()
    st.session_state["filter_modul_nr"] = ["ZAS1"]
    filters._render_active_filter_chips()
    assert fake.captions == [t("guided.filter.chips_caption")]
    assert fake.column_counts == [1]
    label, kwargs = fake.buttons[0]
    assert label == f"{t('guided.search.modul_nr')}: ZAS1  ✕"
    assert kwargs["key"] == "filter_chip_remove_filter_modul_nr"
    assert kwargs["help"] == t("guided.filter.chip_remove_help")
    assert kwargs["width"] == "stretch"
    assert fake.reruns == 0


@pytest.mark.parametrize(
    "active,rows",
    [(1, [1]), (2, [2]), (3, [3]), (4, [3, 1]), (5, [3, 2]), (6, [3, 3]), (7, [3, 3, 1]), (8, [3, 3, 2])],
)
def test_render_wraps_chips_in_rows_of_three(fake_st, active, rows):
    fake = fake_st()
    keys = [*filters._MULTI_VALUE_FILTER_KEYS, "text", "radio"][:active]
    for key in keys:
        if key == "text":
            st.session_state[filters._text_filter_widget_key()] = "q"
        elif key == "radio":
            st.session_state[filters._RADIO_FILTER_KEY] = t("guided.filter.zusatzmodule_only")
        else:
            st.session_state[key] = ["v"]
    filters._render_active_filter_chips()
    assert fake.column_counts == rows
    assert len(fake.buttons) == active
    assert len({kwargs["key"] for _, kwargs in fake.buttons}) == active
    assert len(fake.captions) == 1


def test_render_button_keys_are_unique_per_state_key(fake_st):
    fake = fake_st()
    st.session_state["filter_weekdays"] = ["Montag"]
    st.session_state[filters._text_filter_widget_key()] = "abc"
    filters._render_active_filter_chips()
    assert [kwargs["key"] for _, kwargs in fake.buttons] == [
        "filter_chip_remove_filter_weekdays",
        "filter_chip_remove_filter_search",
    ]


@pytest.mark.parametrize("key", filters._MULTI_VALUE_FILTER_KEYS)
def test_clicking_a_multi_value_chip_removes_only_that_filter_and_reruns(fake_st, key):
    fake = fake_st(clicked=[f"filter_chip_remove_{key}"])
    for other in filters._MULTI_VALUE_FILTER_KEYS:
        st.session_state[other] = ["x"]
    with pytest.raises(_Rerun):
        filters._render_active_filter_chips()
    assert key not in st.session_state
    for other in filters._MULTI_VALUE_FILTER_KEYS:
        if other != key:
            assert st.session_state[other] == ["x"]
    assert fake.reruns == 1
    # no version bump for non-text chips
    assert filters._TEXT_FILTER_VERSION_KEY not in st.session_state


def test_clicking_the_text_chip_bumps_version_and_pops_old_key(fake_st):
    fake_st(clicked=["filter_chip_remove_filter_search"])
    st.session_state[filters._text_filter_widget_key()] = "Statistik"
    with pytest.raises(_Rerun):
        filters._render_active_filter_chips()
    assert st.session_state[filters._TEXT_FILTER_VERSION_KEY] == 1
    assert "filter_search_0" not in st.session_state
    assert filters._text_filter_widget_key() == "filter_search_1"
    assert filters._active_filter_count() == 0


def test_clicking_the_text_chip_after_an_earlier_reset_bumps_from_current_version(fake_st):
    fake_st(clicked=["filter_chip_remove_filter_search"])
    st.session_state[filters._TEXT_FILTER_VERSION_KEY] = 6
    st.session_state["filter_search_6"] = "q"
    with pytest.raises(_Rerun):
        filters._render_active_filter_chips()
    assert st.session_state[filters._TEXT_FILTER_VERSION_KEY] == 7
    assert "filter_search_6" not in st.session_state


def test_clicking_the_text_chip_keeps_other_filters(fake_st):
    fake_st(clicked=["filter_chip_remove_filter_search"])
    st.session_state["filter_lecturers"] = ["Keller"]
    st.session_state[filters._text_filter_widget_key()] = "q"
    with pytest.raises(_Rerun):
        filters._render_active_filter_chips()
    assert st.session_state["filter_lecturers"] == ["Keller"]


def test_clicking_the_radio_chip_pops_the_radio_key(fake_st):
    fake_st(clicked=["filter_chip_remove_filter_zusatzmodule_mode"])
    st.session_state[filters._RADIO_FILTER_KEY] = t("guided.filter.zusatzmodule_hide")
    with pytest.raises(_Rerun):
        filters._render_active_filter_chips()
    assert filters._RADIO_FILTER_KEY not in st.session_state
    assert filters._TEXT_FILTER_VERSION_KEY not in st.session_state


def test_chip_label_uses_text_search_label_and_stripped_value(fake_st):
    fake = fake_st()
    st.session_state[filters._text_filter_widget_key()] = " abc "
    filters._render_active_filter_chips()
    assert fake.buttons[0][0] == f"{t('guided.search.text')}: abc  ✕"


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_render_texts_follow_language(fake_st, lang):
    fake = fake_st()
    st.session_state["ui_language"] = lang
    st.session_state["filter_weekdays"] = ["X"]
    filters._render_active_filter_chips()
    assert fake.captions == [get_text(lang, "guided.filter.chips_caption")]
    assert fake.buttons[0][1]["help"] == get_text(lang, "guided.filter.chip_remove_help")
    assert fake.buttons[0][0].startswith(get_text(lang, "guided.filter.weekdays") + ": X")


# --- _render_active_filter_chips in a real AppTest -----------------------

CHIP_SCRIPT = f"""
import sys
sys.path.insert(0, r"{SRC}")
import streamlit as st
import filters
SETUP_HERE
filters._render_active_filter_chips()
st.write("count=" + str(filters._active_filter_count()))
st.write("version=" + str(st.session_state.get("filter_search_version", 0)))
"""


def _run_chips(setup: str) -> AppTest:
    at = AppTest.from_string(CHIP_SCRIPT.replace("SETUP_HERE", setup))
    at.run(timeout=20)
    assert not at.exception
    return at


def _markdown(at: AppTest) -> list[str]:
    return [m.value for m in at.markdown]


def test_apptest_no_filters_renders_no_chip_buttons():
    at = _run_chips("")
    assert len(at.button) == 0
    assert "count=0" in _markdown(at)


def test_apptest_chip_buttons_show_label_and_value():
    at = _run_chips(
        "st.session_state['filter_weekdays'] = ['Montag', 'Freitag']\nst.session_state['filter_search_0'] = 'Stat'\n"
    )
    labels = sorted(b.label for b in at.button)
    assert labels == sorted(
        [
            f"{t('guided.filter.weekdays')}: Montag, Freitag  ✕",
            f"{t('guided.search.text')}: Stat  ✕",
        ]
    )
    assert "count=2" in _markdown(at)


def test_apptest_clicking_a_multi_value_chip_removes_it():
    at = _run_chips(
        "if 'init' not in st.session_state:\n"
        "    st.session_state['init'] = 1\n"
        "    st.session_state['filter_weekdays'] = ['Montag']\n"
        "    st.session_state['filter_lecturers'] = ['Keller']\n"
    )
    assert len(at.button) == 2
    at.button(key="filter_chip_remove_filter_weekdays").click().run(timeout=20)
    assert not at.exception
    assert [b.key for b in at.button] == ["filter_chip_remove_filter_lecturers"]
    assert at.session_state["filter_lecturers"] == ["Keller"]
    assert "filter_weekdays" not in at.session_state
    assert "count=1" in _markdown(at)


def test_apptest_clicking_the_text_chip_remounts_via_version_bump():
    at = _run_chips(
        "if 'init' not in st.session_state:\n"
        "    st.session_state['init'] = 1\n"
        "    st.session_state['filter_search_0'] = 'Statistik'\n"
    )
    assert len(at.button) == 1
    at.button(key="filter_chip_remove_filter_search").click().run(timeout=20)
    assert not at.exception
    assert len(at.button) == 0
    assert at.session_state["filter_search_version"] == 1
    assert "filter_search_0" not in at.session_state
    assert "count=0" in _markdown(at)


def test_apptest_clicking_the_radio_chip_resets_the_radio():
    only = t("guided.filter.zusatzmodule_only")
    at = _run_chips(
        "if 'init' not in st.session_state:\n"
        "    st.session_state['init'] = 1\n"
        f"    st.session_state['filter_zusatzmodule_mode'] = {only!r}\n"
    )
    assert at.button[0].label == f"{t('guided.filter.zusatzmodule')}: {only}  ✕"
    at.button[0].click().run(timeout=20)
    assert len(at.button) == 0
    assert "filter_zusatzmodule_mode" not in at.session_state


# --- _hidden_selected_count --------------------------------------------


def _mod(name, nr=None, **kw):
    return make_module(modulname=name if len(name) > 1 else name + "x", modul_nr=nr, datum=date(2027, 3, 1), **kw)


def test_hidden_count_module_mode_ignores_course_and_row_selection():
    a, b = _mod("A", "M1"), _mod("B", "M2")
    st.session_state["selected_module_keys"] = ["M1", "M2"]
    st.session_state["selected_course_bases"] = ["A", "B"]
    st.session_state["selected_row_ids"] = [0, 1]
    assert filters._hidden_selected_count([a, b], [a], t("guided.mode.module")) == 1


def test_hidden_count_module_mode_selected_key_not_in_any_module_counts_as_hidden():
    a = _mod("A", "M1")
    st.session_state["selected_module_keys"] = ["M1", "GONE"]
    assert filters._hidden_selected_count([a], [a], t("guided.mode.module")) == 1


def test_hidden_count_module_mode_all_filtered_out():
    a, b = _mod("A", "M1"), _mod("B", "M2")
    st.session_state["selected_module_keys"] = ["M1", "M2"]
    assert filters._hidden_selected_count([a, b], [], t("guided.mode.module")) == 2


def test_hidden_count_module_mode_duplicates_in_selection_count_once():
    a = _mod("A", "M1")
    st.session_state["selected_module_keys"] = ["M1", "M1"]
    assert filters._hidden_selected_count([a], [], t("guided.mode.module")) == 1


def test_hidden_count_module_mode_uses_basis_key_when_modul_nr_missing():
    a = _mod("Statistik II/Gruppe A", None)
    b = _mod("Ethik", None)
    st.session_state["selected_module_keys"] = ["BASIS::statistik ii", "BASIS::ethik"]
    assert filters._hidden_selected_count([a, b], [a], t("guided.mode.module")) == 1


def test_hidden_count_module_mode_two_rows_of_same_module_count_as_visible_once():
    a1, a2 = _mod("A/Gruppe A", "M1"), _mod("A/Gruppe B", "M1")
    st.session_state["selected_module_keys"] = ["M1"]
    assert filters._hidden_selected_count([a1, a2], [a1], t("guided.mode.module")) == 0


def test_hidden_count_course_mode_compares_base_titles():
    a1, a2, b = _mod("Statistik/Gruppe A", "M1"), _mod("Statistik/Gruppe B", "M1"), _mod("Ethik", "M2")
    st.session_state["selected_course_bases"] = ["Statistik", "Ethik"]
    assert filters._hidden_selected_count([a1, a2, b], [a2], t("guided.mode.course")) == 1
    assert filters._hidden_selected_count([a1, a2, b], [a2, b], t("guided.mode.course")) == 0


def test_hidden_count_course_mode_is_case_sensitive_on_base_title():
    a = _mod("Statistik", "M1")
    st.session_state["selected_course_bases"] = ["statistik"]
    assert filters._hidden_selected_count([a], [a], t("guided.mode.course")) == 1


def test_hidden_count_row_mode_counts_positions_in_all_modules_not_in_filtered():
    mods = [_mod(f"K{i}", f"M{i}") for i in range(4)]
    st.session_state["selected_row_ids"] = [0, 2, 3]
    assert filters._hidden_selected_count(mods, [mods[0], mods[1]], t("guided.mode.row")) == 2


def test_hidden_count_row_mode_ignores_out_of_range_positions():
    mods = [_mod("K0", "M0")]
    st.session_state["selected_row_ids"] = [0, 5, 99]
    assert filters._hidden_selected_count(mods, [], t("guided.mode.row")) == 1


def test_hidden_count_row_mode_uses_identity_not_equality():
    a = _mod("K", "M")
    twin = _mod("K", "M")
    assert a == twin and a is not twin
    st.session_state["selected_row_ids"] = [0]
    assert filters._hidden_selected_count([a], [twin], t("guided.mode.row")) == 1
    assert filters._hidden_selected_count([a], [a], t("guided.mode.row")) == 0


def test_hidden_count_unknown_mode_falls_back_to_row_mode():
    mods = [_mod("K0", "M0"), _mod("K1", "M1")]
    st.session_state["selected_row_ids"] = [1]
    assert filters._hidden_selected_count(mods, [mods[0]], "irgendwas") == 1


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_hidden_count_mode_labels_are_language_specific(lang):
    st.session_state["ui_language"] = lang
    a, b = _mod("A", "M1"), _mod("B", "M2")
    st.session_state["selected_module_keys"] = ["M1", "M2"]
    assert filters._hidden_selected_count([a, b], [a], get_text(lang, "guided.mode.module")) == 1


def test_hidden_count_mode_label_of_other_language_is_treated_as_row_mode():
    a, b = _mod("A", "M1"), _mod("B", "M2")
    st.session_state["ui_language"] = "en"
    st.session_state["selected_module_keys"] = ["M1", "M2"]
    st.session_state["selected_row_ids"] = []
    # German label while the UI is English: no module branch -> row branch -> nothing selected
    assert filters._hidden_selected_count([a, b], [a], get_text("de", "guided.mode.module")) == 0


@pytest.mark.parametrize("mode_key", ["guided.mode.module", "guided.mode.course", "guided.mode.row"])
def test_hidden_count_without_selection_is_zero(mode_key):
    mods = [_mod("A", "M1")]
    assert filters._hidden_selected_count(mods, [], t(mode_key)) == 0


@pytest.mark.parametrize("mode_key", ["guided.mode.module", "guided.mode.course", "guided.mode.row"])
def test_hidden_count_empty_modules_is_zero(mode_key):
    assert filters._hidden_selected_count([], [], t(mode_key)) == 0


def test_hidden_count_does_not_modify_session_state_or_inputs():
    mods = [_mod("A", "M1"), _mod("B", "M2")]
    filtered = [mods[0]]
    st.session_state["selected_module_keys"] = ["M1", "M2"]
    filters._hidden_selected_count(mods, filtered, t("guided.mode.module"))
    assert st.session_state["selected_module_keys"] == ["M1", "M2"]
    assert mods[0].modul_nr == "M1" and len(mods) == 2 and filtered == [mods[0]]
