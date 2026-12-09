"""
ZHAW MSc Psychology - Timetable Planner (Conflict Logic Layer)
Description: Pure, Streamlit-independent conflict detection over validated
`ZHAWModule` objects:
  - find_time_conflicts(): pairwise overlap detection (same date, or same
    weekday if undated).
  - find_critical_first_session_conflicts(): Passerelle-specific narrowing
    to conflicts hitting a course's first/second session.
Imported by src/app.py; covered by tests/test_scheduler.py.

(An earlier standalone Streamlit prototype that used to live below these
functions was removed - it was never imported by anything.)
"""

from datetime import time
from typing import Any, Callable, Iterable

from models import ZHAWModule

# ==========================================
# 0. ACTIVE CONFLICT-DETECTION LOGIC
# (imported by src/app.py - this is the part of the file that is actually used)
# ==========================================


def _weekday_key(module: ZHAWModule) -> str:
    """Return a normalized weekday key (e.g. "montag") for robust comparison."""
    # `module.wochentag` is a `Weekday` enum member; `.value` gives the
    # plain string. The getattr fallback also tolerates being handed a
    # raw string directly (defensive, in case this is ever called with
    # something other than a full ZHAWModule).
    value = getattr(module.wochentag, "value", module.wochentag)
    return str(value).strip().lower()


def _to_minutes(value: time) -> int:
    """Convert a time object to minutes since midnight (e.g. 08:15 -> 495)."""
    return value.hour * 60 + value.minute


def _same_occurrence(left: ZHAWModule, right: ZHAWModule) -> bool:
    """
    Return True when two rows refer to the same schedulable occurrence,
    i.e. they *could* conflict at all before we even look at the times.

    If both rows carry a real `datum`, "same occurrence" means the exact
    same calendar date - a Monday 08:00 lecture on 2026-09-14 does not
    conflict with a different Monday 08:00 lecture on 2026-09-21, even
    though both are "Monday mornings". Only when a date is missing on
    either side do we fall back to comparing weekdays, which is a looser
    check (assumes the module recurs on that weekday every week).
    """
    left_date = getattr(left, "datum", None)
    right_date = getattr(right, "datum", None)
    if left_date is not None and right_date is not None:
        return left_date == right_date
    return _weekday_key(left) == _weekday_key(right)


def _semantic_signature(module: ZHAWModule) -> tuple:
    """
    Stable signature to suppress exact duplicate rows in conflict results.

    Some source exports contain the literal same session twice (e.g. once
    per "SG"/study-program variant). Two rows with an identical signature
    describe the same real-world event, not two different modules that
    happen to clash - so they must never be reported as a "conflict" with
    each other (see the `left_signature == right_signature` skip below).
    """
    return (
        getattr(module, "datum", None),
        _weekday_key(module),
        _to_minutes(module.startzeit),
        _to_minutes(module.endzeit),
        str(getattr(module, "modul_nr", "") or "").strip(),
        str(getattr(module, "kurs_nr", "") or "").strip(),
        str(getattr(module, "modulname", "") or "").strip(),
        str(getattr(module, "raum", "") or "").strip(),
    )


def is_same_course(left: ZHAWModule, right: ZHAWModule) -> bool:
    """
    True when two rows belong to the SAME course (same Kurs-Nr within the
    same Modul-Nr and the same upload origin) - e.g. "Gruppe A" and
    "Gruppe B" of one course running at the same time, or two sessions of
    the same course.

    Such rows are alternatives/parts of ONE course and never count as a
    conflict with each other: a student attends only one group, or - while
    the group is still undecided - the groups are not competing with
    themselves. They can of course still conflict with OTHER courses.

    Deliberately conservative: without a Kurs-Nr nothing can be said, so
    this returns False (the pair is then judged purely by time as before).
    An exam row vs. a non-exam row of the same course is also not treated
    as "same course" - an exam overlapping a regular session is a data
    oddity worth flagging.
    """
    left_kurs = str(getattr(left, "kurs_nr", "") or "").strip()
    right_kurs = str(getattr(right, "kurs_nr", "") or "").strip()
    if not left_kurs or left_kurs != right_kurs:
        return False
    if str(getattr(left, "modul_nr", "") or "").strip() != str(getattr(right, "modul_nr", "") or "").strip():
        return False
    if bool(getattr(left, "ist_zusatzmodul", False)) != bool(getattr(right, "ist_zusatzmodul", False)):
        return False
    return bool(getattr(left, "ist_pruefung", False)) == bool(getattr(right, "ist_pruefung", False))


