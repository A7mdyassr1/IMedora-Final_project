"""B13 PDF checks (app/utils/documents.py), without a database."""
import zlib

import pytest

from app.utils import documents
from app.utils.documents import InvalidDocument, check_pdf


def pdf(extra=b"", body=b"BT (hello) Tj ET"):
    return (b"%PDF-1.4\n1 0 obj << /Type /Catalog " + extra + b">> endobj\n2 0 obj << /Length 9 >>\nstream\n" + body +
            b"\nendstream\nendobj\n%%EOF\n")


def test_a_plain_pdf_is_kept_byte_for_byte():
    doc = check_pdf(pdf())
    assert doc.content == pdf() and doc.mime_type == "application/pdf" and doc.extension == ".pdf"


@pytest.mark.parametrize("extra", [b"/JS (x)", b"/JavaScript 3 0 R", b"/J#61vaScript 3 0 R", b"/#4A#53 (x)", b"/Launch 3 0 R",
                                   b"/EmbeddedFile 3 0 R", b"/RichMedia 3 0 R", b"/XFA 3 0 R", b"/SubmitForm 3 0 R",
                                   b"/ImportData 3 0 R", b"/GoToR 3 0 R", b"/GoToE 3 0 R"])
def test_active_content_is_refused(extra):
    with pytest.raises(InvalidDocument, match="active content"):
        check_pdf(pdf(extra))


def test_active_content_inside_compressed_streams_is_found():
    with pytest.raises(InvalidDocument, match="active content"):
        check_pdf(pdf(body=zlib.compress(b"<< /Type /ObjStm >> 4 0 obj << /S /JavaScript >>")))
    check_pdf(pdf(body=zlib.compress(b"q 1 0 0 1 0 0 cm Q")))  # ordinary compressed content is fine


def test_names_that_only_start_like_forbidden_ones_are_fine():
    check_pdf(pdf(b"/JSON 1 /Launcher 2 /JavaScriptless 3"))


def test_encrypted_truncated_and_other_files():
    with pytest.raises(InvalidDocument, match="Encrypted"):
        check_pdf(pdf(b"/Encrypt 9 0 R"))
    with pytest.raises(InvalidDocument, match="incomplete"):
        check_pdf(pdf()[:-10])
    for other in (b"", b"PK\x03\x04", b"GIF89a", b"  %PDF-1.4"):
        with pytest.raises(InvalidDocument, match="Only PDF"):
            check_pdf(other)


def test_a_compression_bomb_costs_nothing(monkeypatch):
    monkeypatch.setattr(documents, "MAX_INFLATED_BYTES", 1024 * 1024)
    with pytest.raises(InvalidDocument, match="expands"):
        check_pdf(pdf(body=zlib.compress(b"\0" * (8 * 1024 * 1024))))


def test_local_storage_keeps_pdfs(tmp_path):
    from app.storage.local import LocalDiskStorage
    store = LocalDiskStorage(tmp_path)
    key = store.save(b"%PDF-1.4 x %%EOF", ".pdf")
    assert key.endswith(".pdf") and store.open(key) == b"%PDF-1.4 x %%EOF"
    with pytest.raises(ValueError):
        store.save(b"x", ".exe")
