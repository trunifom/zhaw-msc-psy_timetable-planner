"""
ZHAW MSc Psychology - Timetable Planner (Export Layer)
Description: Turns a list of validated `ZHAWModule` objects (models.py)
into downloadable files - an Excel/XLSX schedule and an RFC5545 calendar
(.ics) that Outlook/Google/Apple Calendar and any other standard calendar
app can import.

Everything here works purely in-memory (`io.BytesIO`) and returns raw
`bytes` - nothing is ever written to disk, matching the app's "no data
persistence" privacy stance (see README.md "Datenschutz").

ICS design notes (see `generate_ics_download`'s docstring for the full
rationale): every module produces exactly one calendar event, in local
Europe/Zurich time converted to UTC (no external timezone dependency),
folded to RFC5545's 75-octet line length, with exams visually marked and
given extra reminders, and category tags that let supporting calendar
apps auto-color events by course.
"""

import pandas as pd
import io
import re
import logging
from datetime import datetime, date, time, timedelta, timezone
from typing import Iterable, Any

from course_logic import _split_course_variant

# Same self-contained per-module logging pattern as data_loader.py/app.py -
# see app.py's "0. LOGGING" section for why (Streamlit never surfaces this
# in the UI; it only ever reaches the terminal running `streamlit run`).
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)
if not logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s'))
    logger.addHandler(_handler)


# Control characters (except line breaks, handled separately) can never appear
# in an ICS text value; a bare CR or a Unicode line separator would otherwise
# start a new content line, i.e. let uploaded text forge calendar properties.
_ICS_DROP = {code: None for code in (*range(0, 9), 11, 12, *range(14, 32), 127, *range(128, 160))}
_ICS_LINE_BREAKS = (chr(13) + chr(10), chr(13), chr(0x2028), chr(0x2029))


def _strip_control_characters(value: Any) -> Any:
    """Remove control characters from a text cell (other values pass through unchanged)."""
    if not isinstance(value, str):
        return value
    return value.translate(_ICS_DROP)


def _escape_ics_text(value: str) -> str:
    """Escape text according to RFC5545 for ICS payloads (also neutralises control characters)."""
    text = str(value)
    for line_break in _ICS_LINE_BREAKS:
        text = text.replace(line_break, chr(10))
    text = text.translate(_ICS_DROP)
    return (
        text.replace(chr(92), chr(92) * 2)
        .replace(";", chr(92) + ";")
        .replace(",", chr(92) + ",")
        .replace(chr(10), chr(92) + "n")
    )


def _fold_ics_line(line: str) -> str:
    """
    Fold a content line to a maximum of 75 octets per RFC5545 (section 3.1),
    with continuation lines prefixed by a single space. Strict calendar
    clients (e.g. Outlook) can silently truncate or reject long unfolded
    lines, which is why SUMMARY/DESCRIPTION lines need this once real
    module details are appended.
    """
    encoded = line.encode("utf-8")
    if len(encoded) <= 75:
        return line

    segments = []
    start = 0
    limit = 75
    while start < len(encoded):
        end = min(start + limit, len(encoded))
        # Never split in the middle of a multi-byte UTF-8 sequence.
        while end < len(encoded) and (encoded[end] & 0xC0) == 0x80:
            end -= 1
        segments.append((" " if start else "") + encoded[start:end].decode("utf-8"))
        start = end
        limit = 74  # continuation lines: 1 leading space + 74 content octets = 75 total
    return "\r\n".join(segments)


def _last_sunday(year: int, month: int) -> date:
    """Return the date of the last Sunday in the given month/year."""
    next_month = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    last_day = next_month - timedelta(days=1)
    return last_day - timedelta(days=(last_day.weekday() - 6) % 7)


def _is_zurich_dst(local_dt: datetime) -> bool:
    """EU DST rule: clocks go forward last Sunday of March 02:00, back last Sunday of October 03:00."""
    dst_start = datetime.combine(_last_sunday(local_dt.year, 3), time(2, 0))
    dst_end = datetime.combine(_last_sunday(local_dt.year, 10), time(3, 0))
    return dst_start <= local_dt < dst_end


