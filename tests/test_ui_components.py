"""
Direct tests for src/ui_components.py: card(), badge(), _help_popover(), the floating feedback and survey
widgets and the locally generated QR codes.

The st.* calls are replaced by recorders (monkeypatch); a few tests run the pieces in a real
streamlit.testing.v1.AppTest to see what a student's page would contain.
"""

import base64
import io
import re
import socket
from contextlib import contextmanager
from html import escape, unescape
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
import qrcode
import streamlit as st
from PIL import Image, ImageChops
from streamlit.testing.v1 import AppTest

import app_settings as settings
import ui_components
from i18n import get_text

LANGS = ("de", "en", "fr")
SRC = str(Path(ui_components.__file__).resolve().parent)

KINDS = ("success", "warning", "danger", "info")


@pytest.fixture(autouse=True)
def _clean_state():
    for key in ("ui_language", "ui_theme"):
        st.session_state.pop(key, None)
    ui_components._qr_data_url.cache_clear()
    yield
    for key in ("ui_language", "ui_theme"):
        st.session_state.pop(key, None)
    ui_components._qr_data_url.cache_clear()


@pytest.fixture
def markdown_calls(monkeypatch):
    calls = []
    monkeypatch.setattr(st, "markdown", lambda text, **kwargs: calls.append((text, kwargs)))
    return calls


@pytest.fixture
def events(monkeypatch):
    """Records container/popover enter-exit and markdown calls in the order they happen."""
    log = []

    @contextmanager
    def container(*args, **kwargs):
        log.append(("enter", "container", args, kwargs))
        try:
            yield
        finally:
            log.append(("exit", "container"))

    @contextmanager
    def popover(label, *args, **kwargs):
        log.append(("enter", "popover", label))
        try:
            yield
        finally:
            log.append(("exit", "popover"))

    monkeypatch.setattr(st, "container", container)
    monkeypatch.setattr(st, "popover", popover)
    monkeypatch.setattr(st, "markdown", lambda text, **kwargs: log.append(("markdown", text, kwargs)))
    return log


def decode_png(data_url: str) -> Image.Image:
    assert data_url.startswith("data:image/png;base64,")
    return Image.open(io.BytesIO(base64.b64decode(data_url.split(",", 1)[1])))


def run_script(body: str) -> AppTest:
    script = f"import sys\nsys.path.insert(0, r'{SRC}')\nimport streamlit as st\nimport ui_components\n{body}\n"
    at = AppTest.from_string(script, default_timeout=30).run()
    assert not at.exception, at.exception
    return at


# ---------------------------------------------------------------- badge


@pytest.mark.parametrize("kind", KINDS)
def test_badge_renders_a_span_with_the_semantic_class(kind):
    assert ui_components.badge("OK", kind) == f'<span class="zp-badge zp-badge-{kind}">OK</span>'


def test_badge_defaults_to_info():
    assert ui_components.badge("Hinweis") == '<span class="zp-badge zp-badge-info">Hinweis</span>'


@pytest.mark.parametrize("bad_kind", ["", "Success", "SUCCESS", "error", "neutral", " info", "info ", None, 3])
def test_badge_unknown_kind_falls_back_to_info(bad_kind):
    html = ui_components.badge("x", bad_kind)
    assert html == '<span class="zp-badge zp-badge-info">x</span>'


def test_badge_kind_cannot_inject_attributes_or_markup():
    hostile = 'info" onmouseover="alert(1)'
    html = ui_components.badge("x", hostile)
    assert "onmouseover" not in html and html.count('"') == 2


def test_badge_text_is_placed_between_the_tags_unchanged_including_glyphs_and_unicode():
    assert ">✓ Gruppe gewählt<" in ui_components.badge("✓ Gruppe gewählt", "success")
    assert ">▶ Étape 2 – Ça marche<" in ui_components.badge("▶ Étape 2 – Ça marche")


def test_badge_with_empty_text_still_renders_an_empty_pill():
    assert ui_components.badge("") == '<span class="zp-badge zp-badge-info"></span>'


def test_badge_returns_a_string_and_is_deterministic():
    assert isinstance(ui_components.badge("a", "danger"), str)
    assert ui_components.badge("a", "danger") == ui_components.badge("a", "danger")


