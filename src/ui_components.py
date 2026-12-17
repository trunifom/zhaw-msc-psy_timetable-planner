"""
ZHAW MSc Psychology - Timetable Planner (shared UI building blocks)
Description: Small presentation pieces that several tabs use: the bordered
`card()` section, the `badge()` chip, the "Hilfe" popover, and the two
floating page widgets (feedback tab, survey tab) with their locally generated
QR codes. Styled by the CSS in ui_theme.py.

Split out of app.py (2026-12). No business logic lives here.
"""

import base64
import io
from contextlib import contextmanager
from functools import lru_cache
from html import escape
from urllib.parse import quote

import qrcode
import streamlit as st

import app_settings as settings
from ui_text import t


@contextmanager
def card(key: str, title: str = "", subtitle: str = ""):
    """
    Design-system building block: a bordered "card" section with an
    optional title+subtitle header, styled by the CSS rules in
    _inject_design_system_css() in ui_theme.py (Gestalt "common region" grouping -
    see that function's docstring). Use as:

        with card("dashboard-metrics", t("dashboard.section.metrics")):
            st.metric(...)
            ...

    `key` must be unique per card *on the page it's used on* and should not
    include the "zp-card-" prefix (added here) - it becomes part of a CSS
    class name, so keep it to ASCII letters/digits/hyphens. Passing an
    empty `title` renders the card with no header row at all (just the
    bordered container), for cases where the surrounding code already
    provides its own heading.

    Gotcha when migrating an old `st.markdown(t("..."))` section header into
    a card title: several i18n strings (originally written for direct
    `st.markdown()` calls, which parse markdown) still have a literal
    "**...**" baked into the translated text for bolding. `title` here is
    inserted as plain text inside an HTML <span> (see below), NOT run
    through markdown, so passing one of those strings unmodified renders
    the literal asterisks on screen - call `.strip("*")` on the translation
    first (see the guided-planning/conflicts/raw-data card() calls in this
    file for the pattern). This bit the "Wichtige Kennzahlen" dashboard
    card during development; grep this file for `.strip("*")` before adding
    a new card title to see whether the key you're using needs it too.
    """
    with st.container(border=True, key=f"zp-card-{key}"):
        if title:
            subtitle_html = f'<span class="zp-card-subtitle">{subtitle}</span>' if subtitle else ""
            st.markdown(
                f'<div class="zp-card-header">'
                f'<span class="zp-card-title">{title}</span>'
                f'{subtitle_html}'
                f'</div>',
                unsafe_allow_html=True,
            )
        yield


def _render_feedback_widget() -> None:
    """
    Low-key "give feedback" tab pinned to the right edge of the viewport,
    visible on every tab since it's rendered once in main() outside the
    st.tabs() blocks. Pure HTML/CSS (<details>/<summary>, styled in
    _inject_design_system_css()) - no Streamlit widget or session_state
    behind it, so opening it does not trigger a script rerun. Deliberately
    invites more than bug reports (praise, criticism, improvement ideas),
    not just defects - see the "feedback.*" i18n keys' wording.

    No mail server is available on Streamlit Community Cloud, so this
    doesn't try to submit a form anywhere: it's a mailto: link (opens the
    user's own email client) plus a QR code encoding that same link for
    scanning with a phone. The QR image is generated locally (qrcode is a
    dependency anyway for the survey QR): since 2026-12 nothing is fetched
    from a third-party QR service, so a visitor's browser never contacts one
    just because the page is open. The mailto link only encodes the
    FEEDBACK_EMAIL address plus a translated subject/body.

    Recipient address: settings.FEEDBACK_EMAIL, not hardcoded here, so it
    can be changed in one place (src/settings.py) without touching this
    function.
    """
    mailto = f"mailto:{settings.FEEDBACK_EMAIL}?subject={quote(t('feedback.mail_subject'))}&body={quote(t('feedback.mail_body'))}"
    qr_src = _qr_data_url(mailto)

    # Since 2026-12-17 a labelled "⚠ Fehler melden" tab in the danger colour,
    # right below the survey tab, so it is easy to find and cannot be mistaken
    # for the survey (accent colour). On narrow screens only the ⚠ stays.
    position_class = " zp-feedback-bug-below" if settings.SHOW_SURVEY_WIDGET else ""
    label = escape(t("feedback.tab_label"), quote=True)
    st.markdown(
        f"""
        <details class="zp-feedback zp-bug{position_class}">
            <summary title="{label}" aria-label="{label}"><span class="zp-bug-icon" aria-hidden="true">⚠</span><span class="zp-bug-label">{label}</span></summary>
            <div class="zp-feedback-panel">
                <div class="zp-feedback-title">{t('feedback.title')}</div>
                <div class="zp-feedback-text">{t('feedback.instructions')}</div>
                <img src="{qr_src}" alt="{t('feedback.qr_alt', email=settings.FEEDBACK_EMAIL)}" width="150" height="150" loading="lazy" />
                <div class="zp-feedback-text">{t('feedback.email_label')}<br>
                    <span class="zp-feedback-email">{settings.FEEDBACK_EMAIL}</span>
                </div>
                <a class="zp-feedback-btn" href="{mailto}">{t('feedback.button_label')}</a>
            </div>
        </details>
        """,
        unsafe_allow_html=True,
    )


@lru_cache(maxsize=8)
def _qr_data_url(text: str) -> str:
    """A QR code for `text` (a URL or mailto: link) as a PNG data URL, generated locally."""
    image = qrcode.make(text)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _render_survey_widget() -> None:
    url = escape(settings.SURVEY_URL, quote=True)
    qr_src = _qr_data_url(settings.SURVEY_URL)
    st.markdown(
        f"""
        <details class="zp-feedback zp-survey">
            <summary title="{escape(t('survey.tab_label'), quote=True)}" aria-label="{escape(t('survey.tab_label'), quote=True)}"><span class="zp-survey-label">{escape(t('survey.tab_label'))}</span></summary>
            <div class="zp-feedback-panel">
                <div class="zp-feedback-title">{escape(t('survey.title'))}</div>
                <div class="zp-feedback-text">{escape(t('survey.instructions'))}</div>
                <img src="{qr_src}" alt="{escape(t('survey.qr_alt'), quote=True)}" width="200" height="200" />
                <a class="zp-feedback-btn" href="{url}" target="_blank" rel="noopener noreferrer">{escape(t('survey.button_label'))}</a>
            </div>
        </details>
        """,
        unsafe_allow_html=True,
    )


def badge(text: str, kind: str = "info") -> str:
    """
    Return an HTML snippet for a small color-coded status pill (see the
    .zp-badge* CSS rules in _inject_design_system_css()). `kind` is one of
    "success"/"warning"/"danger"/"info" and maps to the matching semantic
    color token - callers must still pass a `text` that also conveys the
    status in words (e.g. "OK"/"Risiko"), since color alone must never be
    the only signal (see this app's color-accessibility principle, also
    applied in _style_absence_rows/_style_attendance_rows). Must be rendered with
    st.markdown(..., unsafe_allow_html=True) by the caller.
    """
    safe_kind = kind if kind in {"success", "warning", "danger", "info"} else "info"
    return f'<span class="zp-badge zp-badge-{safe_kind}">{text}</span>'


def _help_popover(body: str) -> None:
    """
    A compact "ℹ️ Hilfe" button that opens `body` (markdown) in a popover.
    Keeps long explanations available on demand without leaving a wall of
    grey text permanently on the page: pair it with ONE short caption line
    that says what the section is, and put the 'how to read this'
    explanation in here.
    """
    with st.popover(t("ui.help_button")):
        st.markdown(body)
