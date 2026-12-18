"""KYC document processing service — genuine, content-based extraction.

Pipeline (all transient; raw file purged at the end):
  1. Read the encrypted transient upload and extract the REAL text from it
     (:mod:`app.services.extraction`).
  2. Classify the document and extract structured fields by type, with the
     page/line each field came from (:mod:`app.services.field_extraction`).
  3. Validate structured fields (formats, checksums, cross-field totals); detect
     PII; report expected-but-missing fields honestly.
  4. MASK sensitive fields for display; keep informational fields (amounts,
     dates, biller, status) visible so the metadata is actually useful.
  5. ENCRYPT the masked display fields, the raw fields and the transaction
     candidates at rest. Raw values and candidates are restricted — never shown
     in the normal metadata view; they feed reconciliation and the confirmed
     profile-update workflow only.
  6. Purge the raw upload after successful processing. If it could not be read
     yet (e.g. no OCR engine), keep it encrypted until it expires so the user
     can retry. The extracted text is kept encrypted only until the user
     confirms the document (or it expires), so a mis-detected type can be
     corrected without re-uploading.

There is no mock and no fabricated output: if extraction fails or yields nothing,
the metadata records an honest ``extraction_status`` (e.g. ``needs_manual_review``)
and stores no invented fields. Only document ids/statuses are logged — never
document content.
"""
from __future__ import annotations

import json
import os
import re
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models.base import utcnow
from app.models.document import Document, DocumentMetadata
from app.security.encryption import decrypt, decrypt_bytes, encrypt, encrypt_bytes
from app.security.masking import mask_account, mask_date, mask_email, mask_last_four, mask_name, mask_phone
from app.security.pii import detect_pii, summarize_pii
from app.services import extraction, field_extraction
from app.services import normalization as norm
from app.utils.logging import get_logger

logger = get_logger(__name__)

# --------------------------------------------------------------------------- #
# Masking policy (explicit per field; anything not listed is informational)
# --------------------------------------------------------------------------- #
_NAME_FIELDS = {"name", "father_name", "employee_name", "account_holder", "policy_holder"}
_LAST4_FIELDS = {
    "pan", "account_number", "consumer_no", "transaction_ref", "utr", "policy_no", "loan_account",
    "employee_id", "id_number", "certificate_no", "bill_number", "invoice_no", "payment_account", "gstin",
}
# Fields that are bookkeeping, not content — they never count as "something was extracted".
_BOOKKEEPING = {"status", "category", "payment_status", "transaction_count"}

FIELD_LABELS = {
    "name": "Name", "father_name": "Father's name", "date_of_birth": "Date of birth",
    "year_of_birth": "Year of birth", "pan": "PAN", "aadhaar": "Aadhaar", "id_number": "ID number",
    "email": "Email", "mobile": "Mobile", "address": "Address", "pincode": "PIN code", "state": "State",
    "account_holder": "Account holder", "account_number": "Account number", "ifsc": "IFSC",
    "statement_period": "Statement period", "transaction_count": "Transactions",
    "employer": "Employer", "employee_name": "Employee name", "pay_period": "Pay period",
    "gross_salary": "Gross salary", "total_deductions": "Total deductions", "net_pay": "Net pay",
    "biller": "Biller / provider", "consumer_no": "Consumer / reference number",
    "billing_period": "Billing period", "amount_due": "Amount due", "due_date": "Due date",
    "amount_paid": "Amount paid", "payment_date": "Payment date", "transaction_ref": "Transaction / reference ID",
    "payment_status": "Payment status", "insurer": "Insurer", "policy_no": "Policy number",
    "premium_due": "Premium due", "premium_paid": "Premium paid", "sum_assured": "Sum assured",
    "premium_amount": "Premium amount", "lender": "Lender", "loan_account": "Loan account",
    "emi_paid": "EMI paid", "emi_amount": "EMI amount", "vendor": "Vendor", "invoice_no": "Invoice number",
    "invoice_date": "Invoice date", "total_amount": "Total amount", "annual_income": "Annual income",
    "certificate_no": "Certificate number",
}


