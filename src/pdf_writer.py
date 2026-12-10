"""
ZHAW MSc Psychology - Timetable Planner (minimal PDF writer)
Description: A tiny, dependency-free PDF 1.4 writer - just enough for the
"Planübersicht" document (plan_document.py): text in the three built-in
Helvetica fonts, filled/stroked rectangles and lines, several A4 pages,
document metadata. Nothing is written to disk; `PdfDocument.render()`
returns the file as `bytes`, like export.py does for Excel/ICS.

Why hand-rolled instead of reportlab/fpdf2: the app deliberately keeps its
dependency list short (see requirements.txt) and a plan document needs no
images, embedded fonts or form fields. The 14 standard PDF fonts are built
into every PDF viewer, so no font file has to be shipped either.

Coordinates: the API uses a TOP-LEFT origin in points (1 pt = 1/72 inch,
y grows downwards) because that is how a page layout is reasoned about;
the PDF's own bottom-left origin is applied internally.

Text encoding: fonts are declared with /WinAnsiEncoding (cp1252), so the
German/French accents work. Characters outside cp1252 (emoji, check marks)
are replaced by "?" - callers sanitize first where that matters
(see plan_document._pdf_safe).
"""

from __future__ import annotations

import zlib
from datetime import datetime

A4_WIDTH = 595.28
A4_HEIGHT = 841.89

Color = tuple[float, float, float]

# Built-in font resource names -> PDF base font names.
FONT_REGULAR = "F1"
FONT_BOLD = "F2"
FONT_ITALIC = "F3"
_BASE_FONTS = {FONT_REGULAR: "Helvetica", FONT_BOLD: "Helvetica-Bold", FONT_ITALIC: "Helvetica-Oblique"}

# Glyph advance widths (1/1000 em) of Helvetica / Helvetica-Bold for the
# ASCII range 32..126 (Adobe's published standard-font metrics). Accented
# Latin letters are measured like their base letter; anything else uses the
# digit width - close enough for wrapping with a small safety margin.
_REGULAR_WIDTHS = (
    "278 278 355 556 556 889 667 191 333 333 389 584 278 333 278 278 "
    "556 556 556 556 556 556 556 556 556 556 278 278 584 584 584 556 "
    "1015 667 667 722 722 667 611 778 722 278 500 667 556 833 722 778 "
    "667 778 722 667 611 722 667 944 667 667 611 278 278 278 469 556 "
    "333 556 556 500 556 556 278 556 556 222 222 500 222 833 556 556 "
    "556 556 333 500 278 556 500 722 500 500 500 334 260 334 584"
)
_BOLD_WIDTHS = (
    "278 333 474 556 556 889 722 238 333 333 389 584 278 333 278 278 "
    "556 556 556 556 556 556 556 556 556 556 333 333 584 584 584 611 "
    "975 722 722 722 722 667 611 778 722 278 556 722 611 833 722 778 "
    "667 778 722 667 611 722 667 944 667 667 611 333 278 333 584 556 "
    "333 556 611 556 611 556 333 611 611 278 278 556 278 889 611 611 "
    "611 611 389 556 333 611 556 778 556 556 500 389 280 389 584"
)
_WIDTHS = {
    FONT_REGULAR: [int(v) for v in _REGULAR_WIDTHS.split()],
    FONT_ITALIC: [int(v) for v in _REGULAR_WIDTHS.split()],  # Oblique shares Helvetica's metrics
    FONT_BOLD: [int(v) for v in _BOLD_WIDTHS.split()],
}

_ACCENT_BASE = {}
for _base, _chars in {
    "a": "àáâãäå", "e": "èéêë", "i": "ìíîï", "o": "òóôõö", "u": "ùúûü", "c": "ç", "n": "ñ", "y": "ýÿ",
    "A": "ÀÁÂÃÄÅ", "E": "ÈÉÊË", "I": "ÌÍÎÏ", "O": "ÒÓÔÕÖ", "U": "ÙÚÛÜ", "C": "Ç", "N": "Ñ",
}.items():
    for _ch in _chars:
        _ACCENT_BASE[_ch] = _base