def _zurich_to_utc(local_dt: datetime) -> datetime:
    """
    Convert a naive Europe/Zurich wall-clock datetime to UTC.
    Implemented without zoneinfo/pytz so it works without an IANA tzdata
    package being installed (notably on plain Windows Python installs).
    """
    offset = timedelta(hours=2) if _is_zurich_dst(local_dt) else timedelta(hours=1)
    return local_dt - offset


def _clean_field(value: Any) -> str | None:
    """Return a trimmed string, or None if the value is empty/a placeholder."""
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.upper() == "N/A":
        return None
    return text


def _format_number(value: Any) -> str | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return f"{number:g}"


def _group_slug(module: Any) -> str:
    """Slug of the row's group/variant marker ("gruppe-a"); "" for rows without one."""
    _base, variant, _is_exam = _split_course_variant(str(getattr(module, "modulname", "") or ""))
    variant = (variant or "").strip()
    if not variant or variant.upper() in ("STANDARD", "PRUEFUNG", "PRÜFUNG"):
        return ""
    return re.sub(r"[^A-Za-z0-9]+", "-", variant).strip("-").lower()


def _uid_base(module: Any) -> str:
    """Build a stable, mostly-ASCII UID fragment (course code preferred over a raw counter)."""
    raw = (
        _clean_field(getattr(module, "kurs_nr", None))
        or _clean_field(getattr(module, "modul_nr", None))
        or getattr(module, "modulname", "modul")
    )
    slug = re.sub(r"[^A-Za-z0-9]+", "-", str(raw)).strip("-").lower()
    return slug or "modul"


_EXAM_SUFFIX_RE = re.compile(r"\s*/\s*PR(?:UE|U|Ü)FUNG\s*$", re.IGNORECASE)


# Notes the app cannot be sure about. The developer is a student and gives no
# guarantee for the source data, so every text says "should/could" and points
# to the official places (lecture announcement, myZHAW).
NOTE_EXAM_SLOT = (
    "Hinweis: Zu dieser Prüfung gibt es mehrere Termine. Vermutlich hast du nur einen davon "
    "(z. B. eine Einzelprüfung mit eigenem Zeitfenster). Dein Zeitfenster sollte in der Vorlesung "
    "bekannt gegeben werden, sonst bitte in myZHAW nachschauen."
)
NOTE_GROUP_UNDECIDED = (
    "Hinweis: Du hattest deine Gruppe noch nicht gewählt - dieser Termin könnte zu einer "
    "anderen Gruppe gehören. Nach der Einteilung bitte neu exportieren."
)
CALENDAR_DISCLAIMER = (
    "Angaben ohne Gewähr (inoffizielles Studierendenprojekt). Massgebend sind myZHAW und die "
    "Ankündigungen in der Vorlesung."
)


# Calendar appearance. What an .ics file can do about colours is limited and
# differs per app (researched 2026-12):
#  - Outlook imports CATEGORIES (comma separated, parameters ignored) as
#    categories and takes NO colour from the file; the student assigns a colour
#    to a category once (right-click an event -> Categorize), after which every
#    event of that category follows. Hence readable category names.
#  - RFC 7986 COLOR (a CSS3 colour name) per event is honoured by some apps
#    (e.g. GNOME Calendar, partly Thunderbird); others ignore it without harm.
#  - Google Calendar takes no per-event colour from a file; the colour is a
#    property of the whole imported calendar (X-APPLE-CALENDAR-COLOR /
#    X-WR-CALCOLOR are the de-facto hints for it, ZHAW blue here).
CATEGORY_EXAM = "ZHAW Prüfung"
CATEGORY_LESSON = "ZHAW Unterricht"
CALENDAR_COLOR_HEX = "#0064A6"  # ZHAW Blau
EXAM_COLOR_NAME = "red"
# CSS3 names, in the order of plan_document.COURSE_COLORS (nearest match), without red tones
# so an exam never looks like a lesson.
COURSE_COLOR_NAMES = (
    "steelblue", "mediumvioletred", "seagreen", "darkorchid", "midnightblue", "chocolate", "teal",
    "darkolivegreen", "slategray", "brown", "olivedrab", "mediumpurple", "sienna",
)


def _course_code(module: Any) -> str:
    return _clean_field(getattr(module, "kurs_nr", None)) or _clean_field(getattr(module, "modul_nr", None)) or ""