def mask_value(key: str, value: str) -> str:
    """Mask one structured field according to the application's privacy rules."""
    value = str(value)
    if key in _NAME_FIELDS:
        return mask_name(value)
    if key == "date_of_birth":
        return mask_date(value)
    if key == "year_of_birth":
        return "XXXX"
    if key == "aadhaar":
        return mask_account(value)
    if key == "email":
        return mask_email(value)
    if key == "mobile":
        return mask_phone(value)
    if key == "address":
        return "[address hidden]"
    if key == "pincode":
        return "XX" + value[-4:] if len(value) >= 4 else "XXXXXX"
    if key == "ifsc":
        return value[:4] + "*******"
    if key in _LAST4_FIELDS:
        return mask_last_four(value)
    return value


def _mask_display(fields: Dict[str, object]) -> Dict[str, str]:
    return {k: mask_value(k, v) for k, v in fields.items() if v not in (None, "")}


def _encrypt_fields(fields: Dict[str, str]) -> Dict[str, str]:
    """Encrypt each field value for encryption-at-rest."""
    return {name: encrypt(str(value)) for name, value in fields.items()}


def decrypt_fields(fields: Optional[Dict[str, str]]) -> Dict[str, str]:
    """Decrypt stored field values. Tolerant of legacy plaintext rows."""
    out: Dict[str, str] = {}
    for name, token in (fields or {}).items():
        try:
            out[name] = decrypt(token)
        except Exception:  # noqa: BLE001 - legacy/plaintext value, show as-is
            out[name] = token
    return out


def _encrypt_json(obj) -> Optional[str]:
    if obj in (None, [], {}):
        return None
    return encrypt(json.dumps(obj, default=str))


def decrypt_json(token: Optional[str]):
    if not token:
        return None
    try:
        return json.loads(decrypt(token))
    except Exception:  # noqa: BLE001
        return None


# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #
_AMOUNT_FIELDS = {
    "amount_paid", "amount_due", "total_amount", "gross_salary", "net_pay", "total_deductions", "basic_pay",
    "hra", "special_allowance", "provident_fund", "professional_tax", "income_tax", "premium_paid",
    "premium_due", "premium_amount", "sum_assured", "emi_paid", "emi_amount", "principal_component",
    "interest_component", "fees_component", "outstanding_principal", "opening_balance", "closing_balance",
    "annual_income",
}
_DATE_FIELDS = {"date_of_birth", "payment_date", "due_date", "bill_date", "invoice_date", "issue_date",
                "policy_start", "policy_end", "next_due_date"}
_RE_EMAIL = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
_RE_MOBILE = re.compile(r"^(?:\+?91[\-\s]?)?[6-9]\d{9}$")
_RE_GSTIN = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")


def _age_on(dob: date, today: Optional[date] = None) -> int:
    today = today or date.today()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


def validate_fields(fields: Dict[str, str]) -> Dict[str, str]:
    """Per-field validation flags (deterministic)."""
    today = date.today()
    out: Dict[str, str] = {}
    for key, value in fields.items():
        if value in (None, ""):
            continue
        v = str(value)
        if key == "pan":
            out[key] = "valid" if norm.validate_pan(v) else "invalid_format"
        elif key == "aadhaar":
            out[key] = "valid" if norm.validate_aadhaar(v) else "invalid_checksum"
        elif key == "pincode":
            out[key] = "valid" if norm.validate_pincode(v) else "invalid_format"
        elif key == "ifsc":
            out[key] = "valid" if norm.validate_ifsc(v) else "invalid_format"
        elif key == "gstin":
            out[key] = "valid" if _RE_GSTIN.match(v.upper()) else "invalid_format"
        elif key == "email":
            out[key] = "valid" if _RE_EMAIL.match(v) else "invalid_format"
        elif key == "mobile":
            out[key] = "valid" if _RE_MOBILE.match(v.replace(" ", "")) else "invalid_format"
        elif key in _AMOUNT_FIELDS:
            out[key] = "valid" if norm.parse_amount(v) else "unparseable"
        elif key in _DATE_FIELDS:
            d = norm.parse_date(v)
            if d is None:
                out[key] = "unparseable"
            elif key == "date_of_birth":
                out[key] = "valid" if 0 <= _age_on(d, today) <= 120 else "implausible"
            elif key == "payment_date" and d > today + timedelta(days=1):
                out[key] = "future_date"
            else:
                out[key] = "valid"
        else:
            out[key] = "present"

    # Cross-field consistency (only when every input is present).
    gross, ded, net = (norm.parse_amount(fields.get(k)) for k in ("gross_salary", "total_deductions", "net_pay"))
    if None not in (gross, ded, net):
        out["net_pay"] = "consistent" if abs(gross - ded - net) <= 1.0 else "inconsistent_with_gross_minus_deductions"
    paid = norm.parse_amount(fields.get("emi_paid"))
    parts = [norm.parse_amount(fields.get(k)) for k in ("principal_component", "interest_component")]
    if paid is not None and None not in parts:
        total = sum(parts) + (norm.parse_amount(fields.get("fees_component")) or 0.0)
        out["emi_paid"] = "consistent" if abs(total - paid) <= 1.0 else "inconsistent_with_breakdown"
    return out


