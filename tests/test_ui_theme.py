"""
Direct tests for src/ui_theme.py: the light/dark design tokens, the chart colour
palettes and the CSS injected by _inject_design_system_css().

Nothing here starts a Streamlit app: st.markdown is replaced by a recorder and
the theme is chosen via st.session_state["ui_theme"] (cleaned up around every test).
"""

import re

import pytest
import streamlit as st

import ui_theme

THEMES = ("light", "dark")
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
RGBA = re.compile(r"^rgba\(\d{1,3},\s*\d{1,3},\s*\d{1,3},\s*(0|1|0?\.\d+)\)$")
RGB = re.compile(r"^rgb\(\d{1,3},\s*\d{1,3},\s*\d{1,3}\)$")
SHADOW = re.compile(r"^\d+(px)? \d+px \d+px rgba\(\d{1,3},\d{1,3},\d{1,3},0?\.\d+\)$")

# Every token name the stylesheets/components of the app rely on.
REQUIRED_TOKENS = {
    "bg", "surface", "surface-hover", "border", "border-strong", "text", "text-muted", "accent", "accent-text",
    "button-primary-text", "success", "success-bg", "warning", "warning-bg", "danger", "danger-bg", "info",
    "info-bg", "shadow",
}  # fmt: skip


@pytest.fixture(autouse=True)
def _clean_theme_state():
    st.session_state.pop("ui_theme", None)
    yield
    st.session_state.pop("ui_theme", None)


@pytest.fixture
def css_calls(monkeypatch):
    """Records every st.markdown(...) call as (text, kwargs)."""
    calls = []
    monkeypatch.setattr(st, "markdown", lambda text, **kwargs: calls.append((text, kwargs)))
    return calls


def render_css(theme=None):
    """Run the injector for `theme` (None = leave ui_theme unset) and return the emitted text."""
    if theme is not None:
        st.session_state["ui_theme"] = theme
    ui_theme._inject_design_system_css()