def _natural_sort_key(text: str) -> list[Any]:
    return [int(part) if part.isdigit() else part.lower() for part in re.split("([0-9]+)", text)]


def course_color_names(modules: Iterable) -> dict[str, str]:
    """
    course code -> CSS3 colour name for the calendar's COLOR property. Deterministic
    (natural order of the codes), so the same selection always gets the same colours.
    """
    codes = sorted({_course_code(m) for m in modules if _course_code(m)}, key=_natural_sort_key)
    return {code: COURSE_COLOR_NAMES[i % len(COURSE_COLOR_NAMES)] for i, code in enumerate(codes)}


def _exam_slot_key(module: Any) -> tuple[str, str]:
    course = _clean_field(getattr(module, "kurs_nr", None)) or _clean_field(getattr(module, "modul_nr", None)) or ""
    return (course, str(getattr(module, "modulname", "") or "").strip().lower())


def multi_slot_exam_keys(modules: Iterable) -> set[tuple[str, str]]:
    """
    (course, title) of exams that appear with 2+ dates under the very same
    title (FS27: A11-5 morning/afternoon, OEB11-1 six half-days). The source
    does not say whether all dates apply or whether each student is given one
    time slot, so they are only flagged - never merged or dropped.
    """
    counts: dict[tuple[str, str], int] = {}
    for module in modules:
        if getattr(module, "ist_pruefung", False):
            key = _exam_slot_key(module)
            counts[key] = counts.get(key, 0) + 1
    return {key for key, n in counts.items() if n >= 2}


def module_notes(
    module: Any,
    slot_exam_keys: Iterable[tuple[str, str]] = (),
    undecided_courses: Iterable[str] = (),
) -> list[str]:
    """Uncertainty notes for one row; shared by the ICS description and the Excel "Hinweis" column."""
    notes: list[str] = []
    if getattr(module, "ist_pruefung", False) and _exam_slot_key(module) in set(slot_exam_keys):
        notes.append(NOTE_EXAM_SLOT)
    kurs_nr = _clean_field(getattr(module, "kurs_nr", None))
    if kurs_nr and kurs_nr in set(undecided_courses) and not getattr(module, "ist_pruefung", False):
        notes.append(NOTE_GROUP_UNDECIDED)
    return notes


def _event_summary(module: Any, has_date: bool, slot_open: bool = False, group_open: bool = False) -> str:
    """
    Keep the title short for narrow calendar-grid views. Only genuine
    exceptions (exam, missing date) get a visual marker - regular sessions
    stay undecorated so the exceptions actually stand out.
    """
    name = _clean_field(getattr(module, "modulname", None)) or "Modul"
    is_exam = bool(getattr(module, "ist_pruefung", False))
    if is_exam:
        # Source names often already end in "/ Pruefung" (ZHAW export
        # convention); drop it here since the marker below says the same.
        name = _EXAM_SUFFIX_RE.sub("", name) or name
    if is_exam and not has_date:
        return f"⚠ Prüfung (Datum unbekannt): {name}"
    if is_exam and slot_open:
        return f"⚠ Prüfung (Zeitfenster offen): {name}"
    if is_exam:
        return f"⚠ Prüfung: {name}"
    if not has_date:
        return f"⚠ Kein Datum: {name}"
    if group_open:
        return f"{name} (Gruppe offen)"
    return name