def find_time_conflicts(
    modules: Iterable[ZHAWModule], max_pairs: int | None = None
) -> list[tuple[ZHAWModule, ZHAWModule]]:
    """
    Detect overlapping modules (same date, or same weekday if undated).
    Rows of the SAME course (see is_same_course) are never paired.

    Rows are bucketed by weekday (two rows can only clash on the same
    weekday, dated or not) and swept in start-time order, so only rows that
    actually overlap in time are ever compared - a sweep instead of the
    former all-pairs loop, which became unusable for very large uploads.
    The result order is unchanged: pairs sorted by the position of their
    rows in `modules`, the earlier row first.

    `max_pairs` (default: unlimited) stops the search once that many pairs
    were found - a safety valve so a degenerate list (thousands of rows all
    at the same time) cannot fill memory with millions of pairs.

    Returns:
        list[tuple[ZHAWModule, ZHAWModule]]: Pairs of conflicting modules,
        each pair reported at most once (see `seen_pairs` below).
    """
    module_list = list(modules or [])
    # Tracks signature pairs already reported, so that if the same
    # logical clash is reachable via more than one (i, j) index combination
    # it still only ends up once in the result.
    seen_pairs: set[frozenset] = set()
    found: list[tuple[int, int]] = []

    starts = [_to_minutes(m.startzeit) for m in module_list]
    ends = [_to_minutes(m.endzeit) for m in module_list]
    signatures = [_semantic_signature(m) for m in module_list]

    # Two rows can only clash when they are on the same DATE (both dated) or,
    # if at least one has no date, on the same WEEKDAY (see _same_occurrence).
    # Hence two kinds of buckets: one per date, and one per weekday in which
    # only pairs involving an undated row are of interest.
    by_date: dict[Any, list[int]] = {}
    by_weekday: dict[str, list[int]] = {}
    for index, module in enumerate(module_list):
        day = getattr(module, "datum", None)
        if day is not None:
            by_date.setdefault(day, []).append(index)
        by_weekday.setdefault(_weekday_key(module), []).append(index)

    def sweep(indices: list[int], needs_undated: bool) -> bool:
        """Collect the conflicts among one weekday's rows; False once `max_pairs` is reached."""
        indices.sort(key=lambda idx: (starts[idx], idx))
        for position, first in enumerate(indices):
            for second in indices[position + 1 :]:
                # Sorted by start: once a row starts at/after `first` ends,
                # neither it nor any later row can overlap `first`.
                # Half-open intervals: [a,b) and [c,d) overlap iff a < d and
                # c < b, so a module ending exactly when another starts
                # (10:00-12:00 / 12:00-14:00) is correctly NOT a conflict.
                if starts[second] >= ends[first]:
                    break
                left_index, right_index = (first, second) if first < second else (second, first)
                left, right = module_list[left_index], module_list[right_index]
                if needs_undated and getattr(left, "datum", None) is not None and getattr(right, "datum", None) is not None:
                    continue  # two dated rows are handled by the per-date buckets
                if not _same_occurrence(left, right):
                    continue
                if is_same_course(left, right):
                    continue  # groups/sessions of one course never conflict with each other
                if signatures[left_index] == signatures[right_index]:
                    continue  # identical row (duplicate data), not a real conflict
                found.append((left_index, right_index))
                if max_pairs is not None and len(found) >= max_pairs:
                    return False
        return True

    for indices in by_date.values():
        if not sweep(indices, needs_undated=False):
            break
    else:
        for indices in by_weekday.values():
            if not sweep(indices, needs_undated=True):
                break

    found.sort()
    conflicts: list[tuple[ZHAWModule, ZHAWModule]] = []
    for left_index, right_index in found:
        # frozenset instead of sorted(): signatures start with the
        # date, which is None for undated rows - comparing None with
        # a date raised a TypeError when a dated and an undated row
        # (matched by weekday) overlapped.
        pair_key = frozenset((signatures[left_index], signatures[right_index]))
        if pair_key in seen_pairs:
            continue
        seen_pairs.add(pair_key)
        conflicts.append((module_list[left_index], module_list[right_index]))

    return conflicts