def test_badge_html_is_one_single_element_without_line_breaks():
    html = ui_components.badge("a\nb", "warning")
    assert html.startswith("<span") and html.endswith("</span>") and html.count("<span") == 1


def test_badge_class_names_exist_in_the_stylesheet(monkeypatch):
    import ui_theme

    css = []
    monkeypatch.setattr(st, "markdown", lambda text, **kwargs: css.append(text))
    ui_theme._inject_design_system_css()
    for kind in KINDS:
        cls = re.search(r'class="([^"]+)"', ui_components.badge("x", kind)).group(1).split()[1]
        assert f".{cls}" in css[0], cls


def test_badges_render_in_a_page_as_html_when_unsafe_html_is_allowed():
    at = run_script("st.markdown(ui_components.badge('Risiko', 'danger'), unsafe_allow_html=True)")
    assert at.markdown[0].value == '<span class="zp-badge zp-badge-danger">Risiko</span>'
    assert at.markdown[0].allow_html is True


# ---------------------------------------------------------------- card


def test_card_opens_a_bordered_container_keyed_with_the_zp_card_prefix(events):
    with ui_components.card("dash-metrics", "Titel"):
        pass
    enter = events[0]
    assert enter[:2] == ("enter", "container")
    assert enter[3] == {"border": True, "key": "zp-card-dash-metrics"}


def test_card_header_contains_title_and_subtitle_as_html(events):
    with ui_components.card("k", "Wichtige Kennzahlen", "im Überblick"):
        pass
    markdown = next(e for e in events if e[0] == "markdown")
    assert markdown[1] == (
        '<div class="zp-card-header"><span class="zp-card-title">Wichtige Kennzahlen</span>'
        '<span class="zp-card-subtitle">im Überblick</span></div>'
    )
    assert markdown[2] == {"unsafe_allow_html": True}


def test_card_without_subtitle_has_no_subtitle_span(events):
    with ui_components.card("k", "Nur Titel"):
        pass
    html = next(e for e in events if e[0] == "markdown")[1]
    assert "zp-card-subtitle" not in html and "Nur Titel" in html


def test_card_without_title_renders_no_header_at_all(events):
    with ui_components.card("k"):
        pass
    assert [e for e in events if e[0] == "markdown"] == []


def test_card_ignores_a_subtitle_when_there_is_no_title(events):
    with ui_components.card("k", "", "orphan subtitle"):
        pass
    assert [e for e in events if e[0] == "markdown"] == []


def test_card_header_is_drawn_before_the_body_and_inside_the_container(events):
    with ui_components.card("k", "T"):
        events.append(("body",))
    kinds = [e[0] for e in events]
    assert kinds == ["enter", "markdown", "body", "exit"]


def test_card_container_is_closed_even_when_the_body_raises(events):
    with pytest.raises(ValueError, match="boom"):
        with ui_components.card("k", "T"):
            raise ValueError("boom")
    assert events[-1] == ("exit", "container")


def test_card_yields_nothing_to_bind():
    @contextmanager
    def container(**kwargs):
        yield

    st_container = st.container
    st.container = container
    try:
        with ui_components.card("k") as value:
            assert value is None
    finally:
        st.container = st_container


def test_card_title_is_inserted_verbatim_so_markdown_asterisks_stay_visible(events):
    """The documented gotcha: titles are NOT run through markdown, callers strip the ** themselves."""
    with ui_components.card("k", "**Fett**"):
        pass
    assert "<span class=\"zp-card-title\">**Fett**</span>" in next(e for e in events if e[0] == "markdown")[1]


def test_card_title_with_unicode_and_glyphs(events):
    with ui_components.card("k", "Prüfungen & Übersicht ✓"):
        pass
    assert "Prüfungen & Übersicht ✓" in next(e for e in events if e[0] == "markdown")[1]


def test_nested_cards_open_two_containers_with_their_own_keys(events):
    with ui_components.card("outer", "A"):
        with ui_components.card("inner", "B"):
            pass
    keys = [e[3]["key"] for e in events if e[0] == "enter"]
    assert keys == ["zp-card-outer", "zp-card-inner"]
    assert [e[0] for e in events].count("exit") == 2