def _event_description(module: Any, has_date: bool, notes: Iterable[str] = ()) -> str:
    """
    Build a multi-line description, most actionable/relevant info first.
    Details already visible elsewhere in the calendar UI (start/end time
    for a properly dated event) are left out to avoid clutter.
    """
    lines: list[str] = []
    for note in notes:
        lines.extend([note, ""])

    if not has_date:
        wochentag = getattr(module, "wochentag", None)
        wochentag_label = str(getattr(wochentag, "value", wochentag) or "").capitalize()
        start_time = getattr(module, "startzeit", None)
        end_time = getattr(module, "endzeit", None)
        lines.append(
            "Hinweis: Für dieses Modul liegt in der Kursliste kein Datum vor. "
            "Bitte Wochentag und Zeit mit myZHAW abgleichen."
        )
        if wochentag_label and start_time and end_time:
            lines.append(f"Laut Kursliste: {wochentag_label}, {start_time.strftime('%H:%M')}-{end_time.strftime('%H:%M')}")
        lines.append("")

    dozierende = _clean_field(getattr(module, "dozierende", None))
    modul_nr = _clean_field(getattr(module, "modul_nr", None))
    kurs_nr = _clean_field(getattr(module, "kurs_nr", None))
    modultyp = _clean_field(getattr(module, "modultyp", None))
    ects = getattr(module, "ects", None)
    attendance = _format_number(getattr(module, "anwesenheitspflicht_prozent", None))
    ist_pruefung = getattr(module, "ist_pruefung", False)

    if dozierende:
        lines.append(f"Dozent:in: {dozierende}")

    if modul_nr and kurs_nr and modul_nr != kurs_nr:
        lines.append(f"Modul/Kurs: {modul_nr} / {kurs_nr}")
    elif kurs_nr:
        lines.append(f"Kurs-Nr: {kurs_nr}")
    elif modul_nr:
        lines.append(f"Modul-Nr: {modul_nr}")

    if modultyp:
        lines.append(f"Modulart: {modultyp}")
    if ects:  # 0 = not stated in the source file (e.g. FS27 has no ECTS column)
        lines.append(f"ECTS: {ects}")
    if attendance is not None:
        lines.append(f"Anwesenheitspflicht: {attendance}%")
    if ist_pruefung:
        lines.append("Prüfung: Ja")
    if getattr(module, "ist_zusatzmodul", False):
        # A Passerelle student's supplementary-module sessions look
        # identical to their main-list sessions once exported into a
        # calendar app, so this line is the only place that distinction
        # survives outside the app itself.
        lines.append("Zusatzmodul (Passerelle)")

    return "\n".join(lines)

def prepare_timetable_for_export(schedule_data: Iterable, undecided_courses: Iterable[str] = ()) -> pd.DataFrame:
    """
    Transformiert die internen Datenstrukturen (z.B. aus models.py)
    in einen flachen pandas DataFrame, der optimal für den Export ist.

    Feeds `generate_excel_download` below - this is the Excel/XLSX export
    path only (the ICS/calendar path further down builds its own text
    directly from the ZHAWModule objects, it doesn't go through this
    DataFrame). Accepts either real `ZHAWModule` objects (detected via
    `hasattr(item, "to_ui_dict")`, duck-typed rather than isinstance-checked
    so any object with that method works) or plain dicts, so callers that
    already have a dict-shaped row don't need to wrap it in a ZHAWModule
    just to export it.

    Pilot feedback (2026-12): the sheet is CHRONOLOGICAL (Datum, then
    start time, then module name; undated rows last) instead of following
    the order of the student's selection (= grouped by module), and "Datum"/
    "Von"/"Bis" are real `date`/`time` objects (not text), so Excel itself
    can sort and filter them. Columns start with what a beginner looks for
    first (Datum, Tag, Von, Bis, Modul). Plain-dict rows are appended
    unsorted after the module rows.
    """
    module_rows = []
    dict_rows = []
    schedule_data = list(schedule_data)
    slot_keys = multi_slot_exam_keys(i for i in schedule_data if hasattr(i, "to_ui_dict"))
    for item in schedule_data:
        if hasattr(item, "to_ui_dict"):
            datum_value = getattr(item, "datum", None)
            module_rows.append(
                {
                    "Datum": datum_value,
                    "Tag": getattr(item.wochentag, "value", item.wochentag).capitalize(),
                    "KW": datum_value.isocalendar()[1] if datum_value else None,
                    "Von": item.startzeit,
                    "Bis": item.endzeit,
                    "Modul": item.modulname,
                    "Raum": item.raum,
                    "Dozent:in": item.dozierende,
                    "Prüfung": "Ja" if getattr(item, "ist_pruefung", False) else "Nein",
                    "ECTS": item.ects,
                    "Typ": item.modultyp,
                    "Modul-Nr": getattr(item, "modul_nr", None) or "",
                    "Kurs-Nr": getattr(item, "kurs_nr", None) or "",
                    # Hardcoded German like every other column here, since
                    # this file has no i18n dependency at all (unlike
                    # app.py's in-UI tables via t()/c()).
                    "Quelle": "Zusatzmodul" if getattr(item, "ist_zusatzmodul", False) else "Hauptliste",
                    "Hinweis": " ".join(module_notes(item, slot_keys, undecided_courses)),
                }
            )
        elif isinstance(item, dict):
            dict_rows.append(item)

    # Chronological; rows without a date go last (date.max), ties by time/name.
    module_rows.sort(
        key=lambda r: (
            r["Datum"] is None,
            r["Datum"] or date.max,
            r["Von"] or time.min,
            str(r["Modul"]).lower(),
        )
    )

    df = pd.DataFrame(module_rows + dict_rows)
    if df.empty:
        return df

    # Source files without a room column (FS27) leave the placeholder "N/A"
    # in every row; without ECTS information the loader fills 0. Neither is
    # information: blank cells / no column instead of 382 x "N/A" and "0".
    if "Raum" in df.columns:
        df["Raum"] = df["Raum"].map(lambda v: "" if str(v).strip().upper() == "N/A" else v)
    if "ECTS" in df.columns and (pd.to_numeric(df["ECTS"], errors="coerce").fillna(0) == 0).all():
        df = df.drop(columns=["ECTS"])
    # Notes column only when at least one row has a note (keeps the sheet lean).
    if "Hinweis" in df.columns and not df["Hinweis"].astype(str).str.strip().any():
        df = df.drop(columns=["Hinweis"])

    preferred_order = [
        "Datum",
        "Tag",
        "KW",
        "Von",
        "Bis",
        "Modul",
        "Raum",
        "Dozent:in",
        "Prüfung",
        "ECTS",
        "Typ",
        "Modul-Nr",
        "Kurs-Nr",
        "Quelle",
    ]
    ordered = [col for col in preferred_order if col in df.columns]
    remaining = [col for col in df.columns if col not in ordered]
    return df[ordered + remaining]


