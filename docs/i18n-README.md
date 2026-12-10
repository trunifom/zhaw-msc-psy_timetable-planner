# i18n Guide

This project uses a simple key-based localization system in `src/i18n.py`.

## Overview
- `TEXTS` stores all translations by language code (`de`, `en`, `fr`).
- `get_text(lang, key, **kwargs)` returns the localized text.
- Fallback order is:
  1. selected language
  2. German (`de`)
  3. the key itself

## Usage in the UI modules
`t()` and `c()` live in `src/ui_text.py`; every UI module imports them from there (`from ui_text import t, c`).

- Use `t("namespace.key")` for normal UI text.
- Use `c("column_key")` for DataFrame and table column labels.

Examples:

```python
st.subheader(t("dashboard.subheader"))
df = pd.DataFrame([{c("metric"): "...", c("value"): 42}])
```

The same `c(...)` pattern is also used for Plotly `hover_data` columns, not
just `st.dataframe` tables: Plotly Express auto-labels a hover field with
the DataFrame column's own name, so naming that column `c("occurrences")`/
`c("period")` (rather than a raw internal name) makes the tooltip label
translated for free, with no separate `hovertemplate` needed. See
`_weekly_grid_figure()` in `src/charts.py` for an example.

## Key Naming Rules
- Keep keys stable and lowercase.
- Use namespaces:
  - `app.*`, `sidebar.*`, `guided.*`, `dashboard.*`, `conflicts.*`, `raw.*`, `export.*`, `chart.*`, `feedback.*`, `attendance.*`, `passerelle_critical.*`
  - `passerelle_critical.*` is a deliberate exception to the "namespace by tab/section" rule above: its text (the "why does this matter" rationale and the actionable tips) is shown verbatim in two different places (the Dashboard and Konfliktanalyse tabs' "kritische Ersttermine" cards) rather than being duplicated under both `dashboard.*` and `conflicts.*` - keep any future addition to this explanation under the shared `passerelle_critical.*` prefix too, not copied into a tab-specific one, so the two call sites can never drift apart.
  - `col.*` for DataFrame column names
- Do not reuse one key for different meanings.
- Prefer short, explicit keys over ambiguous ones.
- Define each key exactly once per language block: in a Python dict literal the last duplicate silently wins. `tests/test_i18n.py` fails on duplicates.
- Delete a key from all three languages when the text is no longer used: the same test fails for keys that appear nowhere in `src/`, `tests/` or `scripts/` as a quoted string (all of `src/` except `i18n.py` is scanned, so a key used in any UI module counts). Keys built at run time (`col.*`, `weekday.*`, `attendance.status.*`) are exempt.

## Placeholders
- Use named placeholders for dynamic text:
  - `"{count}"`, `"{sheet_name}"`, `"{error}"`
- Keep the same placeholder names across all languages.

Example:

```python
"upload.success_sheet": "Loaded data from sheet '{sheet_name}'."
```

## Adding a New Language
1. Add a new language block in `TEXTS` (for example `"it"`).
2. Copy all keys from `de` and translate values.
3. Add the language option in `_render_header_language_switcher()` and the `_language_option_to_code` map (`app.py`).
4. Verify app import and basic rendering.

## Consistency Checklist
- All new visible strings use `t(...)`.
- All new DataFrame column labels use `c(...)`.
- No hardcoded user-facing labels in tables/charts.
- New keys are added to all active languages (`de`, `en`, `fr`).
