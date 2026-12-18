"""Generate non-sensitive sample documents for testing + manual demo.

Run:  python scripts/generate_sample_documents.py
Writes a small set of realistic (but entirely synthetic) documents to
``tests/sample_docs/`` and exposes reusable builders + sample texts that the
test-suite imports. ALL content is fake — no real people, PAN, Aadhaar or money.

The builders produce REAL files (a text-layer PDF, a DOCX, an XLSX, CSV, TXT) so
the extraction pipeline is exercised end-to-end on genuine content.
"""
from __future__ import annotations

import io
import os
from typing import List

# --------------------------------------------------------------------------- #
# Sample content (synthetic). Field labels match the extractor's expectations.
# --------------------------------------------------------------------------- #
SAMPLE_PAN = """INCOME TAX DEPARTMENT
GOVERNMENT OF INDIA
Permanent Account Number Card
Name: PRIYA MENON
Father's Name: RAVI MENON
Date of Birth: 05/09/1992
PAN: ABCPM1234K
"""

SAMPLE_ADDRESS_PROOF = """ADDRESS PROOF
Name: PRIYA MENON
Address: 42 Residency Road, Bengaluru, Karnataka
Pin Code: 560025
State: Karnataka
"""

SAMPLE_ELECTRICITY_RECEIPT = """BESCOM - Bangalore Electricity Supply Company
Electricity Bill Payment Receipt
Biller Name: BESCOM
Consumer Number: 1234567890
Payment received with thanks. Transaction successful.
Amount Paid: Rs. 2,000.00
Payment Date: 02/10/2025
Transaction ID: UTR9988776655
Payment Status: Success
"""

SAMPLE_ELECTRICITY_BILL_DUE = """BESCOM - Bangalore Electricity Supply Company
Electricity Bill
Biller Name: BESCOM
Consumer Number: 1234567890
Billing Period: September 2025
Amount Due: Rs. 2,450.00
Due Date: 20/10/2025
Please pay before the due date to avoid disconnection.
"""

SAMPLE_RENT_RECEIPT = """RENT PAYMENT RECEIPT
Paid To: Sunrise Apartments
Amount Paid: Rs. 15,000.00
Payment Date: 01/10/2025
Payment received. Transaction ID: TXN55512345
"""

SAMPLE_SALARY_SLIP = """ACME TECHNOLOGIES PRIVATE LIMITED
Salary Slip for the month of September 2025
Employer: ACME TECHNOLOGIES PRIVATE LIMITED
Employee Name: PRIYA MENON
Pay Period: September 2025
Gross Salary: Rs. 85,000.00
Total Deductions: Rs. 12,000.00
Net Pay: Rs. 73,000.00
"""

SAMPLE_INSURANCE_NOTICE_DUE = """DEMOLIFE INSURANCE COMPANY
Premium Payment Notice
Insurer: DemoLife Insurance Company
Policy Number: POL778899
Premium Due: Rs. 8,500.00
Due Date: 30/10/2025
Please pay your premium to keep the policy active.
"""

SAMPLE_INSURANCE_RECEIPT = """DEMOLIFE INSURANCE COMPANY
Premium Payment Receipt
Insurer: DemoLife Insurance Company
Policy Number: POL778899
Payment received. Premium Paid: Rs. 8,500.00
Payment Date: 03/10/2025
Transaction ID: INSUTR4455
"""

SAMPLE_EMI_RECEIPT = """HDFC BANK
Loan EMI Payment Receipt
Lender: HDFC Bank
Loan Account: LN00123456
Payment received. EMI Paid: Rs. 10,400.00
Payment Date: 05/10/2025
Transaction ID: EMIUTR7788
"""

# Bank statement rows (header + 3 transactions). Used for CSV and XLSX samples.
SAMPLE_STATEMENT_ROWS: List[list] = [
    ["Date", "Description", "Reference", "Debit", "Credit", "Balance"],
    ["01/09/2025", "Electricity Payment BESCOM", "UTR1111", "2000.00", "", "48000.00"],
    ["05/09/2025", "Salary Credit ACME", "SAL2025", "", "73000.00", "121000.00"],
    ["10/09/2025", "Grocery Store Purchase", "POS2222", "3500.00", "", "117500.00"],
]


