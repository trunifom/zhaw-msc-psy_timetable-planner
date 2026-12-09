"""
Tests for the upload guard (data_loader.validate_upload, settings.MAX_UPLOAD_MB,
.streamlit/config.toml maxUploadSize): a course list may never be larger than
10 MB, must be .xlsx or .csv, and must not be a zip bomb. Plus the end-to-end
behaviour through upload_section.handle_file_upload (clear message, session untouched).
"""

import io
import re
import zipfile
from pathlib import Path

import pytest

import app
import app_settings
import upload_section
from data_loader import UploadRejectedError, validate_upload
from tests.test_app_helpers import _FakeUpload

MB = 1024 * 1024
REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "vorlesungsverzeichnis_fiktiv.xlsx"


def make_zip(entries: dict[str, bytes], compression=zipfile.ZIP_DEFLATED) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression) as archive:
        for name, payload in entries.items():
            archive.writestr(name, payload)
    return buf.getvalue()


def fake_xlsx(extra: dict[str, bytes] | None = None) -> bytes:
    entries = {"xl/workbook.xml": b"<workbook/>", "[Content_Types].xml": b"<Types/>"}
    entries.update(extra or {})
    return make_zip(entries)


def reject_key(filename, data, max_bytes=10 * MB) -> str:
    with pytest.raises(UploadRejectedError) as info:
        validate_upload(filename, data, max_bytes)
    return info.value.i18n_key


# ------------------------------------------------------------------ settings


def test_limit_is_ten_megabytes():
    assert app_settings.MAX_UPLOAD_MB == 10


def test_streamlit_config_limit_matches_the_app_setting():
    text = (REPO_ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8")
    server = text.split("[server]", 1)[1]
    assert int(re.search(r"^maxUploadSize\s*=\s*(\d+)", server, re.M).group(1)) == app_settings.MAX_UPLOAD_MB


# ------------------------------------------------------------------ validate_upload


def test_real_fixture_workbook_is_accepted():
    assert validate_upload(FIXTURE.name, FIXTURE.read_bytes(), 10 * MB) == ".xlsx"


def test_extension_check_is_case_insensitive_and_normalized():
    assert validate_upload("LISTE.XLSX", fake_xlsx(), 10 * MB) == ".xlsx"
    assert validate_upload("Liste.CSV", b"a,b\n1,2\n", 10 * MB) == ".csv"


@pytest.mark.parametrize("name", ["liste.xls", "liste.pdf", "liste.exe", "liste", "", "liste.xlsx.exe", "liste.xlsm"])
def test_unsupported_types_are_rejected(name):
    assert reject_key(name, b"irgendwas") == "upload.error_file_type"


def test_legacy_xls_is_refused_with_a_hint_to_convert():
    from i18n import get_text

    assert "xlsx" in get_text("de", "upload.error_file_type")


def test_empty_file_is_rejected():
    assert reject_key("a.csv", b"") == "upload.error_empty"
    assert reject_key("a.xlsx", b"") == "upload.error_empty"


def test_size_limit_is_enforced_exactly_at_the_boundary():
    limit = 10 * MB
    assert validate_upload("a.csv", b"x" * limit, limit) == ".csv"  # exactly the limit is fine
    with pytest.raises(UploadRejectedError) as info:
        validate_upload("a.csv", b"x" * (limit + 1), limit)
    assert info.value.i18n_key == "upload.error_too_large"
    assert info.value.i18n_kwargs["max_mb"] == 10
    assert info.value.i18n_kwargs["size_mb"] == 10.0


def test_a_200_mb_file_is_rejected_before_any_parsing():
    assert reject_key("riesig.xlsx", b"PK\x03\x04" + b"0" * (200 * MB)) == "upload.error_too_large"


def test_csv_with_binary_content_is_rejected():
    assert reject_key("a.csv", b"abc\x00\x01\x02def") == "upload.error_not_csv"


def test_xlsx_that_is_not_a_zip_is_rejected():
    assert reject_key("a.xlsx", b"das ist kein excel") == "upload.error_not_excel"
    assert reject_key("a.xlsx", b"PK\x03\x04kaputt") == "upload.error_not_excel"


def test_zip_without_workbook_part_is_rejected():
    assert reject_key("a.xlsx", make_zip({"readme.txt": b"hallo"})) == "upload.error_not_excel"


def test_zip_bomb_by_compression_ratio_is_rejected():
    bomb = fake_xlsx({"xl/worksheets/sheet1.xml": b"0" * (60 * MB)})  # compresses ~1000:1
    assert len(bomb) < 1 * MB  # small upload ...
    assert reject_key("bombe.xlsx", bomb) == "upload.error_suspicious"  # ... huge when expanded


def test_zip_with_too_many_entries_is_rejected():
    many = fake_xlsx({f"xl/media/{i}.bin": b"x" for i in range(600)})
    assert reject_key("viele.xlsx", many) == "upload.error_suspicious"


def test_legitimately_large_but_plausible_workbook_is_accepted():
    # ~3 MB of poorly compressible XML-ish data stays below every threshold
    import os

    data = fake_xlsx({"xl/worksheets/sheet1.xml": os.urandom(3 * MB)})
    assert validate_upload("gross.xlsx", data, 10 * MB) == ".xlsx"


# ------------------------------------------------------------------ through the app


def test_oversized_upload_shows_a_clear_error_and_does_not_keep_the_old_file(monkeypatch):
    shown = []
    monkeypatch.setattr(app.st, "error", lambda msg, *a, **k: shown.append(msg))
    monkeypatch.setattr(app.st, "toast", lambda *a, **k: None)
    monkeypatch.setitem(app.st.session_state, "processed_modules_main", ["alt"])

    upload = _FakeUpload("zu_gross.xlsx", b"PK\x03\x04" + b"0" * (11 * MB))
    upload_section.handle_file_upload(upload)

    assert len(shown) == 1
    assert "10" in shown[0] and "11" in shown[0]
    # A rejected file must never be shown as loaded: the slot is emptied ...
    assert app.st.session_state["processed_modules_main"] == []
    assert app.st.session_state["raw_data_file_id"] is None
    # ... and the failure is remembered by file id, so the next rerun can
    # show the message again without parsing the file once more.
    file_id, error = app.st.session_state["upload_failure_main"]
    assert file_id == upload.file_id
    assert type(error).__name__ == "UploadRejectedError"


@pytest.mark.parametrize("language", ["de", "en", "fr"])
def test_every_rejection_message_exists_in_all_languages(language):
    from i18n import get_text

    for key in ("file_type", "empty", "too_large", "not_excel", "not_csv", "suspicious"):
        text = get_text(language, f"upload.error_{key}", size_mb=11.0, max_mb=10)
        assert text and "{" not in text


def test_valid_workbook_still_uploads_end_to_end(monkeypatch):
    monkeypatch.setattr(app.st, "toast", lambda *a, **k: None)
    monkeypatch.setattr(app.st, "error", lambda msg, *a, **k: pytest.fail(f"unexpected error: {msg}"))
    upload_section.handle_file_upload(_FakeUpload(FIXTURE.name, FIXTURE.read_bytes()))
    assert app.st.session_state["processed_modules_main"]


def test_uppercase_extension_uploads_end_to_end(monkeypatch):
    monkeypatch.setattr(app.st, "toast", lambda *a, **k: None)
    monkeypatch.setattr(app.st, "error", lambda msg, *a, **k: pytest.fail(f"unexpected error: {msg}"))
    upload_section.handle_file_upload(_FakeUpload("KURSLISTE.XLSX", FIXTURE.read_bytes()))
    assert app.st.session_state["processed_modules_main"]
