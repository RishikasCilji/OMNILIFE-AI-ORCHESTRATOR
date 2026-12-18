"""Masking utilities for PII minimization."""
from __future__ import annotations

from typing import List

from app.security.pii import detect_pii


def mask_name(name: str) -> str:
    name = (name or "").strip()
    if not name:
        return ""
    parts = name.split()
    masked = [p[0] + "*" * max(len(p) - 1, 1) for p in parts]
    return " ".join(masked)


def mask_last_four(value: str) -> str:
    digits = "".join(ch for ch in (value or "") if ch.isalnum())
    if len(digits) <= 4:
        return "X" * len(digits)
    return "X" * (len(digits) - 4) + digits[-4:]


def mask_account(value: str) -> str:
    """Format as ``XXXX XXXX 1234``."""
    masked = mask_last_four(value)
    grouped = [masked[i : i + 4] for i in range(0, len(masked), 4)]
    return " ".join(grouped)


def mask_email(email: str) -> str:
    if "@" not in (email or ""):
        return "***"
    local, domain = email.split("@", 1)
    if not local:
        return "***@" + domain
    return local[0] + "*" * max(len(local) - 1, 1) + "@" + domain


def mask_phone(phone: str) -> str:
    return mask_last_four(phone)


def mask_date(_value: str) -> str:
    return "XX/XX/XXXX"


_MASKERS = {
    "EMAIL": mask_email,
    "PHONE": mask_phone,
    "AADHAAR": mask_account,
    "PAN": mask_last_four,
    "ACCOUNT": mask_account,
    "IFSC": lambda v: v[:4] + "****",
    "NAME": mask_name,
    "PINCODE": lambda v: "XX" + v[-4:] if len(v) >= 4 else "XXXXXX",
    "ADDRESS": lambda v: "[address hidden]",
}


def redact_text(text: str) -> str:
    """Replace detected PII in free text with masked equivalents."""
    if not text:
        return text
    findings = detect_pii(text)
    # Replace from the end to keep indices valid.
    for f in sorted(findings, key=lambda x: x["start"], reverse=True):
        masker = _MASKERS.get(f["type"], lambda v: "[redacted]")
        replacement = masker(f["value"])
        text = text[: f["start"]] + replacement + text[f["end"] :]
    return text


def mask_field(field_name: str, value: str) -> str:
    """Mask a named structured field using a sensible per-field strategy."""
    key = field_name.lower()
    if value is None:
        return value
    value = str(value)
    if "name" in key:
        return mask_name(value)
    if "email" in key:
        return mask_email(value)
    if "phone" in key or "mobile" in key:
        return mask_phone(value)
    if "account" in key or "aadhaar" in key or "card" in key:
        return mask_account(value)
    if "pan" in key or "document" in key or "id" in key:
        return mask_last_four(value)
    if "dob" in key or "birth" in key or "date" in key or "expiry" in key:
        return mask_date(value)
    if "address" in key:
        return "[address hidden]"
    return redact_text(value)


def pii_types(text: str) -> List[str]:
    from app.security.pii import summarize_pii

    return summarize_pii(detect_pii(text))
