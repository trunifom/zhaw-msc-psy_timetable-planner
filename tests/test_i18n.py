"""
Tests for src/i18n.py - the translation lookup helper and, importantly,
consistency across the three language packs (de/en/fr). See
docs/i18n-README.md for the authoring conventions these tests enforce.
"""

import ast
import re
from pathlib import Path

import pytest

from i18n import TEXTS, get_text

LANGUAGES = ["de", "en", "fr"]
APP_PY_PATH = Path(__file__).resolve().parent.parent / "src" / "app.py"
SRC_DIR = APP_PY_PATH.parent


def test_all_languages_define_the_exact_same_keys():
    # The most valuable test in this file: if a key is added/renamed in
    # only one language block, get_text() would silently fall back to
    # German (or the raw key) for the others instead of failing loudly -
    # this test is what actually catches that drift, at review/CI time
    # rather than a student noticing an English label stuck in German.
    key_sets = {lang: set(TEXTS[lang]) for lang in LANGUAGES}
    de_keys = key_sets["de"]
    for lang in LANGUAGES:
        missing = de_keys - key_sets[lang]
        extra = key_sets[lang] - de_keys
        assert not missing, f"{lang} is missing keys present in de: {sorted(missing)}"
        assert not extra, f"{lang} has keys not present in de: {sorted(extra)}"


def test_all_translation_values_are_non_empty_strings():
    for lang in LANGUAGES:
        for key, value in TEXTS[lang].items():
            assert isinstance(value, str)
            assert value.strip() != "", f"{lang}.{key} is empty"


def test_get_text_returns_the_requested_language():
    assert get_text("en", "export.subheader") == TEXTS["en"]["export.subheader"]


def test_get_text_falls_back_to_german_for_unknown_language():
    # "xx" is not a configured language pack at all.
    assert get_text("xx", "export.subheader") == TEXTS["de"]["export.subheader"]


def test_get_text_falls_back_to_key_when_missing_everywhere():
    assert get_text("de", "this.key.does.not.exist") == "this.key.does.not.exist"


def test_get_text_formats_placeholders():
    text = get_text("de", "export.ics_summary", count=5)
    assert "5" in text


def test_get_text_returns_unformatted_text_on_placeholder_mismatch():
    # If the caller forgets a placeholder the translated string expects,
    # get_text must degrade gracefully (return the raw text) instead of
    # raising a KeyError and crashing the page.
    text = get_text("de", "export.ics_summary")  # missing the {count} kwarg
    assert text == TEXTS["de"]["export.ics_summary"]


@pytest.mark.parametrize("lang", LANGUAGES)
def test_column_label_namespace_is_populated(lang):
    # "col.*" keys back app.py's c() helper (dataframe column headers) -
    # spot-check one to make sure that namespace is genuinely translated,
    # not just present as an empty placeholder.
    assert TEXTS[lang]["col.module"].strip() != ""


# --- app.py <-> i18n.py cross-check -------------------------------------
# The tests above only check TEXTS for *internal* consistency (do de/en/fr
# agree with each other). None of them can catch app.py calling
# t("some.key") for a key that was never added to TEXTS at all - that
# failure mode is exactly what was reported live against this app: a
# sidebar card showing the literal text "sidebar.section.zusatzmodule"
# instead of a translated label, because get_text()'s fallback chain (see
# its own docstring) is deliberately lenient at runtime - it shows the
# raw key instead of crashing the page, which is good for end users but
# means a missing key is otherwise silent. These two tests read app.py's
# actual source and make that loud again, at test time.

def _ui_source_files() -> list[Path]:
    """
    Every module of src/ that can show text: all of them except i18n.py itself (the
    dictionary). app.py was split into many modules (2026-12); scanning only app.py would
    silently stop checking the keys used in the others.
    """
    return sorted(p for p in SRC_DIR.glob("*.py") if p.name not in ("i18n.py", "__init__.py"))


def _static_i18n_keys_referenced_in_app_py() -> set[str]:
    """
    Every literal-string key passed to t("...")/c("...") anywhere in src/ - the
    real, ground-truth set of i18n keys the running app can ask for.

    Parses the actual syntax tree (via `ast`) rather than
    regex-scanning the source text - an earlier version of this function
    used a regex, which does NOT understand Python syntax and happily
    "matched" illustrative example text like `t("upload.\n    dates_
    missing", count=3))` inside t()'s own docstring (a few lines above
    this file, prose showing how to call t() - never executed as code) as
    if it were a real call, producing false-positive "missing key"
    reports. Walking the AST's actual Call nodes can't make that mistake:
    a docstring is just a string *value* in the tree, never parsed as
    nested Python syntax, so text that merely *looks* like a call inside
    a comment or docstring is never visited as one.

    Not covered: the ~8 call sites in app.py that build a key
    dynamically at runtime (e.g. `t(f"weekday.{day_key}")`,
    `t(f"chart.settings_{option_key}")`) - an f-string's key can't be
    known without executing it. This is a known, accepted gap in this
    scan, not a silently missed case: every one of those dynamic
    prefixes ("weekday.", "chart.palette.", "chart.settings_", "col.")
    already has at least one *static* call site elsewhere in app.py that
    this function does catch, so a wholesale missing namespace would
    still be caught - only a single missing variant within an
    otherwise-present namespace could slip through.
    """
    keys: set[str] = set()
    for path in _ui_source_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.args):
                continue
            first_arg = node.args[0]
            if not (isinstance(first_arg, ast.Constant) and isinstance(first_arg.value, str)):
                continue  # dynamic key (f-string, variable, ...) - not statically checkable
            if node.func.id == "t":
                keys.add(first_arg.value)
            elif node.func.id == "c":
                keys.add(f"col.{first_arg.value}")
    return keys