def _char_width(ch: str, font: str) -> int:
    table = _WIDTHS[font]
    code = ord(_ACCENT_BASE.get(ch, ch))
    if 32 <= code <= 126:
        return table[code - 32]
    return 556  # en dash, em dash, sharp s, digits-like default


def text_width(text: str, font: str = FONT_REGULAR, size: float = 10) -> float:
    """Width in points of `text` set in `font` at `size`."""
    return sum(_char_width(ch, font) for ch in text) * size / 1000.0


def wrap_text(text: str, font: str, size: float, max_width: float) -> list[str]:
    """
    Break `text` into lines no wider than `max_width` (points). Explicit
    newlines are kept, words longer than a whole line are cut. Always
    returns at least one (possibly empty) line.
    """
    lines: list[str] = []
    for paragraph in str(text).split("\n"):
        current = ""
        for word in paragraph.split(" "):
            candidate = word if not current else f"{current} {word}"
            if text_width(candidate, font, size) <= max_width:
                current = candidate
                continue
            if current:
                lines.append(current)
            # The word alone may still be too wide: cut it character-wise.
            while text_width(word, font, size) > max_width and len(word) > 1:
                cut = len(word) - 1
                while cut > 1 and text_width(word[:cut], font, size) > max_width:
                    cut -= 1
                lines.append(word[:cut])
                word = word[cut:]
            current = word
        lines.append(current)
    return lines or [""]


def truncate_to_width(text: str, font: str, size: float, max_width: float, ellipsis: str = "...") -> str:
    """`text` cut so that it (plus the ellipsis) fits `max_width`; unchanged if it already fits."""
    if text_width(text, font, size) <= max_width:
        return text
    while text and text_width(text + ellipsis, font, size) > max_width:
        text = text[:-1]
    return (text.rstrip() + ellipsis) if text else ""


def _pdf_string(text: str) -> str:
    """Literal-string body for the content stream: cp1252 bytes, escaped."""
    out = []
    for byte in text.encode("cp1252", errors="replace"):
        ch = chr(byte)
        if ch in "\\()":
            out.append("\\" + ch)
        elif 32 <= byte <= 126:
            out.append(ch)
        else:
            out.append(f"\\{byte:03o}")
    return "".join(out)


def _hex_utf16(text: str) -> str:
    """Metadata string as UTF-16BE hex (any character, byte-order mark included)."""
    return "<" + (b"\xfe\xff" + text.encode("utf-16-be")).hex().upper() + ">"


def _num(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".") or "0"


class PdfPage:
    """One page: collects drawing operators; coordinates are top-left based."""

    def __init__(self, width: float = A4_WIDTH, height: float = A4_HEIGHT) -> None:
        self.width = width
        self.height = height
        self._ops: list[str] = []

    def text(
        self,
        x: float,
        y: float,
        text: str,
        font: str = FONT_REGULAR,
        size: float = 10,
        color: Color = (0, 0, 0),
    ) -> None:
        """Draw `text` with its BASELINE at (x, y)."""
        if not text:
            return
        r, g, b = color
        self._ops.append(
            f"BT /{font} {_num(size)} Tf {_num(r)} {_num(g)} {_num(b)} rg "
            f"{_num(x)} {_num(self.height - y)} Td ({_pdf_string(text)}) Tj ET"
        )

    def rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        fill: Color | None = None,
        stroke: Color | None = None,
        line_width: float = 0.5,
    ) -> None:
        """Rectangle with its TOP-left corner at (x, y), `h` pointing downwards."""
        if fill is None and stroke is None:
            return
        parts = ["q"]
        if fill is not None:
            parts.append(f"{_num(fill[0])} {_num(fill[1])} {_num(fill[2])} rg")
        if stroke is not None:
            parts.append(f"{_num(stroke[0])} {_num(stroke[1])} {_num(stroke[2])} RG {_num(line_width)} w")
        paint = "B" if fill is not None and stroke is not None else ("f" if fill is not None else "S")
        parts.append(f"{_num(x)} {_num(self.height - y - h)} {_num(w)} {_num(h)} re {paint}")
        parts.append("Q")
        self._ops.append(" ".join(parts))

    def line(
        self, x1: float, y1: float, x2: float, y2: float, color: Color = (0, 0, 0), width: float = 0.5
    ) -> None:
        self._ops.append(
            f"q {_num(color[0])} {_num(color[1])} {_num(color[2])} RG {_num(width)} w "
            f"{_num(x1)} {_num(self.height - y1)} m {_num(x2)} {_num(self.height - y2)} l S Q"
        )

    def content(self) -> bytes:
        return "\n".join(self._ops).encode("latin-1")