# --------------------------------------------------------------------------- #
# Raw upload on disk (encrypted at rest, transient)
# --------------------------------------------------------------------------- #
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]")


def _now() -> datetime:
    return utcnow().replace(tzinfo=None)  # stored naive-UTC, like TimestampMixin


def retention_deadline() -> datetime:
    return _now() + timedelta(hours=max(1, settings.UPLOAD_RETENTION_HOURS))


def temp_path(document_id: int, filename: str) -> str:
    """Server-chosen path: the client filename is sanitized and never trusted."""
    safe = _SAFE_NAME.sub("_", os.path.basename(filename or ""))[:80] or "upload"
    return os.path.join(settings.UPLOAD_DIR, f"{document_id}__{safe}.enc")


def store_raw(document: Document, content: bytes) -> None:
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    with open(temp_path(document.id, document.filename), "wb") as fh:
        fh.write(encrypt_bytes(content))
    document.raw_expires_at = retention_deadline()


def read_raw(document: Document) -> bytes:
    path = temp_path(document.id, document.filename)
    if not os.path.exists(path):
        return b""
    with open(path, "rb") as fh:
        blob = fh.read()
    try:
        return decrypt_bytes(blob)
    except Exception:  # noqa: BLE001 - unreadable/foreign file: treat as missing
        logger.warning("Raw upload for document %s could not be decrypted.", document.id)
        return b""


def purge_raw(document: Document) -> None:
    path = temp_path(document.id, document.filename)
    if os.path.exists(path):
        try:
            os.remove(path)
        except OSError as exc:  # pragma: no cover
            logger.warning("Could not purge raw upload for document %s: %s", document.id, type(exc).__name__)
            return
    document.raw_purged = True
    document.raw_expires_at = None


def raw_available(document: Document) -> bool:
    return not document.raw_purged and os.path.exists(temp_path(document.id, document.filename))


def purge_expired(db: Session, user_id: Optional[int] = None) -> int:
    """Purge raw uploads and retained text past their retention deadline."""
    now = _now()
    purged = 0
    stmt = select(Document).where(
        Document.raw_purged.is_(False), Document.raw_expires_at.is_not(None), Document.raw_expires_at < now
    )
    if user_id is not None:
        stmt = stmt.where(Document.user_id == user_id)
    for doc in db.execute(stmt).scalars().all():
        purge_raw(doc)
        if doc.status == "uploaded":
            doc.status = "expired"
        purged += 1
    mstmt = select(DocumentMetadata).where(
        DocumentMetadata.retained_until.is_not(None), DocumentMetadata.retained_until < now
    )
    for meta in db.execute(mstmt).scalars().all():
        meta.retained_payload = None
        meta.retained_until = None
        purged += 1
    if purged:
        db.flush()
    return purged


# --------------------------------------------------------------------------- #
# Extraction → metadata
# --------------------------------------------------------------------------- #
def _human(fields: List[str]) -> str:
    return ", ".join(FIELD_LABELS.get(f, f.replace("_", " ")) for f in fields)


