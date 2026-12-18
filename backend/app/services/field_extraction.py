from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional, Tuple

from app.services import normalization as norm

# --------------------------------------------------------------------------- #
# Document-type taxonomy
# --------------------------------------------------------------------------- #
IDENTITY_PAN = "identity_pan"
IDENTITY_AADHAAR = "identity_aadhaar"
IDENTITY_OTHER = "identity_other"
ADDRESS_PROOF = "address_proof"
BANK_STATEMENT = "bank_statement"
SALARY_SLIP = "salary_slip"
UTILITY_BILL = "utility_bill"
PAYMENT_RECEIPT = "payment_receipt"
INVOICE = "invoice"
INSURANCE_PREMIUM = "insurance_premium"
INSURANCE_POLICY = "insurance_policy"
EMI_STATEMENT = "emi_statement"
INCOME_CERTIFICATE = "income_certificate"
OTHER = "other"

IDENTITY_TYPES = (IDENTITY_PAN, IDENTITY_AADHAAR, IDENTITY_OTHER)

# The UI's Document Type dropdown values → internal types. ``None`` = auto-detect.
DOC_TYPE_ALIASES: Dict[str, Optional[str]] = {
    "auto": None,
    "unknown": None,
    "pan": IDENTITY_PAN,
    "aadhaar": IDENTITY_AADHAAR,
    "passport": IDENTITY_OTHER,
    "driving_license": IDENTITY_OTHER,
    "voter_id": IDENTITY_OTHER,
    "address_proof": ADDRESS_PROOF,
    "bank_statement": BANK_STATEMENT,
    "salary_slip": SALARY_SLIP,
    "payslip": SALARY_SLIP,
    "electricity_bill": UTILITY_BILL,
    "water_bill": UTILITY_BILL,
    "gas_bill": UTILITY_BILL,
    "internet_bill": UTILITY_BILL,
    "telephone_bill": UTILITY_BILL,
    "utility_bill": UTILITY_BILL,
    "payment_receipt": PAYMENT_RECEIPT,
    "rent_receipt": PAYMENT_RECEIPT,
    "loan_repayment_receipt": EMI_STATEMENT,
    "emi": EMI_STATEMENT,
    "emi_statement": EMI_STATEMENT,
    "loan_statement": EMI_STATEMENT,
    "insurance": INSURANCE_PREMIUM,
    "insurance_premium": INSURANCE_PREMIUM,
    "insurance_policy": INSURANCE_POLICY,
    "invoice": INVOICE,
    "income_certificate": INCOME_CERTIFICATE,
    "other": None,
}

# A user-selected bill type also tells us the bill category.
_USER_CATEGORY_HINTS = {
    "electricity_bill": "electricity", "water_bill": "water", "gas_bill": "gas",
    "internet_bill": "internet", "telephone_bill": "telephone", "rent_receipt": "rent",
}

# Expected fields per type — anything not found is reported as "Not found".
_EXPECTED: Dict[str, Tuple[str, ...]] = {
    IDENTITY_PAN: ("name", "pan", "date_of_birth"),
    IDENTITY_AADHAAR: ("name", "aadhaar", "date_of_birth"),
    IDENTITY_OTHER: ("name", "id_number", "date_of_birth"),
    ADDRESS_PROOF: ("name", "address", "pincode"),
    BANK_STATEMENT: ("account_holder", "account_number", "statement_period", "transaction_count"),
    SALARY_SLIP: ("employer", "pay_period", "gross_salary", "total_deductions", "net_pay"),
    INVOICE: ("vendor", "invoice_no", "invoice_date", "total_amount"),
    INSURANCE_POLICY: ("insurer", "policy_no", "sum_assured", "premium_amount"),
    INCOME_CERTIFICATE: ("name", "annual_income", "certificate_no"),
    OTHER: (),
}
_EXPECTED_BILL_DUE = ("biller", "consumer_no", "billing_period", "amount_due", "due_date")
_EXPECTED_RECEIPT = ("biller", "amount_paid", "payment_date", "transaction_ref", "payment_status")
_EXPECTED_PREMIUM_DUE = ("insurer", "policy_no", "premium_due", "due_date")
_EXPECTED_PREMIUM_PAID = ("insurer", "policy_no", "premium_paid", "payment_date", "transaction_ref")
_EXPECTED_EMI_PAID = ("lender", "loan_account", "emi_paid", "payment_date", "transaction_ref")
_EXPECTED_EMI_REF = ("lender", "loan_account", "emi_amount")


# --------------------------------------------------------------------------- #
# Line-aware document model
# --------------------------------------------------------------------------- #
Location = Dict[str, int]


class _Doc:
    """The extracted text as located lines: (text, page, line)."""

    def __init__(self, text: str, pages: Optional[List[str]] = None, rows: Optional[List[List[str]]] = None):
        src = [p for p in (pages or []) if p is not None]
        if not any((p or "").strip() for p in src):
            src = [text or ""]
        self.lines: List[Tuple[str, int, int]] = []
        for p_idx, page in enumerate(src, start=1):
            for l_idx, line in enumerate((page or "").splitlines(), start=1):
                if line.strip():
                    self.lines.append((line.strip(), p_idx, l_idx))
        self.text = text or "\n".join(src)
        self.low = self.text.lower()
        self.rows = rows or []
        self.fields: Dict[str, str] = {}
        self.sources: Dict[str, Location] = {}

    # -- recording ---------------------------------------------------------
    def put(self, key: str, value, loc: Optional[Location]) -> None:
        if value is None or value == "":
            return
        self.fields[key] = value if isinstance(value, str) else str(value)
        if loc:
            self.sources[key] = loc

    # -- searching ---------------------------------------------------------
    def find(self, labels: Iterable[str], skip=None) -> Optional[Tuple[str, Location]]:
        """Value for the first label (in priority order) present in the document.

        Two passes: explicit ``Label: value`` lines first; only if none of the
        labels appears that way, bare ``Label value`` at a line start (OCR text
        often loses colons). This keeps titles such as "ADDRESS PROOF" from
        being read as an address when a real "Address: ..." line exists.
        """
        labels = tuple(labels)
        for strict in (True, False):
            for label in labels:
                hit = self._find_one(label, skip=skip, strict=strict)
                if hit:
                    return hit
        return None

    def _find_one(self, label: str, skip=None, strict: bool = True) -> Optional[Tuple[str, Location]]:
        lab = r"[\s._]*".join(re.escape(part) for part in label.split())
        tail = r"(?![A-Za-z])\s*(?:\([^)]*\))?\s*"
        if strict:
            # Label at a line start, or after sentence/column punctuation, followed
            # by an explicit separator. "Bill Date:" never satisfies the label "date".
            pattern = re.compile(r"(?:^[\W_]{0,3}|[.|;,]\s*|\s{2,})" + lab + tail + r"[:\-–=|#]\s*(.*)$", re.I)
            matcher = pattern.search
        else:
            pattern = re.compile(r"^[\W_]{0,3}" + lab + tail + r"(.*)$", re.I)
            matcher = pattern.match
        for idx, (line, page, lno) in enumerate(self.lines):
            if skip is not None and skip(line):
                continue
            m = matcher(line)
            if not m:
                continue
            value = _clean_value(m.group(1))
            if value and not strict and " " not in label and not re.match(r"^[₹\d]|^rs\.?\s*\d", value, re.I):
                # Bare one-word labels ("Bank Statement", "Policy Terms") are titles,
                # not "label value" pairs — accept them only before a number/amount.
                continue
            if value:
                return value, {"page": page, "line": lno}
            if idx + 1 < len(self.lines):
                # Label alone on its line → the value is on the next line (common in OCR/PDF).
                nxt, npage, nline = self.lines[idx + 1]
                if not _looks_labelled(nxt):
                    return _clean_value(nxt), {"page": npage, "line": nline}
        return None

    def search(self, pattern: re.Pattern) -> Optional[Tuple[str, Location]]:
        for line, page, lno in self.lines:
            m = pattern.search(line)
            if m:
                return m.group(1).strip(), {"page": page, "line": lno}
        return None

    def has(self, *phrases: str) -> bool:
        return any(re.search(r"\b" + re.escape(p) + r"\b", self.low) for p in phrases)


