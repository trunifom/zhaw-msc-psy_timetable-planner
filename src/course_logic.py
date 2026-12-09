"""
ZHAW MSc Psychology - Timetable Planner (course / module logic)

Pure, Streamlit-independent helpers about how the uploaded rows belong
together: splitting a title into course + group variant, grouping rows into
modules and courses, exam detection, per-week figures, overlap marking and
weekday lanes for the timetable charts. Nothing in here touches
`st.session_state` or the UI language, so it can be tested without a running
app. src/app.py imports these names (and tests still reach them as
`app._name`).
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, List

import pandas as pd

# Variant labels that are NOT a choice but sessions every group attends
# ("STANDARD" = no group suffix, "GANZKLASSE" = the whole class together).
_COMMON_VARIANTS = ("STANDARD", "GANZKLASSE")

# A module with this many (or more) course components is a "pick what you
# attend" module (FS27 A11: seven courses, students take two). For those the
# components start UNCHECKED: pre-selecting all of them made the preview and
# the conflict list explode with clashes between courses nobody attends.
BIG_MODULE_MIN_COMPONENTS = 5

_PRUEFUNGSEINSICHT_PATTERN = re.compile(r"pr(?:u|ue|ü)fungseinsicht", flags=re.IGNORECASE)

_EXAM_MARKER_COLOR = "#E62154"  # ZHAW Koralle - same red used across this app's CHART_PALETTES

_EXAM_MARKER_COLOR_UNSELECTED = "#8a8f99"  # muted grey-blue, distinct from the plain white default outline but not as loud as the red used for a SELECTED exam

_CONFLICT_MARKER_COLOR = "#111111"


def _plan_course_title(module: Any) -> str:
    """Plain course title of one row: no group marker, no exam suffix, no course code."""
    base = _split_course_variant(module.modulname)[0]
    return _strip_code_prefix(base, str(getattr(module, "kurs_nr", "") or ""))


def _weekday_key(module: Any) -> str:
    """Return canonical weekday key (language independent)."""
    value = getattr(module.wochentag, "value", module.wochentag)
    return str(value).strip().lower()


def _weekday_keys_in_order() -> list[str]:
    """Canonical (language-independent) weekday keys, Monday-first - the
    counterpart to _weekday_labels_in_order() used wherever code needs a
    stable key rather than a translated label (e.g. session-state storage,
    index lookups)."""
    return ["montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag"]


def _blocking_weekday_keys() -> list[str]:
    """Weekday keys shown in blocked-days selector; weekends remain supported internally."""
    return _weekday_keys_in_order()[:5]


def _is_regular_module_row(module: Any) -> bool:
    """A row of a real module (has a Modul-Nr) as opposed to a stand-alone
    event such as "Diplomfeier Master" (22.09.) or "Studierendenkongress"
    (FS27 "Spezialtermin" rows have no Modul-Nr)."""
    return bool(str(getattr(module, "modul_nr", "") or "").strip())


def _count_modules(modules: List[Any]) -> int:
    """Number of modules in `modules` for the "N Module" figures: stand-alone
    events do not count as modules (unless nothing else is there)."""
    regular = [m for m in modules if _is_regular_module_row(m)]
    return len({_module_group_key(m) for m in (regular or modules)})


def _semester_date_bounds(modules: List[Any]) -> tuple[date | None, date | None]:
    """Return (earliest, latest) date among all dated schedule rows.
    Used to bound date_input widgets (so students can't pick an absence date
    outside the actual semester) and as a fallback date for export. Rows
    without a concrete date (getattr(m, "datum", None) is None - e.g.
    recurring weekly slots with no fixed calendar date) are ignored; returns
    (None, None) if no row has a date at all."""
    # Stand-alone events decide nothing about the semester: FS27's "Diplomfeier
    # Master" on 22.09. made it "22.02.2027 bis 22.09.2027" instead of ending
    # end of June (date pickers, "available semester data" line).
    regular = [m for m in modules if _is_regular_module_row(m) and getattr(m, "datum", None) is not None]
    source = regular or modules
    dates = sorted({m.datum for m in source if getattr(m, "datum", None) is not None})
    if not dates:
        return (None, None)
    return (dates[0], dates[-1])


def _default_absence_end(start_value: date, max_value: date | None) -> date:
    """Prefer the following day as default end date, capped by semester max date."""
    candidate = start_value + timedelta(days=1)
    if max_value is not None and candidate > max_value:
        return max_value
    return candidate


def _lessons_per_week(modules: List[Any]) -> tuple[float, float, int]:
    """
    Estimate a representative weekly teaching load, expressed both as
    "lessons" (45-minute academic units, the standard Swiss/ZHAW lesson
    length) and as hours. Returns (lessons_per_week, hours_per_week,
    observed_weeks).

    The schedule mixes two kinds of rows: recurring rows with no fixed
    `datum` (they repeat every week, e.g. a weekly seminar slot) and dated
    rows tied to a specific calendar date (e.g. a one-off workshop day).
    These can't just be summed and divided by the number of calendar weeks,
    because recurring rows contribute their full duration to *every* week
    while dated rows only contribute to the specific week they fall in. So:
      - undated_minutes: summed once, since a recurring row's load repeats
        identically every week.
      - dated rows: grouped by ISO (year, week) and averaged, giving the
        *typical* additional per-week load contributed by one-off dated
        events across the whole observed period.
    total_week_minutes is then the recurring load plus that average dated
    load, giving a representative single "typical week" figure rather than
    a simple grand total. observed_weeks is returned for transparency, so
    the UI can caption "based on N weeks with dated sessions".
    """
    if not modules:
        return (0.0, 0.0, 0)

    undated_minutes = sum(m.duration_minutes for m in modules if getattr(m, "datum", None) is None)

    dated_rows = []
    for module in modules:
        datum_value = getattr(module, "datum", None)
        if datum_value is None:
            continue
        iso = datum_value.isocalendar()
        dated_rows.append({"year": iso.year, "week": iso.week, "minutes": module.duration_minutes})

    avg_dated_week_minutes = 0.0
    observed_weeks = 0
    if dated_rows:
        dated_df = pd.DataFrame(dated_rows)
        weekly = dated_df.groupby(["year", "week"], as_index=False)["minutes"].sum()
        avg_dated_week_minutes = float(weekly["minutes"].mean())
        observed_weeks = int(len(weekly))

    total_week_minutes = undated_minutes + avg_dated_week_minutes
    lessons = round(total_week_minutes / 45.0, 1)
    hours = round(total_week_minutes / 60.0, 1)
    return (lessons, hours, observed_weeks)


def _lecturer_names(module: Any) -> list[str]:
    """Individual lecturer names of one row: the export joins several people
    with "&" or ";" ("Zirkler Michael & Vetter Ariane", "A; B; C")."""
    raw = str(getattr(module, "dozierende", "") or "").strip()
    if not raw or raw.upper() == "N/A":
        return []
    return [name.strip() for name in re.split(r"\s*[;&]\s*", raw) if name.strip()]


def _split_course_variant(course_name: str) -> tuple[str, str, bool]:
    """
    Split a raw course title into (base_title, variant_label, is_exam).

    Background: ZHAW exports encode multiple pieces of information into a
    single free-text course name using "/" or "-" separated suffixes, e.g.:
        "Statistik II/Gruppe A"
        "Statistik II/Gruppe A/Prüfung"
        "Praktikum/TK1 Gruppe A & Gruppe B"
        "Seminar/Durchführung 2"
    There is no separate structured column for "which group/run/exam this
    is" - it all lives inside `modulname`. This function reverse-engineers
    that structure with regexes so the rest of the app can group rows that
    belong to the same underlying course ("Statistik II") while still
    telling its group/run/exam variants apart. The result feeds the
    module/course grouping helpers below (_module_group_key,
    _module_course_family_key, _module_variant_label) which decide what
    counts as "the same thing" vs. "a choice between alternatives" during
    guided planning.

    Algorithm (suffixes are stripped from the end, right to left):
      1. Exam suffix: a trailing "/Prüfung" (or "-Prüfung", with common
         umlaut/typo spelling variants uf/ue/ü) is detected and removed
         first, setting is_exam=True and recording a synthetic "PRUEFUNG"
         variant marker. This must run before the generic variant loop
         below, otherwise ".../Gruppe A/Prüfung" would leave "Prüfung"
         attached to the "Gruppe A" match (variant_pattern's trailing
         "$" anchor only strips one suffix per iteration, but exam
         suffixes don't share the group/run vocabulary so they need their
         own dedicated pass).
      2. Variant suffix loop: repeatedly strips one recognized suffix at a
         time from the end of the (already exam-stripped) name - covering
         "Ganzklasse" (whole-class), "Halbklasse <n>" (a numbered half-class
         split, e.g. "Halbklasse 1"/"Halbklasse 2" - see below), "Gruppe
         <label>" (a lettered/numbered group, e.g. "Gruppe A" or "Gruppe
         A+B"), "TK<n> Gruppe <letter>[ & Gruppe <letter>]" (teaching-group
         combinations), and "Durchführung <n>" (a numbered repeated run of
         the same course).
         It loops (not just a single re.sub) because some titles stack more
         than one suffix, e.g. "Kurs/TK1 Gruppe A/Durchführung 2" - each
         iteration peels off the outermost (rightmost) suffix and
         re-anchors on what's left. Recognized parts are inserted at the
         front of variant_parts (index 0) so the final joined variant label
         reads in the same left-to-right order as they appeared in the
         original title, despite being discovered right-to-left.
      3. Whatever remains after stripping known suffixes is the base title
         (e.g. "Statistik II"), used to group all variants of one course
         together; if stripping ever leaves an empty string (a pathological
         input), we fall back to the original raw title rather than losing
         it.

    variant is the recognized suffixes joined with " | " (e.g.
    "GRUPPE A | DURCHFUEHRUNG 2"), or "" if none matched - a plain title
    with no variant suffix. is_exam additionally influences ist_pruefung
    detection alongside the explicit flag/model-level inference in
    models.py (ZHAWModule.validate_time_logic).

    Real-data bug fixed here: "Halbklasse <n>" (half-class split, e.g. a
    module taught twice in parallel to two half-sized groups) was NOT
    recognized as a variant suffix until this fix - verified against the
    real ZHAW Bachelor catalog (`data/real/`, gitignored), where e.g.
    module "IN1" has two rows "Grundlagen der Intervention - Halbklasse 1"
    and "... - Halbklasse 2" sharing the SAME Kurs-Nr (distinguished only
    by this title suffix and by lecturer). Before this fix, both halves
    normalized to the identical variant label "STANDARD" (nothing to
    strip), so guided planning's "module" mode treated them as a single
    "only one way to do this" mandatory component and silently included
    BOTH half-classes' sessions in the student's selection at once -
    exactly the kind of case _has_undistinguished_parallel_offerings()
    already flags with a caption, but the underlying selection still
    needed the student to pick just one. Recognizing "Halbklasse <n>" here
    makes the two rows resolve to two distinct variant labels instead,
    which already triggers the existing 2+-variants "mutually exclusive,
    pick one" selectbox path below - the same mechanism "Gruppe A"/"Gruppe
    B" already used - rather than needing any new UI.
    """
    raw = str(course_name or "").strip()
    if not raw:
        return ("Unbekannter Kurs", "", False)

    name = raw
    variant_parts: list[str] = []
    is_exam = False

    # Exam-suffix spelling variants: slash/no-slash umlaut-vs-ASCII renders of
    # "Prüfung" ("pruefung"/"prufung"/"pruefung"); listed once each (an
    # earlier version listed "uef" twice, a harmless but confusing copy-paste
    # duplicate - removed here).
    # "Nachweis" (FS27: "F13-1 ... / Nachweis") is an exam-like assessment
    # date and is treated like "Prüfung".
    exam_pattern = r"\s*[/\-]\s*(?:pr(?:u|ue|uef|uf|ü)fung|(?:leistungs)?nachweis)\s*$"
    if re.search(exam_pattern, name, flags=re.IGNORECASE):
        is_exam = True
        variant_parts.append("PRUEFUNG")
        name = re.sub(exam_pattern, "", name, flags=re.IGNORECASE).strip()

    # Recognized group/run markers. "Teilklasse" (A11-6) is the same idea as
    # "Halbklasse", "Gr." (A11-3/-4 "Supervision Gr. A", AFK "GR. A") the same
    # as "Gruppe" - and is normalized to it below so the same group reads the
    # same in every component.
    variant_core = (
        r"ganzklasse|"
        r"(?:halb|teil)klasse\s+\d+|"
        r"(?:gruppe\s+|gr\.\s*)[a-z0-9][a-z0-9\s&+\-]*|"
        r"gruppen\s+[a-z0-9](?![a-z0-9])|"  # HS26 "Durchführung 1 / Gruppen C" - single label only, never "Gruppen und Teams"
        r"tk\d+\s+gruppe\s+[a-z](?:\s*&\s*gruppe\s*[a-z])?|"
        r"durchf(?:u|ue|ü)hrung\s*\d+"
    )
    # Separator may be "/", "-", ":" or "_" (FS27: "Suchtberatung: GANZKLASSE",
    # "... Erwachsene _ Gruppe D").
    variant_pattern = r"\s*[/\-:_]\s*(" + variant_core + r")\s*$"
    # Real-data case (ZHAW MSc "DIG1-2"): "... Digitalisierung Gruppe A" -
    # the group label follows the title with a plain space, no separator.
    # Deliberately narrow (single letter or 1-2 digit number at the very end
    # of the title) so that ordinary titles that merely contain the word
    # "Gruppe" (e.g. "Gruppe der Primaten") are never cut apart.
    space_variant_pattern = r"\s+((?:gruppen?\s+|gr\.\s*|halbklasse\s+|teilklasse\s+)(?:[a-z]|\d{1,2})|ganzklasse)\s*$"
    # A trailing parenthetical only ANNOTATES a group ("Gruppe A (AAI)",
    # "Halbklasse 1 (Präsentation Nachweise)"): look through it, so the row
    # still belongs to that group. Parentheses after anything else stay part
    # of the title ("Kolloquium (ohne Nachweis)").
    paren_tail = r"\s*\([^()]{1,60}\)\s*$"

    def _find_variant(text: str):
        for pattern in (variant_pattern, space_variant_pattern):
            found = re.search(pattern, text, flags=re.IGNORECASE)
            if found:
                return pattern, found, text
        if re.search(paren_tail, text):
            inner = re.sub(paren_tail, "", text, count=1)
            for pattern in (variant_pattern, space_variant_pattern):
                found = re.search(pattern, inner, flags=re.IGNORECASE)
                if found:
                    return pattern, found, inner
        return None

    while True:
        hit = _find_variant(name)
        if hit is None:
            break
        active_pattern, match, source_text = hit
        variant_text = re.sub(r"\s+", " ", match.group(1).strip().upper())
        variant_text = re.sub(r"^(?:GR\.\s*|GRUPPEN\s+)", "GRUPPE ", variant_text)
        # Insert at the front: suffixes are discovered right-to-left (each
        # loop iteration strips the current rightmost suffix), but should be
        # displayed in their original left-to-right order.
        variant_parts.insert(0, variant_text)
        name = re.sub(active_pattern, "", source_text, count=1, flags=re.IGNORECASE).strip()

    base = name.strip("-/ ") or raw
    variant = " | ".join(variant_parts)
    return (base, variant, is_exam)


def _is_exam_row(module: Any) -> bool:
    """
    Single, shared "is this row an exam, for the purposes of the 'Prüfungs-
    termine in die Auswahl einschliessen' checkbox" check - a row counts as
    an exam if EITHER the structured `ist_pruefung` field says so OR its
    title carries a "/Prüfung"-style suffix per _split_course_variant().

    Both signals exist and can legitimately disagree: `ist_pruefung` is set
    from an explicit source column (or inferred in models.py from other
    structured fields), while the title suffix is reverse-engineered from
    free text - a row could have one without the other depending on how
    consistently a given ZHAW export fills in each.

    Before this helper existed, each of guided planning's three selection
    modes checked a DIFFERENT one of these two signals on its own ("module"
    mode: only `ist_pruefung`; "row" mode: only the title-suffix flag;
    "course" mode: already correctly checked both) - a real, reported-
    adjacent bug: unticking "Prüfungstermine einschliessen" could leave
    exam rows in the selection (or exclude rows that aren't actually exams)
    depending purely on which of the three mode tabs was used to select
    them. All three modes now call this one function instead of
    re-deriving their own partial check.
    """
    return bool(getattr(module, "ist_pruefung", False)) or _split_course_variant(module.modulname)[2]


def _module_group_key(module: Any) -> str:
    """
    Return a stable key identifying which "module" (the top-level grouping
    unit in guided-planning's "module" selection mode) a row belongs to.
    Prefers the structured Modul-Nr identifier from the source data when
    present (e.g. "KP10-1") since it's the most reliable grouping signal;
    falls back to a "BASIS::<lowercased base title>" key derived from
    _split_course_variant() when Modul-Nr is missing, so rows can still be
    grouped by course name alone. The "BASIS::" prefix keeps the fallback
    namespace visually/programmatically distinct from real Modul-Nr values
    (see _module_group_display, which checks for this prefix).
    """
    modul_nr = str(getattr(module, "modul_nr", "") or "").strip()
    if modul_nr:
        return modul_nr
    base, _, _ = _split_course_variant(module.modulname)
    return f"BASIS::{base.lower()}"


def _module_group_display(module_key: str, modules: List[Any]) -> str:
    """Human-readable group label for module-level selection: just the base
    course title for name-derived (BASIS::) keys, or "<Modul-Nr> - <titles>"
    when a real module number is available, so the number stays visible for
    students cross-referencing the official course catalog. A module has no
    title of its own in the export, only its courses do: one course ->
    its title (code not repeated); several -> their titles side by side, so
    "A11" no longer looks like it IS "Beratung bei problematischem
    Medienumgang"."""
    if module_key.startswith("BASIS::"):
        base, _, _ = _split_course_variant(modules[0].modulname)
        return base
    by_course: dict[str, list[str]] = {}
    for module in modules:
        base = _split_course_variant(module.modulname)[0]
        by_course.setdefault(_module_course_family_key(module), []).append(base)
    titles = []
    for course_key in sorted(by_course):
        bases = by_course[course_key]
        shortest = min(bases, key=len)
        # parallel offerings ("Kolloquium Allgemein", "Kolloquium Institut ...")
        # share a title start: use that instead of one arbitrary row's title
        common: list[str] = []
        for tokens in zip(*[b.split() for b in set(bases)]):
            if len(set(tokens)) != 1:
                break
            common.append(tokens[0])
        title = " ".join(common) if len(set(bases)) > 1 and len(common) >= 2 else shortest
        titles.append(_strip_code_prefix(title, course_key).strip(" -:/"))
    label = " · ".join(dict.fromkeys(t_ for t_ in titles if t_))
    return f"{module_key} - {_truncate_text(label, 80)}" if label else module_key


def _selectable_group_names(variant_names: list[str]) -> list[str]:
    """
    The variant labels of one course component a student can pick between.
    Common labels (see _COMMON_VARIANTS: no suffix / "Ganzklasse") are
    dropped as soon as at least two REAL groups exist next to them - those
    rows are sessions common to all groups (see render_guided_planning). With
    fewer real groups nothing is dropped (unchanged behaviour), EXCEPT when
    there is no real group at all: then there is nothing to choose.
    """
    real = [v for v in variant_names if v not in _COMMON_VARIANTS]
    if not real:
        return []
    has_common = any(v in _COMMON_VARIANTS for v in variant_names)
    return real if len(real) >= 2 and has_common else list(variant_names)


def _variant_dimension(part: str) -> str:
    """Which kind of choice a variant part is ("Durchführung 1/2", "Halbklasse
    1/2", "Teilklasse 1-3", otherwise a group). Independent kinds can sit in
    ONE course (FS27 A11-4: Halbklasse x Supervisionsgruppe; HS26 EF12-1:
    Durchführung x Gruppe) and must be chosen separately."""
    head = part.upper()
    for dim in ("HALBKLASSE", "TEILKLASSE"):
        if head.startswith(dim):
            return dim
    if head.startswith("DURCHF"):
        return "DURCHFÜHRUNG"
    return "GRUPPE"


def _family_variant_overrides(modules: List[Any]) -> dict[tuple[str, str, str], str]:
    """
    Group markers that live in the TITLE but not in the "Gruppe A" vocabulary
    of _split_course_variant (real FS27 cases): "ZRM-Grundkurs ... (Tamara
    Schneider)" / "(Maike Vogel)", "Forschungsplanung - Qualitativ (Mugier)"
    / "- Quantitativ (Ulrich)", "Kolloquium Institut für Mental Health" ...
    Without this every such parallel offering is bundled into one
    "STANDARD" variant and the student gets ALL of them.

    Per course (Kurs-Nr): the non-exam rows WITHOUT a recognized marker are
    compared with all rows' titles; what follows the common title prefix
    (whole words) becomes the row's variant label. Only applied when at least
    TWO different labels exist - a single extra title ("... - Fragestunde
    freiwillig") is just an extra session, not a group choice. Returns
    {(Modul-Nr, Kurs-Nr, modulname): label}.
    """
    by_course: dict[tuple[str, str, bool], list[Any]] = {}
    for module in modules:
        identity = _course_identity(module)
        if identity[1] and not _is_exam_row(module):
            by_course.setdefault(identity, []).append(module)

    paren_end = re.compile(r"\s*\([^()]*\)\s*$")
    overrides: dict[tuple[str, str, str], str] = {}
    for rows in by_course.values():
        split = {m.modulname: _split_course_variant(m.modulname) for m in rows}
        bases = {base for base, _, _ in split.values()}
        plain_bases = sorted({base for base, variant, _ in split.values() if not variant})
        if len(bases) < 2 or not plain_bases:
            continue
        prefix: list[str] = []
        for tokens in zip(*[b.split() for b in bases]):
            if len(set(tokens)) != 1:
                break
            prefix.append(tokens[0])
        prefix_text = " ".join(prefix)
        if len(prefix) < 2 or len(prefix_text) < 0.4 * min(len(b) for b in bases):
            continue
        labels = {base: base[len(prefix_text):].strip(" -/:_") for base in plain_bases}
        # A parenthetical every labelled title ends with ("(ohne Nachweis)")
        # is a shared annotation, not part of the group name.
        tails = {paren_end.search(v).group(0).strip() for v in labels.values() if v and paren_end.search(v)}
        if len(tails) == 1 and all(v.endswith(next(iter(tails))) for v in labels.values() if v):
            tail = next(iter(tails))
            labels = {k: (v[: -len(tail)].strip(" -/:_") if v else v) for k, v in labels.items()}
        distinct = {v for v in labels.values() if v}
        if len(distinct) < 2 or any(len(v) > 60 for v in distinct):
            continue
        for module in rows:
            base, variant, _ = split[module.modulname]
            if variant or not labels.get(base):
                continue
            label = labels[base].strip()
            if label.startswith("(") and label.endswith(")") and label.count("(") == 1:
                label = label[1:-1].strip()  # "(Maike Vogel)" -> "Maike Vogel"; "Qualitativ (Mugier)" stays
            overrides[(str(module.modul_nr or ""), str(module.kurs_nr or ""), module.modulname)] = label
    return overrides


def _strip_code_prefix(title: str, code: str) -> str:
    """Remove a leading course/module code from a title ("A11-1 Beratung" ->
    "Beratung", also for "AS 2-1" vs. code "AS2-1") - the code is shown
    separately, repeating it reads as a duplicate."""
    chars = [re.escape(ch) for ch in str(code) if ch not in " -"]
    if not chars:
        return title
    pattern = r"^\s*" + r"[\s\-]*".join(chars) + r"[\s:.\-–]*"
    stripped = re.sub(pattern, "", title, count=1, flags=re.IGNORECASE).strip()
    # The export sometimes carries another course's code in the title (FS27:
    # Kurs-Nr EF11-2 titled "EF11-1 Erziehungs- ..."): drop any code-shaped start.
    stripped = re.sub(r"^[A-Za-z]{1,6}\s?\d+-\d+[\s:.\-–]+", "", stripped, count=1).strip()
    return stripped or title


def _component_display_label(fam_key: str, fam_items: List[Any], max_len: int = 60) -> str:
    """
    Human-readable name of one course component inside a module, e.g.
    "A11-3 · Digitale Beratungsmethoden" (Kurs-Nr + the shortest base title
    of its rows, i.e. without group/"Supervision" additions, without the
    Kurs-Nr repeated) instead of the bare internal family key ("A11-3", or
    "BASIS::..." when the source has no Kurs-Nr). Used for the component
    checkbox and the component table so every component reads the same way.
    """
    bases = [_split_course_variant(m.modulname)[0] for m in fam_items]
    base = min(bases, key=len) if bases else ""
    if str(fam_key).startswith("BASIS::"):
        return _truncate_text(base, max_len) or str(fam_key)[len("BASIS::"):]
    base = _truncate_text(_strip_code_prefix(base, fam_key), max_len)
    return f"{fam_key} · {base}" if base else str(fam_key)


def _starts_without_components(component_count: int) -> bool:
    """True when a freshly selected module's components start unchecked (see BIG_MODULE_MIN_COMPONENTS)."""
    return component_count >= BIG_MODULE_MIN_COMPONENTS


def _multi_slot_exam_courses(exam_rows: List[Any]) -> list[str]:
    """
    Kurs-Nr of courses with SEVERAL exam rows of the very same title (FS27
    OEB11-1: six half-day exam slots on three days, A11-5: morning and
    afternoon). The source does not say whether all of them apply or whether
    students are assigned ONE slot, so the app keeps them all and only
    flags it - the student confirms the real slot in the official plan.
    """
    counts: dict[tuple[str, str], int] = {}
    for row in exam_rows:
        key = (_module_course_family_key(row), row.modulname)
        counts[key] = counts.get(key, 0) + 1
    return sorted({fam.replace("BASIS::", "") for (fam, _), n in counts.items() if n >= 2})


def _module_course_family_key(module: Any) -> str:
    """
    Return the grouping key for one "course component/family" inside a
    module - the level at which mandatory-vs-choice variant detection
    happens (see render_guided_planning's "module" selection mode).
    Example: a module might contain both a lecture component and a seminar
    component, each of which might itself have "Gruppe A"/"Gruppe B"
    variants; each component is its own family so the seminar's group choice
    doesn't get mixed up with the lecture's.
    Prefers Kurs-Nr (course identifier) when present, since it's the most
    reliable signal for "these rows are the same course component"; falls
    back to a "BASIS::<base title>" key (base title from
    _split_course_variant, NOT lowercased here - unlike _module_group_key -
    since this key is only used for internal grouping/lookup, never
    case-insensitively compared against user text).
    """
    kurs_nr = str(getattr(module, "kurs_nr", "") or "").strip()
    if kurs_nr:
        return kurs_nr
    base, _, _ = _split_course_variant(module.modulname)
    return f"BASIS::{base}"


def _module_label(module: Any) -> str:
    """Human-readable label used in charts and tables (e.g. as the Plotly
    color/hover legend entry, or a table's module-name column): combines
    Modul-Nr and/or Kurs-Nr with the raw module title when available,
    falling back to just the title when neither identifier is present, so
    students can always cross-reference a chart entry back to the source
    catalog numbers."""
    modul_nr = str(getattr(module, "modul_nr", "") or "").strip()
    kurs_nr = str(getattr(module, "kurs_nr", "") or "").strip()
    # FS27 titles already start with their Kurs-Nr ("A11-1 Beratung ..."):
    # repeating it gave "A11-1 - A11-1 Beratung ..." in legends and tables.
    base = _strip_code_prefix(str(getattr(module, "modulname", "") or "").strip(), kurs_nr or modul_nr)
    if modul_nr and kurs_nr:
        return f"{modul_nr} / {kurs_nr} - {base}"
    if modul_nr:
        return f"{modul_nr} - {base}"
    if kurs_nr:
        return f"{kurs_nr} - {base}"
    return base


def _truncate_text(text: str, max_len: int = 28) -> str:
    """Shorten `text` to at most `max_len` characters, replacing the cut-off
    tail with a single ellipsis character - used wherever a real ZHAW
    course title (sometimes 60+ characters) would otherwise overflow or
    clutter a chart legend/axis. Returns the text unchanged (no ellipsis)
    when it already fits."""
    text = str(text or "").strip()
    if len(text) <= max_len:
        return text
    return text[: max(0, max_len - 1)].rstrip() + "…"


def _module_legend_label(module: Any, max_len: int = 28) -> str:
    """Short, chart-legend-friendly variant of _module_label(): same
    "<Modul-Nr/Kurs-Nr> - <title>" shape, but the title portion is
    truncated to `max_len` characters. Real ZHAW course titles are
    frequently very long, which made every chart's legend/color-group
    labels (previously built from the untruncated _module_label()) wide
    and cluttered. The full, untruncated name remains available everywhere
    these charts also set `hover_name=`/`hover_data=` from _module_label()
    - only the on-screen legend/axis text is shortened here."""
    modul_nr = str(getattr(module, "modul_nr", "") or "").strip()
    kurs_nr = str(getattr(module, "kurs_nr", "") or "").strip()
    base = _truncate_text(_strip_code_prefix(str(getattr(module, "modulname", "") or ""), kurs_nr or modul_nr), max_len)
    if kurs_nr and kurs_nr != modul_nr:
        return f"{kurs_nr} - {base}"
    if modul_nr:
        return f"{modul_nr} - {base}"
    return base


def _module_group_title(module: Any) -> str:
    """Short group title for one module: its Modul-Nr if available, else its
    base course title (no variant suffix). Used as the grouping key for
    dashboard/absence summaries (e.g. _attendance_status_dataframe),
    distinct from _module_group_display which additionally needs a `modules`
    list to render the "<Modul-Nr> - <title>" combined display form."""
    modul_nr = str(getattr(module, "modul_nr", "") or "").strip()
    if modul_nr:
        return modul_nr
    base, _, _ = _split_course_variant(module.modulname)
    return base


def _minutes_overlap(left: Any, right: Any) -> int:
    """
    Return the overlap, in minutes, between two modules' time-of-day
    intervals [start, end) - regardless of date/weekday (callers are
    responsible for first checking the two rows actually occur on the same
    day, e.g. via _same_occurrence_context()).

    Standard interval-overlap formula: given [left_start, left_end) and
    [right_start, right_end), the overlapping region is
    [max(left_start, right_start), min(left_end, right_end)); its length is
    min(left_end, right_end) - max(left_start, right_start). If the
    intervals don't actually overlap this comes out negative, hence the
    max(0, overlap) clamp - a negative "overlap" would be meaningless here
    and always means "no overlap", not "overlap of X minutes in the past".
    """
    left_start = left.startzeit.hour * 60 + left.startzeit.minute
    left_end = left.endzeit.hour * 60 + left.endzeit.minute
    right_start = right.startzeit.hour * 60 + right.startzeit.minute
    right_end = right.endzeit.hour * 60 + right.endzeit.minute
    overlap = min(left_end, right_end) - max(left_start, right_start)
    return max(0, overlap)


def _course_identity(module: Any) -> tuple[str, str, bool]:
    """(Modul-Nr, Kurs-Nr, ist_zusatzmodul) - the key scheduler.is_same_course() also uses."""
    return (
        str(getattr(module, "modul_nr", "") or "").strip(),
        str(getattr(module, "kurs_nr", "") or "").strip(),
        bool(getattr(module, "ist_zusatzmodul", False)),
    )


def _is_pruefungseinsicht(module: Any) -> bool:
    """True for an exam-review session ("Pruefungseinsicht"/"Prüfungseinsicht"):
    detected by title text, the same way _split_course_variant() detects an
    exam-variant suffix - there is no dedicated boolean field for this in
    ZHAWModule, it's a real recurring title pattern in the ZHAW catalogs."""
    return bool(_PRUEFUNGSEINSICHT_PATTERN.search(str(getattr(module, "modulname", "") or "")))


def _mark_exam_sessions(fig, selected_index: int | None = None) -> None:
    """
    Give exam sessions ("ist_pruefung") a distinctly thicker marker outline
    on a px.scatter figure built with `custom_data=["_is_exam", ...]`, so a
    student can spot an exam date at a glance in any per-session chart
    without it changing the course's own fill color (which still encodes
    *which course* the session belongs to). Applied per-trace since Plotly
    Express splits one trace per color group, and marker outline color/
    width can be set as a per-point array within each trace.

    `selected_index`: if given, the position within each trace's
    `custom_data` tuple that holds an "is this session part of the
    student's current selection" boolean. When provided, an exam gets the
    loud red outline ONLY if it's also selected; an unselected exam (e.g.
    a parallel course on offer but not chosen) gets a muted grey outline
    instead - still visually distinct from a plain non-exam session, but
    without implying "this exam concerns you" for something that doesn't.
    Before this flag existed, _semester_grid_figure() (the guided-planning
    Schritt-3 preview, which plots every offered session - selected and
    not - on one grid) gave EVERY exam the same loud red ring regardless of
    selection, which a user reported as misleading ("why are unrelated
    exams highlighted in red?"). Other callers that only ever plot already-
    selected sessions (e.g. _weekly_timeline_figure) can omit this
    parameter and keep the simple "every exam is red" behavior, since there
    is no "unselected" case to distinguish there.
    """
    for trace in fig.data:
        if trace.customdata is None:
            continue
        is_exam_flags = [bool(row[0]) for row in trace.customdata]
        if not any(is_exam_flags):
            continue
        base_line_color = trace.marker.line.color or "rgba(255,255,255,0.6)"
        base_line_width = trace.marker.line.width or 1
        if selected_index is None:
            exam_colors = [_EXAM_MARKER_COLOR if is_exam else base_line_color for is_exam in is_exam_flags]
        else:
            is_selected_flags = [bool(row[selected_index]) for row in trace.customdata]
            exam_colors = [
                _EXAM_MARKER_COLOR if (is_exam and is_selected) else (_EXAM_MARKER_COLOR_UNSELECTED if is_exam else base_line_color)
                for is_exam, is_selected in zip(is_exam_flags, is_selected_flags)
            ]
        trace.marker.line.color = exam_colors
        trace.marker.line.width = [3 if is_exam else base_line_width for is_exam in is_exam_flags]


def _mark_conflicted_sessions(fig, conflict_index: int = 1) -> None:
    """
    Give a session that time-conflicts with another SELECTED session (see
    scheduler.find_time_conflicts) a solid black, extra-thick marker
    outline - two conflicting sessions in `_semester_grid_figure` otherwise
    land on the exact same grid cell and silently overplot one another with
    no visual sign that there even are two different courses there. Must
    run AFTER `_mark_exam_sessions()` (on the same figure) so a
    double-booked exam still reads as "conflict" (black) rather than
    quietly losing that higher-priority signal to the red exam outline -
    reads the existing per-point outline color/width it set as the
    fallback for non-conflicting points instead of overwriting them.
    Expects the figure's `custom_data` to include the conflict flag at
    `conflict_index` (index 1 for `_semester_grid_figure`, which passes
    `custom_data=["_is_exam", "_is_conflict"]`).
    """

    def _at(value, i, default):
        if isinstance(value, (list, tuple)):
            return value[i]
        return value if value is not None else default

    for trace in fig.data:
        if trace.customdata is None:
            continue
        is_conflict_flags = [bool(row[conflict_index]) for row in trace.customdata]
        if not any(is_conflict_flags):
            continue
        base_line_color = trace.marker.line.color
        base_line_width = trace.marker.line.width
        trace.marker.line.color = [
            _CONFLICT_MARKER_COLOR if is_conflict else _at(base_line_color, i, "rgba(255,255,255,0.6)")
            for i, is_conflict in enumerate(is_conflict_flags)
        ]
        trace.marker.line.width = [
            4 if is_conflict else _at(base_line_width, i, 1) for i, is_conflict in enumerate(is_conflict_flags)
        ]


def _module_short_code(module: Any) -> str:
    """Short label for one module tile (e.g. the guided-planning semester
    preview grid): the Kurs-Nr when it differs from the Modul-Nr (e.g.
    "AKP10-1"), else just the Modul-Nr (e.g. "AS1"), else a short prefix of
    the base course title (no variant/group suffix) as a readable fallback
    - unlike _module_group_key(), which is optimized for uniqueness as a
    grouping key (and so returns a long "BASIS::..." string when Modul-Nr
    is missing), this is optimized for fitting inside a small chart tile.

    Preferring Kurs-Nr over bare Modul-Nr matters because one module can
    consist of several mandatory course components that are always
    selected together (e.g. module AKP10 = courses AKP10-1 and AKP10-2) -
    showing only "AKP10" for both made it impossible to tell which
    component a given tile/session actually was without hovering."""
    modul_nr = str(getattr(module, "modul_nr", "") or "").strip()
    kurs_nr = str(getattr(module, "kurs_nr", "") or "").strip()
    if kurs_nr and kurs_nr != modul_nr:
        return kurs_nr
    if modul_nr:
        return modul_nr
    base, _, _ = _split_course_variant(module.modulname)
    return base[:10]


def _assign_weekday_lanes(slots_for_day: list[dict]) -> int:
    """
    Greedy interval-graph-coloring/lane-packing for one weekday's slots -
    the same convention Google Calendar/Outlook/Apple Calendar/
    FullCalendar use to lay out overlapping calendar events side by side
    instead of stacking them on top of each other (see
    docs/UX-OPTIMIERUNGEN-README.md Punkt 2). Mutates each dict in
    `slots_for_day` in place, adding a "lane" key (0-based); returns the
    number of lanes needed for this day (at least 1).

    Algorithm: sort slots by start time (longer duration first on a tie,
    matching the convention documented for Google Calendar/FullCalendar),
    then assign each slot to the first lane whose previous occupant has
    already ended by this slot's start - the standard greedy
    interval-scheduling lane assignment, open a new lane only when none of
    the existing ones are free yet.
    """

    def _minutes(hhmmss: str) -> int:
        hours, minutes, _seconds = (int(part) for part in hhmmss.split(":"))
        return hours * 60 + minutes

    ordered = sorted(
        slots_for_day,
        key=lambda slot: (_minutes(slot["start"]), -(_minutes(slot["end"]) - _minutes(slot["start"]))),
    )
    lane_end_minutes: list[int] = []
    for slot in ordered:
        start_minutes = _minutes(slot["start"])
        end_minutes = _minutes(slot["end"])
        lane = next((idx for idx, lane_end in enumerate(lane_end_minutes) if start_minutes >= lane_end), None)
        if lane is None:
            lane = len(lane_end_minutes)
            lane_end_minutes.append(end_minutes)
        else:
            lane_end_minutes[lane] = end_minutes
        slot["lane"] = lane
    return max(len(lane_end_minutes), 1)


def _calendar_weeks(modules: List[Any]) -> list[tuple[date, str, int]]:
    """(monday, label "KW 40 (28.09.)", number of sessions) per calendar week
    that has dated sessions, in chronological order (HS spans the year end, so
    ordering is by the real Monday date, not the ISO week number)."""
    counts: dict[date, int] = {}
    for module in modules:
        datum_value = getattr(module, "datum", None)
        if datum_value is not None:
            monday = datum_value - timedelta(days=datum_value.weekday())
            counts[monday] = counts.get(monday, 0) + 1
    return [
        (monday, f"KW {monday.isocalendar().week} ({monday.strftime('%d.%m.')})", counts[monday])
        for monday in sorted(counts)
    ]


def _modules_in_week(modules: List[Any], monday: date) -> list[Any]:
    """Sessions dated within the week starting at `monday`; undated rows
    (recurring, no date) are kept because they apply to every week."""
    sunday = monday + timedelta(days=6)
    return [m for m in modules if getattr(m, "datum", None) is None or monday <= m.datum <= sunday]


def semester_label(first_date: date | None) -> str:
    """
    "FS27" / "HS26" for the semester that contains `first_date` (spring
    semester: February-August, autumn semester: September-January, whose
    January belongs to the autumn semester that started the year before);
    "" without a date. Used for download file names.
    """
    if first_date is None:
        return ""
    if 2 <= first_date.month <= 8:
        return f"FS{first_date.year % 100:02d}"
    year = first_date.year - 1 if first_date.month == 1 else first_date.year
    return f"HS{year % 100:02d}"