def test_every_static_i18n_key_used_in_app_py_is_defined():
    referenced_keys = _static_i18n_keys_referenced_in_app_py()
    # Sanity check on the extraction itself: app.py has hundreds of t()/
    # c() calls, so finding suspiciously few would mean the regex broke
    # (e.g. after a refactor that changes how t()/c() are invoked) rather
    # than that app.py genuinely stopped using translations.
    assert len(referenced_keys) > 300  # a scan that misses modules would find far fewer

    missing = sorted(
        (lang, key)
        for key in referenced_keys
        for lang in LANGUAGES
        if key not in TEXTS[lang]
    )
    assert not missing, (
        f"app.py calls t()/c() with {len(missing)} (language, key) combination(s) that "
        "don't exist in i18n.TEXTS - these render as the raw key string in the UI "
        f"instead of translated text: {missing}"
    )


def test_get_text_never_echoes_a_key_that_app_py_actually_uses():
    """
    Stronger, behavioural companion to the test above: not just "the key
    exists in TEXTS", but "calling get_text() for it doesn't fall through
    to the raw-key fallback" - also guards against a key existing with a
    falsy-ish value (empty string) that get_text()'s
    `lang_pack.get(key) or ...` chain would treat as absent.
    """
    for key in sorted(_static_i18n_keys_referenced_in_app_py()):
        for lang in LANGUAGES:
            resolved = get_text(lang, key)
            assert resolved != key, (
                f"get_text({lang!r}, {key!r}) returned the raw key instead of a translation "
                "- app.py uses this key, but it resolves to nothing in any language."
            )


# --- Hilfe-Popover: keine Textwände (Pilot-Feedback 2026-12) -------------------

# Texte, die in einem "ℹ️ Hilfe"-Popover (app._help_popover) landen. Pilot-
# testende fanden einen einzigen langen Absatz "erschlagend" - Struktur
# (Absätze/Stichpunkte) und eine Obergrenze verhindern, dass das wiederkommt.
HELP_POPOVER_KEYS = [
    "guided.step3_preview_caption",
    "guided.module_status_caption",
    "dashboard.attendance.caption",
    "conflicts.groups_caption",
    "sidebar.zusatzmodule.description",
    "app.purpose_text",
    "app.quickstart_requirements",
]


@pytest.mark.parametrize("lang", ["de", "en", "fr"])
@pytest.mark.parametrize("key", HELP_POPOVER_KEYS)
def test_help_popover_texts_are_short_and_structured(lang, key):
    text = TEXTS[lang][key]
    assert len(text.split()) <= 90, f"{lang}/{key} is a wall of text"
    assert "\n\n" in text, f"{lang}/{key} has no paragraph/list structure"


# ---------------------------------------------------------------- hygiene (2026-12 audit)

I18N_PY_PATH = APP_PY_PATH.parent / "i18n.py"
# Keys that are assembled at run time (f"weekday.{day}") and so never appear as a literal.
DYNAMIC_PREFIXES = ("col.", "weekday.", "attendance.status.")


def _language_blocks() -> list[ast.Dict]:
    tree = ast.parse(I18N_PY_PATH.read_text(encoding="utf-8"))
    blocks = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Dict) and sum(isinstance(k, ast.Constant) for k in node.keys) > 20
    ]
    return sorted(blocks, key=lambda node: node.lineno)


def test_no_key_is_defined_twice_in_a_language_block():
    # In a dict literal the last duplicate silently wins, so a stale copy of a
    # key (or a pasted block) can override the intended text without any error.
    blocks = _language_blocks()
    assert len(blocks) == len(LANGUAGES)
    for lang, block in zip(LANGUAGES, blocks):
        seen: dict[str, int] = {}
        for key in block.keys:
            assert key.value not in seen, f"{lang}: {key.value!r} defined at lines {seen[key.value]} and {key.lineno}"
            seen[key.value] = key.lineno


def test_every_defined_key_is_used_somewhere():
    # Dead texts cost translation effort in three languages and hide which
    # wording is actually on screen. A key counts as used when its full name
    # appears as a quoted string in any source or test file.
    quoted = re.compile(r"""['"]([A-Za-z_]+(?:\.[A-Za-z0-9_]+)+)['"]""")
    used: set[str] = set()
    root = APP_PY_PATH.parent.parent
    for folder in ("src", "tests", "scripts"):
        for path in (root / folder).glob("*.py"):
            if path != I18N_PY_PATH:
                used.update(quoted.findall(path.read_text(encoding="utf-8", errors="ignore")))
    unused = sorted(k for k in TEXTS["de"] if k not in used and not k.startswith(DYNAMIC_PREFIXES))
    assert not unused, f"unused i18n keys (delete them from all languages): {unused}"