_LABEL_LIKE = re.compile(r"^[A-Za-z][A-Za-z .'/&()]{1,40}\s*[:=]")


def _looks_labelled(line: str) -> bool:
    return bool(_LABEL_LIKE.match(line))


def _clean_value(value: str) -> str:
    """Trim separators and cut off a second ``Label: value`` pair on the same line."""
    v = (value or "").strip(" :|\t-–=#")
    v = re.split(r"\s{2,}(?=[A-Za-z][A-Za-z .'/]{1,30}\s*:)|\s+\|\s+", v)[0]
    return v.strip(" :|\t-–=#")


def _first_token(value: str) -> str:
    parts = value.split()
    return parts[0].strip(".,;") if parts else value


# --------------------------------------------------------------------------- #
# Shared regexes
# --------------------------------------------------------------------------- #
_RE_PAN = re.compile(r"\b([A-Z]{5}[0-9]{4}[A-Z])\b")
_RE_AADHAAR = re.compile(r"(?<!\d)([2-9]\d{3}\s?\d{4}\s?\d{4})(?!\d)")
_RE_EMAIL = re.compile(r"([A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,})")
_RE_MOBILE = re.compile(r"(?<!\d)((?:\+91[\-\s]?)?[6-9]\d{9})(?!\d)")
_RE_PINCODE = re.compile(r"(?<!\d)([1-9]\d{2}\s?\d{3})(?!\d)")
_RE_IFSC = re.compile(r"\b([A-Z]{4}0[A-Z0-9]{6})\b")
_RE_GSTIN = re.compile(r"\b(\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b")
_RE_GENDER = re.compile(r"\b(male|female|transgender)\b", re.I)
_RE_NAME_VALUE = re.compile(r"^[A-Za-z][A-Za-z .']{1,60}$")
_RE_LINE_REF = re.compile(
    r"\b(?:UTR|RRN|UPI|IMPS|NEFT|RTGS|REF(?:\s*NO)?|TXN(?:\s*ID)?|CHQ(?:\s*NO)?)[\s:/#\-]*([A-Z0-9]{6,22})\b",
    re.I,
)

_CORPORATE_SUFFIX = re.compile(r"\b(limited|ltd|pvt|private|llp|inc|corporation|company|co\.)\b", re.I)


