"""
ZHAW MSc Psychology - Timetable Planner (table styling)
Description: pandas Styler helpers and st.dataframe column configs that give
the tables their meaning-carrying colours (status tones, red risk ramp, source
rows, attendance tiers).

The colour ramp is built by hand on purpose: Styler.background_gradient()
needs matplotlib, which is not a dependency (see README "Troubleshooting").
Split out of app.py (2026-12).
"""

from typing import Any

import pandas as pd
import streamlit as st

from ui_text import c, t

# Semantic row-tint colors for pandas Styler output, expressed as the same
# CSS custom properties _inject_design_system_css() defines on :root (see
# THEME_TOKENS). Browsers resolve var(...) inside an inline style="..."
# attribute too (which is what df.style.apply(...) below produces), so
# these tints automatically follow the active light/dark theme instead of
# being pinned to whichever theme they were originally tuned against - the
# same "success"/"warning"/"danger"/"info" vocabulary as badge() in ui_components.py,
# just for whole table rows instead of a single inline pill.
_ROW_TONE_COLORS = {
    "success": "var(--zp-success-bg)",
    "warning": "var(--zp-warning-bg)",
    "danger": "var(--zp-danger-bg)",
    "info": "var(--zp-info-bg)",
}


def _style_status_column(df: pd.DataFrame, status_col: str, tone_map: dict[str, str]) -> Any:
    """
    Tint every row's background according to one column's (already-
    localized) status text, using the app's semantic status tones.

    `tone_map` maps the exact, localized cell values that can appear in
    `status_col` to one of "success"/"warning"/"danger"/"info" (see
    _ROW_TONE_COLORS); any value not present in `tone_map` (including "")
    gets no styling rather than raising. This is the reusable, whole-row
    counterpart to badge() - built once here so every status-bearing table
    in the app (guided-planning module status, exam feasibility, ...) gets
    the same color treatment instead of each call site reinventing it.
    """
    def _row_style(row: pd.Series) -> list[str]:
        tone = tone_map.get(str(row.get(status_col, "")))
        color = _ROW_TONE_COLORS.get(tone)
        return [f"background-color: {color}" if color else ""] * len(row)

    return df.style.apply(_row_style, axis=1)


# Matches matplotlib's "Reds" colormap endpoints (very light pink -> deep
# red) closely enough for a severity ramp, without actually depending on
# matplotlib - see _style_sequential_red() below for why that matters.
_RED_RAMP_LOW = (255, 245, 240)


_RED_RAMP_HIGH = (103, 0, 13)


def _style_sequential_red(df: pd.DataFrame, value_col: str) -> Any:
    """
    Tint one column's cell backgrounds with a red intensity proportional to
    that cell's value (linearly normalized across the column's own min..max,
    same idea as a heatmap) - a sequential "how severe is this" encoding,
    matching the color language _apply_chart_theme() already uses for the
    equivalent charts (continuous "Reds" scale = higher number = worse).

    This exists as a dependency-free replacement for pandas' built-in
    `Styler.background_gradient(cmap="Reds")`: that method requires
    matplotlib to resolve the named colormap, which is NOT a dependency of
    this project (not in requirements.txt/environment.yaml) - calling it
    raises `ImportError: background_gradient requires matplotlib.` the
    first time a student's data actually reaches a table using it, not at
    import time, so this was a real, previously-shipped, latent crash
    (see docs/TESTING-README.md's regression-test notes) rather than a
    theoretical concern. Every other Styler helper in this file
    (_style_absence_rows, _style_attendance_rows, _style_status_column) already
    only emits plain CSS strings for exactly this reason.
    """
    values = df[value_col].astype(float)
    vmin, vmax = values.min(), values.max()
    span = (vmax - vmin) or 1.0  # avoid a division by zero when every value is identical

    def _cell_color(value: Any) -> str:
        ratio = max(0.0, min(1.0, (float(value) - vmin) / span))
        r = round(_RED_RAMP_LOW[0] + ratio * (_RED_RAMP_HIGH[0] - _RED_RAMP_LOW[0]))
        g = round(_RED_RAMP_LOW[1] + ratio * (_RED_RAMP_HIGH[1] - _RED_RAMP_LOW[1]))
        b = round(_RED_RAMP_LOW[2] + ratio * (_RED_RAMP_HIGH[2] - _RED_RAMP_LOW[2]))
        # The ramp's dark-red end is too dark for default (dark) cell text
        # to stay readable against - switch to white past the midpoint,
        # same "flip label color over a dark fill" rule any heatmap needs.
        text_color = "white" if ratio > 0.5 else "black"
        return f"background-color: rgb({r}, {g}, {b}); color: {text_color}"

    return df.style.map(_cell_color, subset=[value_col])