def _fill_metadata(
    meta: DocumentMetadata,
    document: Document,
    text: str,
    pages: List[str],
    rows: List[List[str]],
    base_status: str,
    base_error: Optional[str],
) -> None:
    """Classify + extract + validate + mask + encrypt into ``meta`` (no commit)."""
    detected = field_extraction.classify_document(text, document.filename)
    eff_type = field_extraction.effective_type(document.doc_type, detected)
    extracted = field_extraction.extract_fields(
        text, eff_type, pages=pages, rows=rows, user_doc_type=document.doc_type
    )
    raw_fields = {k: v for k, v in extracted["fields"].items() if v not in (None, "")}
    transactions = extracted["transactions"]
    missing = extracted["missing"]

    informative = [k for k in raw_fields if k not in _BOOKKEEPING]
    status, error = base_status, base_error
    if not informative and not transactions:
        status = extraction.STATUS_MANUAL
        error = (
            f"Text was read, but none of the fields expected for a "
            f"{eff_type.replace('_', ' ')} were found. Check the document type or review manually."
        )
    elif missing:
        status = extraction.STATUS_PARTIAL
        note = f"Not found in the document: {_human(missing)}."
        error = f"{base_error} {note}".strip() if base_error else note

    meta.detected_type = detected
    meta.effective_type = eff_type
    meta.document_category = extracted["document_category"]
    meta.suggested_type = field_extraction.type_conflict(document.doc_type, text)
    meta.extraction_status = status
    meta.error = (error or None) and error[:255]
    meta.extracted_fields = _encrypt_fields(_mask_display(raw_fields))      # masked, then encrypted
    meta.raw_fields = _encrypt_fields({k: str(v) for k, v in raw_fields.items()})  # raw, encrypted
    meta.transaction_candidates = {
        "payment": _encrypt_json(extracted["payment"]),
        "transactions": _encrypt_json(transactions),
    }
    meta.field_validation = validate_fields(raw_fields)
    meta.field_sources = extracted["sources"] or None
    meta.missing_fields = missing or None
    meta.pii_detected = summarize_pii(detect_pii(text))  # types only, never values
    document.detected_type = detected


def _blank_metadata(meta: DocumentMetadata, status: str, error: Optional[str]) -> None:
    """Honest failure — store NO fabricated fields."""
    meta.detected_type = None
    meta.effective_type = None
    meta.document_category = None
    meta.suggested_type = None
    meta.extraction_status = status
    meta.error = (error or None) and error[:255]
    meta.extracted_fields = {}
    meta.raw_fields = {}
    meta.transaction_candidates = {"payment": None, "transactions": None}
    meta.field_validation = {}
    meta.field_sources = None
    meta.missing_fields = None
    meta.pii_detected = []


def get_metadata(db: Session, document_id: int) -> Optional[DocumentMetadata]:
    return db.scalar(select(DocumentMetadata).where(DocumentMetadata.document_id == document_id))


def process_document(db: Session, document: Document) -> DocumentMetadata:
    """Run the full KYC pipeline for ``document`` and return masked metadata.

    Re-processing (e.g. a retry after installing the OCR engine) replaces the
    previous metadata row instead of adding a second one.
    """
    content = read_raw(document)
    result = extraction.extract(content, document.filename)

    meta = get_metadata(db, document.id)
    if meta is None:
        meta = DocumentMetadata(document_id=document.id)
        db.add(meta)

    if result.ok and result.text:
        _fill_metadata(meta, document, result.text, result.pages, result.rows, result.status, result.error)
        meta.retained_payload = _encrypt_json({"text": result.text, "pages": result.pages, "rows": result.rows})
        meta.retained_until = retention_deadline()
    else:
        logger.info("Extraction produced no usable text for document %s (status=%s).",
                    document.id, result.status)
        _blank_metadata(meta, result.status, result.error)
        meta.retained_payload = None
        meta.retained_until = None

    meta.source_meta = result.source_meta()
    meta.ocr_confidence = result.confidence or 0.0   # internal diagnostics only
    meta.ocr_engine = result.engine
    document.page_count = result.page_count
    document.status = "processed"

    # Purge the raw upload after successful processing. Keep it (encrypted, until
    # it expires) ONLY when it could not be read yet, so a retry is possible.
    if result.status == extraction.STATUS_MANUAL and not result.ok and content:
        document.raw_expires_at = document.raw_expires_at or retention_deadline()
        logger.info("Retaining encrypted raw upload for document %s for a retry.", document.id)
    else:
        purge_raw(document)
        logger.info("Purged raw KYC upload for document %s.", document.id)

    db.flush()
    return meta