def test_card_in_a_real_page_renders_header_then_body():
    at = run_script(
        "with ui_components.card('demo', 'Titel', 'Untertitel'):\n    st.write('im Inneren')\nst.write('danach')"
    )
    values = [m.value for m in at.markdown]
    assert values[0].startswith('<div class="zp-card-header">') and "Untertitel" in values[0]
    assert values[1:] == ["im Inneren", "danach"]


def test_two_cards_with_different_keys_coexist_on_a_page():
    at = run_script(
        "with ui_components.card('a', 'Eins'):\n    st.write('x')\nwith ui_components.card('b', 'Zwei'):\n    st.write('y')"
    )
    headers = [m.value for m in at.markdown if "zp-card-title" in m.value]
    assert len(headers) == 2 and "Eins" in headers[0] and "Zwei" in headers[1]


# ---------------------------------------------------------------- _help_popover


@pytest.mark.parametrize("lang", LANGS)
def test_help_popover_label_is_the_translated_help_button(events, lang):
    st.session_state["ui_language"] = lang
    ui_components._help_popover("Erklärung")
    assert events[0] == ("enter", "popover", get_text(lang, "ui.help_button"))


def test_help_popover_labels_differ_between_german_and_english():
    assert get_text("de", "ui.help_button") != get_text("en", "ui.help_button")


def test_help_popover_puts_the_body_markdown_inside_the_popover(events):
    ui_components._help_popover("**So liest du das**\n\n- Punkt")
    assert events[1] == ("markdown", "**So liest du das**\n\n- Punkt", {})
    assert events[0][1] == "popover" and events[-1] == ("exit", "popover")


def test_help_popover_body_is_not_treated_as_html(events):
    ui_components._help_popover("<b>x</b>")
    assert events[1][2] == {}  # no unsafe_allow_html: Streamlit sanitises the text


def test_help_popover_accepts_an_empty_body(events):
    ui_components._help_popover("")
    assert events[1] == ("markdown", "", {})


def test_help_popover_in_a_real_page_holds_the_body():
    at = run_script("ui_components._help_popover('Lange Erklaerung')")
    popover = at.get("popover")[0]
    assert popover.proto.popover.label == get_text("de", "ui.help_button")
    assert [m.value for m in popover.markdown] == ["Lange Erklaerung"]


# ---------------------------------------------------------------- _qr_data_url


def test_qr_data_url_is_a_png_data_url():
    url = ui_components._qr_data_url("https://example.org")
    assert url.startswith("data:image/png;base64,")
    raw = base64.b64decode(url.split(",", 1)[1], validate=True)
    assert raw[:8] == bytes([0x89]) + b"PNG" + bytes([0x0D, 0x0A, 0x1A, 0x0A])


def test_qr_data_url_image_is_square_and_big_enough_to_scan():
    image = decode_png(ui_components._qr_data_url("https://example.org"))
    assert image.width == image.height and image.width >= 100


def test_qr_data_url_is_pixel_identical_to_a_fresh_qrcode():
    text = "mailto:someone@example.org?subject=Hi"
    actual = decode_png(ui_components._qr_data_url(text)).convert("RGB")
    expected = qrcode.make(text).get_image().convert("RGB")
    assert actual.size == expected.size
    assert ImageChops.difference(actual, expected).getbbox() is None


def test_qr_data_url_differs_for_different_text():
    assert ui_components._qr_data_url("a") != ui_components._qr_data_url("b")


def test_qr_data_url_is_cached_per_text():
    ui_components._qr_data_url("same")
    ui_components._qr_data_url("same")
    ui_components._qr_data_url("other")
    info = ui_components._qr_data_url.cache_info()
    assert (info.hits, info.misses) == (1, 2)


def test_qr_data_url_cache_is_bounded():
    assert ui_components._qr_data_url.cache_info().maxsize == 8


def test_qr_data_url_handles_unicode_text():
    assert decode_png(ui_components._qr_data_url("ZHAW Studienplaner – Ärger über Prüfung ✓")).width > 0


def test_qr_data_url_handles_a_long_survey_url():
    text = "https://forms.example.org/Pages/ResponsePage.aspx?id=" + "A1b2" * 40
    small = decode_png(ui_components._qr_data_url("x")).width
    big = decode_png(ui_components._qr_data_url(text)).width
    assert big > small  # longer payload -> denser code -> larger image


