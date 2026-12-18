"""Deterministic normalization + validation helpers for extracted document data.

Pure functions, standard library only. The LLM never parses these values — this
module turns the messy text an OCR/extractor produces into clean, comparable
Python values (amounts, dates, reference ids) and validates structured fields.

Indian-context aware: rupee symbols, "Rs."/"INR", lakh/crore multipliers, the
1,23,456.78 digit grouping, the common dd/mm/yyyy family of date formats, and
the PAN / Aadhaar (Verhoeff) / IFSC / PIN-code identifier rules.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Optional, Set

# --------------------------------------------------------------------------- #
# Amounts
# --------------------------------------------------------------------------- #
_CURRENCY_RE = re.compile(r"(?:₹|\brs\b\.?|\binr\b)\s*[:\-]?\s*", re.IGNORECASE)
# A number with optional Indian/western grouping and optional decimals.
_NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
_LAKH_RE = re.compile(r"\b(lakh|lac|lakhs)\b", re.IGNORECASE)
_MONTH_WORD = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
# Anything that looks like a date — stripped before looking for an amount so the
# "02" of "02/10/2025" is never mistaken for money.
_ANY_DATE_RE = re.compile(
    r"\b\d{1,4}[\/\-.]\d{1,2}[\/\-.]\d{2,4}\b"
    r"|\b\d{1,2}\s*(?:st|nd|rd|th)?[\s\-]*" + _MONTH_WORD + r"[\s\-,]*\d{2,4}\b"
    r"|\b" + _MONTH_WORD + r"\s+\d{1,2}(?:st|nd|rd|th)?[,\s]+\d{4}\b",
    re.IGNORECASE,
)
_MAX_REASONABLE_AMOUNT = 1e10  # ₹1,000 crore — anything larger is a mis-parse (e.g. an id)


def _to_float(raw: str) -> Optional[float]:
    raw = raw.replace(",", "").rstrip(".")
    if not raw:
        return None
    # An integer part longer than 11 digits is an identifier, not money.
    if len(raw.split(".")[0]) > 11:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def parse_amount(value: Optional[str]) -> Optional[float]:
    """Parse a monetary amount from free text, or return ``None``.

    Handles ``₹2,000``, ``Rs. 1,23,456.78``, ``INR 2000``, ``Rs.2,000/-``,
    ``2.5 lakh`` and trailing ``Dr``/``Cr`` markers. When a currency marker is
    present the number right after it wins; otherwise dates are stripped first so
    a date's digits are never read as money. Returns a non-negative float (the
    direction is handled by the caller) or ``None`` when nothing amount-like is
    present.
    """
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None

    multiplier = 1.0
    if _LAKH_RE.search(text):
        multiplier = 1e5
    elif re.search(r"\b(crore|crores)\b", text, re.IGNORECASE):
        multiplier = 1e7

    amount: Optional[float] = None
    cur = _CURRENCY_RE.search(text)
    if cur:
        m = _NUMBER_RE.match(text, cur.end())
        if m:
            amount = _to_float(m.group(0))
    if amount is None:
        stripped = _ANY_DATE_RE.sub(" ", text)
        m = _NUMBER_RE.search(stripped)
        if not m:
            return None
        amount = _to_float(m.group(0))
    if amount is None:
        return None
    amount *= multiplier
    if amount < 0 or amount > _MAX_REASONABLE_AMOUNT:
        return None
    return round(amount, 2)


def parse_debit_credit(value: Optional[str]) -> Optional[str]:
    """Return 'debit' | 'credit' from a Dr/Cr marker or keyword, else ``None``."""
    if not value:
        return None
    text = str(value).lower()
    if re.search(r"\b(cr|credit|credited|deposit|received|inflow|refund|salary)\b", text):
        return "credit"
    if re.search(r"\b(dr|debit|debited|withdrawal|paid|payment|outflow|purchase|pos|atm)\b", text):
        return "debit"
    return None


# --------------------------------------------------------------------------- #
# Dates
# --------------------------------------------------------------------------- #
_NUMERIC_DATE_RE = re.compile(r"\b(\d{1,4})[\/\-.](\d{1,2})[\/\-.](\d{2,4})\b")
_TEXT_DATE_RE = re.compile(
    r"\b(\d{1,2})\s*(?:st|nd|rd|th)?[\s\-]*"
    r"([A-Za-z]{3,9})[\s\-,]*(\d{4}|\d{2})\b"
)
_TEXT_DATE_MDY_RE = re.compile(r"\b([A-Za-z]{3,9})\s+(\d{1,2})(?:st|nd|rd|th)?[,\s]+(\d{4})\b")
_MONTH_YEAR_RE = re.compile(r"\b([A-Za-z]{3,9})[\s\-,']*(\d{4})\b")


def _year(y: int) -> int:
    """Expand a 2-digit year to 4 digits (00-79 -> 2000s, 80-99 -> 1900s)."""
    if y < 100:
        return 2000 + y if y < 80 else 1900 + y
    return y


def _safe_date(y: int, m: int, d: int) -> Optional[date]:
    try:
        return date(_year(y), m, d)
    except (ValueError, TypeError):
        return None


_MONTH_NAMES = ("january", "february", "march", "april", "may", "june", "july",
                "august", "september", "october", "november", "december")


def _month_of(name: str) -> Optional[int]:
    """Month number for ``Sep``/``Sept``/``September`` — but not ``decided``."""
    low = name.lower()
    if len(low) < 3:
        return None
    for idx, full in enumerate(_MONTH_NAMES, start=1):
        if full.startswith(low):
            return idx
    return None


def parse_date(value: Optional[str]) -> Optional[date]:
    """Parse the first date found in ``value`` across common Indian formats.

    Supports dd/mm/yyyy, dd-mm-yyyy, dd.mm.yyyy, yyyy-mm-dd, ``14 Aug 1996``,
    ``02-Oct-25`` and ``Aug 14, 2025``. Day-first is assumed for ambiguous
    numeric dates (Indian convention); yyyy-mm-dd is detected by a 4-digit first
    group. Returns ``None`` when no valid date is present.
    """
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None

    m = _NUMERIC_DATE_RE.search(text)
    if m:
        a, b, c = (int(x) for x in m.groups())
        if len(m.group(1)) == 4:  # yyyy-mm-dd
            parsed = _safe_date(a, b, c)
        elif len(m.group(1)) <= 2:  # dd-mm-yyyy (day-first)
            parsed = _safe_date(c, b, a)
        else:
            parsed = None
        if parsed:
            return parsed

    for regex, order in ((_TEXT_DATE_RE, "dmy"), (_TEXT_DATE_MDY_RE, "mdy")):
        for tm in regex.finditer(text):
            if order == "dmy":
                day_s, mon_s, year_s = tm.groups()
            else:
                mon_s, day_s, year_s = tm.groups()
            month = _month_of(mon_s)
            if month:
                parsed = _safe_date(int(year_s), month, int(day_s))
                if parsed:
                    return parsed
    return None


def parse_month_year(value: Optional[str]) -> Optional[str]:
    """Parse a billing/pay period such as ``September 2025`` → ``"2025-09"``."""
    if not value:
        return None
    for m in _MONTH_YEAR_RE.finditer(str(value)):
        month = _month_of(m.group(1))
        if month:
            return f"{int(m.group(2)):04d}-{month:02d}"
    d = parse_date(value)
    return f"{d.year:04d}-{d.month:02d}" if d else None


# --------------------------------------------------------------------------- #
# Identifiers / references
# --------------------------------------------------------------------------- #
def normalize_ref(value: Optional[str]) -> str:
    """Canonicalise a transaction/UTR/reference id for comparison.

    Uppercases and strips every non-alphanumeric character so ``UTR: 1234-5678``
    and ``utr 12345678`` compare equal.
    """
    if not value:
        return ""
    return re.sub(r"[^A-Za-z0-9]", "", str(value)).upper()


# Rail / label prefixes that banks and billers prepend to the same underlying id.
_REF_PREFIXES = ("UTR", "TXN", "TXNID", "REF", "REFNO", "RRN", "UPI", "NEFT", "IMPS", "RTGS", "ID", "NO")
_MIN_REF_CORE = 6  # shorter cores are too generic to prove two payments are the same


def ref_variants(value: Optional[str]) -> Set[str]:
    """All comparable forms of a reference: the normalized id plus its core.

    ``UTR9988776655``, ``UPI/9988776655`` and ``9988776655`` share the core
    ``9988776655``. Cores shorter than six characters are discarded so trivial
    tokens never produce a match.
    """
    norm = normalize_ref(value)
    if not norm:
        return set()
    variants = {norm} if len(norm) >= _MIN_REF_CORE else set()
    core = norm
    changed = True
    while changed:
        changed = False
        for prefix in _REF_PREFIXES:
            if core.startswith(prefix) and len(core) - len(prefix) >= _MIN_REF_CORE:
                core = core[len(prefix):]
                changed = True
    if len(core) >= _MIN_REF_CORE:
        variants.add(core)
    return variants


_PAN_RE = re.compile(r"^[A-Z]{3}[ABCFGHLJPT][A-Z][0-9]{4}[A-Z]$")
_IFSC_RE = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")
_AADHAAR_RE = re.compile(r"^[2-9]\d{11}$")
_PINCODE_RE = re.compile(r"^[1-9]\d{5}$")

# Verhoeff checksum tables (Aadhaar's last digit is a Verhoeff check digit).
_VERHOEFF_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9), (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6), (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8), (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2), (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4), (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_VERHOEFF_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9), (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2), (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0), (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5), (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)


def verhoeff_valid(digits: str) -> bool:
    check = 0
    for i, ch in enumerate(reversed(digits)):
        check = _VERHOEFF_D[check][_VERHOEFF_P[i % 8][int(ch)]]
    return check == 0


def validate_pan(value: Optional[str]) -> bool:
    """PAN format: 5 letters (4th = holder type), 4 digits, 1 letter."""
    return bool(value) and bool(_PAN_RE.match(str(value).strip().upper()))


def validate_ifsc(value: Optional[str]) -> bool:
    return bool(value) and bool(_IFSC_RE.match(str(value).strip().upper()))


def validate_aadhaar(value: Optional[str]) -> bool:
    """12 digits, not starting with 0/1, passing the Verhoeff checksum."""
    digits = re.sub(r"\s", "", str(value or ""))
    return bool(_AADHAAR_RE.match(digits)) and verhoeff_valid(digits)


def validate_pincode(value: Optional[str]) -> bool:
    return bool(value) and bool(_PINCODE_RE.match(str(value).strip()))


def validate_amount(value: Optional[float]) -> bool:
    return isinstance(value, (int, float)) and value > 0


def validate_date(value) -> bool:
    return isinstance(value, date)


def collapse_whitespace(text: Optional[str]) -> str:
    """Collapse runs of whitespace to single spaces (keeps the text comparable)."""
    return re.sub(r"\s+", " ", (text or "")).strip()


# --------------------------------------------------------------------------- #
# Indian states / UTs (used to read a state out of an address)
# --------------------------------------------------------------------------- #
INDIAN_STATES = (
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa",
    "Gujarat", "Haryana", "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala",
    "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland",
    "Odisha", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura",
    "Uttar Pradesh", "Uttarakhand", "West Bengal",
    "Andaman and Nicobar Islands", "Chandigarh", "Dadra and Nagar Haveli and Daman and Diu",
    "Delhi", "Jammu and Kashmir", "Ladakh", "Lakshadweep", "Puducherry",
)
_STATE_ALIASES = {"orissa": "Odisha", "new delhi": "Delhi", "nct of delhi": "Delhi",
                  "pondicherry": "Puducherry", "j&k": "Jammu and Kashmir"}


def find_state(text: Optional[str]) -> Optional[str]:
    """Return the Indian state/UT named in ``text`` (longest match wins)."""
    low = (text or "").lower()
    if not low:
        return None
    best: Optional[str] = None
    for state in INDIAN_STATES:
        if re.search(r"\b" + re.escape(state.lower()) + r"\b", low):
            if best is None or len(state) > len(best):
                best = state
    if best:
        return best
    for alias, state in _STATE_ALIASES.items():
        if re.search(r"\b" + re.escape(alias) + r"\b", low):
            return state
    return None