def find_critical_first_session_conflicts(
    modules: Iterable[ZHAWModule],
    family_key: Callable[[ZHAWModule], str],
    protected_sessions: int = 2,
) -> list[dict]:
    """
    Passerelle-specific narrowing of find_time_conflicts(): flag only the
    conflicts a Passerelle student most needs to act on.

    Background: a Passerelle student's schedule combines Master modules
    with Bachelor "Zusatzmodule" (see ZHAWModule.ist_zusatzmodul), and the
    two catalogs collide far more often than two Master modules normally
    would. Not every collision is avoidable - but a collision landing on a
    course's FIRST or SECOND session is much higher-stakes than a later
    one: ZHAW courses conventionally use those early sessions to cover
    assessment requirements ("Leistungsnachweise"), exam format, group
    assignment ("Gruppenbildung"), the course structure ("Ablauf") and the
    reading list - information a student can't easily recover later
    (unlike catching up on regular course content).

    This is deliberately a pure function over a plain `ZHAWModule` list
    (like find_time_conflicts itself), NOT tied to any Streamlit
    session_state - so unlike almost everything else this app's UI layer
    (src/app.py) surfaces, it can be (and is, see tests/test_scheduler.py)
    covered by ordinary pytest unit tests.

    Args:
        modules: the schedule to check (typically a student's current
            selection) - passed through to find_time_conflicts() as-is.
        family_key: groups `modules` into "one course component" for the
            purpose of counting "1st/2nd session" - the caller supplies
            this (course_logic's `_module_course_family_key`, which prefers
            Kurs-Nr and falls back to a parsed base title) rather than
            this module reimplementing that grouping/variant-parsing
            logic, keeping scheduler.py decoupled from the UI's course-
            title parsing rules.
        protected_sessions: how many of a family's earliest dated,
            non-exam sessions count as "critical" (default 2, matching
            "the first 1-2 sessions" from the feature request - both
            positions are treated as equally critical, no severity
            distinction between 1st and 2nd).

    A family's own exam rows (`ist_pruefung=True`) and undated rows
    (`datum is None`) are excluded before counting "1st"/"2nd" - an exam
    slot doesn't carry the intro information described above, and an
    undated row has no reliable chronological position to assign.

    Returns:
        One dict per flagged conflict pair: `{"left": ZHAWModule, "right":
        ZHAWModule, "left_session_position": int | None,
        "right_session_position": int | None}` - the 1-based position
        within its own family for whichever side(s) are protected (`None`
        for a side that isn't). A pair is only included when AT LEAST ONE
        side is a Zusatzmodul (i.e. not a pure Master-vs-Master conflict -
        that's what the regular conflict analysis already covers) AND AT
        LEAST ONE side is protected.
    """
    module_list = list(modules or [])

    families: dict[str, list[ZHAWModule]] = {}
    for module in module_list:
        if getattr(module, "ist_pruefung", False):
            continue
        if getattr(module, "datum", None) is None:
            continue
        families.setdefault(family_key(module), []).append(module)

    session_position: dict[int, int] = {}
    for items in families.values():
        for position, module in enumerate(sorted(items, key=lambda m: m.datum), start=1):
            if position > protected_sessions:
                break
            session_position[id(module)] = position

    results: list[dict] = []
    for left, right in find_time_conflicts(module_list):
        if not (getattr(left, "ist_zusatzmodul", False) or getattr(right, "ist_zusatzmodul", False)):
            continue  # pure Master-vs-Master - not this feature's concern

        left_position = session_position.get(id(left))
        right_position = session_position.get(id(right))
        if left_position is None and right_position is None:
            continue

        results.append(
            {
                "left": left,
                "right": right,
                "left_session_position": left_position,
                "right_session_position": right_position,
            }
        )

    return results
