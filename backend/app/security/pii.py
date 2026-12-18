"""PII detection.

Primary path: regex detectors (always available, no heavy dependency).
Optional path: Microsoft Presidio, auto-enabled if installed.

Returns a list of findings: ``{"type", "value", "start", "end"}``.
"""
from __future__ import annotations

import re
from typing import Dict, List

# Indian-context + generic PII regexes. These are intentionally conservative.
_PATTERNS: Dict[str, re.Pattern] = {
    "EMAIL": re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}"),
    "PHONE": re.compile(r"(?<!\d)(?:\+91[\-\s]?|0)?[6-9]\d{9}(?!\d)"),
    "AADHAAR": re.compile(r"(?<!\d)\d{4}\s?\d{4}\s?\d{4}(?!\d)"),
    "PAN": re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b"),
    "ACCOUNT": re.compile(r"(?<!\d)\d{9,18}(?!\d)"),
    "IFSC": re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b"),
    "PINCODE": re.compile(r"(?<!\d)\d{6}(?!\d)"),
}

_PRESIDIO_TYPES = {
    "PERSON": "NAME",
    "EMAIL_ADDRESS": "EMAIL",
    "PHONE_NUMBER": "PHONE",
    "LOCATION": "ADDRESS",
    "IN_PAN": "PAN",
    "IN_AADHAAR": "AADHAAR",
    "CREDIT_CARD": "ACCOUNT",
}

_presidio_analyzer = None
_presidio_checked = False


def _get_presidio():
    global _presidio_analyzer, _presidio_checked
    if _presidio_checked:
        return _presidio_analyzer
    _presidio_checked = True
    try:  # pragma: no cover - optional dependency
        from presidio_analyzer import AnalyzerEngine

        _presidio_analyzer = AnalyzerEngine()
    except Exception:
        _presidio_analyzer = None
    return _presidio_analyzer


def detect_pii(text: str, use_presidio: bool = True) -> List[dict]:
    """Detect PII entities in ``text``. Never logs or returns raw text elsewhere."""
    if not text:
        return []

    findings: List[dict] = []
    seen_spans: set[tuple[int, int]] = set()

    if use_presidio:
        analyzer = _get_presidio()
        if analyzer is not None:  # pragma: no cover - optional path
            try:
                results = analyzer.analyze(text=text, language="en")
                for r in results:
                    # Only entity types we can mask. Unmapped ones (DATE_TIME,
                    # US_BANK_NUMBER, ...) would otherwise redact ordinary words
                    # and claim spans before the regex PHONE/ACCOUNT checks.
                    mapped = _PRESIDIO_TYPES.get(r.entity_type)
                    if mapped is None:
                        continue
                    span = (r.start, r.end)
                    if span in seen_spans:
                        continue
                    seen_spans.add(span)
                    findings.append(
                        {
                            "type": mapped,
                            "value": text[r.start : r.end],
                            "start": r.start,
                            "end": r.end,
                        }
                    )
            except Exception:
                pass  # fall through to regex

    for pii_type, pattern in _PATTERNS.items():
        for m in pattern.finditer(text):
            span = (m.start(), m.end())
            if span in seen_spans:
                continue
            # PAN takes priority over ACCOUNT for overlapping matches
            seen_spans.add(span)
            findings.append(
                {"type": pii_type, "value": m.group(), "start": m.start(), "end": m.end()}
            )

    findings.sort(key=lambda f: f["start"])
    return findings


def summarize_pii(findings: List[dict]) -> List[str]:
    """Return the set of PII *types* detected (no raw values) for safe logging."""
    return sorted({f["type"] for f in findings})
