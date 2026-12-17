"""
ZHAW MSc Psychology - Timetable Planner (Design System)
Description: The app-wide design tokens (light/dark colour palettes), the
chart colour palettes and the CSS that turns them into one consistent look.

Moved out of app.py (2026-12 analysis) because it is ~600 lines of pure
presentation data with no dependency on the app's logic: it only needs
Streamlit's `st.markdown` and the active theme name in
`st.session_state["ui_theme"]`. app.py re-exports the public names, so
`app.THEME_TOKENS`, `app._chart_palettes` and `app._inject_design_system_css`
keep working for every caller.
"""

import streamlit as st
import plotly.express as px

# --- Design tokens -----------------------------------------------------
# Single source of truth for every color used in the custom CSS below.
# Two palettes (dark/light) sharing the same token *names* is what makes
# the light/dark toggle possible without touching component-level CSS
# rules - only this dict changes per theme, the rules that reference
# `var(--zp-*)` stay identical. "zp" = ZHAW Planner, used as a namespace
# prefix so these custom properties/classes never collide with Streamlit's
# own CSS variables or a future third-party component's.
#
# `accent` and (light-mode) `text` follow the ZHAW corporate design: ZHAW
# Blau (#0064A6) is the university's prescribed title/accent color on a
# light background, used here for `accent` and therefore for headings (see
# `.stApp h1/h2/h3` below, which read `var(--zp-accent)`) and the active-tab
# underline; light-mode body text uses Nacht Dunkelblau (#05366C), the
# CI's dark-navy body-text color. Neither is CI-defined for a *dark*
# background (the ZHAW brand guide is written for print/light contexts), so
# dark mode substitutes Himmel Blau (#9ADCF6) - the CI's own light-blue
# tint, already close to this app's previous dark-mode accent - for
# `accent`, and keeps the pre-existing off-white for dark-mode `text`
# rather than force-fitting an unspecified color.
THEME_TOKENS: dict[str, dict[str, str]] = {
    "dark": {
        "bg": "#0b0d12",
        "surface": "#1a1f2e",
        "surface-hover": "#212739",
        "border": "rgba(255,255,255,0.14)",
        "border-strong": "rgba(255,255,255,0.24)",
        "text": "#eaeef7",
        "text-muted": "#9aa3b8",
        "accent": "#9ADCF6",
        "accent-text": "#0b0d12",  # dark text: white on the light accent would be unreadable
        "button-primary-text": "#0b0d12",  # dark text: white on the light accent would be unreadable
        "success": "#22c55e",
        "success-bg": "rgba(34,197,94,0.14)",
        "warning": "#eab308",
        "warning-bg": "rgba(234,179,8,0.14)",
        "danger": "#f87171",
        "danger-bg": "rgba(239,68,68,0.16)",
        "info": "#38bdf8",
        "info-bg": "rgba(56,189,248,0.14)",
        "shadow": "0 8px 24px rgba(0,0,0,0.20)",
    },
    "light": {
        "bg": "#f4f5f9",
        "surface": "#ffffff",
        "surface-hover": "#eef0f6",
        "border": "rgba(15,17,23,0.12)",
        "border-strong": "rgba(15,17,23,0.22)",
        "text": "#05366C",
        "text-muted": "#5b6472",
        "accent": "#0064A6",
        "accent-text": "#ffffff",
        "button-primary-text": "#ffffff",
        "success": "#15803d",
        "success-bg": "rgba(21,128,61,0.10)",
        "warning": "#a15c07",
        "warning-bg": "rgba(161,92,7,0.10)",
        "danger": "#c0272d",
        "danger-bg": "rgba(192,39,45,0.10)",
        "info": "#0c6faa",
        "info-bg": "rgba(12,111,170,0.10)",
        "shadow": "0 8px 24px rgba(15,17,23,0.10)",
    },
}

