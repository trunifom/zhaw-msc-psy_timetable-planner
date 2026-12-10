"""
Tests for src/pdf_writer.py - the dependency-free PDF writer behind the
plan document. No PDF library is available in this project, so the tests
include a tiny PDF reader (`parse_pdf`) that checks the file the hard way:
header/trailer, cross-reference offsets pointing at the right objects, page
tree consistency and the text actually drawn on each page.
"""

import re
import zlib
from datetime import datetime

import pdf_writer as pdf


# ---------------------------------------------------------------- helpers


def parse_pdf(data: bytes) -> dict:
    """Minimal PDF reader: validates structure, returns pages' decoded content streams + info."""
    assert data.startswith(b"%PDF-1.4\n")
    assert data.rstrip().endswith(b"%%EOF")

    startxref = int(re.search(rb"startxref\s+(\d+)\s+%%EOF\s*$", data).group(1))
    assert data[startxref : startxref + 4] == b"xref"
    header = re.match(rb"xref\n0 (\d+)\n", data[startxref:])
    count = int(header.group(1))
    entries = data[startxref + header.end() : startxref + header.end() + 20 * count]
    lines = [entries[i : i + 20] for i in range(0, len(entries), 20)]
    assert len(lines) == count
    assert lines[0] == b"0000000000 65535 f \n"
    objects: dict[int, bytes] = {}
    for number, line in enumerate(lines[1:], start=1):
        assert re.fullmatch(rb"\d{10} 00000 n \n", line), line
        offset = int(line[:10])
        # the offset must point exactly at "<number> 0 obj"
        assert data[offset:].startswith(f"{number} 0 obj\n".encode()), (number, offset)
        end = data.index(b"endobj", offset)
        objects[number] = data[offset + len(f"{number} 0 obj\n") : end]
    trailer = data[data.index(b"trailer") :]
    assert f"/Size {count}".encode() in trailer
    assert b"/Root 1 0 R" in trailer

    catalog = objects[1]
    assert b"/Type /Catalog" in catalog and b"/Pages 2 0 R" in catalog
    tree = objects[2]
    kids = [int(n) for n in re.findall(rb"(\d+) 0 R", re.search(rb"/Kids \[(.*?)\]", tree).group(1))]
    assert int(re.search(rb"/Count (\d+)", tree).group(1)) == len(kids)

    pages = []
    for kid in kids:
        page = objects[kid]
        assert b"/Type /Page" in page and b"/Parent 2 0 R" in page
        assert re.search(rb"/MediaBox \[0 0 595\.28 841\.89\]", page)
        content_id = int(re.search(rb"/Contents (\d+) 0 R", page).group(1))
        stream_obj = objects[content_id]
        length = int(re.search(rb"/Length (\d+)", stream_obj).group(1))
        body = stream_obj[stream_obj.index(b"stream\n") + 7 :]
        body = body[:length]
        assert stream_obj.rstrip().endswith(b"endstream")
        if b"/FlateDecode" in stream_obj:
            body = zlib.decompress(body)
        pages.append(body.decode("latin-1"))
    return {"pages": pages, "objects": objects, "info": objects[6]}


def decode_literal(raw: str) -> str:
    """Undo the writer's escaping of one (...) string body (cp1252 bytes)."""
    out = bytearray()
    i = 0
    while i < len(raw):
        ch = raw[i]
        if ch == "\\":
            nxt = raw[i + 1]
            if nxt.isdigit():
                out.append(int(raw[i + 1 : i + 4], 8))
                i += 4
                continue
            out.append(ord(nxt))
            i += 2
            continue
        out.append(ord(ch))
        i += 1
    return out.decode("cp1252")


def page_texts(page_stream: str) -> list[str]:
    return [decode_literal(m) for m in re.findall(r"\(((?:[^()\\]|\\.)*)\) Tj", page_stream)]


def make_doc(**kwargs) -> pdf.PdfDocument:
    return pdf.PdfDocument(title="Titel", created=datetime(2026, 12, 9, 10, 30, 5), **kwargs)


# ---------------------------------------------------------------- structure


def test_empty_document_still_has_one_valid_page():
    parsed = parse_pdf(make_doc().render())
    assert len(parsed["pages"]) == 1


def test_structure_is_valid_for_several_pages_compressed_and_not():
    for compress in (True, False):
        doc = make_doc(compress=compress)
        for n in range(3):
            doc.new_page().text(50, 100, f"Seite {n}")
        parsed = parse_pdf(doc.render())
        assert len(parsed["pages"]) == 3
        assert [page_texts(p) for p in parsed["pages"]] == [["Seite 0"], ["Seite 1"], ["Seite 2"]]


def test_compression_shrinks_a_large_page_and_keeps_content_identical():
    doc_a, doc_b = make_doc(compress=True), make_doc(compress=False)
    for doc in (doc_a, doc_b):
        page = doc.new_page()
        for i in range(200):
            page.text(40, 20 + i * 3, "Wiederholter Text zum Komprimieren")
    a, b = doc_a.render(), doc_b.render()
    assert len(a) < len(b) / 3
    assert parse_pdf(a)["pages"] == parse_pdf(b)["pages"]


def test_render_is_deterministic_for_a_fixed_creation_date():
    def build():
        doc = make_doc()
        doc.new_page().text(10, 20, "Hallo")
        return doc.render()

    assert build() == build()


def test_metadata_is_utf16_hex_and_has_creation_date():
    doc = pdf.PdfDocument(title="Stundenplan ÄÖÜ", author="Ünï", created=datetime(2027, 1, 2, 3, 4, 5))
    doc.new_page()
    info = parse_pdf(doc.render())["info"].decode("ascii")
    title_hex = re.search(r"/Title <([0-9A-F]+)>", info).group(1)
    assert bytes.fromhex(title_hex).decode("utf-16") == "Stundenplan ÄÖÜ"  # BOM FEFF handled by "utf-16"
    assert "/CreationDate (D:20270102030405)" in info


