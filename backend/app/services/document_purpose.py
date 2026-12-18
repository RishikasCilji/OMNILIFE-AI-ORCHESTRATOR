"""Upload purposes and what each one permits (single source of truth).

Documents are processed only for the purpose the user selected at upload
(spec privacy rules + TASKS "process files according to the selected purpose").
A KYC upload can never move money; a reconciliation upload never feeds the
scheme-eligibility profile. The frontend reads these from
``GET /documents/supported-formats`` so the UI and backend never disagree.
"""
from __future__ import annotations

from typing import Dict, Optional

PURPOSES: Dict[str, dict] = {
    "kyc_verification": {
        "label": "KYC verification",
        "uses": {"profile"},
        "description": "Identity / address verification. May propose profile details for your confirmation.",
    },
    "financial_reconciliation": {
        "label": "Financial reconciliation",
        "uses": {"banking", "lending", "insurance"},
        "description": "Bills, receipts and statements that may update Banking, Lending or Insurance records.",
    },
    "scheme_application": {
        "label": "Scheme application / eligibility",
        "uses": {"profile"},
        "description": "Evidence (age, state, income) for scheme eligibility — applied only after you confirm.",
    },
    "loan_application": {
        "label": "Loan application",
        "uses": {"lending", "profile"},
        "description": "Income and loan documents. Loan repayment receipts may update Lending records.",
    },
}

# Legacy / shorthand values accepted from older clients.
_ALIASES = {"kyc": "kyc_verification", "reconciliation": "financial_reconciliation"}

FINANCIAL_MODULES = ("banking", "lending", "insurance")


def normalize_purpose(value: Optional[str]) -> Optional[str]:
    key = (value or "").strip().lower()
    key = _ALIASES.get(key, key)
    return key if key in PURPOSES else None


def allows(purpose: Optional[str], use: str) -> bool:
    key = normalize_purpose(purpose)
    return bool(key) and use in PURPOSES[key]["uses"]


def allows_any_financial(purpose: Optional[str]) -> bool:
    return any(allows(purpose, m) for m in FINANCIAL_MODULES)


def label(purpose: Optional[str]) -> str:
    key = normalize_purpose(purpose)
    return PURPOSES[key]["label"] if key else (purpose or "unknown")


def as_options() -> list:
    return [
        {"value": key, "label": spec["label"], "uses": sorted(spec["uses"]), "description": spec["description"]}
        for key, spec in PURPOSES.items()
    ]