# Curated qualitative color sequences offered to the user in each chart's
# "Diagramm-Einstellungen" panel (see render_dashboard). Kept as a name ->
# sequence mapping (rather than exposing raw hex lists in the UI) so the
# selectbox can show a short, translatable label. "colorblind_safe"
# specifically maps to Plotly's "Safe" set, designed to stay distinguishable
# under the most common forms of color vision deficiency - offered
# explicitly rather than only as an implicit default, per this app's
# accessibility-in-color-coding principle (see also
# _style_absence_rows/_style_attendance_rows, which pair color with text/labels
# rather than relying on color alone for the same reason).
#
# "default" ("Standard" in the UI, and the selectbox's first/pre-selected
# option) uses the ZHAW corporate-design colors rather than Plotly's own
# palette, since the university prescribes a fixed color set for charts -
# this is the closest thing this app has to a "house style" for plots. Only
# 5 of the 12 official CI colors are used here (ZHAW Blau, Koralle,
# Ozean, Pflaume, Eukalyptus, in this exact order): the other 7 (Nacht
# Dunkelblau, Himmel Blau, Fuchsia, Sakura Rosa, Gras, Honig, Yuzu Gelb) are
# either too light/desaturated to read as a distinct categorical fill on a
# plain background, or too close to a neighboring CI color for people with
# color vision deficiency to tell apart - each candidate combination was
# checked against a standard six-point categorical-palette validator
# (lightness band, chroma floor, adjacent-pair CVD separation, a
# normal-vision floor, and contrast vs. the chart surface) before being
# included. The dark-theme variant below isn't the same hex values - two of
# the five (ZHAW Blau, Pflaume) are too dark to read against this app's near-
# black chart surface, so they're lightened for dark mode specifically
# (re-validated against that surface) rather than reused as-is; Koralle,
# Ozean and Eukalyptus already passed unchanged.
# The first five are the ZHAW CI colors. Only 5 used to be defined, so with
# more than 5 selected courses colors repeated (two different courses in the
# same color on the semester grid/charts). 7 more, mutually distinguishable
# hues follow; deliberately no grey (reserved for "not selected").
_EXTRA_DISTINCT_COLORS = ["#E8832A", "#C9A400", "#56B4E9", "#8C564B", "#6B7A00", "#D95FA6", "#4B4B8F"]

CHART_PALETTES_LIGHT: dict[str, list[str]] = {
    "default": ["#0064A6", "#E62154", "#00919B", "#8A249E", "#00795D", *_EXTRA_DISTINCT_COLORS],
    "pastel": px.colors.qualitative.Pastel,
    "vivid": px.colors.qualitative.Vivid,
    "colorblind_safe": px.colors.qualitative.Safe,
    "dark24": px.colors.qualitative.Dark24,
}
CHART_PALETTES_DARK: dict[str, list[str]] = {
    **CHART_PALETTES_LIGHT,
    "default": ["#3383b8", "#E62154", "#00919B", "#9c45ad", "#00795D", *_EXTRA_DISTINCT_COLORS],
}


def _chart_palettes() -> dict[str, list[str]]:
    """The theme-appropriate CHART_PALETTES variant for the current ui_theme."""
    return CHART_PALETTES_DARK if st.session_state.get("ui_theme", "light") == "dark" else CHART_PALETTES_LIGHT