def _write_schedule_sheet(writer: Any, df: pd.DataFrame, sheet_name: str) -> None:
    """
    Write `df` to `sheet_name` with beginner-friendly formatting: bold,
    frozen header row, autofilter, date/time number formats, auto-sized
    columns, and a light tint on exam rows. Only the first 26 columns (A-Z)
    get width tuning via `chr(64 + idx)` - a real export never has that many.
    """
    from openpyxl.styles import Font, PatternFill

    df.to_excel(writer, index=False, sheet_name=sheet_name)
    worksheet = writer.sheets[sheet_name]
    # Text from the uploaded file that starts with "=" must stay text: openpyxl
    # would otherwise store it as a live formula that runs when the student
    # opens the export in Excel.
    for row in worksheet.iter_rows():
        for cell in row:
            if isinstance(cell.value, str) and cell.value.startswith("="):
                cell.data_type = "s"
    if df.empty:
        return

    worksheet.freeze_panes = "A2"
    worksheet.auto_filter.ref = worksheet.dimensions
    for cell in worksheet[1]:
        cell.font = Font(bold=True)

    exam_fill = PatternFill(start_color="FDE9E7", end_color="FDE9E7", fill_type="solid")
    exam_col = list(df.columns).index("Prüfung") + 1 if "Prüfung" in df.columns else None

    for idx, col in enumerate(df.columns, start=1):
        if col == "Datum":
            number_format, width = "DD.MM.YYYY", 12
        elif col in ("Von", "Bis"):
            number_format, width = "HH:MM", 8
        else:
            number_format, width = None, None
        if number_format:
            for row in worksheet.iter_rows(min_row=2, min_col=idx, max_col=idx):
                for cell in row:
                    cell.number_format = number_format
        if width is None:
            width = min(max(df[col].astype(str).map(len).max(), len(str(col))) + 2, 80)
        if idx <= 26:
            worksheet.column_dimensions[chr(64 + idx)].width = width

    if exam_col:
        for row in worksheet.iter_rows(min_row=2):
            if row[exam_col - 1].value == "Ja":
                for cell in row:
                    cell.fill = exam_fill


