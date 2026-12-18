"""Document-driven reconciliation tests (TASKS.txt task 4).

Covers the required cases: a new receipt creates one debit; re-uploading it is a
duplicate (no second debit); a different reference with the same amount is NOT
auto-rejected; an unpaid bill creates no debit; a bank statement skips
already-recorded transactions; a loan EMI receipt updates the loan once; an
insurance notice is not marked paid; a receipt records a payment; extraction
failure changes nothing; and retrying an applied import is idempotent.

Uses TXT/CSV uploads so the tests exercise the real pipeline without depending
on optional PDF/OCR libraries.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import func, select

from app.models.financial import InsurancePayment, Transaction
from scripts.generate_sample_documents import (
    SAMPLE_ELECTRICITY_BILL_DUE,
    SAMPLE_ELECTRICITY_RECEIPT,
    SAMPLE_EMI_RECEIPT,
    SAMPLE_INSURANCE_NOTICE_DUE,
    SAMPLE_INSURANCE_RECEIPT,
    statement_csv,
)

WATER_RECEIPT = """WATER BILL PAYMENT RECEIPT
Biller Name: City Water Board
Amount Paid: Rs. 2,000.00
Payment Date: 20/10/2025
Payment received. Transaction ID: WTRUTR0001
"""


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _set_balance(client, headers, balance: float) -> None:
    r = client.put("/api/profile/financial", json={"current_balance": balance}, headers=headers)
    assert r.status_code == 200, r.text


def _balance(client, headers) -> float:
    return client.get("/api/banking/summary", headers=headers).json()["current_balance"]


def _txn_count(client, headers) -> int:
    return len(client.get("/api/banking/transactions", headers=headers).json())


def _upload_process(client, headers, name, content, doc_type, ctype="text/plain"):
    data = content if isinstance(content, bytes) else content.encode("utf-8")
    up = client.post(
        "/api/documents/upload",
        files={"file": (name, data, ctype)},
        data={"doc_type": doc_type, "purpose": "financial_reconciliation"},
        headers=headers,
    )
    assert up.status_code == 201, up.text
    doc_id = up.json()["id"]
    proc = client.post(f"/api/documents/{doc_id}/process", headers=headers)
    assert proc.status_code == 200, proc.text
    return doc_id


def _preview(client, headers, doc_id):
    return client.get(f"/api/documents/{doc_id}/reconcile/preview", headers=headers).json()


def _apply(client, headers, doc_id, confirm=False):
    r = client.post(
        f"/api/documents/{doc_id}/reconcile/apply",
        json={"confirm": confirm}, headers=headers,
    )
    assert r.status_code == 200, r.text
    return r.json()


# --------------------------------------------------------------------------- #
# Cases
# --------------------------------------------------------------------------- #
def test_new_receipt_creates_single_debit_and_updates_balance(client, auth_header):
    headers, _ = auth_header
    _set_balance(client, headers, 50000)
    doc = _upload_process(client, headers, "elec_receipt.txt", SAMPLE_ELECTRICITY_RECEIPT, "payment_receipt")

    preview = _preview(client, headers, doc)
    assert preview["action"] == "apply", preview

    result = _apply(client, headers, doc)
    assert result["status"] == "applied"
    assert result["balance"] == 48000.0
    assert _balance(client, headers) == 48000.0

    txns = client.get("/api/banking/transactions", headers=headers).json()
    debit = [t for t in txns if t["transaction_type"] == "debit" and t["amount"] == 2000.0]
    assert len(debit) == 1
    assert debit[0]["category"] == "electricity"


def test_reupload_same_receipt_is_duplicate_without_second_debit(client, auth_header):
    headers, _ = auth_header
    _set_balance(client, headers, 50000)
    doc1 = _upload_process(client, headers, "r1.txt", SAMPLE_ELECTRICITY_RECEIPT, "payment_receipt")
    assert _apply(client, headers, doc1)["status"] == "applied"
    assert _txn_count(client, headers) == 1

    # A second upload of the same receipt (same reference) is a duplicate.
    doc2 = _upload_process(client, headers, "r2.txt", SAMPLE_ELECTRICITY_RECEIPT, "payment_receipt")
    assert _preview(client, headers, doc2)["action"] == "duplicate"
    result = _apply(client, headers, doc2, confirm=False)
    assert result["status"] == "duplicate"
    assert result["balance_updated"] is False
    assert _txn_count(client, headers) == 1          # no second debit
    assert _balance(client, headers) == 48000.0


def test_apply_is_idempotent_on_retry(client, auth_header):
    headers, _ = auth_header
    _set_balance(client, headers, 50000)
    doc = _upload_process(client, headers, "r.txt", SAMPLE_ELECTRICITY_RECEIPT, "payment_receipt")
    first = _apply(client, headers, doc)
    assert first["status"] == "applied"

    # Retrying the same document must not create a second transaction.
    second = _apply(client, headers, doc)
    assert second["status"] == "applied"
    assert second["balance_updated"] is False
    assert _txn_count(client, headers) == 1
    assert _balance(client, headers) == 48000.0


def test_different_reference_same_amount_is_not_auto_duplicate(client, auth_header):
    headers, _ = auth_header
    _set_balance(client, headers, 50000)
    doc1 = _upload_process(client, headers, "elec.txt", SAMPLE_ELECTRICITY_RECEIPT, "payment_receipt")
    _apply(client, headers, doc1)

    # Same ₹2,000 amount but a different reference, biller, date → a NEW payment.
    doc2 = _upload_process(client, headers, "water.txt", WATER_RECEIPT, "payment_receipt")
    preview = _preview(client, headers, doc2)
    assert preview["action"] == "apply", preview  # not rejected merely for matching amount
    assert _apply(client, headers, doc2)["status"] == "applied"
    assert _txn_count(client, headers) == 2


def test_unpaid_bill_does_not_create_debit(client, auth_header):
    headers, _ = auth_header
    _set_balance(client, headers, 50000)
    doc = _upload_process(client, headers, "bill.txt", SAMPLE_ELECTRICITY_BILL_DUE, "electricity_bill")

    assert _preview(client, headers, doc)["action"] == "not_payable"
    result = _apply(client, headers, doc)
    assert result["status"] == "not_payable"
    assert result["balance_updated"] is False
    assert _txn_count(client, headers) == 0
    assert _balance(client, headers) == 50000.0


def test_bank_statement_skips_already_recorded_transaction(client, auth_header, db_session):
    headers, _ = auth_header
    uid = client.get("/api/auth/me", headers=headers).json()["id"]
    _set_balance(client, headers, 100000)

    # Pre-record a transaction that matches one statement line (01/09/2025, 2000, debit).
    db_session.add(Transaction(
        user_id=uid, transaction_date=date(2025, 9, 1), amount=2000.0,
        transaction_type="debit", category="electricity", description="pre-existing",
    ))
    db_session.commit()

    doc = _upload_process(client, headers, "stmt.csv", statement_csv(), "bank_statement", "text/csv")
    preview = _preview(client, headers, doc)
    assert preview["action"] == "statement"
    assert preview["statement"]["duplicates"] >= 1

    result = _apply(client, headers, doc)
    assert result["status"] == "applied"
    assert result["skipped_count"] >= 1          # the already-recorded line was skipped
    assert result["created_count"] >= 1          # the genuinely new lines were imported


def test_emi_receipt_updates_loan_payment_once(client, auth_header):
    headers, _ = auth_header
    _set_balance(client, headers, 100000)
    loan = client.post(
        "/api/loans",
        json={"loan_type": "personal", "principal": 300000, "interest_rate": 12, "tenure_months": 12},
        headers=headers,
    )
    assert loan.status_code == 201, loan.text
    loan_id = loan.json()["id"]

    doc = _upload_process(client, headers, "emi.txt", SAMPLE_EMI_RECEIPT, "emi_statement")
    result = _apply(client, headers, doc)
    assert result["status"] == "applied"

    analysis = client.get(f"/api/loans/{loan_id}/analysis", headers=headers).json()
    assert analysis["schedule"]["paid"] == 1

    # Idempotent: re-applying does not mark a second instalment paid.
    _apply(client, headers, doc)
    analysis2 = client.get(f"/api/loans/{loan_id}/analysis", headers=headers).json()
    assert analysis2["schedule"]["paid"] == 1


def test_emi_receipt_with_two_loans_asks_which(client, auth_header):
    """Ambiguous association is never guessed: two active loans → needs_selection."""
    headers, _ = auth_header
    _set_balance(client, headers, 100000)
    for principal in (300000, 500000):
        r = client.post(
            "/api/loans",
            json={"loan_type": "personal", "principal": principal, "interest_rate": 12, "tenure_months": 12},
            headers=headers,
        )
        assert r.status_code == 201, r.text

    doc = _upload_process(client, headers, "emi2.txt", SAMPLE_EMI_RECEIPT, "emi_statement")
    assert _apply(client, headers, doc)["status"] == "needs_selection"
    assert _balance(client, headers) == 100000.0


def test_insurance_notice_is_not_marked_paid(client, auth_header, db_session):
    headers, _ = auth_header
    uid = client.get("/api/auth/me", headers=headers).json()["id"]
    _set_balance(client, headers, 50000)
    doc = _upload_process(client, headers, "notice.txt", SAMPLE_INSURANCE_NOTICE_DUE, "insurance")

    assert _preview(client, headers, doc)["action"] == "not_payable"
    assert _apply(client, headers, doc)["status"] == "not_payable"
    paid = db_session.scalar(
        select(func.count()).select_from(InsurancePayment).where(InsurancePayment.user_id == uid)
    )
    assert paid == 0
    assert _balance(client, headers) == 50000.0


def test_insurance_receipt_records_payment(client, auth_header, db_session):
    headers, _ = auth_header
    uid = client.get("/api/auth/me", headers=headers).json()["id"]
    _set_balance(client, headers, 50000)
    doc = _upload_process(client, headers, "ins.txt", SAMPLE_INSURANCE_RECEIPT, "insurance")
    result = _apply(client, headers, doc)
    assert result["status"] == "applied"
    assert _balance(client, headers) == 41500.0  # 50000 - 8500
    paid = db_session.scalar(
        select(func.count()).select_from(InsurancePayment).where(InsurancePayment.user_id == uid)
    )
    assert paid == 1


def test_extraction_failure_changes_nothing(client, auth_header):
    headers, _ = auth_header
    _set_balance(client, headers, 50000)
    # A file with no readable content → honest 'empty' status, no fields, no money moved.
    doc = _upload_process(client, headers, "blank.txt", "        \n   \n", "payment_receipt")
    result = _apply(client, headers, doc)
    assert result["status"] in ("no_evidence", "not_payable")
    assert result["balance_updated"] is False
    assert _txn_count(client, headers) == 0
    assert _balance(client, headers) == 50000.0
