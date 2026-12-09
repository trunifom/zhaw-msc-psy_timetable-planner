"""
Direct tests for src/ui_text.py: t() and c() look every visible string up in the
language stored in st.session_state["ui_language"] (German when unset or unknown).
"""

import pytest
import streamlit as st

from i18n import TEXTS, get_text
from ui_text import c, t

_LANG_KEY = "ui_language"


@pytest.fixture(autouse=True)
def _clean_language():
    if _LANG_KEY in st.session_state:
        del st.session_state[_LANG_KEY]
    yield
    if _LANG_KEY in st.session_state:
        del st.session_state[_LANG_KEY]


# --------------------------------------------------------------------------
# t(): language selection
# --------------------------------------------------------------------------
def test_t_defaults_to_german_without_a_language_in_the_session():
    assert _LANG_KEY not in st.session_state
    assert t("weekday.montag") == "Montag"


@pytest.mark.parametrize(
    "lang, expected",
    [("de", "Montag"), ("en", "Monday"), ("fr", "Lundi")],
)
def test_t_follows_the_session_language(lang, expected):
    st.session_state[_LANG_KEY] = lang
    assert t("weekday.montag") == expected


def test_t_switches_when_the_language_changes_between_calls():
    st.session_state[_LANG_KEY] = "en"
    first = t("weekday.freitag")
    st.session_state[_LANG_KEY] = "fr"
    second = t("weekday.freitag")
    assert (first, second) == ("Friday", "Vendredi")


@pytest.mark.parametrize("bad", ["xx", "", "DE", "deutsch", None])
def test_t_unknown_language_falls_back_to_german(bad):
    st.session_state[_LANG_KEY] = bad
    assert t("weekday.dienstag") == "Dienstag"


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_t_missing_key_returns_the_key_itself(lang):
    st.session_state[_LANG_KEY] = lang
    assert t("no.such.key") == "no.such.key"
    assert t("") == ""


def test_t_key_missing_in_the_chosen_language_uses_german(monkeypatch):
    monkeypatch.setitem(TEXTS["de"], "test.only_german", "Nur Deutsch")
    st.session_state[_LANG_KEY] = "en"
    assert "test.only_german" not in TEXTS["en"]
    assert t("test.only_german") == "Nur Deutsch"


def test_t_matches_i18n_get_text_for_every_language():
    for lang in ("de", "en", "fr"):
        st.session_state[_LANG_KEY] = lang
        for key in ("weekday.montag", "col.source.bsc", "common.unknown_date", "guided.variant_standard"):
            assert t(key) == get_text(lang, key)


def test_t_returns_str():
    assert isinstance(t("weekday.montag"), str)


# --------------------------------------------------------------------------
# t(): placeholders
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "lang, fragment",
    [("de", "Bei 3 Zeile(n)"), ("en", "3 row(s) had no readable date"), ("fr", "3 ligne(s) n'avaient pas")],
)
def test_t_formats_placeholders(lang, fragment):
    st.session_state[_LANG_KEY] = lang
    text = t("upload.dates_missing", count=3)
    assert fragment in text
    assert "{count}" not in text


def test_t_formats_several_placeholders():
    st.session_state[_LANG_KEY] = "en"
    text = t("conflicts.origin_breakdown_caption", bachelor_master=2, total=7)
    assert text.startswith("2 of 7 conflicts")


def test_t_missing_placeholder_returns_unformatted_text_instead_of_raising():
    st.session_state[_LANG_KEY] = "de"
    text = t("upload.dates_missing")
    assert "{count}" in text
    # a wrongly named placeholder must not raise either
    assert "{count}" in t("upload.dates_missing", wrong=1)


def test_t_extra_kwargs_are_ignored_by_format():
    st.session_state[_LANG_KEY] = "de"
    assert t("weekday.montag", count=5) == "Montag"


def test_t_placeholder_value_can_be_unicode_and_any_type():
    st.session_state[_LANG_KEY] = "de"
    assert "Zürich" in t("upload.dates_missing", count="Zürich")
    assert "0" in t("upload.dates_missing", count=0)


def test_t_formats_the_key_itself_when_unknown():
    # the unknown key is the "text": format() on it is a no-op without braces
    assert t("some.unknown.key", count=1) == "some.unknown.key"


# --------------------------------------------------------------------------
# c(): column labels
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "lang, expected",
    [("de", "Tag"), ("en", "Weekday"), ("fr", "Jour")],
)
def test_c_translates_col_namespace(lang, expected):
    st.session_state[_LANG_KEY] = lang
    assert c("weekday") == expected


def test_c_is_t_of_col_prefix():
    for lang in ("de", "en", "fr"):
        st.session_state[_LANG_KEY] = lang
        assert c("source") == t("col.source") != "col.source"


def test_c_default_language_is_german():
    assert c("source") == "Quelle"


def test_c_unknown_column_returns_prefixed_key():
    assert c("does_not_exist") == "col.does_not_exist"


def test_c_does_not_resolve_keys_outside_the_col_namespace():
    # "montag" exists only as "weekday.montag", never as "col.montag"
    assert c("montag") == "col.montag"


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_c_source_variants_exist_in_every_language(lang):
    st.session_state[_LANG_KEY] = lang
    assert c("source.bsc") == "BSc"
    assert c("source.msc") == "MSc"


# --------------------------------------------------------------------------
# catalogue samples (t() outside a running app is slow, so only a slice is walked)
# --------------------------------------------------------------------------
@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_sampled_german_keys_resolve_to_visible_text_in_every_language(lang):
    st.session_state[_LANG_KEY] = lang
    keys = sorted(TEXTS["de"])[::12]
    assert len(keys) >= 20
    unresolved = [key for key in keys if not t(key).strip() or t(key) == key]
    assert unresolved == []


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_col_keys_are_reachable_through_c(lang):
    st.session_state[_LANG_KEY] = lang
    col_keys = [key[len("col.") :] for key in sorted(TEXTS["de"]) if key.startswith("col.")][:12]
    assert len(col_keys) == 12
    assert all(c(key) == get_text(lang, f"col.{key}") for key in col_keys)
    assert all(not c(key).startswith("col.") for key in col_keys)