def generate_excel_download(df: pd.DataFrame) -> bytes:
    """
    Erzeugt ein Excel-Dokument im Arbeitsspeicher (RAM) für den
    direkten Download in Streamlit, ohne lokale Dateien zu schreiben.

    Two sheets: "Stundenplan" (the chronological view, as given in `df`)
    and "Nach Modul" (same rows grouped by module, then date - the former
    default view, kept for anyone who prefers it).
    """
    output = io.BytesIO()
    if df is None:
        df = pd.DataFrame()
    # Control characters make openpyxl refuse the whole workbook.
    df = df.apply(lambda column: column.map(_strip_control_characters))

    by_module = df
    if not df.empty and "Modul" in df.columns:
        # Stable: df is already chronological, so sorting by module name
        # alone keeps each module's rows in date order (undated last).
        order = sorted(range(len(df)), key=lambda i: str(df.iloc[i]["Modul"]).lower())
        by_module = df.iloc[order]

    # openpyxl is already used by pandas for Excel input, so no extra
    # dependency is pulled in just for writing. Errors propagate to the
    # caller (the Export tab shows a message for this format only): a
    # "fallback" writer would hit the very same data problem anyway.
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        _write_schedule_sheet(writer, df, "Stundenplan")
        if not df.empty:
            _write_schedule_sheet(writer, by_module, "Nach Modul")

    return output.getvalue()