def reclassify(db: Session, document: Document, new_doc_type: str) -> DocumentMetadata:
    """Re-extract fields against a user-corrected document type.

    Uses the encrypted extracted text retained until confirmation; raises
    ``LookupError`` when that text is no longer available.
    """
    meta = get_metadata(db, document.id)
    payload = decrypt_json(meta.retained_payload) if meta else None
    document.doc_type = new_doc_type
    if not payload:
        raise LookupError(
            "The extracted text is no longer retained (the document was confirmed or the retention "
            "window passed). Upload the document again to extract it as a different type."
        )
    source = meta.source_meta or {}
    base_status = source.get("status") or extraction.STATUS_EXTRACTED
    base_status = base_status if base_status in (extraction.STATUS_EXTRACTED, extraction.STATUS_PARTIAL) \
        else extraction.STATUS_EXTRACTED
    base_error = source.get("error") if base_status == extraction.STATUS_PARTIAL else None
    _fill_metadata(meta, document, payload.get("text") or "", payload.get("pages") or [],
                   payload.get("rows") or [], base_status, base_error)
    db.flush()
    return meta


def release_retained(meta: Optional[DocumentMetadata]) -> None:
    """Drop the retained extracted text (on confirmation / deletion)."""
    if meta is not None:
        meta.retained_payload = None
        meta.retained_until = None


# --------------------------------------------------------------------------- #
# Profile candidates (documents → scheme-eligibility profile, user-confirmed)
# --------------------------------------------------------------------------- #
def profile_candidates(meta: DocumentMetadata) -> List[dict]:
    """Candidate profile attributes evidenced by a document. Never applied automatically.

    Only attributes the document actually states (or that follow arithmetically
    from it, e.g. age from date of birth) are proposed, each with its basis.
    """
    if meta is None or meta.extraction_status not in (extraction.STATUS_EXTRACTED, extraction.STATUS_PARTIAL):
        return []
    raw = decrypt_fields(meta.raw_fields)
    eff = meta.effective_type
    out: List[dict] = []

    dob = norm.parse_date(raw.get("date_of_birth")) if raw.get("date_of_birth") else None
    if dob:
        out.append({"field": "age", "value": _age_on(dob), "basis": "Date of birth on the document",
                    "estimate": False})
    elif raw.get("year_of_birth", "").isdigit():
        out.append({"field": "age", "value": date.today().year - int(raw["year_of_birth"]),
                    "basis": "Year of birth on the document (approximate)", "estimate": True})
    if raw.get("gender") in ("male", "female", "other", "transgender"):
        out.append({"field": "gender", "value": "other" if raw["gender"] == "transgender" else raw["gender"],
                    "basis": "Gender printed on the document", "estimate": False})
    if raw.get("state"):
        out.append({"field": "state", "value": raw["state"], "basis": "State in the document's address",
                    "estimate": False})
    if eff == field_extraction.SALARY_SLIP:
        monthly = norm.parse_amount(raw.get("gross_salary")) or norm.parse_amount(raw.get("net_pay"))
        if monthly:
            basis_field = "gross salary" if raw.get("gross_salary") else "net pay"
            period = raw.get("pay_period") or "the pay period shown"
            out.append({"field": "annual_income", "value": round(monthly * 12, 2),
                        "basis": f"12 × monthly {basis_field} ({period})", "estimate": True})
        out.append({"field": "employment_type", "value": "salaried",
                    "basis": "A salary slip was issued by an employer", "estimate": False})
    if eff == field_extraction.INCOME_CERTIFICATE and norm.parse_amount(raw.get("annual_income")):
        out.append({"field": "annual_income", "value": norm.parse_amount(raw["annual_income"]),
                    "basis": "Annual income stated on the income certificate", "estimate": False})
    return out