def _style_absence_rows(df: pd.DataFrame, reason_col: str) -> Any:
    """Style rows to highlight absence-related violations."""
    def _row_style(row: pd.Series) -> list[str]:
        reason = row.get(reason_col, "")
        has_reason = not pd.isna(reason) and bool(str(reason).strip())
        if has_reason:
            return [f"background-color: {_ROW_TONE_COLORS['danger']}"] * len(row)
        return [""] * len(row)

    return df.style.apply(_row_style, axis=1)


def _style_source_rows(df: pd.DataFrame, source_col: str) -> Any:
    """
    Tint rows whose `source_col` cell is "BSc" (a Zusatzmodul row - see
    _zusatzmodul_marker()) with the "info" tone, so Passerelle/supplementary
    rows are visually distinguishable from regular Master rows in one
    glance, not just via that column's text. Compares against the actual
    BSc marker text rather than "cell is non-empty", since the "Quelle"
    column is always filled now ("BSc"/"MSc" for every row, not blank for
    the main-list case) - an emptiness check would tint every row.

    Used for the read-only tables (Wochenplan, Rohdaten, ...) - the three
    guided-planning selection tables ("module"/"course"/"row" mode) still
    use a 🎓 label prefix instead (see those blocks in
    render_guided_planning() and _module_to_row()), left as-is rather than
    switched to this Styler-based approach when those tables were migrated
    from `st.data_editor` to a natively row-selectable `st.dataframe` (see
    _dataframe_row_selection()) - combining Styler output with `on_select`
    row selection on the same `st.dataframe` call wasn't attempted/verified
    in that migration, so the existing, already-working 🎓 prefix was kept
    rather than risk it.
    """
    bsc_marker = t("col.source.bsc")

    def _row_style(row: pd.Series) -> list[str]:
        is_zusatzmodul = str(row.get(source_col, "")).strip() == bsc_marker
        if is_zusatzmodul:
            return [f"background-color: {_ROW_TONE_COLORS['info']}"] * len(row)
        return [""] * len(row)

    return df.style.apply(_row_style, axis=1)


def _attendance_column_config() -> dict[str, Any]:
    """Shared st.dataframe column_config for _attendance_status_dataframe
    tables (dashboard + Konflikte tab) - without it, `c("attendable_pct")`
    renders with a raw float's full decimal expansion (e.g. "75.000000")
    instead of the already-rounded one-decimal value."""
    return {c("attendable_pct"): st.column_config.NumberColumn(c("attendable_pct"), format="%.1f %%")}


def _style_attendance_rows(df: pd.DataFrame) -> Any:
    """Style the attendance-status table (_attendance_status_dataframe) by
    its red/orange/green tier."""
    status_col = c("attendance_status")

    def _row_style(row: pd.Series) -> list[str]:
        status = str(row.get(status_col, ""))
        if status == t("attendance.status.critical"):
            return [f"background-color: {_ROW_TONE_COLORS['danger']}"] * len(row)
        if status == t("attendance.status.ok"):
            return [f"background-color: {_ROW_TONE_COLORS['success']}"] * len(row)
        return [f"background-color: {_ROW_TONE_COLORS['warning']}"] * len(row)

    return df.style.apply(_row_style, axis=1)


def _ects_column(df: pd.DataFrame) -> Any:
    """Column config of the ECTS column: hidden (None) when the source file
    carries no ECTS at all (the loader then fills 0 - FS27 has none), so a
    column of zeros does not claim that every course is worth 0 credits."""
    if c("ects") in df.columns and (pd.to_numeric(df[c("ects")], errors="coerce").fillna(0) != 0).any():
        return st.column_config.NumberColumn(c("ects"), width="small")
    return None
