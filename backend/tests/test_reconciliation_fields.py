"""Classification, field extraction and normalization tests."""
from __future__ import annotations

from datetime import date

from app.services import field_extraction as fe
from app.services import normalization as norm
from scripts.generate_sample_documents import (
    SAMPLE_ELECTRICITY_BILL_DUE,
    SAMPLE_ELECTRICITY_RECEIPT,
    SAMPLE_PAN,
    SAMPLE_SALARY_SLIP,
    statement_csv,
)


# ------------------------------- normalization ----------------------------- #
def test_parse_amount_indian_formats():
    assert norm.parse_amount("₹2,000") == 2000.0
    assert norm.parse_amount("Rs. 1,23,456.78") == 123456.78
    assert norm.parse_amount("INR 2000.50") == 2000.50
    assert norm.parse_amount("2.5 lakh") == 250000.0
    assert norm.parse_amount("no number here") is None
    assert norm.parse_amount(None) is None


def test_parse_date_formats():
    assert norm.parse_date("02/10/2025") == date(2025, 10, 2)
    assert norm.parse_date("20-10-2025") == date(2025, 10, 20)
    assert norm.parse_date("2025-10-02") == date(2025, 10, 2)
    assert norm.parse_date("14 Aug 1996") == date(1996, 8, 14)
    assert norm.parse_date("not a date") is None


def test_normalize_ref_and_validators():
    assert norm.normalize_ref("UTR 1234-5678") == "UTR12345678"
    assert norm.validate_pan("ABCPM1234K") is True
    assert norm.validate_pan("NOTAPAN") is False
    assert norm.validate_ifsc("HDFC0001234") is True
    assert norm.validate_pincode("560025") is True
    assert norm.validate_pincode("12") is False


# ------------------------------- classification ---------------------------- #
def test_classify_documents():
    assert fe.classify_document(SAMPLE_PAN) == fe.IDENTITY_PAN
    assert fe.classify_document(SAMPLE_ELECTRICITY_RECEIPT) == fe.PAYMENT_RECEIPT
    assert fe.classify_document(SAMPLE_ELECTRICITY_BILL_DUE) == fe.UTILITY_BILL
    assert fe.classify_document(SAMPLE_SALARY_SLIP) == fe.SALARY_SLIP
    assert fe.classify_document(statement_csv()) == fe.BANK_STATEMENT


def test_effective_type_prefers_specific_user_choice():
    # User picked "electricity_bill" → utility even if the text looks like a receipt.
    assert fe.effective_type("electricity_bill", fe.PAYMENT_RECEIPT) == fe.UTILITY_BILL
    # Unknown user choice → fall back to detected type.
    assert fe.effective_type("unknown", fe.BANK_STATEMENT) == fe.BANK_STATEMENT


# ------------------------------- field extraction -------------------------- #
def test_identity_fields_from_pan():
    out = fe.extract_fields(SAMPLE_PAN, fe.IDENTITY_PAN)
    fields = out["fields"]
    assert fields.get("name") == "PRIYA MENON"
    assert fields.get("pan") == "ABCPM1234K"
    assert out["payment"] is None  # identity doc is not a payment


def test_receipt_is_paid_with_amount_and_candidate():
    out = fe.extract_fields(SAMPLE_ELECTRICITY_RECEIPT, fe.PAYMENT_RECEIPT)
    fields, payment = out["fields"], out["payment"]
    assert fields["status"] == "paid"
    assert fields["amount_paid"] == "2000.00"
    assert payment["module"] == "banking"
    assert payment["status"] == "paid"
    assert payment["amount"] == 2000.0
    assert payment["category"] == "electricity"
    assert payment["reference"]  # a normalized reference was captured


def test_bill_is_due_not_paid():
    out = fe.extract_fields(SAMPLE_ELECTRICITY_BILL_DUE, fe.UTILITY_BILL)
    fields, payment = out["fields"], out["payment"]
    assert fields["status"] == "due"
    assert fields.get("amount_due") == "2450.00"
    assert payment["status"] == "due"  # a bill must never read as paid


def test_salary_slip_net_pay_and_no_payment():
    out = fe.extract_fields(SAMPLE_SALARY_SLIP, fe.SALARY_SLIP)
    assert out["fields"].get("net_pay") == "73000.00"
    assert out["payment"] is None  # a payslip is reference, not a bank debit


def test_bank_statement_parses_transactions():
    out = fe.extract_fields(statement_csv(), fe.BANK_STATEMENT)
    txns = out["transactions"]
    assert len(txns) == 3
    # The salary line is a credit; the others are debits.
    directions = {t["direction"] for t in txns}
    assert "credit" in directions and "debit" in directions