def _name(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    v = norm.collapse_whitespace(re.split(r"\s{2,}|\|", value)[0])
    return v if _RE_NAME_VALUE.match(v) and any(ch.isalpha() for ch in v) else None


# --------------------------------------------------------------------------- #
# Classification
# --------------------------------------------------------------------------- #
_CLASS_RULES: Dict[str, Tuple[Tuple[str, int], ...]] = {
    BANK_STATEMENT: (("account statement", 3), ("statement of account", 3), ("bank statement", 3),
                     ("opening balance", 2), ("closing balance", 2), ("withdrawal", 1), ("deposit", 1),
                     ("narration", 2), ("particulars", 1), ("balance", 1), ("debit", 1), ("credit", 1)),
    SALARY_SLIP: (("salary slip", 4), ("payslip", 4), ("pay slip", 4), ("earnings", 1), ("deductions", 1),
                  ("net pay", 2), ("basic pay", 2), ("basic salary", 2), ("hra", 1), ("gross salary", 2),
                  ("employee id", 1), ("employee code", 1)),
    UTILITY_BILL: (("amount due", 2), ("due date", 2), ("bill date", 1), ("consumer number", 2),
                   ("consumer no", 2), ("meter", 1), ("units consumed", 2), ("bill amount", 2),
                   ("please pay", 2), ("billing period", 2), ("electricity bill", 2), ("water bill", 2),
                   ("gas bill", 2), ("telephone bill", 2), ("broadband bill", 2), ("mobile bill", 2)),
    PAYMENT_RECEIPT: (("receipt", 2), ("payment received", 2), ("amount paid", 2), ("payment successful", 2),
                      ("transaction successful", 2), ("transaction id", 1), ("utr", 1), ("paid on", 1),
                      ("received with thanks", 2)),
    INSURANCE_PREMIUM: (("premium", 2), ("policy number", 2), ("policy no", 2), ("insurer", 1),
                        ("insurance", 1), ("premium due", 2), ("premium paid", 2), ("renewal", 1)),
    INSURANCE_POLICY: (("policy schedule", 4), ("sum assured", 2), ("policy term", 2), ("maturity date", 2),
                       ("date of commencement", 2), ("plan name", 1), ("nominee", 1), ("policy document", 3)),
    EMI_STATEMENT: (("emi", 2), ("loan account", 2), ("outstanding principal", 2), ("repayment schedule", 3),
                    ("loan statement", 3), ("instalment", 1), ("installment", 1), ("amortization", 3),
                    ("amortisation", 3), ("lender", 1), ("principal component", 2), ("interest component", 2)),
    INVOICE: (("tax invoice", 4), ("invoice", 2), ("gstin", 2), ("bill to", 1), ("invoice no", 2),
              ("hsn", 2), ("ship to", 1)),
    IDENTITY_PAN: (("income tax department", 3), ("permanent account number", 4)),
    IDENTITY_AADHAAR: (("aadhaar", 3), ("uidai", 3), ("unique identification authority", 3)),
    IDENTITY_OTHER: (("passport", 2), ("driving licence", 3), ("driving license", 3),
                     ("election commission", 3), ("electors photo identity card", 3)),
    ADDRESS_PROOF: (("address proof", 3), ("proof of address", 3), ("residential address", 2),
                    ("address", 1), ("pin code", 1), ("pincode", 1)),
    INCOME_CERTIFICATE: (("income certificate", 4), ("annual income", 2), ("tehsildar", 2)),
}
# Specific types win ties against generic ones (an EMI receipt is also "a receipt").
_PRECEDENCE = (INSURANCE_POLICY, INSURANCE_PREMIUM, EMI_STATEMENT, SALARY_SLIP, BANK_STATEMENT,
               INCOME_CERTIFICATE, INVOICE, PAYMENT_RECEIPT, UTILITY_BILL, IDENTITY_PAN,
               IDENTITY_AADHAAR, IDENTITY_OTHER, ADDRESS_PROOF)


def _phrase_score(low: str, rules: Tuple[Tuple[str, int], ...]) -> int:
    return sum(w for phrase, w in rules if re.search(r"\b" + re.escape(phrase) + r"\b", low))


def classification_scores(text: str) -> Dict[str, int]:
    low = (text or "").lower()
    scores = {t: _phrase_score(low, rules) for t, rules in _CLASS_RULES.items()}
    txn_rows = sum(
        1 for ln in (text or "").splitlines()
        if norm.parse_date(ln) and re.search(r"\d[\d,]*\.\d{2}", ln)
    )
    if txn_rows >= 3:
        scores[BANK_STATEMENT] += 3
    if _RE_PAN.search(text or ""):
        scores[IDENTITY_PAN] += 2
    if any(norm.validate_aadhaar(m.group(1)) for m in _RE_AADHAAR.finditer(text or "")):
        scores[IDENTITY_AADHAAR] += 2
    return scores


def classify_document(text: str, filename: Optional[str] = None) -> str:
    """Heuristically classify a document from its text (deterministic)."""
    scores = classification_scores(text)
    best = max(_PRECEDENCE, key=lambda t: (scores.get(t, 0), -_PRECEDENCE.index(t)))
    return best if scores.get(best, 0) > 0 else OTHER


def effective_type(user_doc_type: Optional[str], detected: str) -> str:
    """The type to extract against: a specific user choice wins, else detected."""
    alias = DOC_TYPE_ALIASES.get((user_doc_type or "").lower())
    return alias or detected


def type_conflict(user_doc_type: Optional[str], text: str) -> Optional[str]:
    """If the user's chosen type clearly contradicts the content, return the detected type.

    Used to prompt "This looks like a utility bill — use that type instead?".
    """
    chosen = DOC_TYPE_ALIASES.get((user_doc_type or "").lower())
    if not chosen:
        return None
    scores = classification_scores(text)
    detected = classify_document(text)
    if detected not in (chosen, OTHER) and scores.get(chosen, 0) == 0 and scores.get(detected, 0) >= 4:
        return detected
    return None


# --------------------------------------------------------------------------- #
# Category (what the bill/receipt is for)
# --------------------------------------------------------------------------- #
_CATEGORY_RULES = {
    "electricity": ("electricity", "electric", "power supply", "units consumed", "kwh", "bescom", "mseb",
                    "msedcl", "tneb", "tangedco", "bses", "tata power", "adani electricity", "discom"),
    "water": ("water", "jal", "sewerage", "water board", "water supply"),
    "gas": ("piped gas", "lpg", "gas bill", "png", "gas connection", "indane", "gail"),
    "internet": ("internet", "broadband", "wifi", "wi-fi", "fiber", "fibre", "data plan"),
    "telephone": ("telephone", "landline", "postpaid", "mobile bill", "airtel", "jio", "vodafone", "vi ", "bsnl"),
    "rent": ("rent", "rental", "lease", "landlord", "tenant"),
}


def detect_category(text: str) -> Optional[str]:
    low = (text or "").lower()
    best, best_score = None, 0
    for category, keywords in _CATEGORY_RULES.items():
        score = sum(1 for k in keywords if re.search(r"\b" + re.escape(k.strip()) + r"\b", low))
        if score > best_score:
            best, best_score = category, score
    return best


# --------------------------------------------------------------------------- #
# Paid vs due vs failed
# --------------------------------------------------------------------------- #
_STRONG_PAID = ("payment received", "paid on", "payment successful", "transaction successful",
                "received with thanks", "successfully paid", "payment confirmation", "payment completed")
_WEAK_PAID = ("amount paid", "paid amount", "premium paid", "emi paid", "receipt", "paid")
_DUE = ("amount due", "due date", "please pay", "pay by", "total payable", "amount payable", "net payable",
        "outstanding", "last date", "bill amount", "total due", "pay before", "premium due", "unpaid",
        "renewal due", "payment due")


def _normalize_payment_status(value: Optional[str]) -> Optional[str]:
    low = (value or "").lower()
    if not low:
        return None
    if re.search(r"\b(fail|failed|declined|unsuccessful|rejected|reversed|cancelled|canceled)\b", low):
        return "failed"
    if re.search(r"\b(pending|processing|initiated|in progress)\b", low):
        return "pending"
    if re.search(r"\b(success|successful|completed|paid|received|confirmed)\b", low):
        return "success"
    if re.search(r"\b(due|unpaid|outstanding)\b", low):
        return "due"
    return None


def amount_status(doc: _Doc, explicit_status: Optional[str] = None) -> str:
    """paid | due | failed | pending | unknown — an unpaid bill is never 'paid'."""
    if explicit_status in ("failed", "pending"):
        return explicit_status
    strong = doc.has(*_STRONG_PAID) or explicit_status == "success"
    weak = doc.has(*_WEAK_PAID)
    due = doc.has(*_DUE)
    if strong:
        return "paid"
    if weak and not due:
        return "paid"
    if due:
        return "due"
    return "unknown"


# --------------------------------------------------------------------------- #
# Field extractors
# --------------------------------------------------------------------------- #
_NAME_LABELS = ("name of the card holder", "card holder name", "full name", "applicant name",
                "holder name", "name")
_NAME_QUALIFIERS = re.compile(
    r"(father|mother|husband|spouse|guardian|biller|employer|company|bank|branch|merchant|nominee|"
    r"plan|product|scheme|payee|account|employee)['’]?s?\s*name", re.I,
)


def _put_name(doc: _Doc, key: str, labels: Iterable[str]) -> None:
    labels = tuple(labels)
    # The bare "name" label must not pick up "Father's Name: ..." and similar lines.
    skip = lambda line: bool(_NAME_QUALIFIERS.search(line))  # noqa: E731
    for strict in (True, False):
        for label in labels:
            hit = doc._find_one(label, skip=None if label != "name" else skip, strict=strict)
            if not hit:
                continue
            clean = _name(hit[0])
            if clean:
                doc.put(key, clean, hit[1])
                return


def _put_regex(doc: _Doc, key: str, pattern: re.Pattern, transform=None) -> None:
    hit = doc.search(pattern)
    if hit:
        value, loc = hit
        doc.put(key, transform(value) if transform else value, loc)


def _put_label(doc: _Doc, key: str, labels: Iterable[str], kind: str = "text") -> None:
    hit = doc.find(labels)
    if not hit:
        return
    value, loc = hit
    if kind == "amount":
        amt = norm.parse_amount(value)
        if amt is not None:
            doc.put(key, f"{amt:.2f}", loc)
    elif kind == "date":
        d = norm.parse_date(value)
        if d is not None:
            doc.put(key, d.isoformat(), loc)
    elif kind == "ref":
        token = _first_token(value)
        if len(norm.normalize_ref(token)) >= 4:
            doc.put(key, token, loc)
    else:
        doc.put(key, norm.collapse_whitespace(value)[:120], loc)


def _address(doc: _Doc) -> None:
    labels = ("residential address", "permanent address", "communication address", "service address",
              "billing address", "correspondence address", "address", "addr")
    hit = doc.find(labels)
    if not hit:
        return
    first, loc = hit
    parts = [first]
    # Continue onto following lines until a blank / labelled line (max 3 more).
    start = next((i for i, (_, p, l) in enumerate(doc.lines) if p == loc["page"] and l == loc["line"]), None)
    if start is not None:
        for nxt, _, _ in doc.lines[start + 1:start + 4]:
            if _looks_labelled(nxt) or _RE_PAN.search(nxt):
                break
            parts.append(nxt)
    doc.put("address", norm.collapse_whitespace(", ".join(parts))[:200], loc)


def _identity_fields(doc: _Doc, doc_type: str) -> None:
    _put_name(doc, "name", _NAME_LABELS)
    _put_name(doc, "father_name", ("father's name", "fathers name", "father name"))
    dob = doc.find(("date of birth", "birth date", "dob", "d.o.b", "year of birth", "yob"))
    if dob:
        value, loc = dob
        d = norm.parse_date(value)
        if d:
            doc.put("date_of_birth", d.isoformat(), loc)
        else:
            year = re.search(r"\b(19|20)\d{2}\b", value)
            if year:
                doc.put("year_of_birth", year.group(0), loc)
    _put_regex(doc, "pan", _RE_PAN)
    if doc_type != IDENTITY_PAN:
        _put_regex(doc, "aadhaar", _RE_AADHAAR, lambda v: re.sub(r"\s", "", v))
    if doc_type == IDENTITY_OTHER:
        _put_label(doc, "id_number", ("passport no", "passport number", "licence no", "license no",
                                      "dl no", "epic no", "voter id no", "id number", "document no"), "ref")
    gender = doc.search(_RE_GENDER)
    if gender and doc_type in (IDENTITY_AADHAAR, IDENTITY_OTHER):
        doc.put("gender", gender[0].lower(), gender[1])
    _put_regex(doc, "email", _RE_EMAIL)
    _put_regex(doc, "mobile", _RE_MOBILE)
    if doc_type in (IDENTITY_AADHAAR, IDENTITY_OTHER):
        _address(doc)
        _put_regex(doc, "pincode", _RE_PINCODE, lambda v: re.sub(r"\s", "", v))


def _address_fields(doc: _Doc) -> None:
    _put_name(doc, "name", _NAME_LABELS)
    _address(doc)
    pin = doc.find(("pin code", "pincode", "pin", "postal code"))
    if pin and _RE_PINCODE.search(pin[0]):
        doc.put("pincode", re.sub(r"\s", "", _RE_PINCODE.search(pin[0]).group(1)), pin[1])
    else:
        _put_regex(doc, "pincode", _RE_PINCODE, lambda v: re.sub(r"\s", "", v))
    state_hit = doc.find(("state",))
    state = norm.find_state(state_hit[0]) if state_hit else None
    if state:
        doc.put("state", state, state_hit[1])
    else:
        found = norm.find_state(doc.fields.get("address") or doc.text)
        if found:
            doc.put("state", found, doc.sources.get("address"))
    _put_regex(doc, "email", _RE_EMAIL)
    _put_regex(doc, "mobile", _RE_MOBILE)


def _salary_fields(doc: _Doc) -> None:
    hit = doc.find(("employer name", "employer", "company name", "organisation", "organization"))
    if hit:
        doc.put("employer", norm.collapse_whitespace(hit[0])[:80], hit[1])
    elif doc.lines and _CORPORATE_SUFFIX.search(doc.lines[0][0]):
        line, page, lno = doc.lines[0]
        doc.put("employer", norm.collapse_whitespace(line)[:80], {"page": page, "line": lno})
    _put_name(doc, "employee_name", ("employee name", "name of employee", "emp name", "name"))
    _put_label(doc, "employee_id", ("employee id", "emp id", "employee code", "emp code", "employee no"), "ref")
    period = doc.find(("pay period", "salary month", "pay month", "for the month of", "salary for", "month"))
    if period:
        doc.put("pay_period", norm.collapse_whitespace(period[0])[:40], period[1])
    elif norm.parse_month_year(doc.text):
        m = re.search(r"(?:salary slip|payslip|pay slip)[^\n]*", doc.text, re.I)
        if m and norm.parse_month_year(m.group(0)):
            doc.put("pay_period", norm.parse_month_year(m.group(0)), None)
    for key, labels in (
        ("basic_pay", ("basic pay", "basic salary", "basic")),
        ("hra", ("house rent allowance", "hra")),
        ("special_allowance", ("special allowance", "other allowances", "allowances")),
        ("gross_salary", ("gross salary", "gross earnings", "total earnings", "gross pay", "gross")),
        ("provident_fund", ("provident fund", "employee pf", "epf", "pf")),
        ("professional_tax", ("professional tax", "prof tax", "p tax")),
        ("income_tax", ("income tax", "tds")),
        ("total_deductions", ("total deductions", "deductions")),
        ("net_pay", ("net pay", "net salary", "take home", "net amount payable", "net payable", "net amount")),
    ):
        _put_label(doc, key, labels, "amount")



def _references(doc: _Doc) -> None:
    _put_label(
        doc,
        "transaction_ref",
        (
            "transaction id", "txn id", "transaction no", "transaction number",
            "transaction ref", "payment id", "payment ref", "order id",
            "receipt no", "receipt number", "reference no", "reference number",
            "ref no", "reference",
        ),
        "ref",
    )
    _put_label(
        doc,
        "utr",
        (
            "utr no", "utr number", "utr", "bank reference no", "bank ref no",
            "bank reference", "rrn", "upi ref no", "upi reference",
            "upi transaction id",
        ),
        "ref",
    )

    # Fallback for OCR lines where labels appear in a multi-column layout.
    # Only capture a token immediately following a recognized reference label.
    fallback_patterns = (
        (
            "transaction_ref",
            re.compile(
                r"\b(?:transaction\s*(?:id|no\.?|number|ref(?:erence)?)"
                r"|txn\s*(?:id|no\.?|ref)"
                r"|payment\s*(?:id|ref(?:erence)?)"
                r"|receipt\s*(?:no\.?|number)"
                r"|reference\s*(?:no\.?|number)"
                r"|ref\s*no\.?)\b"
                r"\s*[:#=\-|]?\s*"
                r"([A-Z0-9][A-Z0-9/-]{3,21})",
                re.I,
            ),
        ),
        (
            "utr",
            re.compile(
                r"\b(?:UPI\s*(?:reference(?:\s*(?:no\.?|number))?"
                r"|ref(?:\s*(?:no\.?|number))?"
                r"|transaction\s*id)"
                r"|UTR(?:\s*(?:no\.?|number))?"
                r"|RRN"
                r"|bank\s*reference(?:\s*(?:no\.?|number))?)\b"
                r"\s*[:#=\-|]?\s*"
                r"([A-Z0-9][A-Z0-9/-]{3,21})",
                re.I,
            ),
        ),
    )

    for key, pattern in fallback_patterns:
        if doc.fields.get(key):
            continue

        for line, page, lno in doc.lines:
            match = pattern.search(line)
            if not match:
                continue

            token = match.group(1).strip(".,;")
            if len(norm.normalize_ref(token)) >= 4:
                doc.put(key, token, {"page": page, "line": lno})
                break

    # Avoid storing the same reference twice.
    if (
        doc.fields.get("utr")
        and norm.normalize_ref(doc.fields["utr"])
        == norm.normalize_ref(doc.fields.get("transaction_ref"))
    ):
        doc.fields.pop("utr")
        doc.sources.pop("utr", None)


def _payment_method(doc: _Doc) -> None:
    hit = doc.find(("payment mode", "payment method", "mode of payment", "paid via", "paid through"))
    text = (hit[0] if hit else doc.text).lower()
    for label, pattern in (("UPI", r"\bupi\b"), ("Net banking", r"\bnet\s*banking\b"),
                           ("Credit card", r"\bcredit card\b"), ("Debit card", r"\bdebit card\b"),
                           ("NEFT", r"\bneft\b"), ("IMPS", r"\bimps\b"), ("RTGS", r"\brtgs\b"),
                           ("Wallet", r"\bwallet\b"), ("Cash", r"\bcash\b"), ("Cheque", r"\bcheque\b")):
        if re.search(pattern, text):
            doc.put("payment_method", label, hit[1] if hit else None)
            return


_BILLER_LABELS = ("biller name", "biller", "service provider", "provider name", "provider", "paid to",
                  "payee name", "payee", "merchant name", "merchant", "payment to", "utility name",
                  "electricity board", "board", "company")


def _bill_or_receipt_fields(doc: _Doc, category_hint: Optional[str]) -> None:
    status_hit = doc.find(("payment status", "transaction status", "txn status", "status"))
    explicit = _normalize_payment_status(status_hit[0]) if status_hit else None
    if status_hit and explicit:
        doc.put("payment_status", explicit, status_hit[1])

    status = amount_status(doc, explicit)
    doc.put("status", status, None)

    if status in ("paid", "due", "failed", "pending"):
        doc.put("payment_status", status, status_hit[1] if status_hit else None)

    doc.put("category", category_hint or detect_category(doc.text), None)

    hit = doc.find(_BILLER_LABELS)
    if hit:
        biller_value = norm.collapse_whitespace(hit[0]).strip(" .,:;|-")
        # A generic label sometimes gets matched to a heading rather than a name.
        # Accept explicit-label values only when they contain meaningful text.
        if biller_value and not re.fullmatch(
            r"(?:utility|gas|electricity|water|internet|telephone)?\s*(?:bill|receipt|invoice|statement|payment)?",
            biller_value, re.I,
        ):
            doc.put("biller", biller_value[:80], hit[1])

    if "biller" not in doc.fields:
        # Provider names are not a closed list: electricity, gas, water, telecom,
        # municipal and other utility suppliers may use any brand or local authority.
        # First look for organization-style headings near the top of the document.
        # Use generic legal/entity and utility-sector terms rather than vendor names.
        entity_markers = re.compile(
            r"\b(?:limited|ltd\.?|corporation|corp\.?|company|co\.?|"
            r"authority|municipal|municipality|council|board|department|"
            r"electricity|electric|power|energy|gas|water|utility|utilities|"
            r"distribution|discom|supply|services|telecom|broadband|"
            r"communications|infrastructure|piped|natural|urban|city)\b",
            re.I,
        )
        excluded_heading = re.compile(
            r"\b(?:utility\s+bill|gas\s+bill|electricity\s+bill|water\s+bill|"
            r"telephone\s+bill|internet\s+bill|payment\s+receipt|bill\s+receipt|"
            r"tax\s+invoice|invoice|receipt|statement|consumer\s+details|"
            r"payment\s+details|billing\s+details|amount\s+due|amount\s+paid|"
            r"customer\s+copy|duplicate\s+copy|original\s+copy)\b",
            re.I,
        )
        for line, page, lno in doc.lines[:12]:
            cleaned = norm.collapse_whitespace(line).strip(" .,:;|_-=#")
            if not cleaned or len(cleaned) < 3 or len(cleaned) > 100:
                continue
            if excluded_heading.search(cleaned):
                continue
            if re.search(r"\d{3,}", cleaned) or "@" in cleaned or re.search(r"https?://|www\.", cleaned, re.I):
                continue
            # A named organization heading is a stronger signal than a generic
            # document title. The provider can be an unfamiliar or local brand.
            words = re.findall(r"[A-Za-z][A-Za-z&'.()-]*", cleaned)
            # Besides sector/legal suffixes, accept a prominent all-caps
            # organization heading (common when OCR reads a logo) so an unfamiliar
            # brand such as a local supplier is not dependent on a vendor allowlist.
            all_caps_heading = (
                len(words) >= 2
                and any(ch.isalpha() for ch in cleaned)
                and cleaned == cleaned.upper()
                and not re.search(r"\b(?:name|address|customer|consumer|account|bill|receipt|invoice|details|date|number|no)\b", cleaned, re.I)
            )
            if len(words) >= 2 and (entity_markers.search(cleaned) or all_caps_heading):
                doc.put("biller", cleaned[:80], {"page": page, "line": lno})
                break


    _put_label(doc, "consumer_no", ("consumer number", "consumer no", "consumer id", "ca number", "ca no",
                                    "customer id", "customer no", "account id", "service number",
                                    "k number", "connection id", "bp number"), "ref")
    _put_label(doc, "bill_number", ("bill number", "bill no", "invoice number", "invoice no"), "ref")
    _put_label(doc, "bill_date", ("bill date", "date of bill", "invoice date"), "date")

    period = doc.find(("billing period", "bill period", "billing cycle", "bill month", "period"))
    if period:
        doc.put("billing_period", norm.collapse_whitespace(period[0])[:40], period[1])

    _put_label(doc, "units_consumed", ("units consumed",))

    if status == "paid" or status in ("failed", "pending"):
        _put_label(doc, "amount_paid", ("amount paid", "paid amount", "payment amount", "total paid",
                                        "amount received", "transaction amount", "amount"), "amount")
        if "amount_paid" not in doc.fields:
            # OCR can put a payment label and value in the same noisy multi-column
            # line, e.g. "... Amount Paid % 1,248.00". Parse only the value after
            # the explicit payment label; do not fall back to a generic bill total.
            for line, page, lno in doc.lines:
                match = re.search(
                    r"\b(?:amount\s*paid|paid\s*amount|payment\s*amount|total\s*paid|amount\s*received)\b"
                    r"[^\d₹]{0,24}([₹]?\s*(?:(?:INR|Rs\.?)\s*)?\d[\d,]*(?:\.\d{2})?)",
                    line, re.I,
                )
                if match:
                    amount = norm.parse_amount(match.group(1))
                    if amount is not None:
                        doc.put("amount_paid", f"{amount:.2f}", {"page": page, "line": lno})
                        break
        _put_label(doc, "payment_date", ("payment date", "paid on", "date of payment", "transaction date",
                                         "txn date", "date & time", "date and time", "date"), "date")
    else:
        _put_label(doc, "amount_due", ("amount due", "total amount due", "net amount payable", "amount payable",
                                       "total payable", "bill amount", "total due", "payable amount",
                                       "net payable", "amount"), "amount")
        _put_label(doc, "due_date", ("due date", "payment due date", "pay by", "last date"), "date")

    _references(doc)
    _payment_method(doc)
    _put_label(doc, "payment_account", ("paid from", "debited from", "from account", "card number", "card no"), "ref")


def _insurance_fields(doc: _Doc, is_policy_doc: bool) -> None:
    hit = doc.find(("insurer name", "insurer", "insurance company", "company name", "provider"))
    if hit:
        doc.put("insurer", norm.collapse_whitespace(hit[0])[:80], hit[1])
    _put_label(doc, "policy_no", ("policy number", "policy no", "certificate no", "policy"), "ref")
    _put_name(doc, "policy_holder", ("policy holder name", "policy holder", "policyholder", "proposer name",
                                     "proposer", "name of the insured", "insured name", "life assured"))
    _put_label(doc, "plan_name", ("plan name", "product name", "plan"))
    _put_label(doc, "sum_assured", ("sum assured", "sum insured", "cover amount"), "amount")
    if is_policy_doc:
        _put_label(doc, "premium_amount", ("premium amount", "annual premium", "installment premium",
                                           "instalment premium", "premium"), "amount")
        _put_label(doc, "premium_frequency", ("premium frequency", "mode of premium", "premium mode"))
        _put_label(doc, "policy_start", ("date of commencement", "policy start date", "start date",
                                         "risk commencement date"), "date")
        _put_label(doc, "policy_end", ("maturity date", "policy end date", "expiry date", "end date"), "date")
        _put_label(doc, "next_due_date", ("next premium due date", "next due date", "due date"), "date")
        return
    status_hit = doc.find(("payment status", "transaction status", "status"))
    explicit = _normalize_payment_status(status_hit[0]) if status_hit else None
    status = amount_status(doc, explicit)
    doc.put("status", status, None)
    if status == "paid":
        _put_label(doc, "premium_paid", ("premium paid", "amount paid", "premium amount", "amount received",
                                         "premium"), "amount")
        _put_label(doc, "payment_date", ("payment date", "paid on", "date of payment", "receipt date", "date"), "date")
    else:
        _put_label(doc, "premium_due", ("premium due", "premium amount", "amount due", "amount payable",
                                        "renewal premium", "premium"), "amount")
        _put_label(doc, "due_date", ("due date", "renewal date", "pay by", "last date"), "date")
    _references(doc)


def _emi_fields(doc: _Doc) -> None:
    hit = doc.find(("lender name", "lender", "financier", "nbfc", "paid to", "biller"))
    if hit:
        doc.put("lender", norm.collapse_whitespace(hit[0])[:80], hit[1])
    elif doc.lines and re.search(r"\b(bank|finance|financial|capital|nbfc)\b", doc.lines[0][0], re.I):
        line, page, lno = doc.lines[0]
        doc.put("lender", norm.collapse_whitespace(line)[:80], {"page": page, "line": lno})
    _put_label(doc, "loan_account", ("loan account number", "loan account no", "loan account", "loan a/c no",
                                     "loan a/c", "loan no", "loan id", "agreement no", "lan"), "ref")
    _put_label(doc, "instalment_no", ("emi no", "instalment no", "installment no", "emi number"))
    status_hit = doc.find(("payment status", "transaction status", "status"))
    explicit = _normalize_payment_status(status_hit[0]) if status_hit else None
    status = amount_status(doc, explicit)
    is_schedule = doc.has("repayment schedule", "amortization", "amortisation", "emi schedule",
                          "schedule of", "loan statement")
    status = "schedule" if is_schedule and status != "paid" else status
    doc.put("status", status, None)
    if status == "paid":
        _put_label(doc, "emi_paid", ("emi paid", "amount paid", "emi amount", "payment amount", "amount"), "amount")
        _put_label(doc, "payment_date", ("payment date", "paid on", "date of payment", "transaction date", "date"), "date")
    else:
        _put_label(doc, "emi_amount", ("emi amount", "emi due", "amount due", "installment amount",
                                       "instalment amount", "emi"), "amount")
        _put_label(doc, "due_date", ("due date", "next due date", "emi date"), "date")
    _put_label(doc, "principal_component", ("principal component", "principal paid", "principal"), "amount")
    _put_label(doc, "interest_component", ("interest component", "interest paid", "interest"), "amount")
    _put_label(doc, "fees_component", ("late fee", "late payment charges", "penal charges", "bounce charges",
                                       "charges", "fees"), "amount")
    _put_label(doc, "outstanding_principal", ("outstanding principal", "principal outstanding",
                                              "principal balance", "balance principal",
                                              "outstanding balance"), "amount")
    _references(doc)


def _invoice_fields(doc: _Doc, category_hint: Optional[str]) -> None:
    hit = doc.find(("sold by", "seller", "vendor", "supplier", "biller", "from"))
    if hit:
        doc.put("vendor", norm.collapse_whitespace(hit[0])[:80], hit[1])
    elif doc.lines:
        line, page, lno = doc.lines[0]
        if not re.search(r"invoice", line, re.I):
            doc.put("vendor", norm.collapse_whitespace(line)[:80], {"page": page, "line": lno})
    _put_label(doc, "invoice_no", ("invoice number", "invoice no", "bill no", "bill number"), "ref")
    _put_label(doc, "invoice_date", ("invoice date", "bill date", "date"), "date")
    _put_label(doc, "total_amount", ("grand total", "total amount", "invoice total", "amount payable",
                                     "net amount", "total"), "amount")
    _put_regex(doc, "gstin", _RE_GSTIN)
    status = amount_status(doc)
    doc.put("status", status if status != "unknown" else "due", None)
    doc.put("category", category_hint or detect_category(doc.text) or "purchase", None)
    if doc.fields.get("status") == "paid":
        if doc.fields.get("total_amount"):
            doc.fields["amount_paid"] = doc.fields["total_amount"]
            if "total_amount" in doc.sources:
                doc.sources["amount_paid"] = doc.sources["total_amount"]
        _put_label(doc, "payment_date", ("payment date", "paid on", "date of payment"), "date")
    _references(doc)


def _income_certificate_fields(doc: _Doc) -> None:
    _put_name(doc, "name", ("name of applicant", "applicant name", "certified that", "name"))
    _put_label(doc, "annual_income", ("total annual income", "annual family income", "annual income",
                                      "family income", "income from all sources", "income"), "amount")
    _put_label(doc, "certificate_no", ("certificate number", "certificate no", "application no",
                                       "reference no", "serial no"), "ref")
    _put_label(doc, "issue_date", ("date of issue", "issue date", "issued on", "date"), "date")
    hit = doc.find(("issuing authority", "issued by", "authority"))
    if hit:
        doc.put("issuing_authority", norm.collapse_whitespace(hit[0])[:80], hit[1])
    state = norm.find_state(doc.text)
    if state:
        doc.put("state", state, None)


# --------------------------------------------------------------------------- #
# Bank statements (column-aware; text-line fallback)
# --------------------------------------------------------------------------- #
_HEADER_KEYS = {
    "date": ("date", "txn date", "transaction date", "tran date", "posting date", "value date", "value dt"),
    "description": ("description", "narration", "particulars", "details", "remarks", "transaction details"),
    "reference": ("reference", "ref no", "ref", "ref no./cheque no.", "chq/ref no", "chq./ref.no.",
                  "cheque no", "chq no", "utr", "transaction id", "txn id"),
    "debit": ("debit", "withdrawal", "withdrawals", "withdrawal amt", "withdrawal amount", "debit amount",
              "debit amt", "dr", "paid out"),
    "credit": ("credit", "deposit", "deposits", "deposit amt", "deposit amount", "credit amount",
               "credit amt", "cr", "paid in"),
    "amount": ("amount", "txn amount", "transaction amount", "amount (inr)", "amount(inr)"),
    "type": ("type", "dr/cr", "cr/dr", "txn type", "transaction type"),
    "balance": ("balance", "closing balance", "running balance", "balance amt", "balance (inr)", "available balance"),
}


def _header_map(row: List[str]) -> Dict[str, int]:
    mapping: Dict[str, int] = {}
    for idx, cell in enumerate(row):
        label = norm.collapse_whitespace(cell).lower().strip(" :.")
        for key, names in _HEADER_KEYS.items():
            if label in names and key not in mapping:
                mapping[key] = idx
                break
    return mapping


def _cell_at(row: List[str], idx: Optional[int]) -> str:
    return row[idx].strip() if idx is not None and idx < len(row) and row[idx] else ""


def _line_reference(text: str) -> Optional[str]:
    m = _RE_LINE_REF.search(text or "")
    return m.group(1) if m else None


def parse_statement_rows(rows: List[List[str]]) -> List[dict]:
    """Parse a tabular statement using its header row. Returns [] if no header found."""
    header_idx, cols = None, {}
    for i, row in enumerate(rows[:15]):
        mapping = _header_map(row)
        if "date" in mapping and ({"debit", "credit"} & set(mapping) or "amount" in mapping):
            header_idx, cols = i, mapping
            break
    if header_idx is None:
        return []
    txns: List[dict] = []
    for r_idx, row in enumerate(rows[header_idx + 1:], start=header_idx + 2):
        d = norm.parse_date(_cell_at(row, cols.get("date")))
        if d is None:
            continue
        desc = norm.collapse_whitespace(_cell_at(row, cols.get("description")))
        debit = norm.parse_amount(_cell_at(row, cols.get("debit")))
        credit = norm.parse_amount(_cell_at(row, cols.get("credit")))
        amount, direction = None, "unknown"
        if debit:
            amount, direction = debit, "debit"
        elif credit:
            amount, direction = credit, "credit"
        elif "amount" in cols:
            raw = _cell_at(row, cols.get("amount"))
            amount = norm.parse_amount(raw)
            marker = " ".join((raw, _cell_at(row, cols.get("type"))))
            direction = norm.parse_debit_credit(marker) or ("debit" if raw.strip().startswith("-") else "unknown")
        if not amount:
            continue
        ref_display = _cell_at(row, cols.get("reference")) or _line_reference(desc)
        txns.append({
            "date": d.isoformat(),
            "description": desc[:120],
            "amount": amount,
            "balance": norm.parse_amount(_cell_at(row, cols.get("balance"))),
            "direction": direction,
            "reference": norm.normalize_ref(ref_display) or None,
            "reference_display": ref_display or None,
            "location": {"row": r_idx},
        })
    return txns


_DEC_AMOUNT = re.compile(r"(?<![\d/.-])(\d{1,3}(?:,\d{2,3})*(?:\.\d{2})|\d+\.\d{2})(?:\s*(Dr|Cr)\b)?", re.I)


def parse_statement_lines(doc: _Doc) -> List[dict]:
    """Text-line fallback for PDF/OCR statements.

    A row is a transaction when it carries a date and a 2-decimal amount. Dates
    are stripped before amounts are read. Direction comes from an explicit Dr/Cr
    marker, else from the running-balance change, else a keyword — and is left
    ``unknown`` (never assumed) when none of these is present.
    """
    txns: List[dict] = []
    prev_balance: Optional[float] = None
    opening = doc.find(("opening balance",))
    if opening:
        prev_balance = norm.parse_amount(opening[0])
    for line, page, lno in doc.lines:
        low = line.lower()
        if any(h in low for h in ("opening balance", "closing balance", "statement period", "page ")):
            continue
        d = norm.parse_date(line)
        if d is None:
            continue
        body = norm._ANY_DATE_RE.sub(" ", line)  # noqa: SLF001 - shared date pattern
        amounts = [(norm.parse_amount(m.group(1)), (m.group(2) or "").lower()) for m in _DEC_AMOUNT.finditer(body)]
        amounts = [(a, mk) for a, mk in amounts if a is not None]
        if not amounts:
            continue
        if len(amounts) >= 2:
            (amount, marker), (balance, _) = amounts[-2], amounts[-1]
        else:
            (amount, marker), balance = amounts[0], None
        direction = {"dr": "debit", "cr": "credit"}.get(marker)
        if direction is None and balance is not None and prev_balance is not None:
            if abs((prev_balance - amount) - balance) < 0.02:
                direction = "debit"
            elif abs((prev_balance + amount) - balance) < 0.02:
                direction = "credit"
        if direction is None:
            direction = norm.parse_debit_credit(body) or "unknown"
        if balance is not None:
            prev_balance = balance
        desc = norm.collapse_whitespace(_DEC_AMOUNT.sub(" ", body))
        ref_display = _line_reference(line)
        txns.append({
            "date": d.isoformat(),
            "description": desc[:120],
            "amount": amount,
            "balance": balance,
            "direction": direction,
            "reference": norm.normalize_ref(ref_display) or None,
            "reference_display": ref_display,
            "location": {"page": page, "line": lno},
        })
    return txns


def _bank_statement_fields(doc: _Doc) -> List[dict]:
    _put_name(doc, "account_holder", ("account holder name", "account holder", "account name",
                                      "customer name", "name"))
    acct = doc.find(("account number", "account no", "a/c no", "a/c number", "acct no", "account"))
    if acct:
        m = re.search(r"[0-9Xx*]{6,20}", acct[0].replace(" ", ""))
        if m:
            doc.put("account_number", m.group(0), acct[1])
    _put_regex(doc, "ifsc", _RE_IFSC)
    _put_label(doc, "bank_name", ("bank name", "bank"))
    period = doc.find(("statement period", "statement from", "period", "from date"))
    if period:
        doc.put("statement_period", norm.collapse_whitespace(period[0])[:60], period[1])
    _put_label(doc, "opening_balance", ("opening balance",), "amount")
    _put_label(doc, "closing_balance", ("closing balance",), "amount")
    txns = parse_statement_rows(doc.rows) if doc.rows else []
    if not txns:
        txns = parse_statement_lines(doc)
    if txns:
        doc.put("transaction_count", str(len(txns)), None)
        if "statement_period" not in doc.fields:
            dates = sorted(t["date"] for t in txns)
            doc.put("statement_period", f"{dates[0]} to {dates[-1]}", None)
    return txns


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def _expected_for(doc_type: str, fields: Dict[str, str]) -> Tuple[str, ...]:
    status = fields.get("status")
    if doc_type in (UTILITY_BILL, PAYMENT_RECEIPT):
        return _EXPECTED_RECEIPT if status == "paid" else _EXPECTED_BILL_DUE
    if doc_type == INSURANCE_PREMIUM:
        return _EXPECTED_PREMIUM_PAID if status == "paid" else _EXPECTED_PREMIUM_DUE
    if doc_type == EMI_STATEMENT:
        return _EXPECTED_EMI_PAID if status == "paid" else _EXPECTED_EMI_REF
    return _EXPECTED.get(doc_type, ())


def _missing(doc_type: str, fields: Dict[str, str]) -> List[str]:
    missing = []
    for key in _expected_for(doc_type, fields):
        if key == "transaction_ref" and (fields.get("transaction_ref") or fields.get("utr")):
            continue
        if not fields.get(key):
            missing.append(key)
    return missing


def document_category(doc_type: str, fields: Dict[str, str], has_amounts: bool = False) -> str:
    """Fine-grained category, e.g. electricity_bill vs electricity_receipt."""
    status = fields.get("status")
    if doc_type in (UTILITY_BILL, PAYMENT_RECEIPT):
        cat = fields.get("category")
        suffix = "receipt" if status == "paid" else "bill"
        if cat == "rent":
            return "rent_receipt" if status == "paid" else "rent_demand"
        return f"{cat}_{suffix}" if cat else ("payment_receipt" if status == "paid" else "utility_bill")
    if doc_type == EMI_STATEMENT:
        if status == "paid":
            return "loan_repayment_receipt"
        return "emi_schedule" if status == "schedule" else "emi_statement"
    if doc_type == INSURANCE_PREMIUM:
        return "insurance_premium_receipt" if status == "paid" else "insurance_premium_notice"
    if doc_type == INVOICE:
        return "invoice_paid" if status == "paid" else "invoice"
    if doc_type == IDENTITY_PAN:
        return "pan_card"
    if doc_type == IDENTITY_AADHAAR:
        return "aadhaar"
    if doc_type == IDENTITY_OTHER:
        return "identity_document"
    if doc_type == OTHER:
        return "other_financial_document" if has_amounts else "other"
    return doc_type


def extract_fields(
    text: str,
    doc_type: str,
    pages: Optional[List[str]] = None,
    rows: Optional[List[List[str]]] = None,
    user_doc_type: Optional[str] = None,
) -> dict:
    """Extract structured fields for ``doc_type`` from the document's real content.

    Returns ``{"fields", "sources", "missing", "transactions", "payment",
    "document_category"}``. ``fields`` are raw (unmasked) values — the KYC
    pipeline masks before display. ``sources`` maps a field to its page/line
    (or row). ``missing`` lists expected fields that are not in the document.
    """
    doc = _Doc(text, pages, rows)
    hint = _USER_CATEGORY_HINTS.get((user_doc_type or "").lower())
    transactions: List[dict] = []

    if doc_type in IDENTITY_TYPES:
        _identity_fields(doc, doc_type)
    elif doc_type == ADDRESS_PROOF:
        _address_fields(doc)
    elif doc_type == BANK_STATEMENT:
        transactions = _bank_statement_fields(doc)
    elif doc_type == SALARY_SLIP:
        _salary_fields(doc)
    elif doc_type in (UTILITY_BILL, PAYMENT_RECEIPT):
        _bill_or_receipt_fields(doc, hint)
        if doc_type == PAYMENT_RECEIPT and doc.fields.get("status") == "unknown":
            # A receipt the user says is a receipt but that carries no paid/due wording
            # stays "unknown" — reconciliation will ask for confirmation, never assume.
            pass
    elif doc_type == INSURANCE_PREMIUM:
        _insurance_fields(doc, is_policy_doc=False)
    elif doc_type == INSURANCE_POLICY:
        _insurance_fields(doc, is_policy_doc=True)
    elif doc_type == EMI_STATEMENT:
        _emi_fields(doc)
    elif doc_type == INVOICE:
        _invoice_fields(doc, hint)
    elif doc_type == INCOME_CERTIFICATE:
        _income_certificate_fields(doc)
    else:  # OTHER — surface any identifiers present so they are masked, nothing more
        _put_regex(doc, "pan", _RE_PAN)
        _put_regex(doc, "email", _RE_EMAIL)
        _put_regex(doc, "mobile", _RE_MOBILE)

    fields = doc.fields
    payment = build_payment_candidate(doc_type, fields, text)
    has_amounts = bool(re.search(r"(₹|\brs\.?|\binr\b)\s*\d", (text or "").lower()))
    return {
        "fields": fields,
        "sources": doc.sources,
        "missing": _missing(doc_type, fields),
        "transactions": transactions,
        "payment": payment,
        "document_category": document_category(doc_type, fields, has_amounts),
    }


def _refs(fields: dict) -> List[str]:
    out: List[str] = []
    for key in ("transaction_ref", "utr"):
        ref = norm.normalize_ref(fields.get(key))
        if ref and ref not in out:
            out.append(ref)
    return out


def build_payment_candidate(doc_type: str, fields: dict, text: str) -> Optional[dict]:
    """Normalize a single payment/transaction candidate for reconciliation.

    Returns ``None`` for documents that are not evidence of a payment or bill.
    ``status`` distinguishes paid vs due; the reconciliation layer only ever
    creates a debit for a *paid* document, never for a *due* bill or notice.
    """
    refs = _refs(fields)
    ref_display = fields.get("transaction_ref") or fields.get("utr")
    common = {
        "direction": "debit",
        "currency": "INR",
        "status": fields.get("status", "unknown"),
        "reference": refs[0] if refs else None,
        "reference_display": ref_display,
        "references": refs,
        "payment_method": fields.get("payment_method"),
        "account_hint": (norm.normalize_ref(fields.get("payment_account"))[-4:] or None)
        if fields.get("payment_account") else None,
    }

    if doc_type in (UTILITY_BILL, PAYMENT_RECEIPT, INVOICE):
        paid = common["status"] == "paid"
        amount = norm.parse_amount(fields.get("amount_paid") if paid else (fields.get("amount_due") or fields.get("total_amount")))
        bill_ref = fields.get("bill_number") or fields.get("invoice_no")
        if not bill_ref and fields.get("consumer_no") and fields.get("billing_period"):
            bill_ref = f"{fields['consumer_no']}-{norm.parse_month_year(fields['billing_period']) or fields['billing_period']}"
        return {
            **common,
            "module": "banking",
            "amount": amount,
            "date": fields.get("payment_date") if paid else (fields.get("due_date") or fields.get("invoice_date")),
            "due_date": fields.get("due_date"),
            "biller": fields.get("biller") or fields.get("vendor"),
            "category": fields.get("category") or "utilities",
            "biller_reference": norm.normalize_ref(bill_ref) or None,
            "consumer_ref": norm.normalize_ref(fields.get("consumer_no")) or None,
        }
    if doc_type == EMI_STATEMENT:
        paid = common["status"] == "paid"
        return {
            **common,
            "module": "lending",
            "amount": norm.parse_amount(fields.get("emi_paid") if paid else fields.get("emi_amount")),
            "date": fields.get("payment_date") if paid else fields.get("due_date"),
            "due_date": fields.get("due_date"),
            "biller": fields.get("lender"),
            "category": "emi",
            "biller_reference": None,
            "loan_account": fields.get("loan_account"),
            "principal_component": norm.parse_amount(fields.get("principal_component")),
            "interest_component": norm.parse_amount(fields.get("interest_component")),
            "fees_component": norm.parse_amount(fields.get("fees_component")),
            "outstanding_principal": norm.parse_amount(fields.get("outstanding_principal")),
        }
    if doc_type == INSURANCE_PREMIUM:
        paid = common["status"] == "paid"
        return {
            **common,
            "module": "insurance",
            "amount": norm.parse_amount(fields.get("premium_paid") if paid else fields.get("premium_due")),
            "date": fields.get("payment_date") if paid else fields.get("due_date"),
            "due_date": fields.get("due_date"),
            "biller": fields.get("insurer"),
            "category": "insurance_premium",
            "biller_reference": None,
            "policy_no": fields.get("policy_no"),
        }
    if doc_type == INSURANCE_POLICY:
        # A policy document is reference information: it can be linked to a
        # policy, but it is never evidence that a premium was paid.
        return {
            **common,
            "module": "insurance",
            "status": "reference",
            "amount": norm.parse_amount(fields.get("premium_amount")),
            "date": None,
            "due_date": fields.get("next_due_date"),
            "biller": fields.get("insurer"),
            "category": "insurance_policy",
            "biller_reference": None,
            "policy_no": fields.get("policy_no"),
        }
    return None
