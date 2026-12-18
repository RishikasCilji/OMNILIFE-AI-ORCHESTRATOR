"""Document-driven financial reconciliation (Task 4).

Turns a verified, *paid* financial document into exactly one financial update —
once — while refusing to double-apply, and refusing to treat an unpaid bill, a
premium notice, an EMI schedule or a policy document as a completed payment.

Guarantees:
  * **Purpose + consent gated**: only documents uploaded for a purpose that
    permits the target module can move money (see ``document_purpose``).
  * **Idempotent**: a document can be applied to a module at most once. The
    outcome is recorded in ``DocumentImport`` (UNIQUE document_id+module), which
    is claimed *before* any money moves; a retried/repeated/concurrent request
    returns the recorded result and never re-debits.
  * **Duplicate-safe** (layered): (1) exact normalized transaction reference,
    (2) biller reference (bill number / consumer no + period), (3) payment
    identifier / bank reference (UTR, RRN …), (4) a fallback on amount + date
    window + direction + biller/category. Amount alone is never a match.
    A *confirmed* duplicate is never inserted again (it can only be linked); an
    *uncertain* match needs explicit user confirmation.
  * **Evidence-gated**: only a document whose status is *paid* creates a debit.
  * **Association-gated**: a repayment/premium updates a specific loan/policy
    only on a reliable identifier match or the user's explicit selection.
  * **Atomic**: the transaction insert, balance update, module records, summary
    recompute, audit and notification commit together or not at all.

The banking data is synthetic — this updates the OMNILIFE demo account only; no
real bank account is read or changed.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, timedelta
from typing import Dict, List, Optional, Set

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.document import Document, DocumentMetadata
from app.models.financial import (
    DocumentImport,
    FinancialProfile,
    InsurancePayment,
    Loan,
    LoanPayment,
    Transaction,
)
from app.models.insurance import InsuranceProfile
from app.security.masking import mask_last_four
from app.services import audit_service, document_purpose, kyc_service
from app.services import normalization as norm
from app.tools import finance_tools
from app.utils.logging import get_logger

logger = get_logger(__name__)

# Actions returned by preview/apply.
APPLY = "apply"
APPLIED = "applied"
DUPLICATE = "duplicate"                    # confirmed existing record — never inserted again
POSSIBLE_DUPLICATE = "possible_duplicate"  # uncertain match — user must confirm
NEEDS_CONFIRMATION = "needs_confirmation"  # completed-payment status / date not reliable
NEEDS_SELECTION = "needs_selection"        # which loan / policy is this for?
NEEDS_REVIEW = "needs_manual_review"       # no reliable amount — cannot be imported
NOT_PAYABLE = "not_payable"                # bill / notice: amount due, or failed/pending payment
REFERENCE_ONLY = "reference_only"          # EMI schedule / policy document: info only
LINKED = "linked_existing"                 # document linked to the existing transaction
NO_EVIDENCE = "no_evidence"
NOT_PERMITTED = "not_permitted"
STATEMENT = "statement"
FAILED = "failed"
PROCESSING = "processing"

_FALLBACK_DAYS = 3
_STATEMENT_DAYS = 1
_AMOUNT_TOL = 0.01

SIMULATION_NOTE = "Updates your simulated OMNILIFE account only — no real bank account is changed."


# --------------------------------------------------------------------------- #
# Candidate access
# --------------------------------------------------------------------------- #
def _metadata(db: Session, document_id: int) -> Optional[DocumentMetadata]:
    return kyc_service.get_metadata(db, document_id)


def _candidate(meta: DocumentMetadata) -> Optional[dict]:
    return kyc_service.decrypt_json((meta.transaction_candidates or {}).get("payment"))


def _statement_txns(meta: DocumentMetadata) -> List[dict]:
    return kyc_service.decrypt_json((meta.transaction_candidates or {}).get("transactions")) or []


def _mask_ref(ref: Optional[str]) -> Optional[str]:
    return mask_last_four(ref) if ref else None


def _candidate_display(c: dict) -> dict:
    """Mask the sensitive references for UI display; keep amount/date/biller visible."""
    return {
        "module": c.get("module"),
        "status": c.get("status"),
        "direction": c.get("direction"),
        "amount": c.get("amount"),
        "currency": c.get("currency", "INR"),
        "date": c.get("date"),
        "due_date": c.get("due_date"),
        "biller": c.get("biller"),
        "category": c.get("category"),
        "payment_method": c.get("payment_method"),
        "reference_masked": _mask_ref(c.get("reference_display") or c.get("reference")),
        "other_references_masked": [_mask_ref(r) for r in (c.get("references") or [])[1:]],
        "loan_account_masked": _mask_ref(c.get("loan_account")),
        "policy_no_masked": _mask_ref(c.get("policy_no")),
    }


# --------------------------------------------------------------------------- #
# Duplicate detection (layered)
# --------------------------------------------------------------------------- #
def _match(txn: Transaction, match_type: str, certainty: str, note: Optional[str] = None) -> dict:
    return {
        "transaction_id": txn.id,
        "date": txn.transaction_date.isoformat(),
        "amount": txn.amount,
        "direction": txn.transaction_type,
        "merchant": txn.merchant,
        "category": txn.category,
        "description": txn.description,
        "reference_masked": _mask_ref(txn.reference_id),
        "source_document_id": txn.source_document_id,
        "match_type": match_type,
        "certainty": certainty,
        "note": note,
    }


def _variants(refs) -> Set[str]:
    out: Set[str] = set()
    for ref in refs:
        out |= norm.ref_variants(ref)
    return out


_BILLER_NOISE = re.compile(r"\b(ltd|limited|pvt|private|llp|inc|co|company|the|corporation)\b")


def _biller_key(value: Optional[str]) -> str:
    low = _BILLER_NOISE.sub(" ", (value or "").lower())
    return re.sub(r"[^a-z0-9]", "", low)


def _same_biller(a: Optional[str], b: Optional[str]) -> bool:
    ka, kb = _biller_key(a), _biller_key(b)
    if len(ka) < 3 or len(kb) < 3:
        return False
    return ka == kb or ka in kb or kb in ka


def find_duplicates(db: Session, user_id: int, candidate: dict, statement_line: bool = False) -> List[dict]:
    """Layered duplicate search over the user's transaction history.

    Returns matches tagged ``certainty``: ``confirmed`` (same reference/bill and
    same amount), ``uncertain`` (needs the user's judgement) or ``probable``
    (statement line with the same amount, posting date and direction).
    """
    rows = list(db.execute(select(Transaction).where(Transaction.user_id == user_id)).scalars().all())
    amount = candidate.get("amount")
    direction = candidate.get("direction", "debit")
    cand_date = norm.parse_date(candidate.get("date")) if candidate.get("date") else None
    primary = norm.ref_variants(candidate.get("reference"))
    cand_refs = _variants([candidate.get("reference"), *(candidate.get("references") or [])])
    biller_ref = candidate.get("biller_reference")

    matches: List[dict] = []
    seen: Set[int] = set()

    def add(t: Transaction, match_type: str, certainty: str, note: Optional[str] = None) -> None:
        if t.id not in seen:
            seen.add(t.id)
            matches.append(_match(t, match_type, certainty, note))

    def same_amount(t: Transaction) -> bool:
        return amount is not None and abs(t.amount - amount) <= _AMOUNT_TOL

    # Layers 1 + 3: transaction reference / payment identifier (UTR, bank ref, …).
    if cand_refs:
        for t in rows:
            t_refs = _variants([t.reference_id, *(t.alt_references or [])])
            if not (t_refs & cand_refs):
                continue
            kind = "transaction_reference" if (primary & t_refs) else "payment_reference"
            if same_amount(t) and t.transaction_type == direction:
                add(t, kind, "confirmed")
            else:
                add(t, kind, "uncertain", "Same reference, but the amount or direction differs.")
    # Layer 2: provider / biller reference (the same bill).
    if biller_ref:
        for t in rows:
            if t.biller_reference and t.biller_reference == biller_ref:
                if same_amount(t) and t.transaction_type == direction:
                    add(t, "biller_reference", "confirmed")
                else:
                    add(t, "biller_reference", "uncertain", "Same bill reference, different amount.")
    if any(m["certainty"] == "confirmed" for m in matches):
        return matches

    # Layer 4: careful fallback — never amount alone.
    if amount is None or cand_date is None:
        return matches
    window = _STATEMENT_DAYS if statement_line else _FALLBACK_DAYS
    category = (candidate.get("category") or "").lower()
    for t in rows:
        if t.id in seen or t.transaction_type != direction or not same_amount(t):
            continue
        if abs((t.transaction_date - cand_date).days) > window:
            continue
        if statement_line:
            add(t, "amount_date_direction", "probable",
                "Same amount, direction and posting date as an existing transaction.")
        elif _same_biller(candidate.get("biller"), t.merchant):
            add(t, "amount_date_biller", "uncertain", "Same biller and amount within a few days.")
        elif category and (t.category or "").lower() == category:
            add(t, "amount_date_category", "uncertain", "Same category and amount within a few days.")
    return matches


# --------------------------------------------------------------------------- #
# Loan / policy association
# --------------------------------------------------------------------------- #
def _last4(value: Optional[str]) -> Optional[str]:
    ref = norm.normalize_ref(value)
    return ref[-4:] if len(ref) >= 4 else None


def _loan_option(loan: Loan) -> dict:
    return {"id": loan.id, "label": f"{loan.loan_type.title()} loan · EMI ₹{loan.emi:,.0f}",
            "emi": loan.emi, "account_last4": loan.account_ref_last4}


def _policy_option(p: InsuranceProfile) -> dict:
    return {"id": p.id, "label": f"{p.policy_type.replace('_', ' ').title()} · {p.provider or 'provider'}",
            "premium": p.premium, "policy_last4": p.policy_ref_last4}


def associate_loan(db: Session, user_id: int, candidate: dict, target_id: Optional[int]) -> dict:
    loans = list(db.execute(select(Loan).where(Loan.user_id == user_id, Loan.status == "active")).scalars().all())
    options = [_loan_option(l) for l in loans]
    if target_id is not None:
        if target_id == 0:
            return {"loan": None, "basis": "user_declined", "needs_selection": False, "options": options}
        loan = next((l for l in loans if l.id == target_id), None)
        if loan is None:
            raise LookupError("That loan was not found among your active loans.")
        return {"loan": loan, "basis": "user_selected", "needs_selection": False, "options": options}
    if not loans:
        return {"loan": None, "basis": "no_loans", "needs_selection": False, "options": []}
    last4 = _last4(candidate.get("loan_account"))
    if last4:
        hits = [l for l in loans if (l.account_ref_last4 or "").upper() == last4.upper()]
        if len(hits) == 1:
            return {"loan": hits[0], "basis": "loan_account", "needs_selection": False, "options": options}
    if len(loans) == 1:
        # The only active loan, unless its stored account reference contradicts the
        # receipt's. Amount alone is never used (part-payments and prepayments differ).
        only = loans[0]
        ref = (only.account_ref_last4 or "").upper()
        if not (last4 and ref and ref != last4.upper()):
            return {"loan": only, "basis": "only_active_loan", "needs_selection": False, "options": options}
    suggested = None
    amount = candidate.get("amount")
    if amount:
        close = [l for l in loans if abs(l.emi - amount) <= max(1.0, 0.01 * l.emi)]
        suggested = close[0].id if len(close) == 1 else None
    return {"loan": None, "basis": "needs_selection", "needs_selection": True, "options": options,
            "suggested_id": suggested}


def associate_policy(db: Session, user_id: int, candidate: dict, target_id: Optional[int]) -> dict:
    policies = list(db.execute(select(InsuranceProfile).where(InsuranceProfile.user_id == user_id)).scalars().all())
    options = [_policy_option(p) for p in policies]
    if target_id is not None:
        if target_id == 0:
            return {"policy": None, "basis": "user_declined", "needs_selection": False, "options": options}
        policy = next((p for p in policies if p.id == target_id), None)
        if policy is None:
            raise LookupError("That policy was not found among your policies.")
        return {"policy": policy, "basis": "user_selected", "needs_selection": False, "options": options}
    if not policies:
        return {"policy": None, "basis": "no_policies", "needs_selection": False, "options": []}
    last4 = _last4(candidate.get("policy_no"))
    if last4:
        hits = [p for p in policies if (p.policy_ref_last4 or "").upper() == last4.upper()]
        if len(hits) == 1:
            return {"policy": hits[0], "basis": "policy_number", "needs_selection": False, "options": options}
    return {"policy": None, "basis": "needs_selection", "needs_selection": True, "options": options,
            "suggested_id": None}


# --------------------------------------------------------------------------- #
# Decision (shared by preview and apply — the backend always re-decides)
# --------------------------------------------------------------------------- #
def _existing_import(db: Session, document_id: int, module: str) -> Optional[DocumentImport]:
    return db.scalar(
        select(DocumentImport).where(
            DocumentImport.document_id == document_id, DocumentImport.target_module == module
        )
    )


_STATUS_REASON = {
    "due": "This is a bill/notice showing an amount DUE, not a completed payment. No debit will be recorded.",
    "failed": "The document shows a FAILED payment. Nothing will be recorded.",
    "pending": "The document shows a PENDING payment. Nothing will be recorded until it completes.",
}


def _decide(db: Session, user_id: int, document: Document, target_id: Optional[int] = None) -> dict:
    meta = _metadata(db, document.id)
    if meta is None:
        return {"action": NO_EVIDENCE, "reason": "Document has not been processed yet."}
    if not document_purpose.allows_any_financial(document.purpose):
        return {"action": NOT_PERMITTED,
                "reason": f"This document was uploaded for '{document_purpose.label(document.purpose)}', "
                          "which does not permit financial updates. Upload it with the "
                          "'Financial reconciliation' purpose to import it."}
    if meta.extraction_status not in ("extracted", "partial"):
        return {"action": NO_EVIDENCE,
                "reason": f"No usable content extracted ({meta.extraction_status}). Manual review required."}

    candidate = _candidate(meta)
    statement = _statement_txns(meta)
    if (not candidate or candidate.get("amount") is None) and statement:
        if not document_purpose.allows(document.purpose, "banking"):
            return {"action": NOT_PERMITTED, "reason": "This purpose does not permit Banking updates."}
        return {"action": STATEMENT, "module": "banking", "lines": statement}
    if not candidate:
        return {"action": NO_EVIDENCE, "reason": "This document does not evidence a payment or bill."}

    module = candidate.get("module") or "banking"
    out = {"module": module, "candidate": candidate}
    if not document_purpose.allows(document.purpose, module):
        return {**out, "action": NOT_PERMITTED,
                "reason": f"The '{document_purpose.label(document.purpose)}' purpose does not permit "
                          f"{module} updates."}

    existing = _existing_import(db, document.id, module)
    if existing and existing.status in (APPLIED, LINKED):
        return {**out, "action": existing.status, "import": existing,
                "reason": "Already imported — no change made." if existing.status == APPLIED
                else "Already linked to an existing transaction — no change made."}

    status = candidate.get("status", "unknown")
    if status in ("due", "failed", "pending"):
        return {**out, "action": NOT_PAYABLE, "reason": _STATUS_REASON[status]}
    if status in ("schedule", "reference"):
        what = "an EMI schedule/statement" if status == "schedule" else "a policy document"
        return {**out, "action": REFERENCE_ONLY,
                "reason": f"This is {what}, not proof of a completed payment. It can be saved as "
                          "reference information only — no debit."}
    if candidate.get("amount") is None:
        return {**out, "action": NEEDS_REVIEW,
                "reason": "Could not read a reliable amount from the document, so it cannot be imported. "
                          "Check the document or record the payment manually."}

    association: dict = {}
    try:
        if module == "lending":
            association = associate_loan(db, user_id, candidate, target_id)
        elif module == "insurance":
            association = associate_policy(db, user_id, candidate, target_id)
    except LookupError as exc:
        return {**out, "action": NEEDS_SELECTION, "reason": str(exc), "association": {}}
    out["association"] = association

    matches = find_duplicates(db, user_id, candidate)
    out["matches"] = matches
    confirmed = [m for m in matches if m["certainty"] == "confirmed"]
    if confirmed:
        return {**out, "action": DUPLICATE,
                "reason": "This payment is already recorded (same reference and amount). It will not be "
                          "imported or deducted again. You can link this document to the existing record."}

    needs: List[str] = []
    if status == "unknown":
        needs.append("The document does not clearly state that the payment was completed.")
    if not candidate.get("date"):
        needs.append("No payment date was found; confirming records it with today's date.")
    if matches:
        needs.append("It may match an existing transaction (see below).")
    if association.get("needs_selection"):
        what = "loan" if module == "lending" else "policy"
        return {**out, "action": NEEDS_SELECTION, "confirmations": needs,
                "reason": f"Select which {what} this payment belongs to (or choose 'not one of mine')."}
    if matches:
        return {**out, "action": POSSIBLE_DUPLICATE, "confirmations": needs,
                "reason": "This payment may already be recorded. Review the possible match before importing."}
    if needs:
        return {**out, "action": NEEDS_CONFIRMATION, "confirmations": needs,
                "reason": "Please confirm before importing: " + " ".join(needs)}
    return {**out, "action": APPLY, "reason": "Ready to import as a new transaction."}


def _association_view(association: dict) -> Optional[dict]:
    if not association:
        return None
    target = association.get("loan") or association.get("policy")
    return {
        "basis": association.get("basis"),
        "target_id": target.id if target is not None else None,
        "needs_selection": association.get("needs_selection", False),
        "options": association.get("options", []),
        "suggested_id": association.get("suggested_id"),
    }


# --------------------------------------------------------------------------- #
# Statements
# --------------------------------------------------------------------------- #
_STATEMENT_CATEGORIES = (
    ("salary", r"\b(salary|payroll|sal)\b"), ("electricity", r"\b(electric|electricity|bescom|power)\b"),
    ("rent", r"\brent\b"), ("emi", r"\b(emi|loan)\b"), ("insurance", r"\b(insurance|premium|lic)\b"),
    ("food", r"\b(grocery|groceries|supermarket|mart|restaurant|food|swiggy|zomato)\b"),
    ("transport", r"\b(fuel|petrol|uber|ola|metro|irctc)\b"), ("utilities", r"\b(water|gas|broadband|mobile|recharge)\b"),
    ("shopping", r"\b(amazon|flipkart|shopping|store|purchase)\b"), ("transfer", r"\b(upi|imps|neft|rtgs|transfer)\b"),
)


def _statement_category(description: str, direction: str) -> str:
    low = (description or "").lower()
    for category, pattern in _STATEMENT_CATEGORIES:
        if re.search(pattern, low):
            return category
    return "income" if direction == "credit" else "other"


def _classify_statement_lines(db: Session, user_id: int, lines: List[dict]) -> List[dict]:
    out = []
    for idx, t in enumerate(lines):
        base = {
            "index": idx, "date": t.get("date"), "amount": t.get("amount"), "direction": t.get("direction"),
            "description": t.get("description"), "reference_masked": _mask_ref(t.get("reference_display")),
            "location": t.get("location"),
        }
        if t.get("amount") is None or t.get("direction") not in ("debit", "credit"):
            out.append({**base, "outcome": "needs_review",
                        "note": "Debit/credit direction could not be determined — not imported."})
            continue
        cand = {"reference": t.get("reference"), "references": [t["reference"]] if t.get("reference") else [],
                "amount": t["amount"], "direction": t["direction"], "date": t.get("date"),
                "biller": None, "category": None}
        matches = find_duplicates(db, user_id, cand, statement_line=True)
        if any(m["certainty"] == "confirmed" for m in matches):
            out.append({**base, "outcome": "duplicate", "matches": matches})
        elif matches:
            out.append({**base, "outcome": "probable_duplicate", "matches": matches})
        else:
            out.append({**base, "outcome": "new"})
    return out


def _statement_summary(classified: List[dict]) -> dict:
    count = lambda o: sum(1 for c in classified if c["outcome"] == o)  # noqa: E731
    return {
        "total": len(classified), "new": count("new"),
        "duplicates": count("duplicate") + count("probable_duplicate"),
        "confirmed_duplicates": count("duplicate"), "probable_duplicates": count("probable_duplicate"),
        "needs_review": count("needs_review"),
    }


# --------------------------------------------------------------------------- #
# Preview
# --------------------------------------------------------------------------- #
def preview_import(db: Session, user_id: int, document: Document, target_id: Optional[int] = None) -> dict:
    """What importing this document WOULD do. Makes no changes."""
    d = _decide(db, user_id, document, target_id)
    action = d["action"]
    if action == STATEMENT:
        classified = _classify_statement_lines(db, user_id, d["lines"])
        summary = _statement_summary(classified)
        existing = _existing_import(db, document.id, "banking")
        if existing and existing.status == APPLIED:
            return {"action": APPLIED, "module": "banking", "reason": "Statement already imported.",
                    "import_id": existing.id, "statement": summary, "simulation_note": SIMULATION_NOTE}
        return {
            "action": STATEMENT, "module": "banking", "statement": summary, "lines": classified,
            "reason": f"Bank statement with {summary['new']} new and {summary['duplicates']} already-recorded "
                      f"transaction(s); {summary['needs_review']} line(s) need review and will not be imported.",
            "simulation_note": SIMULATION_NOTE,
        }
    out = {"action": action, "module": d.get("module"), "reason": d.get("reason")}
    if d.get("candidate"):
        out["candidate"] = _candidate_display(d["candidate"])
    if "matches" in d:
        out["matches"] = d["matches"]
    if d.get("confirmations"):
        out["confirmations"] = d["confirmations"]
    if d.get("association"):
        out["association"] = _association_view(d["association"])
    if d.get("import") is not None:
        out["import_id"] = d["import"].id
        out["transaction_id"] = d["import"].transaction_id
    if action in (APPLY, NEEDS_CONFIRMATION, POSSIBLE_DUPLICATE, NEEDS_SELECTION):
        out["simulation_note"] = SIMULATION_NOTE
    return out


# --------------------------------------------------------------------------- #
# Apply (idempotent + atomic)
# --------------------------------------------------------------------------- #
def _get_financial(db: Session, user_id: int) -> FinancialProfile:
    fp = db.scalar(select(FinancialProfile).where(FinancialProfile.user_id == user_id))
    if fp is None:
        fp = FinancialProfile(user_id=user_id)
        db.add(fp)
        db.flush()
    return fp


def _monthly_average(db: Session, user_id: int, direction: str) -> float:
    """Average monthly total of ``direction`` transactions over the months that have them (last 12)."""
    rows = db.scalars(
        select(Transaction).where(Transaction.user_id == user_id, Transaction.transaction_type == direction)
    ).all()
    by_month: Dict[str, float] = defaultdict(float)
    for t in rows:
        by_month[t.transaction_date.strftime("%Y-%m")] += t.amount
    if not by_month:
        return 0.0
    recent = sorted(by_month.keys())[-12:]
    return round(sum(by_month[m] for m in recent) / len(recent), 2)


def _claim(db: Session, user_id: int, document_id: int, module: str) -> DocumentImport:
    """Get-or-create the ledger row for (document, module) before anything else."""
    row = _existing_import(db, document_id, module)
    if row is not None:
        return row
    row = DocumentImport(user_id=user_id, document_id=document_id, target_module=module, status=PROCESSING)
    db.add(row)
    try:
        db.flush()
    except IntegrityError:  # a concurrent request claimed it first
        db.rollback()
        row = _existing_import(db, document_id, module)
    return row


def _record(db: Session, user_id: int, document_id: int, module: str, status: str, **fields) -> DocumentImport:
    row = _claim(db, user_id, document_id, module)
    if row.status in (APPLIED, LINKED):  # never downgrade a completed import
        return row
    row.status = status
    for key, value in fields.items():
        setattr(row, key, value)
    return row


def _add_transaction(db: Session, user_id: int, cand: dict, document_id: int, note: str = "") -> Transaction:
    cand_date = norm.parse_date(cand.get("date")) if cand.get("date") else None
    biller = (cand.get("biller") or "").strip() or None
    label = (biller or cand.get("category") or "Payment").strip()
    refs = [r for r in (cand.get("references") or []) if r]
    txn = Transaction(
        user_id=user_id,
        transaction_date=cand_date or date.today(),
        category=cand.get("category") or "other",
        amount=round(float(cand["amount"]), 2),
        transaction_type=cand.get("direction", "debit"),
        description=f"{label[:80]} (imported from document #{document_id}){note}"[:255],
        reference_id=cand.get("reference") or (refs[0] if refs else None),
        alt_references=[r for r in refs if r != cand.get("reference")] or None,
        biller_reference=cand.get("biller_reference"),
        merchant=biller[:128] if biller else None,
        source_document_id=document_id,
    )
    db.add(txn)
    db.flush()
    return txn


def _loan_outstanding(db: Session, loan: Loan) -> float:
    """Outstanding principal per the loan's own amortization rules when not yet tracked."""
    if loan.outstanding_principal is not None:
        return loan.outstanding_principal
    paid = db.scalars(select(LoanPayment).where(LoanPayment.loan_id == loan.id, LoanPayment.paid.is_(True))).all()
    if not paid:
        return round(loan.principal, 2)
    split = finance_tools.amortization_split(loan.principal, loan.interest_rate, loan.tenure_months, len(paid))
    return split["closing_balance"]


def _apply_lending(db: Session, loan: Optional[Loan], candidate: dict, txn: Transaction, document_id: int) -> dict:
    if loan is None:
        return {"note": "Recorded as a general EMI debit (not linked to a loan)."}
    schedule = list(db.scalars(
        select(LoanPayment).where(LoanPayment.loan_id == loan.id).order_by(LoanPayment.due_date)
    ).all())
    pending = [p for p in schedule if not p.paid]
    if not pending:
        return {"loan_id": loan.id, "note": "No unpaid instalment left to mark."}
    inst = pending[0]
    instalment_no = schedule.index(inst) + 1
    tol = max(1.0, 0.01 * inst.amount)
    total_paid = round((inst.amount_paid or 0.0) + txn.amount, 2)

    p_doc, i_doc = candidate.get("principal_component"), candidate.get("interest_component")
    f_doc = candidate.get("fees_component") or 0.0
    if p_doc is not None and i_doc is not None and abs(p_doc + i_doc + f_doc - txn.amount) <= 1.0:
        principal, interest, fees, basis = p_doc, i_doc, f_doc, "document_breakdown"
    elif abs(total_paid - inst.amount) <= tol:
        split = finance_tools.amortization_split(loan.principal, loan.interest_rate, loan.tenure_months, instalment_no)
        principal, interest, fees, basis = split["principal"], split["interest"], 0.0, "amortization_schedule"
    else:
        principal = interest = fees = None
        basis = "insufficient_breakdown"

    outstanding = _loan_outstanding(db, loan)
    inst.amount_paid = total_paid
    inst.reference_id = candidate.get("reference")
    inst.source_document_id = document_id
    fully_paid = total_paid >= inst.amount - tol
    if fully_paid:
        inst.paid = True
        inst.paid_date = txn.transaction_date
    if principal is not None:
        inst.principal_component, inst.interest_component, inst.fees_component = principal, interest, fees
        outstanding = round(max(0.0, outstanding - principal), 2)
    loan.outstanding_principal = outstanding
    excess = round(total_paid - inst.amount, 2) if total_paid > inst.amount + tol else None
    return {
        "loan_id": loan.id, "loan_payment_id": inst.id, "instalment_no": instalment_no,
        "instalment_status": "paid" if fully_paid else "partial",
        "principal_component": principal, "interest_component": interest, "fees_component": fees,
        "split_basis": basis, "outstanding_principal": outstanding, "unallocated_excess": excess,
        "lender_reported_outstanding": candidate.get("outstanding_principal"),
        "note": None if principal is not None else
        "Principal not reduced: the document gives no principal/interest breakdown and the amount does "
        "not match a scheduled instalment.",
    }


def _apply_insurance(db: Session, user_id: int, policy: Optional[InsuranceProfile], candidate: dict,
                     txn: Transaction, document_id: int) -> dict:
    pay = InsurancePayment(
        user_id=user_id, insurance_id=policy.id if policy else None, amount=txn.amount,
        paid_date=txn.transaction_date, status="paid", reference_id=candidate.get("reference"),
        source_document_id=document_id,
    )
    db.add(pay)
    if policy is not None and (policy.last_premium_paid_date is None
                               or txn.transaction_date > policy.last_premium_paid_date):
        policy.last_premium_paid_date = txn.transaction_date
    db.flush()
    return {"insurance_payment_id": pay.id, "policy_id": policy.id if policy else None,
            "note": None if policy else "Premium recorded without a linked policy."}


def _reference_decision(candidate: dict, association: dict) -> dict:
    target = (association or {}).get("policy") or (association or {}).get("loan")
    return {
        "kind": candidate.get("status"), "amount": candidate.get("amount"), "due_date": candidate.get("due_date"),
        "category": candidate.get("category"), "linked_id": target.id if target is not None else None,
        "reference_masked": _mask_ref(candidate.get("policy_no") or candidate.get("loan_account")),
    }


def apply_import(
    db: Session, user_id: int, document: Document, module: Optional[str] = None, confirm: bool = False,
    target_id: Optional[int] = None, link_existing: bool = False,
) -> dict:
    """Idempotently apply ``document`` to the appropriate module. Atomic and backend-enforced."""
    d = _decide(db, user_id, document, target_id)
    action = d["action"]
    target = d.get("module") or module or "banking"

    if action == STATEMENT:
        return _apply_statement(db, user_id, document, d["lines"])
    if action in (APPLIED, LINKED):
        imp = d["import"]
        return {"status": action, "module": target, "import_id": imp.id, "transaction_id": imp.transaction_id,
                "balance_updated": False, "message": d["reason"],
                "balance": round(_get_financial(db, user_id).current_balance, 2)}
    if action in (NO_EVIDENCE, NOT_PERMITTED):
        if action == NO_EVIDENCE and d.get("candidate") is not None:
            _record(db, user_id, document.id, target, NO_EVIDENCE)
            db.commit()
        return {"status": action, "module": target, "balance_updated": False, "message": d["reason"]}

    candidate = d["candidate"]
    if action in (NOT_PAYABLE, REFERENCE_ONLY, NEEDS_REVIEW):
        _record(db, user_id, document.id, target, action, amount=candidate.get("amount"),
                biller=(candidate.get("biller") or None) and candidate["biller"][:128],
                decision=_reference_decision(candidate, d.get("association") or {}))
        audit_service.log_action(db, user_id=user_id, action="document.reconcile",
                                 detail={"outcome": action, "module": target})
        db.commit()
        return {"status": action, "module": target, "balance_updated": False, "message": d["reason"]}

    if action == DUPLICATE:
        existing = next(m for m in d["matches"] if m["certainty"] == "confirmed")
        if link_existing:
            row = _record(db, user_id, document.id, target, LINKED, transaction_id=existing["transaction_id"],
                          reference_id=candidate.get("reference"), amount=candidate.get("amount"),
                          decision={"matches": d["matches"], "linked": True})
            audit_service.log_action(db, user_id=user_id, action="document.reconcile",
                                     detail={"outcome": LINKED, "module": target})
            db.commit()
            return {"status": LINKED, "module": target, "import_id": row.id,
                    "transaction_id": existing["transaction_id"], "balance_updated": False,
                    "message": "Linked this document to the existing transaction. Nothing was deducted again."}
        _record(db, user_id, document.id, target, DUPLICATE, reference_id=candidate.get("reference"),
                amount=candidate.get("amount"), decision={"matches": d["matches"]})
        db.commit()
        return {"status": DUPLICATE, "module": target, "matches": d["matches"], "balance_updated": False,
                "message": "Already recorded — not imported again. You can link the document to that record."}

    if action == NEEDS_SELECTION or (action in (NEEDS_CONFIRMATION, POSSIBLE_DUPLICATE) and not confirm):
        _record(db, user_id, document.id, target, action, reference_id=candidate.get("reference"),
                amount=candidate.get("amount"), decision={"matches": d.get("matches", [])})
        db.commit()
        return {"status": action, "module": target, "balance_updated": False, "message": d["reason"],
                "matches": d.get("matches", []), "confirmations": d.get("confirmations", []),
                "association": _association_view(d.get("association", {}))}

    # ---- apply (new, or user-confirmed) — all-or-nothing --------------------
    row = _claim(db, user_id, document.id, target)
    if row.status in (APPLIED, LINKED):
        return {"status": row.status, "module": target, "import_id": row.id, "transaction_id": row.transaction_id,
                "balance_updated": False, "message": "Already imported — no change made.",
                "balance": round(_get_financial(db, user_id).current_balance, 2)}
    association = d.get("association") or {}
    try:
        note = "" if candidate.get("date") else " — date not on document; recorded on import date"
        txn = _add_transaction(db, user_id, candidate, document.id, note)
        fp = _get_financial(db, user_id)
        fp.current_balance = round(fp.current_balance - txn.amount, 2)

        module_detail: dict = {}
        if target == "lending":
            module_detail = _apply_lending(db, association.get("loan"), candidate, txn, document.id)
        elif target == "insurance":
            module_detail = _apply_insurance(db, user_id, association.get("policy"), candidate, txn, document.id)

        fp.monthly_expense_estimate = _monthly_average(db, user_id, "debit")
        row.status = APPLIED
        row.transaction_id = txn.id
        row.reference_id = candidate.get("reference")
        row.amount = txn.amount
        row.biller = txn.merchant
        row.decision = {"confirmed": confirm, "had_possible_match": bool(d.get("matches")),
                        "association_basis": association.get("basis"), **module_detail}
        db.flush()
        audit_service.log_action(
            db, user_id=user_id, action="document.reconcile",
            detail={"outcome": APPLIED, "module": target, "category": candidate.get("category")},
        )
        audit_service.create_notification(
            db, user_id=user_id, title="Document imported",
            message=f"Recorded a ₹{txn.amount:,.0f} {candidate.get('category') or 'payment'} debit from a "
                    "verified document and updated your simulated balance.",
            level="success", category="reconciliation",
        )
        db.commit()
    except Exception as exc:  # noqa: BLE001 - never leave a partial update
        db.rollback()
        logger.exception("Reconciliation apply failed: %s", type(exc).__name__)
        _record(db, user_id, document.id, target, FAILED)
        db.commit()
        return {"status": FAILED, "module": target, "balance_updated": False,
                "message": "Import failed; no changes were made. You can retry safely."}

    return {
        "status": APPLIED, "module": target, "import_id": row.id, "transaction_id": txn.id,
        "balance_updated": True, "balance": round(fp.current_balance, 2),
        "monthly_expense_estimate": fp.monthly_expense_estimate,
        "message": f"Recorded ₹{txn.amount:,.0f} and updated your banking records.",
        "simulation_note": SIMULATION_NOTE,
        **module_detail,
    }


def _apply_statement(db: Session, user_id: int, document: Document, lines: List[dict]) -> dict:
    """Import a bank statement: add NEW lines only; skip recorded/uncertain ones. Idempotent."""
    row = _claim(db, user_id, document.id, "banking")
    if row.status == APPLIED:
        return {"status": APPLIED, "module": "banking", "balance_updated": False,
                "message": "Statement already imported.", "created_count": 0, "skipped_count": 0,
                "balance": round(_get_financial(db, user_id).current_balance, 2)}
    try:
        classified = _classify_statement_lines(db, user_id, lines)
        fp = _get_financial(db, user_id)
        created, credits = 0, 0
        outcomes = []
        for c in classified:
            if c["outcome"] != "new":
                outcomes.append({"index": c["index"], "outcome": c["outcome"],
                                 "matched_ids": [m["transaction_id"] for m in c.get("matches", [])]})
                continue
            line = lines[c["index"]]
            cand = {
                "reference": line.get("reference"), "references": [line["reference"]] if line.get("reference") else [],
                "amount": line["amount"], "direction": line["direction"], "date": line.get("date"),
                "biller": None, "category": _statement_category(line.get("description"), line["direction"]),
                "biller_reference": None,
            }
            txn = _add_transaction(db, user_id, cand, document.id)
            txn.description = f"{(line.get('description') or 'Statement entry')[:80]} (statement #{document.id})"
            if txn.transaction_type == "credit":
                fp.current_balance = round(fp.current_balance + txn.amount, 2)
                credits += 1
            else:
                fp.current_balance = round(fp.current_balance - txn.amount, 2)
            created += 1
            outcomes.append({"index": c["index"], "outcome": "imported", "transaction_id": txn.id})
        fp.monthly_expense_estimate = _monthly_average(db, user_id, "debit")
        if credits:
            fp.monthly_income_estimate = _monthly_average(db, user_id, "credit")
        summary = _statement_summary(classified)
        skipped = summary["duplicates"]
        row.status = APPLIED
        row.decision = {"created": created, "skipped": skipped, "needs_review": summary["needs_review"],
                        "lines": outcomes}
        audit_service.log_action(db, user_id=user_id, action="document.reconcile",
                                 detail={"outcome": "statement", "created": created, "skipped": skipped})
        db.commit()
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        logger.exception("Statement import failed: %s", type(exc).__name__)
        _record(db, user_id, document.id, "banking", FAILED)
        db.commit()
        return {"status": FAILED, "balance_updated": False,
                "message": "Statement import failed; no changes were made. You can retry safely."}
    extra = f"; {summary['needs_review']} need review" if summary["needs_review"] else ""
    return {
        "status": APPLIED, "module": "banking", "balance_updated": created > 0,
        "created_count": created, "skipped_count": skipped, "needs_review_count": summary["needs_review"],
        "balance": round(fp.current_balance, 2), "simulation_note": SIMULATION_NOTE,
        "monthly_expense_estimate": fp.monthly_expense_estimate,
        "monthly_income_estimate": fp.monthly_income_estimate,
        "message": f"Imported {created} new transaction(s); skipped {skipped} already recorded{extra}.",
    }


def import_history(db: Session, user_id: int, document_id: Optional[int] = None) -> List[dict]:
    """Source, time, status and result of each import (for audit + UI)."""
    stmt = select(DocumentImport).where(DocumentImport.user_id == user_id)
    if document_id is not None:
        stmt = stmt.where(DocumentImport.document_id == document_id)
    rows = db.execute(stmt.order_by(DocumentImport.created_at.desc())).scalars().all()
    return [
        {"id": r.id, "document_id": r.document_id, "module": r.target_module, "status": r.status,
         "transaction_id": r.transaction_id, "amount": r.amount, "biller": r.biller,
         "reference_masked": _mask_ref(r.reference_id),
         "created_at": r.created_at.isoformat() if r.created_at else None,
         "updated_at": r.updated_at.isoformat() if r.updated_at else None}
        for r in rows
    ]