def statement_csv() -> str:
    return "\n".join(",".join(r) for r in SAMPLE_STATEMENT_ROWS) + "\n"


# --------------------------------------------------------------------------- #
# Real-file builders
# --------------------------------------------------------------------------- #
def _escape_pdf(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_text_pdf(text: str) -> bytes:
    """Produce a REAL single-page PDF with a text layer that pypdf can read.

    Prefers PyMuPDF when available; otherwise hand-rolls a minimal valid PDF.
    """
    try:  # pragma: no cover - exercised when pymupdf is installed
        import fitz  # PyMuPDF

        doc = fitz.open()
        page = doc.new_page()
        y = 720
        for line in (text.splitlines() or [text]):
            page.insert_text((72, y), line, fontsize=11)
            y -= 16
        data = doc.tobytes()
        doc.close()
        return data
    except Exception:
        pass

    # Fallback: hand-rolled minimal PDF with computed xref offsets.
    lines = text.splitlines() or [""]
    content = "BT /F1 11 Tf 72 720 Td 14 TL "
    content += " ".join(f"({_escape_pdf(line)}) Tj T*" for line in lines)
    content += " ET"
    stream = content.encode("latin-1", errors="replace")

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    pdf = b"%PDF-1.4\n"
    offsets = []
    for i, body in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf += b"%d 0 obj\n%s\nendobj\n" % (i, body)
    xref_pos = len(pdf)
    pdf += b"xref\n0 %d\n" % (len(objects) + 1)
    pdf += b"0000000000 65535 f \n"
    for off in offsets:
        pdf += b"%010d 00000 n \n" % off
    pdf += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (
        len(objects) + 1, xref_pos
    )
    return pdf


def make_docx_bytes(text: str) -> bytes:
    """Produce a REAL .docx with each line as a paragraph."""
    import docx

    document = docx.Document()
    for line in text.splitlines():
        document.add_paragraph(line)
    buf = io.BytesIO()
    document.save(buf)
    return buf.getvalue()


def make_xlsx_bytes(rows: List[list]) -> bytes:
    """Produce a REAL .xlsx from a list of rows."""
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def make_png_bytes(width: int = 64, height: int = 32) -> bytes:
    """A tiny blank PNG (used to test the image/OCR branch without real text)."""
    from PIL import Image

    img = Image.new("RGB", (width, height), "white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# --------------------------------------------------------------------------- #
# Writer
# --------------------------------------------------------------------------- #
def _out_dir() -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(os.path.dirname(here), "tests", "sample_docs")


def main() -> None:
    out = _out_dir()
    os.makedirs(out, exist_ok=True)

    def write(name: str, data: bytes) -> None:
        with open(os.path.join(out, name), "wb") as fh:
            fh.write(data)
        print(f"  wrote {name} ({len(data)} bytes)")

    print(f"Writing sample documents to {out}")
    write("pan_sample.pdf", make_text_pdf(SAMPLE_PAN))
    write("address_proof.txt", SAMPLE_ADDRESS_PROOF.encode("utf-8"))
    write("electricity_receipt.pdf", make_text_pdf(SAMPLE_ELECTRICITY_RECEIPT))
    write("electricity_bill_due.pdf", make_text_pdf(SAMPLE_ELECTRICITY_BILL_DUE))
    write("rent_receipt.txt", SAMPLE_RENT_RECEIPT.encode("utf-8"))
    write("salary_slip.docx", make_docx_bytes(SAMPLE_SALARY_SLIP))
    write("bank_statement.csv", statement_csv().encode("utf-8"))
    write("bank_statement.xlsx", make_xlsx_bytes(SAMPLE_STATEMENT_ROWS))
    write("insurance_notice.pdf", make_text_pdf(SAMPLE_INSURANCE_NOTICE_DUE))
    write("insurance_receipt.pdf", make_text_pdf(SAMPLE_INSURANCE_RECEIPT))
    write("emi_receipt.pdf", make_text_pdf(SAMPLE_EMI_RECEIPT))
    print("Done.")


if __name__ == "__main__":
    main()