def luminance(color: str) -> float:
    channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(a: str, b: str) -> float:
    la, lb = luminance(a), luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def css_rules(css: str):
    """Very small CSS reader: [(selector, {property: value})] for flat (non-nested) rules."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    rules = []
    for match in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
        selector = " ".join(match.group(1).split())
        props = {}
        for declaration in match.group(2).split(";"):
            if ":" in declaration:
                name, _, value = declaration.partition(":")
                props[name.strip()] = " ".join(value.split())
        rules.append((selector, props))
    return rules


# ---------------------------------------------------------------- THEME_TOKENS


def test_exactly_light_and_dark_themes_exist():
    assert set(ui_theme.THEME_TOKENS) == {"light", "dark"}


@pytest.mark.parametrize("theme", THEMES)
def test_every_required_token_is_defined(theme):
    assert REQUIRED_TOKENS <= set(ui_theme.THEME_TOKENS[theme])


def test_light_and_dark_share_exactly_the_same_token_names():
    """Components read var(--zp-*): a token missing in one theme would silently fall back to nothing."""
    assert set(ui_theme.THEME_TOKENS["light"]) == set(ui_theme.THEME_TOKENS["dark"])


@pytest.mark.parametrize("theme", THEMES)
def test_token_values_are_non_empty_strings(theme):
    for name, value in ui_theme.THEME_TOKENS[theme].items():
        assert isinstance(value, str) and value.strip() == value and value, (theme, name)


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize(
    "name",
    ["bg", "surface", "surface-hover", "text", "text-muted", "accent", "accent-text", "button-primary-text",
     "success", "warning", "danger", "info"],
)  # fmt: skip
def test_solid_colour_tokens_are_six_digit_hex(theme, name):
    assert HEX.match(ui_theme.THEME_TOKENS[theme][name]), ui_theme.THEME_TOKENS[theme][name]


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("name", ["border", "border-strong", "success-bg", "warning-bg", "danger-bg", "info-bg"])
def test_translucent_tokens_are_rgba_with_valid_alpha(theme, name):
    value = ui_theme.THEME_TOKENS[theme][name]
    assert RGBA.match(value), value
    alpha = float(value.rsplit(",", 1)[1].rstrip(")"))
    assert 0 < alpha < 1


@pytest.mark.parametrize("theme", THEMES)
def test_shadow_token_is_a_css_box_shadow(theme):
    assert SHADOW.match(ui_theme.THEME_TOKENS[theme]["shadow"])


@pytest.mark.parametrize("theme", THEMES)
def test_rgba_channels_are_within_byte_range(theme):
    for name, value in ui_theme.THEME_TOKENS[theme].items():
        for channel in re.findall(r"rgba?\((\d+),(\d+),(\d+)", value.replace(" ", "")):
            assert all(0 <= int(c) <= 255 for c in channel), (theme, name, value)


def test_themes_actually_differ_on_the_core_surfaces():
    light, dark = ui_theme.THEME_TOKENS["light"], ui_theme.THEME_TOKENS["dark"]
    for name in ("bg", "surface", "text", "accent", "border"):
        assert light[name] != dark[name], name


def test_dark_background_is_darker_than_dark_text_and_light_is_the_opposite():
    dark, light = ui_theme.THEME_TOKENS["dark"], ui_theme.THEME_TOKENS["light"]
    assert luminance(dark["bg"]) < luminance(dark["text"])
    assert luminance(light["bg"]) > luminance(light["text"])


def test_light_theme_uses_the_zhaw_corporate_colours():
    light = ui_theme.THEME_TOKENS["light"]
    assert light["accent"].lower() == "#0064a6"  # ZHAW Blau
    assert light["text"].lower() == "#05366c"  # Nacht Dunkelblau


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("fg", ["text", "text-muted"])
@pytest.mark.parametrize("bg", ["bg", "surface", "surface-hover"])
def test_body_and_muted_text_meet_wcag_aa_on_every_surface(theme, fg, bg):
    tokens = ui_theme.THEME_TOKENS[theme]
    assert contrast(tokens[fg], tokens[bg]) >= 4.5


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("name", ["accent", "success", "warning", "danger", "info"])
def test_accent_and_status_colours_are_legible_as_text_on_the_card_surface(theme, name):
    tokens = ui_theme.THEME_TOKENS[theme]
    assert contrast(tokens[name], tokens["surface"]) >= 4.5


@pytest.mark.parametrize("theme", THEMES)
def test_primary_button_text_is_readable_on_the_accent(theme):
    tokens = ui_theme.THEME_TOKENS[theme]
    assert contrast(tokens["button-primary-text"], tokens["accent"]) >= 4.5


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_accent_text_is_readable_on_the_accent_background(theme):
    tokens = ui_theme.THEME_TOKENS[theme]
    assert contrast(tokens["accent-text"], tokens["accent"]) >= 4.5


# ---------------------------------------------------------------- chart palettes


def test_palette_names_are_the_five_documented_ones_in_both_themes():
    expected = {"default", "pastel", "vivid", "colorblind_safe", "dark24"}
    assert set(ui_theme.CHART_PALETTES_LIGHT) == expected
    assert set(ui_theme.CHART_PALETTES_DARK) == expected


def test_default_palette_is_listed_first_so_the_selectbox_preselects_it():
    assert next(iter(ui_theme.CHART_PALETTES_LIGHT)) == "default"
    assert next(iter(ui_theme.CHART_PALETTES_DARK)) == "default"


@pytest.mark.parametrize("palettes", [ui_theme.CHART_PALETTES_LIGHT, ui_theme.CHART_PALETTES_DARK])
def test_every_palette_entry_is_a_hex_or_rgb_colour_string(palettes):
    for name, colors in palettes.items():
        assert colors, name
        for color in colors:
            assert HEX.match(color) or RGB.match(color), (name, color)


@pytest.mark.parametrize("palettes", [ui_theme.CHART_PALETTES_LIGHT, ui_theme.CHART_PALETTES_DARK])
def test_no_palette_repeats_a_colour(palettes):
    for name, colors in palettes.items():
        normalized = [c.replace(" ", "").lower() for c in colors]
        assert len(set(normalized)) == len(normalized), name


def test_default_palette_has_twelve_entries_five_zhaw_colours_then_seven_extras():
    light = ui_theme.CHART_PALETTES_LIGHT["default"]
    assert len(light) == 12
    assert light[:5] == ["#0064A6", "#E62154", "#00919B", "#8A249E", "#00795D"]
    assert light[5:] == ui_theme._EXTRA_DISTINCT_COLORS
    assert len(ui_theme._EXTRA_DISTINCT_COLORS) == 7


def test_dark_default_only_lightens_the_two_colours_that_are_too_dark_on_a_dark_surface():
    light, dark = ui_theme.CHART_PALETTES_LIGHT["default"], ui_theme.CHART_PALETTES_DARK["default"]
    assert [i for i, (a, b) in enumerate(zip(light, dark)) if a.lower() != b.lower()] == [0, 3]
    for index in (0, 3):
        assert luminance(dark[index]) > luminance(light[index])


def test_dark_palettes_other_than_default_are_the_light_ones():
    for name in ("pastel", "vivid", "colorblind_safe", "dark24"):
        assert ui_theme.CHART_PALETTES_DARK[name] == ui_theme.CHART_PALETTES_LIGHT[name]


def test_default_palette_never_contains_the_grey_reserved_for_not_selected():
    greys = {"#b5bac6", "#808080", "#999999", "#cccccc"}
    for palettes in (ui_theme.CHART_PALETTES_LIGHT, ui_theme.CHART_PALETTES_DARK):
        assert not greys & {c.lower() for c in palettes["default"]}


def test_colorblind_safe_palette_is_plotlys_safe_set():
    import plotly.express as px

    assert ui_theme.CHART_PALETTES_LIGHT["colorblind_safe"] == px.colors.qualitative.Safe


def test_default_extras_are_hex_and_distinct_from_the_zhaw_five():
    five = {c.lower() for c in ui_theme.CHART_PALETTES_LIGHT["default"][:5]}
    for color in ui_theme._EXTRA_DISTINCT_COLORS:
        assert HEX.match(color)
        assert color.lower() not in five


# ---------------------------------------------------------------- _chart_palettes


def test_chart_palettes_default_without_a_theme_is_light():
    assert "ui_theme" not in st.session_state
    assert ui_theme._chart_palettes() is ui_theme.CHART_PALETTES_LIGHT


@pytest.mark.parametrize(
    ("theme", "expected_name"),
    [("light", "CHART_PALETTES_LIGHT"), ("dark", "CHART_PALETTES_DARK")],
)
def test_chart_palettes_follow_the_active_theme(theme, expected_name):
    st.session_state["ui_theme"] = theme
    assert ui_theme._chart_palettes() is getattr(ui_theme, expected_name)


@pytest.mark.parametrize("value", ["", "Dark", "blue", None, 0])
def test_chart_palettes_fall_back_to_light_for_anything_but_dark(value):
    st.session_state["ui_theme"] = value
    assert ui_theme._chart_palettes() is ui_theme.CHART_PALETTES_LIGHT


def test_chart_palettes_react_when_the_theme_is_toggled_back_and_forth():
    st.session_state["ui_theme"] = "dark"
    first = ui_theme._chart_palettes()
    st.session_state["ui_theme"] = "light"
    second = ui_theme._chart_palettes()
    st.session_state["ui_theme"] = "dark"
    assert first is ui_theme._chart_palettes() and first is not second


# ---------------------------------------------------------------- _inject_design_system_css


def test_css_is_emitted_as_one_unsafe_html_markdown_call(css_calls):
    render_css("light")
    assert len(css_calls) == 1
    text, kwargs = css_calls[0]
    assert kwargs == {"unsafe_allow_html": True}
    assert text.count("<style>") == 1 and text.count("</style>") == 1
    assert text.strip().startswith("<style>") and text.strip().endswith("</style>")


@pytest.mark.parametrize("theme", THEMES)
def test_css_declares_every_token_as_custom_property_with_its_value(css_calls, theme):
    render_css(theme)
    css = css_calls[0][0]
    for name, value in ui_theme.THEME_TOKENS[theme].items():
        assert f"--zp-{name}: {value};" in css, name


@pytest.mark.parametrize("theme", THEMES)
def test_css_contains_no_token_of_the_other_theme_only_values(css_calls, theme):
    render_css(theme)
    css = css_calls[0][0]
    other = ui_theme.THEME_TOKENS["dark" if theme == "light" else "light"]
    own = ui_theme.THEME_TOKENS[theme]
    for name in ("bg", "surface", "text", "accent"):
        if other[name] != own[name]:
            assert f"--zp-{name}: {other[name]};" not in css


def test_root_block_defines_each_property_exactly_once(css_calls):
    render_css("dark")
    root = re.search(r":root \{(.*?)\}", css_calls[0][0], flags=re.S).group(1)
    names = re.findall(r"--zp-([a-z-]+):", root)
    assert sorted(names) == sorted(ui_theme.THEME_TOKENS["dark"])
    assert len(names) == len(set(names))


def test_unset_theme_renders_the_light_palette(css_calls):
    render_css(None)
    assert f"--zp-bg: {ui_theme.THEME_TOKENS['light']['bg']};" in css_calls[0][0]


@pytest.mark.parametrize("bad", ["", "sepia", "DARK", None])
def test_unknown_theme_falls_back_to_light_instead_of_crashing(css_calls, bad):
    st.session_state["ui_theme"] = bad
    ui_theme._inject_design_system_css()
    css = css_calls[0][0]
    assert f"--zp-bg: {ui_theme.THEME_TOKENS['light']['bg']};" in css
    assert ui_theme.THEME_TOKENS["dark"]["bg"] not in css


def test_dark_and_light_css_differ_only_in_the_token_block(css_calls):
    render_css("light")
    render_css("dark")
    light_css, dark_css = css_calls[0][0], css_calls[1][0]
    strip_root = lambda css: re.sub(r":root \{.*?\}", "", css, count=1, flags=re.S)  # noqa: E731
    assert strip_root(light_css) == strip_root(dark_css)
    assert light_css != dark_css


def test_injecting_twice_is_idempotent(css_calls):
    render_css("dark")
    render_css("dark")
    assert css_calls[0] == css_calls[1]


def test_f_string_escaping_leaves_no_double_braces_and_balanced_braces(css_calls):
    render_css("light")
    css = css_calls[0][0]
    assert "{{" not in css and "}}" not in css
    assert css.count("{") == css.count("}")


def test_css_leaves_no_unresolved_placeholder(css_calls):
    render_css("light")
    css = css_calls[0][0]
    assert "css_vars" not in css and "{theme" not in css and "None" not in css


def test_every_var_reference_points_at_a_defined_token(css_calls):
    render_css("light")
    css = css_calls[0][0]
    used = set(re.findall(r"var\(--zp-([a-z-]+)\)", css))
    assert used
    assert used <= set(ui_theme.THEME_TOKENS["light"]), used - set(ui_theme.THEME_TOKENS["light"])


@pytest.mark.parametrize("theme", THEMES)
def test_every_token_is_consumed_by_some_rule(css_calls, theme):
    """A token nobody reads is dead weight - and a hint that a component hard-codes the colour instead."""
    render_css(theme)
    css = css_calls[0][0]
    unused = [name for name in ui_theme.THEME_TOKENS[theme] if f"var(--zp-{name})" not in css]
    assert unused == []


@pytest.mark.parametrize(
    "selector",
    [
        ".zp-badge-success", ".zp-badge-warning", ".zp-badge-danger", ".zp-badge-info", ".zp-badge",
        ".zp-card-header", ".zp-card-title", ".zp-card-subtitle", 'div[class*="st-key-zp-card-"]',
        ".zp-feedback", ".zp-feedback-panel", ".zp-feedback-btn", ".zp-feedback-email", ".zp-feedback-title",
        ".zp-feedback-text", ".zp-survey", ".zp-feedback-bug-below", "a.zp-next-link",
        '[data-testid="stExpander"]', '[data-testid="stPopoverBody"]', '[data-testid="stAlertContainer"]',
        'div[data-testid="stTabs"]', "div.st-key-main_tabs",
    ],
)  # fmt: skip
def test_css_has_rules_for_every_class_the_components_emit(css_calls, selector):
    render_css("light")
    assert selector in css_calls[0][0]


def test_badge_kinds_use_their_own_semantic_tokens(css_calls):
    render_css("light")
    rules = dict(css_rules(css_calls[0][0]))
    for kind in ("success", "warning", "danger", "info"):
        props = rules[f".zp-badge-{kind}"]
        assert props["background"] == f"var(--zp-{kind}-bg)"
        assert props["color"] == f"var(--zp-{kind})"


def test_primary_button_rule_reads_the_dedicated_button_text_token(css_calls):
    render_css("dark")
    rules = css_rules(css_calls[0][0])
    primary = [
        props
        for selector, props in rules
        if selector.startswith(".stButton button[data-testid=\"stBaseButton-primary\"],")
    ]
    assert primary and primary[0]["color"] == "var(--zp-button-primary-text) !important"


def test_feedback_panel_is_hidden_until_hover_or_open(css_calls):
    render_css("light")
    rules = dict(css_rules(css_calls[0][0]))
    assert rules[".zp-feedback-panel"]["display"] == "none"
    assert rules[".zp-feedback:hover .zp-feedback-panel, .zp-feedback[open] .zp-feedback-panel"]["display"] == "block"


def test_feedback_widget_sits_above_streamlit_content(css_calls):
    render_css("light")
    rules = dict(css_rules(css_calls[0][0]))
    assert rules[".zp-feedback"]["position"] == "fixed"
    assert int(rules[".zp-feedback"]["z-index"]) >= 1000


def test_no_rule_hard_codes_white_text_on_the_accent_background(css_calls):
    render_css("dark")
    offenders = [
        selector
        for selector, props in css_rules(css_calls[0][0])
        if props.get("background", "").startswith("var(--zp-accent)")
        and props.get("color", "").lower().startswith("#fff")
    ]
    assert offenders == []


def test_main_tab_strip_is_sticky_with_an_opaque_background(css_calls):
    render_css("light")
    rules = css_rules(css_calls[0][0])
    sticky = [props for selector, props in rules if selector.startswith("div.st-key-main_tabs")]
    assert sticky and sticky[0]["position"] == "sticky" and sticky[0]["background"] == "var(--zp-bg)"


def test_css_does_not_touch_session_state(css_calls):
    st.session_state["ui_theme"] = "dark"
    before = dict(st.session_state.items())
    ui_theme._inject_design_system_css()
    assert dict(st.session_state.items()) == before


def test_theme_tokens_are_not_mutated_by_rendering(css_calls):
    snapshot = {theme: dict(tokens) for theme, tokens in ui_theme.THEME_TOKENS.items()}
    render_css("dark")
    render_css("light")
    assert ui_theme.THEME_TOKENS == snapshot