def generate_ics_download(
    schedule_data: Iterable,
    calendar_name: str = "ZHAW Planner",
    fallback_date: date | None = None,
    undecided_courses: Iterable[str] = (),
) -> bytes:
    """
    Create an ICS calendar payload from the currently selected modules.

    Every module produces exactly one VEVENT (one Excel row = one concrete
    session), so nothing selected by the student silently disappears from
    the exported calendar:
      - Modules with a `datum` become a timed event on that exact date.
      - Modules without a `datum` (a data gap in the source Excel, since a
        specific date is expected per row) still become a calendar entry -
        an all-day placeholder on `fallback_date`, clearly flagged in the
        title/description so it isn't mistaken for a confirmed time.

    Exams (`ist_pruefung`) are marked in the title, tagged with the category
    "ZHAW Prüfung" and (when their date is known) get two reminders
    (1 day + 2 hours before). Outlook only imports the FIRST valid VALARM of
    an event, so the day-before reminder comes first.
    Regular sessions get no VALARM so the calendar app's own default
    reminder applies instead of stacking notifications on top of it.

    Events are emitted in chronological order. Every event carries
      - CATEGORIES: "ZHAW Unterricht" / "ZHAW Prüfung" plus the course code, so
        Outlook (which imports no colours) can colour by type or by course once
        the student assigns a colour to the category;
      - COLOR (RFC 7986): one CSS3 colour per course, red for exams, for the
        apps that honour it (see the notes at CATEGORY_EXAM for the research);
      - STATUS: TENTATIVE for everything the app is unsure about (group not yet
        chosen, exam with several slots, no date), otherwise CONFIRMED.
    """
    modules = list(schedule_data)
    slot_keys = multi_slot_exam_keys(modules)
    undecided = {c for c in undecided_courses if c}
    colors = course_color_names(modules)

    def _sort_key(m: Any) -> tuple:
        sort_date = getattr(m, "datum", None) or fallback_date or date.max
        sort_time = getattr(m, "startzeit", None) or time.min
        return (sort_date, sort_time)

    modules.sort(key=_sort_key)

    header_lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//ZHAW Planner//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_escape_ics_text(calendar_name)}",
        f"NAME:{_escape_ics_text(calendar_name)}",
        f"X-APPLE-CALENDAR-COLOR:{CALENDAR_COLOR_HEX}",
        f"X-WR-CALCOLOR:{CALENDAR_COLOR_HEX}",
        "X-WR-TIMEZONE:Europe/Zurich",
        f"X-WR-CALDESC:{_escape_ics_text('Persönlicher Stundenplan-Export aus dem ZHAW MSc Psychology Planer. ' + CALENDAR_DISCLAIMER)}",
    ]
    lines = [_fold_ics_line(entry) for entry in header_lines]

    now_utc = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    anchor_date = fallback_date or date.today()
    used_uids: dict[str, int] = {}

    for module in modules:
        start_time: time | None = getattr(module, "startzeit", None)
        end_time: time | None = getattr(module, "endzeit", None)
        if start_time is None or end_time is None:
            continue

        module_date: date | None = getattr(module, "datum", None)
        has_date = module_date is not None
        is_exam = bool(getattr(module, "ist_pruefung", False))

        location = _clean_field(getattr(module, "raum", None)) or ""
        notes = module_notes(module, slot_keys, undecided)
        group_open = NOTE_GROUP_UNDECIDED in notes
        summary = _event_summary(module, has_date, slot_open=NOTE_EXAM_SLOT in notes, group_open=group_open)
        description = _event_description(module, has_date, notes)

        # Content-based UID (course + date + time + group) instead of a raw
        # counter or the order of the input: re-exporting the same session
        # gives the same UID wherever it stands in the list, so a client that
        # matches on UID updates the entry instead of duplicating it - and
        # parallel groups at the same time never swap UIDs with each other.
        uid_key = f"{_uid_base(module)}-{(module_date or anchor_date).strftime('%Y%m%d')}-{start_time.strftime('%H%M')}"
        group_slug = _group_slug(module)
        if group_slug:
            uid_key = f"{uid_key}-{group_slug}"
        occurrence = used_uids.get(uid_key, 0)
        used_uids[uid_key] = occurrence + 1
        uid = f"zhaw-{uid_key}{f'-{occurrence}' if occurrence else ''}@zhaw-planner"

        # "Tentative" shows the event hatched/lighter in Outlook and Apple Calendar: used for
        # everything the app is not sure about (open group, exam with several slots, no date).
        is_tentative = group_open or NOTE_EXAM_SLOT in notes or not has_date
        event_lines = [
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTAMP:{now_utc}",
            "SEQUENCE:0",
            "STATUS:TENTATIVE" if is_tentative else "STATUS:CONFIRMED",
        ]

        if has_date:
            dt_start_utc = _zurich_to_utc(datetime.combine(module_date, start_time))
            dt_end_utc = _zurich_to_utc(datetime.combine(module_date, end_time))
            event_lines.extend(
                [
                    f"DTSTART:{dt_start_utc.strftime('%Y%m%dT%H%M%SZ')}",
                    f"DTEND:{dt_end_utc.strftime('%Y%m%dT%H%M%SZ')}",
                    # An undecided group's sessions are only "maybe": they
                    # must not make the student look busy eight times over.
                    "TRANSP:TRANSPARENT" if group_open else "TRANSP:OPAQUE",
                ]
            )
        else:
            # No usable date from the source data: keep the module visible
            # as an all-day placeholder instead of dropping it silently.
            # TRANSPARENT so it doesn't visually block the whole day.
            event_lines.extend(
                [
                    f"DTSTART;VALUE=DATE:{anchor_date.strftime('%Y%m%d')}",
                    f"DTEND;VALUE=DATE:{(anchor_date + timedelta(days=1)).strftime('%Y%m%d')}",
                    "TRANSP:TRANSPARENT",
                ]
            )

        categories = [CATEGORY_EXAM if is_exam else CATEGORY_LESSON]
        course_tag = _course_code(module)
        if course_tag:
            categories.append(course_tag)
        color_name = EXAM_COLOR_NAME if is_exam else colors.get(course_tag, COURSE_COLOR_NAMES[0])

        event_lines.extend(
            [
                f"SUMMARY:{_escape_ics_text(summary)}",
                *([f"LOCATION:{_escape_ics_text(location)}"] if location else []),
                f"DESCRIPTION:{_escape_ics_text(description)}",
                f"CATEGORIES:{','.join(_escape_ics_text(c) for c in categories)}",
                f"COLOR:{color_name}",
            ]
        )

        if is_exam and has_date:
            # No reminders for an undated placeholder: they would fire
            # relative to an invented all-day date.
            event_lines.append("PRIORITY:1")
            for trigger in ("-P1D", "-PT2H"):
                event_lines.extend(
                    [
                        "BEGIN:VALARM",
                        "ACTION:DISPLAY",
                        f"DESCRIPTION:{_escape_ics_text(summary)}",
                        f"TRIGGER:{trigger}",
                        "END:VALARM",
                    ]
                )

        event_lines.append("END:VEVENT")
        lines.extend(_fold_ics_line(entry) for entry in event_lines)

    lines.append("END:VCALENDAR")
    # RFC 5545: every content line, the last one included, ends with CRLF.
    return ("\r\n".join(lines) + "\r\n").encode("utf-8")