def _inject_design_system_css() -> None:
    """
    Injects the app-wide design system as CSS custom properties (driven by
    THEME_TOKENS[st.session_state.ui_theme]) plus the component-level rules
    that consume them. Called once per script run, after ui_theme is known.

    Two things this enables beyond the old static dark-only CSS block it
    replaces:
      1. Light/Dark toggle: swapping which token dict is picked is the only
         theme-dependent line here: every rule below reads `var(--zp-*)`,
         so re-running this function after the user flips the sidebar
         theme toggle is enough to restyle the whole app.
      2. A reusable "card" pattern for grouping related content (Gestalt's
         "common region" principle: a shared border/background reads as
         "these things belong together" far more strongly than whitespace
         alone). Any `st.container(border=True, key="zp-card-<name>")` -
         see the `card()` helper below - automatically gets card styling
         via the `[class*="st-key-zp-card-"]` selector, which matches
         Streamlit's documented behavior of adding a `st-key-<key>` CSS
         class to a container created with `key=...`.
    """
    theme = THEME_TOKENS.get(st.session_state.get("ui_theme", "light"), THEME_TOKENS["light"])
    css_vars = "\n".join(f"    --zp-{name}: {value};" for name, value in theme.items())

    st.markdown(
        f"""
        <style>
        :root {{
{css_vars}
        }}

        /* --- Base app surface -------------------------------------- */
        .stApp {{
            background: var(--zp-bg);
            color: var(--zp-text);
            /* ZHAW's CI type family (Helvetica Neue LT Pro / Helvetica
               Rounded LT Pro) is a licensed commercial font this app can't
               ship or link, so this approximates it with the closest
               available system fonts instead - "Helvetica Neue" on macOS/
               iOS (where it's actually installed), falling back to Arial
               (metric-compatible with Helvetica on Windows) and finally the
               platform's own default sans-serif. */
            font-family: "Helvetica Neue", Helvetica, Arial, sans-serif;
        }}
        /* Streamlit's own top toolbar (Deploy/menu/"Stop" while running)
           lives in a separate fixed header above .stApp's own background,
           so without this it stays hard-coded white regardless of theme -
           a jarring bright strip at the very top of an otherwise dark page. */
        header[data-testid="stHeader"] {{
            background: var(--zp-bg);
        }}
        section[data-testid="stSidebar"] {{
            background: var(--zp-surface);
            border-right: 1px solid var(--zp-border);
        }}

        /* --- Typography scale ---------------------------------------
           Streamlit's own h1-h3 (from st.title/st.header/st.subheader)
           get a consistent weight/size/color scale here so visual weight
           always matches semantic importance (pre-attentive hierarchy),
           instead of every heading defaulting to the same look. Headings
           use --zp-accent (ZHAW Blau in light mode) rather than --zp-text,
           matching the CI guide's "title color" rule; line-heights follow
           the same guide's "Titel: 109%" / "Lauftext: 130%" leading spec. */
        .stApp h1 {{ color: var(--zp-accent); font-weight: 800; letter-spacing: -0.01em; line-height: 1.09; }}
        .stApp h2 {{ color: var(--zp-accent); font-weight: 700; line-height: 1.09; }}
        .stApp h3 {{ color: var(--zp-accent); font-weight: 600; line-height: 1.09; }}
        .stApp p, .stApp label {{ color: var(--zp-text); font-size: 0.95rem; line-height: 1.3; }}
        .stCaption, [data-testid="stCaptionContainer"] {{ color: var(--zp-text-muted) !important; font-size: 0.85rem; }}
        [data-testid="stWidgetLabel"] p {{ font-size: 0.9rem; }}

        /* --- Form / input widgets -------------------------------------
           Streamlit's own light/dark theme detection runs independently
           of this app's ui_theme toggle (no .streamlit/config.toml pins
           one), so without this, every actual input control (text/number/
           date inputs, select/multiselect dropdowns, text areas, the file
           uploader) keeps following Streamlit's own built-in theme instead
           of --zp-*. That's what caused inputs to stay a harsh near-black
           on a white background in light mode, and made input text go
           near-invisible in dark mode - restyling them here with the same
           tokens as everything else keeps them softer and theme-consistent. */
        input, textarea, select,
        [data-baseweb="input"] input,
        [data-baseweb="textarea"] textarea,
        [data-baseweb="select"] > div,
        .stTextInput input,
        .stNumberInput input,
        .stDateInput input,
        .stTextArea textarea,
        .stMultiSelect [data-baseweb="select"] > div,
        .stFileUploader section {{
            background: var(--zp-surface) !important;
            color: var(--zp-text) !important;
            border-color: var(--zp-border) !important;
            font-size: 0.9rem !important;
        }}
        input::placeholder, textarea::placeholder {{
            color: var(--zp-text-muted) !important;
        }}
        /* The select/multiselect's own (tiny, empty) text input sits ON TOP of
           the first chip; with the opaque input background above it hid the
           first ~18px of that chip ("ruppe A" instead of "Gruppe A"). */
        [data-baseweb="select"] input {{
            background: transparent !important;
        }}
        [data-baseweb="popover"], [data-baseweb="menu"] {{
            background: var(--zp-surface) !important;
        }}
        [data-baseweb="menu"] li {{
            color: var(--zp-text) !important;
        }}
        .stCheckbox p, .stRadio p, .stToggle p {{
            color: var(--zp-text) !important;
        }}
        /* Buttons (download/export buttons especially) had the same
           native-theme-instead-of-ours problem as the input widgets above:
           unstyled, they fall back to Streamlit's own native button chrome,
           whose background can end up dark regardless of this app's own
           light/dark toggle - paired with dark button text, that reads as
           an unreadable dark-on-dark button in light mode. Restyled with
           the same tokens as inputs/cards so background and text always
           swap together and stay readable in both themes.
           `[data-testid="stBaseButton-secondary"]`/`-primary` is Streamlit's
           actual rendered <button> regardless of which widget wraps it -
           added (not just `.stButton button`/`.stDownloadButton button`,
           which only cover st.button()/st.download_button() specifically)
           because the file uploader's own "Browse files" button uses the
           exact same base button component but isn't wrapped in `.stButton`,
           so it was still falling back to Streamlit's native white-on-light
           chrome and stayed unreadable in dark mode - reported live by a
           user ("weiss und Schrift hellgrau, keine Kontraste"). */
        .stButton button, .stDownloadButton button,
        [data-testid="stBaseButton-secondary"], [data-testid="stBaseButton-primary"] {{
            background: var(--zp-surface) !important;
            color: var(--zp-text) !important;
            border: 1px solid var(--zp-border) !important;
            font-size: 0.9rem;
        }}
        .stButton button:hover, .stDownloadButton button:hover,
        [data-testid="stBaseButton-secondary"]:hover, [data-testid="stBaseButton-primary"]:hover {{
            background: var(--zp-surface-hover) !important;
            border-color: var(--zp-accent) !important;
            color: var(--zp-accent) !important;
        }}

        /* Primary buttons (type="primary": the one main action of a section,
           e.g. the calendar download and "Weiter zum Export") must stand out
           from the secondary ones above. The selector is more specific than
           the generic button rule so it wins regardless of order. */
        .stButton button[data-testid="stBaseButton-primary"],
        .stDownloadButton button[data-testid="stBaseButton-primary"] {{
            background: var(--zp-accent) !important;
            border-color: var(--zp-accent) !important;
            color: var(--zp-button-primary-text) !important;
            font-weight: 600;
        }}
        .stButton button[data-testid="stBaseButton-primary"]:hover,
        .stDownloadButton button[data-testid="stBaseButton-primary"]:hover {{
            background: var(--zp-accent) !important;
            filter: brightness(1.1);
            color: var(--zp-button-primary-text) !important;
        }}
        /* the label sits in a nested <p> that has its own (page text) colour */
        .stButton button[data-testid="stBaseButton-primary"] p,
        .stDownloadButton button[data-testid="stBaseButton-primary"] p {{
            color: var(--zp-button-primary-text) !important;
        }}

        /* --- Expanders (st.expander) - never themed before this app had one
           prominent/often-used enough for it to matter (the new Schritt-2
           "🔍 Filter" section). Unstyled, the header/content both fall back
           to Streamlit's own native (light-grey) chrome regardless of this
           app's light/dark toggle, which in dark mode reads as a light
           block with low-contrast grey text - reported live by a user as
           unreadable while expanded. Themed with the same tokens as cards/
           inputs so it blends into the surrounding card instead of standing
           out as a different, native-styled component. --------------- */
        [data-testid="stExpander"] {{
            border: 1px solid var(--zp-border) !important;
            border-radius: 10px;
            background: var(--zp-surface) !important;
        }}
        [data-testid="stExpander"] summary {{
            background: var(--zp-surface) !important;
            color: var(--zp-text) !important;
        }}
        [data-testid="stExpander"] summary:hover {{
            background: var(--zp-surface-hover) !important;
        }}
        [data-testid="stExpander"] summary p,
        [data-testid="stExpander"] summary span,
        [data-testid="stExpander"] summary [data-testid="stIconMaterial"] {{
            color: var(--zp-text) !important;
        }}
        [data-testid="stExpanderDetails"] {{
            background: var(--zp-surface) !important;
            color: var(--zp-text) !important;
        }}

        /* --- Metrics --------------------------------------------------- */
        .stMetric {{
            background: var(--zp-surface);
            color: var(--zp-text);
            padding: 15px;
            border-radius: 12px;
            border: 1px solid var(--zp-border);
            box-shadow: var(--zp-shadow);
        }}
        .stMetric label, .stMetric [data-testid="stMetricLabel"], .stMetric [data-testid="stMetricDelta"], .stMetric [data-testid="stMetricValue"] {{
            color: var(--zp-text) !important;
        }}

        /* --- Tabs: must read as clickable tabs even without icons (pilot
           feedback: plain text labels did not look like a navigation).
           Every tab is a bordered, rounded "file-card" button; the active
           one is filled with the accent color, the strip sits on an accent
           baseline. Hover/focus states make "you can click this" visible. --- */
        div[data-testid="stTabs"] [role="tablist"] {{
            gap: 0.35rem;
            border-bottom: 2px solid var(--zp-accent);
        }}
        div[data-testid="stTabs"] [data-baseweb="tab-highlight"],
        div[data-testid="stTabs"] [data-baseweb="tab-border"],
        div[data-testid="stTabs"] .react-aria-SelectionIndicator {{
            display: none !important;
        }}
        div[data-testid="stTabs"] [role="tab"] {{
            background: var(--zp-surface) !important;
            border: 1px solid var(--zp-border-strong) !important;
            border-bottom: none !important;
            border-radius: 10px 10px 0 0 !important;
            padding: 0.55rem 1.15rem !important;
            height: auto !important;
            color: var(--zp-text) !important;
            cursor: pointer;
            transition: background 0.12s ease;
        }}
        div[data-testid="stTabs"] [role="tab"] p {{
            color: inherit !important;
            font-weight: 600;
        }}
        div[data-testid="stTabs"] [role="tab"]:hover {{
            background: var(--zp-surface-hover) !important;
        }}
        div[data-testid="stTabs"] [role="tab"][aria-selected="true"] {{
            background: var(--zp-accent) !important;
            border-color: var(--zp-accent) !important;
            color: var(--zp-accent-text) !important;
        }}
        div[data-testid="stTabs"] [role="tab"]:focus-visible {{
            outline: 2px solid var(--zp-accent);
            outline-offset: 2px;
        }}

        /* Keep the main tab strip in view while scrolling (pilot feedback:
           "Konfliktanalyse versteckt sich ganz oben"). Opaque so content does
           not show through. */
        div.st-key-main_tabs [data-baseweb="tab-list"],
        div.st-key-main_tabs [role="tablist"] {{
            position: sticky;
            top: 3.75rem;
            z-index: 50;
            background: var(--zp-bg);
        }}
        #zp-step3-preview {{ scroll-margin-top: 7rem; }}
        a.zp-next-link {{
            display: inline-block;
            margin: 0.25rem 0 0.5rem 0;
            padding: 0.45rem 1rem;
            border-radius: 8px;
            background: var(--zp-accent);
            color: var(--zp-accent-text) !important;
            font-weight: 700;
            text-decoration: none !important;
        }}
        a.zp-next-link:hover {{ filter: brightness(1.12); }}

        .stDataFrame, .stDataEditor {{
            border-radius: 12px;
        }}

        /* --- Card pattern -----------------------------------------------
           See card() helper below: st.container(border=True, key="zp-card-X").
           Streamlit adds a "st-key-zp-card-X" class to the container; the
           substring selector below matches that class regardless of the
           specific card name suffix, so one rule styles every card. */
        div[class*="st-key-zp-card-"] {{
            background: var(--zp-surface) !important;
            border: 1px solid var(--zp-border) !important;
            border-radius: 14px !important;
            box-shadow: var(--zp-shadow);
            padding: 0.25rem 0.25rem 0.5rem 0.25rem;
            margin-bottom: 1rem;
        }}

        /* --- Card header (icon + title + optional subtitle), rendered
           by the card() helper as one consistent block per card. ------ */
        .zp-card-header {{
            display: flex;
            align-items: baseline;
            gap: 0.5rem;
            flex-wrap: wrap;
            padding: 0.5rem 0.75rem 0.75rem 0.75rem;
            margin-bottom: 0.5rem;
            border-bottom: 1px solid var(--zp-border);
        }}
        .zp-card-icon {{ font-size: 1.3rem; line-height: 1; }}
        .zp-card-title {{ font-size: 1.05rem; font-weight: 700; color: var(--zp-text); }}
        .zp-card-subtitle {{ font-size: 0.85rem; color: var(--zp-text-muted); }}

        /* --- Semantic status badges --------------------------------
           Consistent small color-coded pills for OK/warning/danger/info
           states, reused anywhere the app currently shows raw colored
           text (e.g. absence risk, conflict severity, exam status) so
           the same meaning always looks the same everywhere in the app. */
        .zp-badge {{
            display: inline-block;
            padding: 0.15rem 0.6rem;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 700;
            white-space: nowrap;
        }}
        .zp-badge-success {{ background: var(--zp-success-bg); color: var(--zp-success); }}
        .zp-badge-warning {{ background: var(--zp-warning-bg); color: var(--zp-warning); }}
        .zp-badge-danger  {{ background: var(--zp-danger-bg);  color: var(--zp-danger); }}
        .zp-badge-info    {{ background: var(--zp-info-bg);    color: var(--zp-info); }}

        /* Small helper texts that Streamlit colors itself (uploader size
           hint, "?" help icons) were nearly invisible on the dark surface. */
        [data-testid="stFileUploaderDropzoneInstructions"],
        [data-testid="stFileUploaderDropzoneInstructions"] * {{ color: var(--zp-text-muted) !important; }}
        /* Prominent upload dropzone (pilot feedback: the uploader was hard to
           find). Accent-colored dashed frame + tinted surface, both themed
           via tokens so it works in light and dark mode. */
        div[class*="st-key-zp-card-upload"] {{
            border-color: var(--zp-accent) !important;
            border-width: 2px !important;
        }}
        div[class*="st-key-zp-card-upload"] [data-testid="stFileUploaderDropzone"] {{
            border: 2px dashed var(--zp-accent) !important;
            background: var(--zp-info-bg) !important;
            padding: 1.6rem 1rem !important;
        }}
        div[class*="st-key-zp-card-upload"] [data-testid="stFileUploaderDropzone"] button {{
            background: var(--zp-accent) !important;
            color: var(--zp-accent-text) !important;
            border-color: var(--zp-accent) !important;
        }}
        [data-testid="stTooltipIcon"],
        [data-testid="stTooltipIcon"] svg {{ color: var(--zp-text-muted) !important; opacity: 1 !important; }}

        /* --- Native st.info/success/warning/error boxes -------------
           Streamlit paints these with ITS OWN (light-base-theme) tinted
           backgrounds, independent of this app's CSS-only dark toggle,
           while the global text color above turns light in dark mode ->
           light text on a light box (unreadable). Re-skin them from the
           semantic theme tokens so box and text always match the active
           theme. The kind is read from the inner stAlertContent<Kind>
           test-id; :has() is supported by all current browsers. */
        [data-testid="stAlertContainer"] {{ color: var(--zp-text); border-radius: 8px; }}
        [data-testid="stAlertContainer"] p,
        [data-testid="stAlertContainer"] li,
        [data-testid="stAlertContainer"] span {{ color: var(--zp-text); }}
        [data-testid="stAlertContainer"]:has([data-testid="stAlertContentInfo"])    {{ background: var(--zp-info-bg); }}
        [data-testid="stAlertContainer"]:has([data-testid="stAlertContentSuccess"]) {{ background: var(--zp-success-bg); }}
        [data-testid="stAlertContainer"]:has([data-testid="stAlertContentWarning"]) {{ background: var(--zp-warning-bg); }}
        [data-testid="stAlertContainer"]:has([data-testid="stAlertContentError"])   {{ background: var(--zp-danger-bg); }}

        /* --- Feedback tab (see _render_feedback_widget) -----------
           A small tab pinned to the right edge, vertically centered, that
           mostly peeks out from behind the viewport edge at rest (low-key,
           doesn't compete with the actual content) and slides fully into
           view on hover; clicking it (native <details>/<summary>, no JS)
           keeps the panel open, which also covers touch devices that have
           no hover state. Visibility of the panel itself is driven by our
           own :hover/[open] rules below rather than relying purely on the
           browser's default "hide non-summary content unless [open]"
           behavior, precisely so hover alone can reveal it too. */
        .zp-feedback {{
            position: fixed;
            top: 50%;
            right: 0;
            transform: translateY(-50%);
            z-index: 9999;
        }}
        .zp-feedback summary {{
            list-style: none;
            cursor: pointer;
            background: var(--zp-surface);
            border: 1px solid var(--zp-border);
            border-right: none;
            border-radius: 10px 0 0 10px;
            box-shadow: var(--zp-shadow);
            padding: 0.55rem 0.5rem;
            font-size: 1.15rem;
            line-height: 1;
            opacity: 0.55;
            transform: translateX(16px);
            transition: transform 0.2s ease, opacity 0.2s ease;
        }}
        .zp-feedback summary::-webkit-details-marker {{ display: none; }}
        .zp-feedback:hover summary, .zp-feedback[open] summary {{
            opacity: 1;
            transform: translateX(0);
        }}
        .zp-feedback.zp-feedback-bug-below {{ top: calc(50% + 80px); }}
        .zp-feedback.zp-survey summary {{
            background: var(--zp-accent);
            color: var(--zp-accent-text);
            opacity: 1;
            transform: none;
            padding: 0.8rem 0.9rem;
            font-size: 1.15rem;
            font-weight: 700;
        }}
        /* "⚠ Fehler melden": same size and always-visible label as the survey
           tab, but in the danger colour so the two cannot be confused. Text in
           the page background colour: white on the light theme's dark red,
           dark on the dark theme's light red - readable in both. */
        .zp-feedback.zp-bug summary {{
            background: var(--zp-danger);
            color: var(--zp-bg);
            opacity: 1;
            transform: none;
            padding: 0.8rem 0.9rem;
            font-size: 1.15rem;
            font-weight: 700;
            white-space: nowrap;
        }}
        .zp-bug .zp-bug-icon {{ margin-right: 0.4rem; }}
        .zp-feedback.zp-bug .zp-feedback-btn {{ background: var(--zp-danger); color: var(--zp-bg) !important; }}
        @media (max-width: 430px) {{
            .zp-survey .zp-survey-label {{ display: none; }}
            .zp-survey .zp-feedback-panel {{ max-width: calc(100vw - 65px); }}
            .zp-bug .zp-bug-label {{ display: none; }}
            .zp-bug .zp-bug-icon {{ margin-right: 0; }}
            .zp-bug .zp-feedback-panel {{ max-width: calc(100vw - 65px); }}
        }}
        .zp-feedback-panel {{
            display: none;
            position: absolute;
            top: 50%;
            right: 100%;
            transform: translateY(-50%);
            margin-right: 0.5rem;
            width: 260px;
            max-width: 78vw;
            max-height: 85vh;
            overflow-y: auto;
            background: var(--zp-surface);
            border: 1px solid var(--zp-border);
            border-radius: 14px;
            box-shadow: var(--zp-shadow);
            padding: 1rem;
        }}
        .zp-feedback:hover .zp-feedback-panel, .zp-feedback[open] .zp-feedback-panel {{
            display: block;
        }}
        .zp-feedback-title {{ font-weight: 700; color: var(--zp-text); margin-bottom: 0.4rem; }}
        .zp-feedback-text {{ font-size: 0.83rem; color: var(--zp-text-muted); margin-bottom: 0.6rem; }}
        .zp-feedback-panel img {{ display: block; margin: 0 auto 0.6rem auto; border-radius: 8px; max-width: 100%; height: auto; }}
        .zp-feedback-email {{
            font-family: monospace;
            font-size: 0.83rem;
            color: var(--zp-text);
            background: var(--zp-surface-hover);
            padding: 0.2rem 0.45rem;
            border-radius: 6px;
            word-break: break-all;
        }}
        .zp-feedback-btn {{
            display: block;
            text-align: center;
            margin-top: 0.7rem;
            background: var(--zp-accent);
            color: var(--zp-accent-text) !important;
            padding: 0.5rem;
            border-radius: 8px;
            text-decoration: none !important;
            font-weight: 600;
        }}
        .zp-feedback-btn:hover {{ opacity: 0.9; }}

        /* --- Typography scale: ONE family, a small set of sizes ----------
           Measured before this block: two families (Streamlit's "Source
           Sans" plus "Helvetica Neue" on buttons/expanders), eight sizes
           (13.6 ... 44px), muted grey button text. Now:
             title 2.1rem | page heading 1.5rem | section 1.15rem |
             card title 1.05rem | body/labels/buttons 0.95rem | small 0.85rem
           Colors: text (body), text-muted (captions only), accent (headings). */
        .stApp, .stApp button, .stApp summary, .stApp input, .stApp textarea {{
            font-family: "Source Sans", "Source Sans Pro", "Helvetica Neue", Helvetica, Arial, sans-serif;
        }}
        .stApp h1 {{ font-size: 2.1rem; }}
        .stApp h2 {{ font-size: 1.6rem; }}
        .stApp h3 {{ font-size: 1.5rem; }}
        .stApp h4 {{ font-size: 1.15rem; }}
        .stApp label, [data-testid="stWidgetLabel"] p,
        [data-testid="stRadio"] label p, [data-testid="stCheckbox"] label p,
        [data-baseweb="select"] div, [data-baseweb="input"] input,
        [data-testid="stExpander"] summary, [data-testid="stExpander"] summary p,
        .stButton button, .stDownloadButton button, [data-testid="stPopover"] button {{
            font-size: 0.95rem;
        }}
        .stButton button, .stDownloadButton button, [data-testid="stPopover"] button {{
            color: var(--zp-text);
        }}
        /* the "Hilfe" popover buttons stay small and unobtrusive */
        [data-testid="stPopover"] button {{
            font-size: 0.85rem; padding: 0.15rem 0.7rem; min-height: 0;
            background: var(--zp-surface-hover) !important;
            border: 1px solid var(--zp-border) !important;
            color: var(--zp-text) !important;
        }}
        [data-testid="stPopoverBody"], [data-testid="stPopoverBody"] p {{
            background: var(--zp-surface);
            color: var(--zp-text);
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )
