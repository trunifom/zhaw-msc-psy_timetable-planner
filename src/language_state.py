"""
Keeps the student's choices when the UI language is switched.

Several widgets (Ja/Nein questions, the selection mode, sort order, the
weekday filter, ...) use the TRANSLATED label as their option value, so
Streamlit stores that label in `st.session_state`. After a language switch
the stored label ("Ja") is no longer one of the options ("Yes"), and the
widget silently falls back to its default - e.g. an absence period the
student had entered would just switch itself off. `translate_choice_state`
rewrites the stored labels into the new language, once, at the moment the
language changes.

Pure and Streamlit-independent: it works on any mutable mapping.
"""

from __future__ import annotations

from typing import MutableMapping

from i18n import TEXTS, get_text

_YES_NO = ("guided.no", "guided.yes")
_HALFDAYS = ("guided.full_day", "guided.morning", "guided.afternoon")
_WEEKDAYS = tuple(f"weekday.{d}" for d in ("montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag"))

# widget session-state key -> i18n keys of the labels that widget can hold
CHOICE_WIDGETS: dict[str, tuple[str, ...]] = {
    "q_blocked_days": _YES_NO,
    "q_absence_period": _YES_NO,
    "q_absent_dates": _YES_NO,
    "selection_mode": ("guided.mode.module", "guided.mode.course", "guided.mode.row"),
    "filter_sort_mode": ("guided.sort.date", "guided.sort.weekday", "guided.sort.name"),
    "filter_zusatzmodule_mode": (
        "guided.filter.zusatzmodule_all",
        "guided.filter.zusatzmodule_only",
        "guided.filter.zusatzmodule_hide",
    ),
    "filter_weekdays": _WEEKDAYS,  # a list of labels
    "dash_semester_view": ("chart.view_mode_heatmap", "chart.view_mode_list"),
    "timetable_week": ("timetable.week_all",),
    # the active main tab (stored as its translated label since the tab strip is tracked)
    "main_tabs": (
        "app.tab.guided",
        "app.tab.dashboard",
        "app.tab.timetable",
        "app.tab.conflicts",
        "app.tab.export",
        "app.tab.raw",
    ),
}

# a dict whose VALUES are labels (weekday key -> half-day label)
CHOICE_DICT_STATE: dict[str, tuple[str, ...]] = {"absence_blocked_day_halfdays": _HALFDAYS}

# data_editor widgets keep per-row edits (old-language labels) under these key prefixes
RESET_PREFIXES = ("blocked_day_halfday_editor_",)


def _translator(old_lang: str, new_lang: str, i18n_keys: tuple[str, ...]):
    """label in the old language -> same label in the new language (unknown values pass through)."""
    mapping = {get_text(old_lang, key): get_text(new_lang, key) for key in i18n_keys}
    return lambda value: mapping.get(value, value)


def translate_choice_state(state: MutableMapping, old_lang: str, new_lang: str) -> None:
    """Rewrite every language-bound label stored in `state` from `old_lang` to `new_lang`."""
    if old_lang == new_lang or old_lang not in TEXTS or new_lang not in TEXTS:
        return

    for widget_key, i18n_keys in CHOICE_WIDGETS.items():
        if widget_key not in state:
            continue
        translate = _translator(old_lang, new_lang, i18n_keys)
        value = state[widget_key]
        if isinstance(value, list):
            state[widget_key] = [translate(item) for item in value]
        else:
            state[widget_key] = translate(value)

    for dict_key, i18n_keys in CHOICE_DICT_STATE.items():
        stored = state.get(dict_key)
        if isinstance(stored, dict):
            translate = _translator(old_lang, new_lang, i18n_keys)
            state[dict_key] = {day: translate(label) for day, label in stored.items()}

    for key in [k for k in list(state) if isinstance(k, str) and k.startswith(RESET_PREFIXES)]:
        del state[key]