def test_three_standard_fonts_are_declared_with_winansi_encoding():
    doc = make_doc()
    doc.new_page()
    objects = parse_pdf(doc.render())["objects"]
    fonts = {n: objects[n].decode() for n in (3, 4, 5)}
    assert "/BaseFont /Helvetica " in fonts[3] or "/BaseFont /Helvetica\n" in fonts[3] or "Helvetica /" in fonts[3]
    assert "Helvetica-Bold" in fonts[4]
    assert "Helvetica-Oblique" in fonts[5]
    assert all("/WinAnsiEncoding" in f for f in fonts.values())


# ---------------------------------------------------------------- text / drawing


def test_text_uses_top_left_coordinates():
    doc = make_doc()
    page = doc.new_page()
    page.text(50, 100, "X")
    stream = parse_pdf(doc.render())["pages"][0]
    # baseline 100pt from the TOP = 841.89 - 100 from the bottom
    assert "50 741.89 Td" in stream


def test_special_characters_are_escaped_and_accents_survive_roundtrip():
    doc = make_doc(compress=False)
    page = doc.new_page()
    text = "Klammer (offen) und \\ Backslash, äöü éèà ÄÖÜ – Gedankenstrich"
    page.text(10, 10, text)
    assert page_texts(parse_pdf(doc.render())["pages"][0]) == [text]


def test_characters_outside_cp1252_become_question_marks_not_a_crash():
    doc = make_doc()
    page = doc.new_page()
    page.text(10, 10, "Check ✓ Emoji 🎓 ok")
    texts = page_texts(parse_pdf(doc.render())["pages"][0])
    assert texts[0].startswith("Check ")
    assert "?" in texts[0] and texts[0].endswith(" ok")


def test_empty_text_draws_nothing():
    doc = make_doc()
    page = doc.new_page()
    page.text(10, 10, "")
    assert page_texts(parse_pdf(doc.render())["pages"][0]) == []


def test_rect_and_line_operators():
    doc = make_doc()
    page = doc.new_page()
    page.rect(10, 20, 100, 50, fill=(1, 0, 0))
    page.rect(10, 20, 100, 50, stroke=(0, 0, 1))
    page.rect(10, 20, 100, 50, fill=(1, 0, 0), stroke=(0, 0, 1))
    page.rect(10, 20, 100, 50)  # neither fill nor stroke: nothing
    page.line(0, 0, 100, 100)
    stream = parse_pdf(doc.render())["pages"][0]
    # top-left y=20, h=50 -> bottom edge at 841.89 - 20 - 50 = 771.89
    assert stream.count("10 771.89 100 50 re") == 3
    assert " f Q" in stream and " S Q" in stream and " B Q" in stream
    assert stream.count(" re ") == 3
    assert "0 841.89 m 100 741.89 l S" in stream


# ---------------------------------------------------------------- measuring / wrapping


def test_text_width_known_values():
    # Helvetica: "H"=722, "i"=222 -> 944 units; at 10 pt = 9.44 pt
    assert abs(pdf.text_width("Hi", pdf.FONT_REGULAR, 10) - 9.44) < 1e-9
    assert pdf.text_width("", pdf.FONT_REGULAR, 10) == 0
    assert pdf.text_width("Hi", pdf.FONT_BOLD, 10) > pdf.text_width("Hi", pdf.FONT_REGULAR, 10)  # bold i is wider


def test_accented_letters_measure_like_their_base_letter():
    assert pdf.text_width("ä", pdf.FONT_REGULAR, 10) == pdf.text_width("a", pdf.FONT_REGULAR, 10)
    assert pdf.text_width("É", pdf.FONT_BOLD, 10) == pdf.text_width("E", pdf.FONT_BOLD, 10)


def test_width_table_has_all_95_ascii_glyphs():
    for table in pdf._WIDTHS.values():
        assert len(table) == 95


def test_wrap_text_respects_max_width_and_preserves_words():
    text = "Berufs-, Studien- und Laufbahnberatung für Studierende im Masterstudium"
    lines = pdf.wrap_text(text, pdf.FONT_REGULAR, 9, 120)
    assert len(lines) > 1
    assert all(pdf.text_width(line, pdf.FONT_REGULAR, 9) <= 120 for line in lines)
    assert " ".join(lines) == text


def test_wrap_text_cuts_a_word_that_is_wider_than_the_line():
    lines = pdf.wrap_text("Donaudampfschifffahrtsgesellschaftskapitän", pdf.FONT_REGULAR, 10, 60)
    assert len(lines) > 1
    assert all(pdf.text_width(line, pdf.FONT_REGULAR, 10) <= 60 for line in lines)
    assert "".join(lines) == "Donaudampfschifffahrtsgesellschaftskapitän"


def test_wrap_text_keeps_explicit_newlines_and_empty_input():
    assert pdf.wrap_text("a\nb", pdf.FONT_REGULAR, 10, 100) == ["a", "b"]
    assert pdf.wrap_text("", pdf.FONT_REGULAR, 10, 100) == [""]


def test_truncate_to_width():
    assert pdf.truncate_to_width("kurz", pdf.FONT_REGULAR, 10, 200) == "kurz"
    cut = pdf.truncate_to_width("ein sehr langer Titel der nicht passt", pdf.FONT_REGULAR, 10, 80)
    assert cut.endswith("...")
    assert pdf.text_width(cut, pdf.FONT_REGULAR, 10) <= 80
    assert pdf.truncate_to_width("x", pdf.FONT_REGULAR, 10, 0.1) == ""