def test_qr_data_url_is_pure_ascii_and_has_no_whitespace():
    url = ui_components._qr_data_url("hello")
    assert url.isascii() and not any(ch.isspace() for ch in url)


def test_qr_data_url_of_the_empty_string_is_still_a_valid_png():
    assert decode_png(ui_components._qr_data_url("")).width > 0


# ---------------------------------------------------------------- feedback widget


@pytest.fixture
def feedback_html(markdown_calls, monkeypatch):
    monkeypatch.setattr(settings, "FEEDBACK_EMAIL", "team@example.org")
    monkeypatch.setattr(settings, "SHOW_SURVEY_WIDGET", False)

    def render() -> str:
        markdown_calls.clear()
        ui_components._render_feedback_widget()
        assert len(markdown_calls) == 1 and markdown_calls[0][1] == {"unsafe_allow_html": True}
        return markdown_calls[0][0]

    return render


def mailto_of(html: str) -> str:
    return unescape(re.search(r'<a class="zp-feedback-btn" href="([^"]+)"', html).group(1))


@pytest.mark.parametrize("lang", LANGS)
def test_feedback_mailto_carries_recipient_subject_and_body_in_every_language(feedback_html, lang):
    st.session_state["ui_language"] = lang
    parts = urlparse(mailto_of(feedback_html()))
    query = parse_qs(parts.query, keep_blank_values=True)
    assert parts.scheme == "mailto" and parts.path == "team@example.org"
    assert query["subject"] == [get_text(lang, "feedback.mail_subject")]
    assert query["body"] == [get_text(lang, "feedback.mail_body")]


@pytest.mark.parametrize("lang", LANGS)
def test_feedback_mailto_is_a_single_token_without_raw_spaces_quotes_or_newlines(feedback_html, lang):
    st.session_state["ui_language"] = lang
    link = mailto_of(feedback_html())
    assert not re.search(r"[\s\"<>]", link)
    assert link.isascii()


def test_feedback_body_keeps_its_line_breaks_percent_encoded(feedback_html):
    link = mailto_of(feedback_html())
    assert "%0A%0A" in link  # the German body ends with a blank line for the student to type under


def test_feedback_recipient_comes_from_the_setting(feedback_html, monkeypatch):
    monkeypatch.setattr(settings, "FEEDBACK_EMAIL", "other.person@zhaw.ch")
    html = feedback_html()
    assert mailto_of(html).startswith("mailto:other.person@zhaw.ch?")
    assert '<span class="zp-feedback-email">other.person@zhaw.ch</span>' in html
    assert "team@example.org" not in html


def test_feedback_qr_encodes_exactly_the_mailto_link(feedback_html):
    html = feedback_html()
    src = re.search(r'<img src="([^"]+)"', html).group(1)
    actual = decode_png(src).convert("RGB")
    expected = qrcode.make(mailto_of(html)).get_image().convert("RGB")
    assert ImageChops.difference(actual, expected).getbbox() is None


def test_feedback_qr_changes_with_the_language_because_the_mail_text_changes(feedback_html):
    st.session_state["ui_language"] = "de"
    de = re.search(r'<img src="([^"]+)"', feedback_html()).group(1)
    st.session_state["ui_language"] = "en"
    en = re.search(r'<img src="([^"]+)"', feedback_html()).group(1)
    assert de != en


def test_feedback_widget_loads_nothing_from_the_network(feedback_html):
    html = feedback_html()
    assert not re.search(r'(src|srcset|data)="\s*(https?:)?//', html)
    assert not re.search(r"url\(\s*['\"]?https?:", html)
    assert re.search(r'<img src="data:image/png;base64,[A-Za-z0-9+/=]+"', html)


