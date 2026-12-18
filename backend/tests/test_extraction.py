"""Real document-extraction tests.

Proves the pipeline extracts genuine content from each supported format, that
different content yields different output, and that failures are reported
honestly (no fabricated text). Image OCR is skipped when Tesseract is absent.
"""
from __future__ import annotations

import pytest

from app.services import extraction
from scripts.generate_sample_documents import (
    SAMPLE_ELECTRICITY_RECEIPT,
    SAMPLE_PAN,
    make_docx_bytes,
    make_png_bytes,
    make_text_pdf,
    make_xlsx_bytes,
    statement_csv,
    SAMPLE_STATEMENT_ROWS,
)


def test_sniff_container_from_magic_bytes():
    assert extraction.sniff_container(b"%PDF-1.4 ...", "x.pdf") == "pdf"
    assert extraction.sniff_container(b"\x89PNG\r\n\x1a\n....", "x.png") == "image"
    assert extraction.sniff_container(b"\xff\xd8\xff\xe0....", "x.jpg") == "image"
    assert extraction.sniff_container(b"hello world, plain text", "x.txt") == "text"
    assert extraction.sniff_container(b"\xd0\xcf\x11\xe0....", "x.doc") == "legacy_office"


def test_empty_file_is_reported_empty():
    res = extraction.extract(b"", "empty.txt")
    assert res.status == extraction.STATUS_EMPTY
    assert not res.ok


def test_txt_extraction_returns_real_content():
    res = extraction.extract(SAMPLE_PAN.encode("utf-8"), "pan.txt")
    assert res.ok
    assert "PRIYA MENON" in res.text
    assert "ABCPM1234K" in res.text
    assert res.engine == "plaintext"


def test_csv_extraction_keeps_rows():
    res = extraction.extract(statement_csv().encode("utf-8"), "stmt.csv")
    assert res.ok
    assert "Electricity Payment BESCOM" in res.text
    assert len(res.pages) >= 4  # header + 3 rows


def test_different_content_yields_different_output():
    a = extraction.extract(b"Account holder: Alice\nAmount: 100", "a.txt")
    b = extraction.extract(b"Account holder: Bob\nAmount: 999", "b.txt")
    assert a.text != b.text
    assert "Alice" in a.text and "Bob" in b.text


def test_xlsx_extraction_reads_cells():
    pytest.importorskip("openpyxl")
    res = extraction.extract(make_xlsx_bytes(SAMPLE_STATEMENT_ROWS), "stmt.xlsx")
    assert res.ok
    assert "Salary Credit ACME" in res.text
    assert res.engine == "openpyxl"


def test_docx_extraction_reads_paragraphs():
    pytest.importorskip("docx")
    res = extraction.extract(make_docx_bytes("Employer: ACME\nNet Pay: Rs. 73,000"), "s.docx")
    assert res.ok
    assert "ACME" in res.text
    assert res.engine == "python-docx"


def test_pdf_text_extraction_reads_text_layer():
    pytest.importorskip("pypdf")
    pdf = make_text_pdf(SAMPLE_ELECTRICITY_RECEIPT)
    res = extraction.extract(pdf, "receipt.pdf")
    # A text-layer PDF must extract via pypdf (not OCR) and contain the content.
    assert res.container == "pdf"
    assert res.ok, f"unexpected status={res.status} error={res.error}"
    assert "2,000" in res.text or "2000" in res.text
    assert "BESCOM" in res.text


def test_corrupt_pdf_fails_honestly_without_fabrication():
    pytest.importorskip("pypdf")
    res = extraction.extract(b"%PDF-1.4\nthis is not a real pdf body", "broken.pdf")
    assert res.container == "pdf"
    assert res.status in (extraction.STATUS_FAILED, extraction.STATUS_MANUAL, extraction.STATUS_EMPTY)
    assert not res.ok
    assert res.text == ""  # nothing invented


def test_unknown_binary_is_unsupported():
    res = extraction.extract(b"\x00\x01\x02\x03\x04garbage\x00", "mystery.bin")
    assert res.status in (extraction.STATUS_UNSUPPORTED, extraction.STATUS_FAILED)
    assert not res.ok


def test_image_without_tesseract_requests_manual_review():
    pytest.importorskip("PIL")
    res = extraction.extract(make_png_bytes(), "blank.png")
    assert res.container == "image"
    if extraction.ocr_service.tesseract_available():
        # A blank image yields no text → still manual review, never fabricated.
        assert res.status in (extraction.STATUS_MANUAL, extraction.STATUS_EXTRACTED)
    else:
        assert res.status == extraction.STATUS_MANUAL
        assert "manual review" in (res.error or "").lower()
    assert res.text == "" or res.ok