class PdfDocument:
    """A list of pages plus metadata; `render()` serializes everything to PDF bytes."""

    def __init__(
        self,
        title: str = "",
        author: str = "",
        subject: str = "",
        created: datetime | None = None,
        compress: bool = True,
    ) -> None:
        self.title = title
        self.author = author
        self.subject = subject
        self.created = created or datetime.now()
        self.compress = compress
        self.pages: list[PdfPage] = []

    def new_page(self) -> PdfPage:
        page = PdfPage()
        self.pages.append(page)
        return page

    def render(self) -> bytes:
        if not self.pages:
            self.new_page()  # a PDF needs at least one page

        objects: list[bytes] = []  # index i -> object number i + 1

        def add(body: bytes) -> int:
            objects.append(body)
            return len(objects)

        # Fixed object numbers: 1 catalog, 2 page tree, 3..5 fonts, 6 info.
        add(b"")  # 1 catalog, filled below (needs the page tree number)
        add(b"")  # 2 page tree, filled below (needs the page numbers)
        for resource in (FONT_REGULAR, FONT_BOLD, FONT_ITALIC):
            add(
                f"<< /Type /Font /Subtype /Type1 /BaseFont /{_BASE_FONTS[resource]} "
                f"/Encoding /WinAnsiEncoding >>".encode("ascii")
            )
        info_fields = [
            f"/Title {_hex_utf16(self.title)}",
            f"/Author {_hex_utf16(self.author)}",
            f"/Subject {_hex_utf16(self.subject)}",
            "/Producer (ZHAW Stundenplan-Planer)",
            f"/CreationDate (D:{self.created.strftime('%Y%m%d%H%M%S')})",
        ]
        add(("<< " + " ".join(info_fields) + " >>").encode("ascii"))

        page_ids: list[int] = []
        for page in self.pages:
            raw = page.content()
            if self.compress:
                data = zlib.compress(raw)
                dictionary = f"<< /Length {len(data)} /Filter /FlateDecode >>"
            else:
                data = raw
                dictionary = f"<< /Length {len(data)} >>"
            content_id = add(dictionary.encode("ascii") + b"\nstream\n" + data + b"\nendstream")
            page_id = add(
                (
                    f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {_num(page.width)} {_num(page.height)}] "
                    f"/Resources << /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >> >> /Contents {content_id} 0 R >>"
                ).encode("ascii")
            )
            page_ids.append(page_id)

        kids = " ".join(f"{pid} 0 R" for pid in page_ids)
        objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
        objects[1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")

        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets: list[int] = []
        for number, body in enumerate(objects, start=1):
            offsets.append(len(out))
            out += f"{number} 0 obj\n".encode("ascii") + body + b"\nendobj\n"
        xref_at = len(out)
        out += f"xref\n0 {len(objects) + 1}\n".encode("ascii")
        out += b"0000000000 65535 f \n"
        for offset in offsets:
            out += f"{offset:010d} 00000 n \n".encode("ascii")
        out += (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R /Info 6 0 R >>\n"
            f"startxref\n{xref_at}\n%%EOF\n"
        ).encode("ascii")
        return bytes(out)