def test_feedback_widget_opens_no_socket(feedback_html, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("network access while rendering the feedback widget")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    assert "zp-feedback" in feedback_html()


@pytest.mark.parametrize("lang", LANGS)
def test_feedback_texts_are_shown_in_the_active_language(feedback_html, lang):
    st.session_state["ui_language"] = lang
    html = feedback_html()
    for key in ("feedback.title", "feedback.instructions", "feedback.email_label", "feedback.button_label"):
        assert get_text(lang, key) in html
    assert f'title="{get_text(lang, "feedback.tab_label")}"' in html
    assert f'alt="{get_text(lang, "feedback.qr_alt", email="team@example.org")}"' in html


def test_feedback_markup_has_no_unresolved_i18n_key_or_placeholder(feedback_html):
    for lang in LANGS:
        st.session_state["ui_language"] = lang
        html = feedback_html()
        assert "{email}" not in html and "{" not in html
        assert not re.search(r"feedback\.(title|instructions|email_label|button_label|qr_alt|tab_label)", html)


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
def test_bug_tab_is_labelled_with_a_warning_sign_and_text(feedback_html, lang):
    """2026-12-17: a visible "⚠ Fehler melden" label instead of a lone 🐞 that peeked out of the edge."""
    st.session_state["ui_language"] = lang
    html = feedback_html()
    label = get_text(lang, "feedback.tab_label")
    summary = re.search(r"<summary [^>]*>(.*?)</summary>", html).group(1)
    assert '<span class="zp-bug-icon" aria-hidden="true">⚠</span>' in summary
    assert f'<span class="zp-bug-label">{label}</span>' in summary
    assert f'aria-label="{label}"' in html
    assert "🐞" not in html
    assert 'class="zp-feedback zp-bug' in html


def test_bug_tab_texts_ask_for_what_helps_to_fix_a_bug():
    for lang in ("de", "en", "fr"):
        body = get_text(lang, "feedback.mail_body")
        assert body.count("?") >= 3  # what happened, where, last click
        assert get_text(lang, "feedback.tab_label") != get_text(lang, "survey.tab_label")


def test_feedback_is_a_details_element_so_no_rerun_is_triggered(feedback_html):
    html = feedback_html()
    assert html.count("<details") == 1 and html.count("</details>") == 1
    assert "<form" not in html and "<script" not in html


def test_feedback_image_has_fixed_dimensions_and_alt_text(feedback_html):
    html = feedback_html()
    assert 'width="150" height="150"' in html and 'alt="' in html


def test_feedback_sits_below_the_survey_tab_only_when_the_survey_is_shown(feedback_html, monkeypatch):
    assert 'class="zp-feedback zp-bug"' in feedback_html()
    assert "zp-feedback-bug-below" not in feedback_html()
    monkeypatch.setattr(settings, "SHOW_SURVEY_WIDGET", True)
    assert 'class="zp-feedback zp-bug zp-feedback-bug-below"' in feedback_html()


def test_feedback_widget_is_deterministic(feedback_html):
    assert feedback_html() == feedback_html()


def test_feedback_widget_in_a_real_page_emits_exactly_one_html_block():
    at = run_script("ui_components._render_feedback_widget()")
    assert len(at.markdown) == 1 and at.markdown[0].allow_html is True
    assert "zp-feedback-panel" in at.markdown[0].value


def test_feedback_widget_does_not_use_session_state_keys_of_its_own(feedback_html):
    before = set(st.session_state.keys())
    feedback_html()
    assert set(st.session_state.keys()) == before


# ---------------------------------------------------------------- survey widget


@pytest.fixture
def survey_html(markdown_calls, monkeypatch):
    monkeypatch.setattr(settings, "SURVEY_URL", "https://example.org/survey?id=1")

    def render() -> str:
        markdown_calls.clear()
        ui_components._render_survey_widget()
        assert len(markdown_calls) == 1 and markdown_calls[0][1] == {"unsafe_allow_html": True}
        return markdown_calls[0][0]

    return render


def test_survey_link_opens_in_a_new_tab_without_leaking_the_opener(survey_html):
    html = survey_html()
    assert (
        '<a class="zp-feedback-btn" href="https://example.org/survey?id=1" target="_blank" '
        'rel="noopener noreferrer">' in html
    )


def test_survey_url_is_html_escaped_in_the_href_but_encoded_raw_in_the_qr(survey_html, monkeypatch):
    url = 'https://example.org/s?a=1&b="2"&c=<3>'
    monkeypatch.setattr(settings, "SURVEY_URL", url)
    html = survey_html()
    href = re.search(r'href="([^"]*)"', html).group(1)
    assert href == "https://example.org/s?a=1&amp;b=&quot;2&quot;&amp;c=&lt;3&gt;"
    assert unescape(href) == url
    src = re.search(r'<img src="([^"]+)"', html).group(1)
    assert src == ui_components._qr_data_url(url)


def test_survey_hostile_url_cannot_break_out_of_the_href(survey_html, monkeypatch):
    monkeypatch.setattr(settings, "SURVEY_URL", 'https://x.org/"><script>alert(1)</script>')
    html = survey_html()
    assert "<script" not in html and "alert(1)</script>" not in html


@pytest.mark.parametrize("lang", LANGS)
def test_survey_texts_are_shown_in_the_active_language(survey_html, lang):
    st.session_state["ui_language"] = lang
    html = survey_html()
    for key in ("survey.tab_label", "survey.title", "survey.instructions", "survey.button_label"):
        assert escape(get_text(lang, key)) in html  # the survey widget HTML-escapes every text (French apostrophes)
    assert f'alt="{escape(get_text(lang, "survey.qr_alt"), quote=True)}"' in html


def test_survey_tab_label_is_in_the_summary_and_as_title_and_aria_label(survey_html):
    html = survey_html()
    label = get_text("de", "survey.tab_label")
    assert f'title="{label}" aria-label="{label}"' in html
    assert f'<span class="zp-survey-label">{label}</span>' in html


def test_survey_qr_matches_the_configured_url(survey_html):
    html = survey_html()
    actual = decode_png(re.search(r'<img src="([^"]+)"', html).group(1)).convert("RGB")
    expected = qrcode.make("https://example.org/survey?id=1").get_image().convert("RGB")
    assert ImageChops.difference(actual, expected).getbbox() is None


def test_survey_texts_from_the_translation_are_escaped(markdown_calls, monkeypatch):
    monkeypatch.setattr(ui_components, "t", lambda key, **kw: f'<b onclick="x">{key}&</b>')
    ui_components._render_survey_widget()
    html = markdown_calls[0][0]
    assert "<b onclick" not in html
    assert "&lt;b onclick=" in html and "survey.title&amp;" in html


def test_survey_widget_uses_the_survey_classes_and_a_larger_qr_than_the_feedback_widget(survey_html):
    html = survey_html()
    assert 'class="zp-feedback zp-survey"' in html
    assert 'width="200" height="200"' in html
    assert "zp-feedback-bug-below" not in html


def test_survey_widget_loads_nothing_from_the_network(survey_html):
    html = survey_html()
    assert re.search(r'<img src="data:image/png;base64,', html)
    assert not re.search(r'<img[^>]+src="https?:', html)


def test_survey_widget_is_deterministic_and_pure_html(survey_html):
    first, second = survey_html(), survey_html()
    assert first == second and "<script" not in first and "<form" not in first


def test_default_survey_url_setting_is_a_https_link():
    assert settings.SURVEY_URL.startswith("https://")


def test_survey_widget_in_a_real_page_emits_one_html_block():
    at = run_script("ui_components._render_survey_widget()")
    assert len(at.markdown) == 1 and 'class="zp-feedback zp-survey"' in at.markdown[0].value
    assert get_text("de", "survey.button_label") in at.markdown[0].value


def test_survey_double_quotes_in_translated_texts_cannot_break_out_of_any_attribute(markdown_calls, monkeypatch):
    monkeypatch.setattr(ui_components, "t", lambda key, **kw: f'Say "{key}" now')
    ui_components._render_survey_widget()
    html = markdown_calls[0][0]
    summary = re.search(r"<summary[^>]*>", html).group(0)
    # title and aria-label carry the escaped text as ONE attribute value each
    assert summary.count('"') == 4
    assert 'title="Say &quot;survey.tab_label&quot; now"' in summary
    assert 'aria-label="Say &quot;survey.tab_label&quot; now"' in summary
    # the image alt is escaped the same way
    img = re.search(r"<img[^>]*>", html).group(0)
    assert 'alt="Say &quot;survey.qr_alt&quot; now"' in img
    assert img.count('"') == 8  # src, alt, width, height
