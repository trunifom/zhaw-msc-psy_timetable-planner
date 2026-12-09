"""
ZHAW MSc Psychology - Timetable Planner (Plan document layer)
Description: Turns a student's final selection (a list of `ZHAWModule`
objects) into a printable A4 PDF "Planübersicht" - the human-readable
counterpart to the machine-readable calendar export (export.py): chosen
modules and courses (with groups and lecturers), exam dates, a typical-week
grid, clashes and the full chronological date list.

Two clearly separated steps, both Streamlit-free and unit-tested:
  1. build_plan_summary(): selection -> `PlanSummary` (plain dataclasses).
     The app's Export tab also reads this structure for its on-screen
     overview, so screen and PDF can never disagree.
  2. generate_plan_pdf(): `PlanSummary` -> PDF bytes (layout on top of the
     dependency-free writer in pdf_writer.py).

Like export.py, everything works in memory and returns `bytes`; the text is
German (this file has no i18n dependency, same as export.py's Excel/ICS
text). The document states that the data is unofficial ("ohne Gewähr").
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any, Callable, Iterable

import pdf_writer as pdf
from export import CALENDAR_DISCLAIMER, _EXAM_SUFFIX_RE, _clean_field, multi_slot_exam_keys
from scheduler import find_time_conflicts

WEEKDAYS = ["montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag"]
WEEKDAY_LABELS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
WEEKDAY_SHORT = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]

# Rows whose variant label says "this is not a group" (see app._variant_parts).
_NOT_A_GROUP = {"", "STANDARD", "GANZKLASSE"}


# ==========================================
# 1. SUMMARY (data, no layout)
# ==========================================


@dataclass
class WeeklyPattern:
    """A recurring time window of one course: e.g. Tuesday 08:15-10:00, seen 7 times."""

    weekday_index: int
    start: time
    end: time
    count: int  # 0 = unknown: the groups of a still-open course differ, so a count would be meaningless


@dataclass
class PlanCourse:
    modul_nr: str
    kurs_nr: str
    title: str
    groups: list[str]
    lecturers: list[str]
    sessions: int  # regular (non-exam) dates; for an open group: the number per group (see sessions_per_group)
    exams: int
    undated: int  # rows without a concrete date
    first_date: date | None
    last_date: date | None
    patterns: list[WeeklyPattern]
    group_open: bool  # offered in several groups and none was picked yet
    zusatz: bool
    color_index: int = 0
    sessions_per_group: bool = False  # `sessions` was derived per group because the group is still open

    @property
    def code(self) -> str:
        """Short identifier shown in tables/grid: the Kurs-Nr, else the start of the title."""
        return self.kurs_nr or (self.title[:14].rstrip() if self.title else "?")

    @property
    def label(self) -> str:
        return f"{self.code} {_shorten(self.title, 42)}".strip()


@dataclass
class PlanModule:
    key: str
    label: str
    courses: list[PlanCourse]


@dataclass
class PlanSession:
    datum: date | None
    weekday_index: int
    start: time
    end: time
    course_code: str
    title: str
    group: str
    room: str
    is_exam: bool
    slot_open: bool
    in_conflict: bool
    course_color: int
    # Only for sessions of a course whose group is still open: the groups that
    # share this very time window (they are shown once, "choose one of them").
    alternatives: list[str] = field(default_factory=list)
    conflict_with: str = ""  # course codes this session overlaps with, e.g. "A11-1, MP11-1"
    merged: int = 1  # exam rows that were the same exam for several groups/runs


@dataclass
class PlanConflict:
    a: str
    b: str
    count: int  # number of different dates
    dates: list[str]
    tentative: bool  # one side is an exam with several slots under the same title
    when: str = ""  # first clash in words, e.g. "Mo 08.03.: 10:15-12:00 und 11:00-13:00"
    group_dependent: bool = False  # only exists for the groups named in a/b; a different group choice avoids it


@dataclass
class PlanSummary:
    modules: list[PlanModule] = field(default_factory=list)
    sessions: list[PlanSession] = field(default_factory=list)
    conflicts: list[PlanConflict] = field(default_factory=list)
    undecided_courses: list[str] = field(default_factory=list)
    slot_exam_courses: list[str] = field(default_factory=list)
    first_date: date | None = None
    last_date: date | None = None
    undated_count: int = 0

    @property
    def courses(self) -> list[PlanCourse]:
        return [course for module in self.modules for course in module.courses]

    @property
    def exams(self) -> list[PlanSession]:
        return [s for s in self.sessions if s.is_exam]

    @property
    def regular_sessions(self) -> list[PlanSession]:
        return [s for s in self.sessions if not s.is_exam]

    @property
    def is_empty(self) -> bool:
        return not self.sessions


def _shorten(text: str, max_len: int) -> str:
    text = str(text or "").strip()
    return text if len(text) <= max_len else text[: max_len - 1].rstrip() + "…"


def _weekday_index(module: Any) -> int:
    value = str(getattr(module.wochentag, "value", module.wochentag) or "").strip().lower()
    return WEEKDAYS.index(value) if value in WEEKDAYS else 0


def _strip_exam_suffix(name: str) -> str:
    return _EXAM_SUFFIX_RE.sub("", name).strip() or name


def _strip_code_prefix(title: str, code: str) -> str:
    """Drop a leading course code from a title ("A11-1 Beratung" -> "Beratung")."""
    chars = [re.escape(ch) for ch in str(code or "") if ch not in " -"]
    if not chars:
        return title
    pattern = r"^\s*" + r"[\s\-]*".join(chars) + r"[\s:.\-–]*"
    return re.sub(pattern, "", title, count=1, flags=re.IGNORECASE).strip() or title


def _course_key(module: Any) -> tuple[str, str]:
    kurs = _clean_field(getattr(module, "kurs_nr", None))
    modul = _clean_field(getattr(module, "modul_nr", None)) or ""
    if kurs:
        return (modul, kurs)
    return (modul, "title:" + _strip_exam_suffix(str(module.modulname)).lower())


def _date_label(module: Any) -> str:
    datum = getattr(module, "datum", None)
    if datum is not None:
        return datum.strftime("%d.%m.%Y")
    return WEEKDAY_LABELS[_weekday_index(module)] + " (ohne Datum)"


def format_period(first: date | None, last: date | None) -> str:
    """"08.03.-21.06.2027" (year once when both dates share it); "" without dates."""
    if first is None or last is None:
        return ""
    if first == last:
        return first.strftime("%d.%m.%Y")
    if first.year == last.year:
        return f"{first.strftime('%d.%m.')}–{last.strftime('%d.%m.%Y')}"
    return f"{first.strftime('%d.%m.%Y')}–{last.strftime('%d.%m.%Y')}"


def build_plan_summary(
    modules: Iterable[Any],
    *,
    undecided_courses: Iterable[str] = (),
    module_key: Callable[[Any], str] | None = None,
    module_label: Callable[[str, list[Any]], str] | None = None,
    variant_label: Callable[[Any], str] | None = None,
    title_of: Callable[[Any], str] | None = None,
) -> PlanSummary:
    """
    Condense `modules` (the student's selected rows) into a `PlanSummary`.

    Optional hooks let the app plug in its richer grouping knowledge without
    this module depending on it: `module_key(row)` decides which module a
    row belongs to (default: Modul-Nr, else the course title),
    `module_label(key, rows)` is the module heading, `variant_label(row)`
    the group of a regular row ("" = none/common, e.g. "Halbklasse 1"),
    `title_of(row)` the plain course title without code, group marker and
    exam suffix (default: the row title minus code and exam suffix).
    """
    rows = list(modules)
    summary = PlanSummary(undecided_courses=sorted({str(c) for c in undecided_courses if c}))
    if not rows:
        return summary

    key_of = module_key or (lambda m: _clean_field(getattr(m, "modul_nr", None)) or _course_title([m]))
    group_of = variant_label or (lambda m: "")
    plain_title = title_of or (lambda m: _strip_exam_suffix(str(m.modulname)))

    slot_keys = multi_slot_exam_keys(rows)
    conflict_pairs = find_time_conflicts(rows)
    conflict_ids = {id(a) for a, _ in conflict_pairs} | {id(b) for _, b in conflict_pairs}

    # --- courses ---------------------------------------------------------
    by_course: dict[tuple[str, str], list[Any]] = {}
    for module in rows:
        by_course.setdefault(_course_key(module), []).append(module)

    courses: dict[tuple[str, str], PlanCourse] = {}
    for ckey, items in sorted(by_course.items(), key=lambda kv: (kv[0][0], _natural_key(kv[0][1]))):
        regular = [m for m in items if not getattr(m, "ist_pruefung", False)]
        exams = [m for m in items if getattr(m, "ist_pruefung", False)]
        kurs_nr = ckey[1] if not ckey[1].startswith("title:") else ""
        title = _course_title(regular or items, kurs_nr, plain_title)
        groups = sorted({g for g in (group_of(m) for m in regular) if g and g.upper() not in _NOT_A_GROUP})
        dated = sorted(m.datum for m in items if getattr(m, "datum", None) is not None)
        patterns = Counter((_weekday_index(m), m.startzeit, m.endzeit) for m in regular)
        group_open = bool(kurs_nr) and kurs_nr in summary.undecided_courses
        lecturers = _split_lecturers(getattr(m, "dozierende", None) for m in items)
        sessions_count = len(regular)
        per_group = False
        if group_open:
            # Every group's sessions are in the selection although only one is
            # attended: count what ONE group has (common rows count once).
            group_names = {g for g in (group_of(m) for m in regular) if g and g.upper() not in _NOT_A_GROUP}
            common_rows = [m for m in regular if not group_of(m) or group_of(m).upper() in _NOT_A_GROUP]
            if len(group_names) >= 2:
                sessions_count = len(common_rows) + round((len(regular) - len(common_rows)) / len(group_names))
                per_group = True
        courses[ckey] = PlanCourse(
            modul_nr=ckey[0],
            kurs_nr=kurs_nr,
            title=title,
            groups=groups,
            lecturers=lecturers,
            sessions=sessions_count,
            exams=len({(m.datum, m.startzeit, m.endzeit, plain_title(m).lower()) for m in exams}),
            undated=sum(1 for m in items if getattr(m, "datum", None) is None),
            first_date=dated[0] if dated else None,
            last_date=dated[-1] if dated else None,
            patterns=[
                WeeklyPattern(w, s, e, 0 if group_open and per_group else n)
                for (w, s, e), n in sorted(patterns.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2]))
            ],
            group_open=group_open,
            zusatz=any(getattr(m, "ist_zusatzmodul", False) for m in items),
            sessions_per_group=per_group,
        )
    for index, course in enumerate(courses.values()):
        course.color_index = index

    # --- modules ---------------------------------------------------------
    rows_by_module: dict[str, list[Any]] = {}
    for module in rows:
        rows_by_module.setdefault(key_of(module), []).append(module)
    course_of_row = {id(m): courses[_course_key(m)] for m in rows}
    label_for = module_label or (lambda key, items: key)
    for mkey, items in rows_by_module.items():
        seen: dict[tuple[str, str], PlanCourse] = {}
        for m in items:
            seen.setdefault(_course_key(m), course_of_row[id(m)])
        summary.modules.append(
            PlanModule(
                key=mkey,
                label=label_for(mkey, items),
                courses=sorted(seen.values(), key=lambda c: _natural_key(c.kurs_nr or c.title)),
            )
        )
    summary.modules.sort(key=lambda mod: mod.label.lower())

    # --- sessions --------------------------------------------------------
    # Which other courses does each row overlap with (for the "Konflikt mit" hint)?
    partners: dict[int, set[str]] = {}
    for left, right in conflict_pairs:
        partners.setdefault(id(left), set()).add(course_of_row[id(right)].code)
        partners.setdefault(id(right), set()).add(course_of_row[id(left)].code)

    collapsed: dict[tuple, PlanSession] = {}
    for module in rows:
        course = course_of_row[id(module)]
        is_exam = bool(getattr(module, "ist_pruefung", False))
        room = _clean_field(getattr(module, "raum", None)) or ""
        group = "" if is_exam else group_of(module)
        in_group = bool(group) and group.upper() not in _NOT_A_GROUP
        session = PlanSession(
            datum=getattr(module, "datum", None),
            weekday_index=_weekday_index(module),
            start=module.startzeit,
            end=module.endzeit,
            course_code=course.code,
            title=_strip_code_prefix(plain_title(module), course.kurs_nr),
            group=group,
            room=room,
            is_exam=is_exam,
            slot_open=is_exam and _exam_key(module) in slot_keys,
            in_conflict=id(module) in conflict_ids,
            course_color=course.color_index,
            conflict_with=", ".join(sorted(partners.get(id(module), ()))),
        )
        if is_exam:
            # The same exam listed once per group/run is ONE exam for the student.
            key: tuple = ("exam", course.code, session.datum, session.start, session.end, session.title.lower())
        elif course.group_open and course.sessions_per_group and in_group:
            # Sessions of different groups at the very same time: show them once.
            key = ("slot", course.code, session.datum, session.start, session.end)
            session.alternatives = [group]
        else:
            summary.sessions.append(session)
            continue
        existing = collapsed.get(key)
        if existing is None:
            collapsed[key] = session
            summary.sessions.append(session)
            continue
        existing.merged += 1
        existing.in_conflict = existing.in_conflict or session.in_conflict
        existing.slot_open = existing.slot_open or session.slot_open
        for partner in session.conflict_with.split(", "):
            if partner and partner not in existing.conflict_with.split(", "):
                existing.conflict_with = ", ".join(sorted({*existing.conflict_with.split(", "), partner} - {""}))
        if group and group not in existing.alternatives and not is_exam:
            existing.alternatives.append(group)
            existing.alternatives.sort(key=_natural_key)
    summary.sessions.sort(
        key=lambda s: (s.datum is None, s.datum or date.max, s.start, s.course_code, s.title.lower())
    )
    dated_all = [s.datum for s in summary.sessions if s.datum is not None]
    summary.first_date = min(dated_all) if dated_all else None
    summary.last_date = max(dated_all) if dated_all else None
    summary.undated_count = sum(1 for s in summary.sessions if s.datum is None)
    summary.slot_exam_courses = sorted({k[0] for k in slot_keys if k[0]})

    # --- conflicts (one entry per pair of courses/groups) ----------------
    def _row_label(m: Any) -> str:
        course = course_of_row[id(m)]
        group = "" if getattr(m, "ist_pruefung", False) else group_of(m)
        base = course.label
        return f"{base} ({group})" if group and group.upper() not in _NOT_A_GROUP else base

    pairs: dict[tuple[str, str], dict[str, Any]] = {}
    for left, right in conflict_pairs:
        names = sorted([_row_label(left), _row_label(right)])
        entry = pairs.setdefault(
            tuple(names), {"dates": set(), "tentative": False, "when": "", "first": None, "open": False}  # type: ignore[arg-type]
        )
        entry["dates"].add(_date_label(left))
        first = left.datum or date.max
        if entry["first"] is None or first < entry["first"]:
            entry["first"] = first
            day = WEEKDAY_SHORT[_weekday_index(left)]
            when_date = f" {left.datum.strftime('%d.%m.')}" if left.datum else ""
            entry["when"] = (
                f"{day}{when_date}: {_time_label(left.startzeit, left.endzeit)} und "
                f"{_time_label(right.startzeit, right.endzeit)}"
            )
        for m in (left, right):
            if getattr(m, "ist_pruefung", False) and _exam_key(m) in slot_keys:
                entry["tentative"] = True
            if course_of_row[id(m)].group_open and course_of_row[id(m)].sessions_per_group:
                entry["open"] = True
    for (a_label, b_label), entry in pairs.items():
        dates = sorted(entry["dates"], key=_date_sort_key)
        summary.conflicts.append(
            PlanConflict(
                a=a_label,
                b=b_label,
                count=len(dates),
                dates=dates,
                tentative=entry["tentative"],
                when=entry["when"],
                group_dependent=entry["open"],
            )
        )
    summary.conflicts.sort(key=lambda c: (-c.count, c.a, c.b))
    return summary


def _split_lecturers(values: Iterable[Any]) -> list[str]:
    """
    Individual lecturer names of several rows: ZHAW lists them as "Nachname
    Vorname, Nachname Vorname & Nachname Vorname". Split, drop repeats
    (case-insensitive) and keep the order of first appearance.
    """
    names: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = _clean_field(value)
        if not text:
            continue
        for part in re.split(r"\s*(?:,|&|;|\bund\b)\s*", text):
            name = part.strip()
            if name and name.lower() not in seen:
                seen.add(name.lower())
                names.append(name)
    return names


def _natural_key(text: str) -> list[Any]:
    """Sort "A11-2" before "A11-10"."""
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", str(text))]


def _date_sort_key(label: str) -> tuple[int, str]:
    match = re.match(r"(\d{2})\.(\d{2})\.(\d{4})", label)
    return (0, f"{match.group(3)}{match.group(2)}{match.group(1)}") if match else (1, label)


def _exam_key(module: Any) -> tuple[str, str]:
    course = _clean_field(getattr(module, "kurs_nr", None)) or _clean_field(getattr(module, "modul_nr", None)) or ""
    return (course, str(getattr(module, "modulname", "") or "").strip().lower())


def _course_title(
    rows: list[Any], kurs_nr: str = "", plain_title: Callable[[Any], str] | None = None
) -> str:
    """Shortest row title (= without group/lecturer additions), code and exam suffix removed."""
    plain_title = plain_title or (lambda m: _strip_exam_suffix(str(m.modulname)))
    names = [plain_title(m) for m in rows]
    base = min(names, key=len) if names else ""
    return _strip_code_prefix(base, kurs_nr).strip(" -:/") or base


# ==========================================
# 2. PDF LAYOUT
# ==========================================

BLUE = (0 / 255, 100 / 255, 166 / 255)  # ZHAW Blau
NIGHT = (5 / 255, 54 / 255, 108 / 255)
CORAL = (230 / 255, 33 / 255, 84 / 255)
TEXT = (0.10, 0.12, 0.16)
MUTED = (0.38, 0.42, 0.48)
HAIRLINE = (0.84, 0.86, 0.89)
ZEBRA = (0.955, 0.965, 0.98)
WHITE = (1, 1, 1)

# Dark enough for white text (contrast >= 4.5:1), distinguishable from each other.
COURSE_COLORS = [
    (0 / 255, 100 / 255, 166 / 255),
    (178 / 255, 24 / 255, 66 / 255),
    (0 / 255, 121 / 255, 93 / 255),
    (138 / 255, 36 / 255, 158 / 255),
    (5 / 255, 54 / 255, 108 / 255),
    (166 / 255, 84 / 255, 0 / 255),
    (0 / 255, 110 / 255, 120 / 255),
    (96 / 255, 80 / 255, 20 / 255),
    (74 / 255, 85 / 255, 104 / 255),
    (122 / 255, 31 / 255, 61 / 255),
    (86 / 255, 114 / 255, 18 / 255),
    (110 / 255, 64 / 255, 150 / 255),
    (150 / 255, 72 / 255, 40 / 255),
]

_REPLACEMENTS = {
    "→": "->", "✓": "", "⚠": "!", "✕": "x", "•": "-", "…": "...",
    " ": " ", "​": "", "‍": "", "️": "", "‑": "-", "‐": "-",
}


# Line breaks (incl. the Unicode line/paragraph separators) become a space - or,
# for table cells and paragraphs (multiline=True), one real line break that
# pdf_writer.wrap_text honours. Tabs become a space; every other control
# character (NUL, BEL, ESC, C1) is dropped.
_LINE_BREAKS_RE = re.compile("(?:\r\n|[\r\n\u2028\u2029])+")
_TABS_RE = re.compile("\t+")
_CONTROLS_RE = re.compile("[\x00-\x09\x0b-\x1f\x7f-\x9f]")


def _pdf_safe(text: Any, multiline: bool = False) -> str:
    """
    Text the built-in PDF fonts can show: emoji dropped, arrows/ticks mapped, rest cp1252 or "?".
    Line breaks survive only with `multiline=True` (table cells, paragraphs): a single-line
    text such as a heading or a legend entry must never contain one.
    """
    out = str(text if text is not None else "")
    out = _TABS_RE.sub(" ", _LINE_BREAKS_RE.sub("\n" if multiline else " ", out))
    out = _CONTROLS_RE.sub("", out)
    for old, new in _REPLACEMENTS.items():
        out = out.replace(old, new)
    out = "".join(ch for ch in out if ord(ch) <= 0xFFFF)  # emoji live outside the BMP
    return out.encode("cp1252", errors="replace").decode("cp1252")


@dataclass
class _Cell:
    text: str
    bold: bool = False
    color: tuple[float, float, float] | None = None
    chip: int | None = None  # course colour index: a small colour mark before the text


@dataclass
class _Band:
    """A full-width sub-heading row inside a table (e.g. one calendar week)."""

    text: str


class _Flow:
    """Top-to-bottom page layout with automatic page breaks."""

    MARGIN_X = 42.0
    CHIP_W = 8.0  # room taken by a course colour mark in front of a cell text
    TOP = 50.0
    BOTTOM = pdf.A4_HEIGHT - 56.0

    def __init__(self, doc: pdf.PdfDocument) -> None:
        self.doc = doc
        self.width = pdf.A4_WIDTH - 2 * self.MARGIN_X
        self.page = doc.new_page()
        self.y = self.TOP

    def new_page(self) -> None:
        self.page = self.doc.new_page()
        self.y = self.TOP

    def ensure(self, height: float) -> None:
        if self.y + height > self.BOTTOM:
            self.new_page()

    def space(self, amount: float) -> None:
        self.y += amount

    def heading(self, text: str, level: int = 1) -> None:
        size = 14 if level == 1 else 10.5
        self.ensure(size + (90 if level == 1 else 60))  # keep a heading together with what follows
        if level == 1:
            self.space(10)
        self.page.text(self.MARGIN_X, self.y + size, _pdf_safe(text), pdf.FONT_BOLD, size, NIGHT if level == 1 else TEXT)
        self.y += size + 4
        if level == 1:
            self.page.line(self.MARGIN_X, self.y, self.MARGIN_X + self.width, self.y, BLUE, 1.2)
            self.y += 8

    def paragraph(
        self,
        text: str,
        size: float = 9,
        font: str = pdf.FONT_REGULAR,
        color: tuple[float, float, float] = TEXT,
        indent: float = 0,
        after: float = 4,
    ) -> None:
        leading = size * 1.3
        for line in pdf.wrap_text(_pdf_safe(text, multiline=True), font, size, self.width - indent):
            self.ensure(leading)
            self.page.text(self.MARGIN_X + indent, self.y + size, line, font, size, color)
            self.y += leading
        self.y += after

    # --- tables ----------------------------------------------------------

    def table(
        self,
        columns: list[tuple[str, float, str]],
        rows: list[Any],
        size: float = 8,
        highlight_color: tuple[float, float, float] | None = None,
    ) -> None:
        """
        columns: (header, width in pt, "l"/"r"/"c" alignment); widths should
        add up to self.width. rows: lists of cells (str or _Cell) or _Band.
        The header repeats after a page break.
        """
        leading = size * 1.28
        pad = 3.0
        widths = [w for _, w, _ in columns]

        def wrapped(row: list[Any]) -> list[list[str]]:
            out = []
            for cell, width in zip(row, widths):
                cell_text = cell.text if isinstance(cell, _Cell) else cell
                font = pdf.FONT_BOLD if isinstance(cell, _Cell) and cell.bold else pdf.FONT_REGULAR
                chip_w = self.CHIP_W if isinstance(cell, _Cell) and cell.chip is not None else 0.0
                out.append(pdf.wrap_text(_pdf_safe(cell_text, multiline=True), font, size, width - 2 * pad - chip_w))
            return out

        def draw_header() -> None:
            height = leading + 2 * pad
            self.page.rect(self.MARGIN_X, self.y, self.width, height, fill=BLUE)
            x = self.MARGIN_X
            for header, width, align in columns:
                self._draw_cell(x, self.y, width, [_pdf_safe(header)], size, pdf.FONT_BOLD, WHITE, align, leading, pad)
                x += width
            self.y += height

        header_h = leading + 2 * pad
        first_h = self._row_height(rows[0], wrapped, leading, pad) if rows else 0
        self.ensure(header_h + first_h)
        draw_header()
        zebra = False
        for index, row in enumerate(rows):
            height = self._row_height(row, wrapped, leading, pad)
            needed = height
            if isinstance(row, _Band) and index + 1 < len(rows):
                # keep a sub-heading together with the row that follows it
                needed += self._row_height(rows[index + 1], wrapped, leading, pad)
            if self.y + needed > self.BOTTOM:
                self.new_page()
                draw_header()
            if isinstance(row, _Band):
                self.page.rect(self.MARGIN_X, self.y, self.width, height, fill=(0.89, 0.93, 0.97))
                self.page.text(
                    self.MARGIN_X + pad, self.y + pad + size, _pdf_safe(row.text), pdf.FONT_BOLD, size, NIGHT
                )
                self.y += height
                zebra = False
                continue
            if highlight_color is not None and any(isinstance(c, _Cell) and c.color == highlight_color for c in row):
                self.page.rect(self.MARGIN_X, self.y, self.width, height, fill=(1.0, 0.94, 0.95))
            elif zebra:
                self.page.rect(self.MARGIN_X, self.y, self.width, height, fill=ZEBRA)
            x = self.MARGIN_X
            for cell, (_, width, align), lines in zip(row, columns, wrapped(row)):
                is_cell = isinstance(cell, _Cell)
                self._draw_cell(
                    x,
                    self.y,
                    width,
                    lines,
                    size,
                    pdf.FONT_BOLD if is_cell and cell.bold else pdf.FONT_REGULAR,
                    (cell.color or TEXT) if is_cell else TEXT,
                    align,
                    leading,
                    pad,
                    chip=cell.chip if is_cell else None,
                )
                x += width
            self.page.line(self.MARGIN_X, self.y + height, self.MARGIN_X + self.width, self.y + height, HAIRLINE, 0.4)
            self.y += height
            zebra = not zebra
        self.y += 6

    @staticmethod
    def _row_height(row: Any, wrapped: Callable[[list[Any]], list[list[str]]], leading: float, pad: float) -> float:
        if isinstance(row, _Band):
            return leading + 2 * pad
        return max(len(lines) for lines in wrapped(row)) * leading + 2 * pad

    def _draw_cell(
        self,
        x: float,
        y: float,
        width: float,
        lines: list[str],
        size: float,
        font: str,
        color: tuple[float, float, float],
        align: str,
        leading: float,
        pad: float,
        chip: int | None = None,
    ) -> None:
        indent = 0.0
        if chip is not None:
            self.page.rect(x + pad, y + pad + 1.5, 5, 5, fill=COURSE_COLORS[chip % len(COURSE_COLORS)])
            indent = self.CHIP_W
        for i, line in enumerate(lines):
            line_w = pdf.text_width(line, font, size)
            if align == "r":
                tx = x + width - pad - line_w
            elif align == "c":
                tx = x + (width - line_w) / 2
            else:
                tx = x + pad + indent
            self.page.text(tx, y + pad + size + i * leading, line, font, size, color)

    # --- special blocks --------------------------------------------------

    def note_box(self, heading: str, notes: list[str], size: float = 8.5) -> None:
        """Highlighted box with a bullet list (what the student still has to do or watch out for)."""
        pad = 8.0
        leading = size * 1.3
        inner = self.width - 2 * pad - 8
        wrapped = [pdf.wrap_text(_pdf_safe(note), pdf.FONT_REGULAR, size, inner) for note in notes]
        height = 2 * pad + 13 + sum(len(lines) * leading + 3 for lines in wrapped)
        self.ensure(height + 6)
        self.page.rect(self.MARGIN_X, self.y, self.width, height, fill=(1.0, 0.965, 0.87), stroke=(0.93, 0.78, 0.35), line_width=0.8)
        self.page.text(self.MARGIN_X + pad, self.y + pad + 9, _pdf_safe(heading), pdf.FONT_BOLD, 10, TEXT)
        y = self.y + pad + 13
        for lines in wrapped:
            self.page.text(self.MARGIN_X + pad, y + size, "-", pdf.FONT_BOLD, size, TEXT)
            for line in lines:
                self.page.text(self.MARGIN_X + pad + 8, y + size, line, pdf.FONT_REGULAR, size, TEXT)
                y += leading
            y += 3
        self.y += height + 8

    def kpi_boxes(self, items: list[tuple[str, str]]) -> None:
        gap = 8.0
        box_w = (self.width - gap * (len(items) - 1)) / len(items)
        box_h = 46.0
        self.ensure(box_h + 8)
        for i, (value, label) in enumerate(items):
            x = self.MARGIN_X + i * (box_w + gap)
            self.page.rect(x, self.y, box_w, box_h, fill=(0.94, 0.96, 0.99), stroke=HAIRLINE, line_width=0.6)
            self.page.text(x + 10, self.y + 24, _pdf_safe(value), pdf.FONT_BOLD, 18, BLUE)
            self.page.text(x + 10, self.y + 38, _pdf_safe(label), pdf.FONT_REGULAR, 8, MUTED)
        self.y += box_h + 10

    def week_grid(self, summary: PlanSummary) -> None:
        """Typical week: Mon-Fri columns (plus weekend days if used), hours on the left."""
        entries = _grid_entries(summary)
        if not entries:
            self.paragraph("Keine wiederkehrenden Termine mit Wochentag und Zeit vorhanden.", color=MUTED)
            return
        days = sorted({e["day"] for e in entries} | set(range(5)))
        first_hour = max(6, min(8, min(e["start"] for e in entries) // 60))
        last_hour = min(22, max(18, -(-max(e["end"] for e in entries) // 60)))
        hour_h = 25.0
        axis_w = 34.0
        head_h = 16.0
        grid_h = (last_hour - first_hour) * hour_h
        self.ensure(head_h + grid_h + 8)
        x0 = self.MARGIN_X + axis_w
        col_w = (self.width - axis_w) / len(days)
        y0 = self.y + head_h
        page = self.page
        for i, day in enumerate(days):
            page.text(x0 + i * col_w + 4, self.y + 11, WEEKDAY_LABELS[day], pdf.FONT_BOLD, 8, NIGHT)
        for hour in range(first_hour, last_hour + 1):
            y = y0 + (hour - first_hour) * hour_h
            page.line(x0, y, x0 + col_w * len(days), y, HAIRLINE, 0.4)
            page.text(self.MARGIN_X, y + 3, f"{hour:02d}:00", pdf.FONT_REGULAR, 7, MUTED)
        for i in range(len(days) + 1):
            page.line(x0 + i * col_w, y0, x0 + i * col_w, y0 + grid_h, HAIRLINE, 0.4)

        for i, day in enumerate(days):
            day_entries = sorted((e for e in entries if e["day"] == day), key=lambda e: (e["start"], e["end"]))
            for entry, lane, lanes in _assign_lanes(day_entries):
                bw = (col_w - 4) / lanes
                bx = x0 + i * col_w + 2 + lane * bw
                by = y0 + (entry["start"] - first_hour * 60) / 60 * hour_h
                bh = max(8.0, (entry["end"] - entry["start"]) / 60 * hour_h - 1)
                color = COURSE_COLORS[entry["color"] % len(COURSE_COLORS)]
                if entry["open"]:
                    # still-open group: drawn as an outline, the exact group is not known yet
                    page.rect(bx, by, bw - 1, bh, fill=WHITE, stroke=color, line_width=1.2)
                    text_color = color
                else:
                    page.rect(bx, by, bw - 1, bh, fill=color, stroke=WHITE, line_width=0.6)
                    text_color = WHITE
                texts = [(entry["code"], pdf.FONT_BOLD)]
                if bw >= 46:  # the time does not fit into very narrow lanes
                    texts.append((entry["time"], pdf.FONT_REGULAR))
                if entry["count"] > 1:
                    texts.append((f"{entry['count']}x", pdf.FONT_REGULAR))
                for n, (txt, font) in enumerate(texts):
                    ty = by + 7 + n * 7.5
                    if ty > by + bh:
                        break
                    safe = _pdf_safe(txt)
                    size = 6.5
                    while size > 5 and pdf.text_width(safe, font, size) > bw - 4:
                        size -= 0.5  # shrink a long course code instead of cutting it off
                    page.text(bx + 2, ty, pdf.truncate_to_width(safe, font, size, bw - 4, ""), font, size, text_color)
        self.y = y0 + grid_h + 8

        # legend: which colour is which course (only courses present in the grid)
        legend: dict[int, str] = {}
        for course in summary.courses:
            if any(e["color"] == course.color_index for e in entries):
                legend[course.color_index] = course.label
        col = 0
        col_width = self.width / 2
        for color_index, label in sorted(legend.items()):
            if col == 0:
                self.ensure(12)
            x = self.MARGIN_X + col * col_width
            page = self.page
            page.rect(x, self.y + 1, 8, 8, fill=COURSE_COLORS[color_index % len(COURSE_COLORS)])
            page.text(
                x + 12,
                self.y + 8,
                pdf.truncate_to_width(_pdf_safe(label), pdf.FONT_REGULAR, 8, col_width - 18),
                pdf.FONT_REGULAR,
                8,
                TEXT,
            )
            if col == 1:
                self.y += 12
            col = 1 - col
        if col == 1:
            self.y += 12
        note = "Die Zahl (z. B. 6x) ist die Anzahl Termine im Semester."
        if any(e["open"] for e in entries):
            note += " Umrandete Blöcke: Gruppe noch offen, die Zeit hängt von deiner Gruppe ab."
        self.paragraph(note, 7.5, color=MUTED, after=2)


def _grid_entries(summary: PlanSummary) -> list[dict[str, Any]]:
    """
    Blocks of the typical-week grid. Recurring windows (seen 2+ times) are
    drawn; a course whose every window is a one-off is drawn with all of
    them, so no chosen course is missing from the grid.
    """
    entries: list[dict[str, Any]] = []
    for course in summary.courses:
        patterns = [p for p in course.patterns if p.count != 1] or course.patterns
        for p in patterns:
            entries.append(
                {
                    "day": p.weekday_index,
                    "start": p.start.hour * 60 + p.start.minute,
                    "end": max(p.end.hour * 60 + p.end.minute, p.start.hour * 60 + p.start.minute + 15),
                    "code": course.code,
                    "time": _time_label(p.start, p.end),
                    "count": p.count,
                    "color": course.color_index,
                    "open": course.group_open and p.count == 0,
                }
            )
    return entries


def _assign_lanes(entries: list[dict[str, Any]]) -> list[tuple[dict[str, Any], int, int]]:
    """Place overlapping blocks of one day side by side: (entry, lane, lanes in its cluster)."""
    result: list[tuple[dict[str, Any], int, int]] = []
    cluster: list[tuple[dict[str, Any], int]] = []
    lane_ends: list[int] = []
    cluster_end = -1

    def flush() -> None:
        for entry, lane in cluster:
            result.append((entry, lane, max(1, len(lane_ends))))

    for entry in entries:
        if cluster and entry["start"] >= cluster_end:
            flush()
            cluster, lane_ends = [], []
        lane = next((i for i, end in enumerate(lane_ends) if end <= entry["start"]), None)
        if lane is None:
            lane_ends.append(entry["end"])
            lane = len(lane_ends) - 1
        else:
            lane_ends[lane] = entry["end"]
        cluster.append((entry, lane))
        cluster_end = max(cluster_end, entry["end"])
    flush()
    return result


def _iso_week_label(day: date) -> str:
    monday = day - timedelta(days=day.weekday())
    sunday = monday + timedelta(days=6)
    return f"KW {day.isocalendar()[1]}  ·  {monday.strftime('%d.%m.')}–{sunday.strftime('%d.%m.%Y')}"


def _time_label(start: time, end: time) -> str:
    """"08:15–10:00" with a proper en dash (the PDF fonts have one; the screen texts keep a plain hyphen)."""
    return f"{start.strftime('%H:%M')}–{end.strftime('%H:%M')}"


def generate_plan_pdf(
    summary: PlanSummary,
    *,
    title: str = "Mein Stundenplan",
    created: datetime | None = None,
    compress: bool = True,
) -> bytes:
    """
    Render `summary` as an A4 PDF and return its bytes. An empty summary
    yields a one-page document saying that nothing is selected (never an
    exception - the caller decides whether to offer the download at all).
    `compress=False` keeps the page streams readable (used by the tests).
    """
    created = created or datetime.now()
    doc = pdf.PdfDocument(
        title=title,
        author="ZHAW Stundenplan-Planer",
        subject="Zusammenfassung",
        created=created,
        compress=compress,
    )
    flow = _Flow(doc)
    page = flow.page

    # --- title block -----------------------------------------------------
    page.text(flow.MARGIN_X, flow.y + 18, _pdf_safe(title), pdf.FONT_BOLD, 20, NIGHT)
    flow.y += 28
    period = format_period(summary.first_date, summary.last_date)
    sub = "Zusammenfassung" + (f"  ·  Semesterzeitraum {period}" if period else "")
    page.text(flow.MARGIN_X, flow.y + 9, _pdf_safe(sub), pdf.FONT_REGULAR, 10, MUTED)
    flow.y += 14
    page.text(
        flow.MARGIN_X,
        flow.y + 9,
        _pdf_safe(f"Erstellt am {created.strftime('%d.%m.%Y')} mit dem Stundenplan-Planer MSc Psychologie (ZHAW)"),
        pdf.FONT_REGULAR,
        8,
        MUTED,
    )
    flow.y += 20

    if summary.is_empty:
        flow.paragraph("Es sind noch keine Module oder Kurse ausgewählt.", 11)
        flow.paragraph(CALENDAR_DISCLAIMER, 8, color=MUTED)
        return _finish(doc, created, title)

    courses = summary.courses
    flow.kpi_boxes(
        [
            (str(len(summary.modules)), "Module"),
            (str(len(courses)), "Kurse"),
            (str(len(summary.regular_sessions)), "Termine"),
            (str(len(summary.exams)), "Prüfungen"),
            (str(len(summary.conflicts)), "Überschneidungen"),
        ]
    )

    flow.paragraph(
        "Inhalt:  1 Module und Kurse  ·  2 Prüfungstermine  ·  3 Typische Woche  ·  4 Überschneidungen  ·  5 Alle Termine",
        8.5,
        color=MUTED,
        after=1,
    )
    flow.paragraph(
        "Die kleine Farbmarke vor einem Kurs ist dieselbe Farbe wie in der typischen Woche (Abschnitt 3).",
        8.5,
        color=MUTED,
        after=8,
    )

    # --- attention notes ---------------------------------------------------
    notes = _attention_notes(summary)
    if notes:
        flow.note_box("Wichtig", notes)

    has_rooms = any(s.room for s in summary.sessions)

    # --- 1. modules and courses ----------------------------------------------
    flow.heading("1  Gewählte Module und Kurse")
    exam_dates: dict[str, list[str]] = {}
    for exam in summary.exams:
        label = exam.datum.strftime("%d.%m.") if exam.datum else "ohne Datum"
        if label not in exam_dates.setdefault(exam.course_code, []):
            exam_dates[exam.course_code].append(label)
    show_info = any(c.groups or c.group_open or c.code in exam_dates for c in courses)
    if show_info:
        columns = [
            ("Kurs", 54, "l"),
            ("Titel", 130, "l"),
            ("Wann (typische Woche)", 126, "l"),
            ("Dozent:in", 105, "l"),
            ("Gruppe / Prüfung", 96, "l"),
        ]
    else:
        columns = [("Kurs", 54, "l"), ("Titel", 162, "l"), ("Wann (typische Woche)", 150, "l"), ("Dozent:in", 145, "l")]
    for module in summary.modules:
        flow.ensure(70)
        flow.heading(module.label, 2)
        rows = []
        for course in module.courses:
            title_text = course.title + (" (Zusatzmodul)" if course.zusatz else "")
            row = [
                _Cell(course.code, bold=True, chip=course.color_index),
                title_text,
                _when_text(course),
                _lecturer_text(course.lecturers) or "–",
            ]
            if show_info:
                row.append(_info_text(course, exam_dates.get(course.code, [])) or "–")
            rows.append(row)
        flow.table(columns, rows)

    # --- 2. exams ------------------------------------------------------------
    flow.heading("2  Prüfungstermine")
    exams = summary.exams
    if not exams:
        flow.paragraph("In deiner Auswahl sind keine Prüfungstermine enthalten.", color=MUTED)
    else:
        exam_rows = []
        for exam in exams:
            marks = (" *" if exam.slot_open else "") + (" **" if exam.merged > 1 else "")
            row = [
                _Cell(exam.datum.strftime("%d.%m.%Y") if exam.datum else "ohne Datum", bold=True),
                WEEKDAY_SHORT[exam.weekday_index],
                _time_label(exam.start, exam.end),
                _Cell(exam.course_code, bold=True, chip=exam.course_color),
                f"{exam.title}{marks}",
            ]
            if has_rooms:
                row.append(exam.room or "–")
            exam_rows.append(row)
        flow.table(
            [("Datum", 62, "l"), ("Tag", 28, "l"), ("Zeit", 64, "l"), ("Kurs", 60, "l"), ("Prüfung", 227 if has_rooms else 297, "l")]
            + ([("Raum", 70, "l")] if has_rooms else []),
            exam_rows,
        )
        if any(e.slot_open for e in exams):
            flow.paragraph(
                "* Zu dieser Prüfung gibt es mehrere Termine unter demselben Titel. Vermutlich hast du nur einen "
                "davon (z. B. eigenes Zeitfenster) - bitte in der Vorlesung bzw. in myZHAW nachschauen.",
                8,
                color=MUTED,
            )
        if any(e.merged > 1 for e in exams):
            flow.paragraph(
                "** Dieser Termin gilt für mehrere Gruppen bzw. Durchführungen und ist hier nur einmal aufgeführt.",
                8,
                color=MUTED,
            )

    # --- 3. typical week -----------------------------------------------------
    if flow.BOTTOM - flow.y < 350:
        flow.new_page()  # the weekly plan should sit on one page, heading and grid together
    flow.heading("3  Typische Woche")
    flow.paragraph(
        "Wiederkehrende Zeitfenster deiner Kurse. Einzelne Ausnahmen und einmalige Termine stehen in der Terminliste "
        "(Abschnitt 5).",
        8.5,
        color=MUTED,
    )
    flow.week_grid(summary)

    # --- 4. conflicts --------------------------------------------------------
    flow.heading("4  Überschneidungen")
    if not summary.conflicts:
        flow.paragraph("Keine zeitlichen Überschneidungen zwischen deinen gewählten Kursen.", color=TEXT)
    else:
        flow.paragraph(
            "Bei diesen Kursen liegen Termine gleichzeitig - du kannst nicht beide besuchen. Mögliche Lösung: eine "
            "andere Gruppe wählen oder einen der Kurse in einem anderen Semester belegen. Kurse derselben "
            "Veranstaltung (z. B. verschiedene Gruppen) zählen nicht als Überschneidung.",
            8.5,
            color=MUTED,
        )
        conflict_rows = []
        for conflict in summary.conflicts:
            when = conflict.when or (conflict.dates[0] if conflict.dates else "")
            if conflict.group_dependent:
                when += " (nur bei dieser Gruppenwahl)"
            if conflict.tentative:
                when += " (evtl. nicht zutreffend)"
            conflict_rows.append([conflict.a, conflict.b, when, str(conflict.count)])
        flow.table(
            [("Kurs A", 140, "l"), ("Kurs B", 140, "l"), ("Erstes Beispiel", 190, "l"), ("Anzahl", 41, "r")],
            conflict_rows,
        )

    # --- 5. all dates --------------------------------------------------------
    flow.heading("5  Alle Termine nach Kalenderwoche")
    rows: list[Any] = []
    current_week: tuple[int, int] | None = None
    undated_band_added = False
    for s in summary.sessions:
        if s.datum is not None:
            week = s.datum.isocalendar()[:2]
            if week != current_week:
                rows.append(_Band(_iso_week_label(s.datum)))
                current_week = week
            date_text = s.datum.strftime("%d.%m.")
        else:
            if not undated_band_added:
                rows.append(_Band("Ohne Datum (nur Wochentag und Zeit laut Kursliste)"))
                undated_band_added = True
            date_text = "–"
        title_text = s.title + (f" - {s.group}" if s.group and not s.alternatives else "")
        if s.alternatives:
            title_text += f" - {_alternatives_text(s.alternatives)} (eine davon)"
        flags = []
        if s.is_exam:
            flags.append("Prüfung" + (" *" if s.slot_open else "") + (" **" if s.merged > 1 else ""))
        if s.in_conflict:
            flags.append("Konflikt mit " + s.conflict_with if s.conflict_with else "Konflikt")
        row = [
            date_text,
            WEEKDAY_SHORT[s.weekday_index],
            _time_label(s.start, s.end),
            _Cell(s.course_code, bold=True, chip=s.course_color),
            _Cell(title_text, bold=s.is_exam),
        ]
        if has_rooms:
            row.append(s.room or "–")
        row.append(_Cell(" · ".join(flags), bold=True, color=CORAL) if flags else "")
        rows.append(row)
    flow.table(
        [("Datum", 38, "l"), ("Tag", 24, "l"), ("Zeit", 62, "l"), ("Kurs", 56, "l"), ("Titel / Gruppe", 205 if has_rooms else 249, "l")]
        + ([("Raum", 44, "l")] if has_rooms else [])
        + [("Hinweis", 82 if has_rooms else 82, "l")],
        rows,
        size=7.5,
        highlight_color=CORAL,
    )
    flow.paragraph(CALENDAR_DISCLAIMER, 8, font=pdf.FONT_ITALIC, color=MUTED)
    return _finish(doc, created, title)


def _when_text(course: PlanCourse) -> str:
    """When a course typically takes place: weekday + time (+ how often), then period and session count."""
    patterns = [p for p in course.patterns if p.count != 1] or course.patterns
    one_offs = len(course.patterns) - len([p for p in course.patterns if p.count != 1])
    lines = []
    for p in patterns[:4]:
        times = _time_label(p.start, p.end)
        lines.append(f"{WEEKDAY_SHORT[p.weekday_index]} {times}" + (f" ({p.count}×)" if p.count > 1 else ""))
    if len(patterns) > 4:
        lines.append(f"+ {len(patterns) - 4} weitere Zeitfenster")
    if patterns is not course.patterns and one_offs:
        lines.append(f"+ {one_offs} Einzeltermin{'e' if one_offs != 1 else ''}")
    if course.group_open and course.sessions_per_group:
        lines.append("(je nach Gruppe)")
    if not lines:
        lines.append("nur Prüfung" if course.exams else "ohne Zeitangabe")
    period = format_period(course.first_date, course.last_date)
    count = (
        f"{course.sessions} Termin{'e' if course.sessions != 1 else ''}"
        + (" je Gruppe" if course.sessions_per_group else "")
        if course.sessions
        else ""
    )
    tail = " · ".join(part for part in (period, count) if part)
    if tail:
        lines.append(tail)
    return "\n".join(lines)


def _info_text(course: PlanCourse, exam_dates: list[str]) -> str:
    """Group and exam information of a course for the "Gruppe / Prüfung" column."""
    lines = []
    if course.group_open:
        lines.append("Gruppe noch offen" + (f" ({len(course.groups)} Gruppen)" if len(course.groups) >= 2 else ""))
    elif course.groups:
        lines.append(", ".join(course.groups))
    if exam_dates:
        lines.append("Prüfung: " + ", ".join(exam_dates[:3]) + (" u. a." if len(exam_dates) > 3 else ""))
    return "\n".join(lines)


def _lecturer_text(lecturers: list[str]) -> str:
    """Up to three whole names (never cut in the middle of a name), then "u. a."."""
    text = "; ".join(lecturers[:3])
    return text + (" u. a." if len(lecturers) > 3 else "")


def _alternatives_text(groups: list[str]) -> str:
    """"Gruppe A / Gruppe B" - at most four, then how many more."""
    shown = " / ".join(groups[:4])
    return shown + (f" u. a. ({len(groups)})" if len(groups) > 4 else "")


def _attention_notes(summary: PlanSummary) -> list[str]:
    notes: list[str] = []
    if summary.conflicts:
        n = len(summary.conflicts)
        notes.append(f"{n} Überschneidung{'en' if n != 1 else ''} zwischen Kursen - Details in Abschnitt 4.")
    if summary.undecided_courses:
        titles = {c.code: c.label for c in summary.courses}
        named = "; ".join(titles.get(code, code) for code in summary.undecided_courses)
        notes.append(
            f"Gruppe noch nicht gewählt bei: {named}. Jedes Zeitfenster der Gruppen steht in diesem Plan nur einmal "
            "(\"eine davon\"), die Termine sind je Gruppe gezählt. Sobald du deine Gruppe kennst: Auswahl anpassen "
            "und den Plan neu erstellen. Der Kalenderexport enthält vorläufig alle Gruppen."
        )
    if summary.slot_exam_courses:
        notes.append(
            "Mehrere Prüfungstermine mit gleichem Titel bei: "
            + ", ".join(summary.slot_exam_courses)
            + " (vermutlich nur ein Zeitfenster pro Person)."
        )
    if summary.undated_count:
        notes.append(
            f"{summary.undated_count} Termin{'e' if summary.undated_count != 1 else ''} ohne Datum in der Kursliste - "
            "nur Wochentag und Zeit bekannt."
        )
    return notes


def _finish(doc: pdf.PdfDocument, created: datetime, title: str = "") -> bytes:
    """Colour bar on top of every page, running title from page 2 on, footer with page numbers, then serialize."""
    total = len(doc.pages)
    for number, page in enumerate(doc.pages, start=1):
        page.rect(0, 0, pdf.A4_WIDTH, 6, fill=BLUE)
        if number > 1 and title:
            # A loose printed sheet still says whose plan it is.
            page.text(_Flow.MARGIN_X, 30, _pdf_safe(title), pdf.FONT_BOLD, 8, NIGHT)
        y = pdf.A4_HEIGHT - 28
        page.line(_Flow.MARGIN_X, y - 10, pdf.A4_WIDTH - _Flow.MARGIN_X, y - 10, HAIRLINE, 0.5)
        page.text(
            _Flow.MARGIN_X,
            y,
            "Stundenplan-Planer MSc Psychologie (ZHAW) - inoffiziell, ohne Gewähr",
            pdf.FONT_REGULAR,
            7.5,
            MUTED,
        )
        label = f"Seite {number} von {total}"
        page.text(
            pdf.A4_WIDTH - _Flow.MARGIN_X - pdf.text_width(label, pdf.FONT_REGULAR, 7.5),
            y,
            label,
            pdf.FONT_REGULAR,
            7.5,
            MUTED,
        )
    return doc.render()


def generate_plan_document(
    modules: Iterable[Any],
    *,
    undecided_courses: Iterable[str] = (),
    module_key: Callable[[Any], str] | None = None,
    module_label: Callable[[str, list[Any]], str] | None = None,
    variant_label: Callable[[Any], str] | None = None,
    title_of: Callable[[Any], str] | None = None,
    title: str = "Mein Stundenplan",
    created: datetime | None = None,
    compress: bool = True,
) -> bytes:
    """Convenience: build_plan_summary() + generate_plan_pdf() in one call."""
    summary = build_plan_summary(
        modules,
        undecided_courses=undecided_courses,
        module_key=module_key,
        module_label=module_label,
        variant_label=variant_label,
        title_of=title_of,
    )
    return generate_plan_pdf(summary, title=title, created=created, compress=compress)
