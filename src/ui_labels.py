"""
ZHAW MSc Psychology - Timetable Planner (display labels)
Description: Short translated labels derived from a module: weekday names,
group display names, the Zusatzmodul marker, the date/origin wording of a
conflict. Depends on t() and so on the active UI language.

Split out of app.py (2026-12).
"""

from typing import Any

from course_logic import _variant_dimension
from group_logic import _variant_parts
from ui_text import t


def _plan_variant_label(module: Any) -> str:
    """Readable group of one row for the plan overview/PDF ("Halbklasse 1 · Gruppe A"; "" = none)."""
    return " · ".join(_variant_display_name(value) for _dim, value in _variant_parts(module))


def _weekday_label(module: Any) -> str:
    """Return the localized, display-ready weekday name for a module row
    (e.g. "Montag"/"Monday"/"Lundi" depending on ui_language). Falls back to
    a capitalized raw value if no translation exists for that key."""
    value = getattr(module.wochentag, "value", module.wochentag)
    normalized = str(value).strip().lower()
    translated = t(f"weekday.{normalized}")
    if translated.startswith("weekday."):
        return str(value).capitalize()
    return translated


def _weekday_labels_in_order() -> list[str]:
    """Localized weekday labels in Monday-first chronological order; used as
    the category_orders/axis order for charts and filter widgets so weekdays
    never appear alphabetically sorted."""
    return [
        t("weekday.montag"),
        t("weekday.dienstag"),
        t("weekday.mittwoch"),
        t("weekday.donnerstag"),
        t("weekday.freitag"),
        t("weekday.samstag"),
        t("weekday.sonntag"),
    ]


def _variant_display_name(variant: str) -> str:
    """Label of a variant in the UI: the technical "STANDARD" becomes plain
    text, group markers read as words ("Gruppe A" not "GRUPPE A"); labels
    taken from a title (a lecturer, an institute) keep their own spelling."""
    if variant == "STANDARD":
        return t("guided.variant_standard")
    if variant.isupper() and _variant_dimension(variant) != "GRUPPE" or variant.startswith("GRUPPE "):
        return variant.title()
    return variant


def _zusatzmodul_marker(module: Any) -> str:
    """
    Text for the "Quelle" column shown wherever module rows are tabulated:
    "BSc" for a row that came from the optional Zusatzmodule/Passerelle
    upload (see ZHAWModule.ist_zusatzmodul), "MSc" for a row from the main
    upload. Always filled (not blank for the main-list case) - a student
    with no Zusatzmodule upload only ever sees "MSc" here, which is still
    unambiguous and consistent, and was explicitly requested over the
    previous "blank for Master rows" behaviour (that blank cell made it
    look like the column had simply not been filled in for those rows,
    and the previous Zusatzmodul-only badge/emoji was reported as
    confusing).
    """
    return t("col.source.bsc") if getattr(module, "ist_zusatzmodul", False) else t("col.source.msc")


def _conflict_date_label(module: Any) -> str:
    """Display-ready date for conflict/overlap tables: the row's actual date
    if known, otherwise a localized "unknown date" placeholder (used for
    undated, recurring rows where only the weekday is meaningful)."""
    datum_value = getattr(module, "datum", None)
    if datum_value is None:
        return t("common.unknown_date")
    return datum_value.strftime("%Y-%m-%d")


def _conflict_origin_label(left: Any, right: Any) -> str:
    """
    Classify a conflict pair by where its two sides come from: both from
    the main Master list ("Master ↔ Master"), one from each ("Bachelor ↔
    Master"), or both from a Zusatzmodule/Passerelle upload ("Bachelor ↔
    Bachelor" - two supplementary-list rows conflicting with each other).

    Requested explicitly because Bachelor-level Passerelle modules clash
    with Master modules far more often than Master modules clash with each
    other (different curricula weren't scheduled with each other in mind) -
    surfacing this breakdown in the Konfliktanalyse tab lets a Passerelle
    student see at a glance how much of their conflict load is the
    "expected" Bachelor/Master friction versus a same-curriculum clash.
    """
    left_is_zusatz = bool(getattr(left, "ist_zusatzmodul", False))
    right_is_zusatz = bool(getattr(right, "ist_zusatzmodul", False))
    if left_is_zusatz and right_is_zusatz:
        return t("conflicts.origin.bachelor_bachelor")
    if left_is_zusatz or right_is_zusatz:
        return t("conflicts.origin.bachelor_master")
    return t("conflicts.origin.master_master")
