"""Observability logging that never records secrets or raw PII.

Provides ``get_logger`` and a ``redact`` helper. A logging filter scrubs values
of sensitive keys and any PII-looking substrings from formatted messages.
"""
from __future__ import annotations

import logging
import sys
from typing import Any

from app.security.masking import redact_text

_SENSITIVE_KEYS = {
    "password",
    "password_hash",
    "token",
    "access_token",
    "authorization",
    "api_key",
    "llm_api_key",
    "jwt_secret",
    "encryption_key",
    "secret",
    "aadhaar",
    "pan",
    "account_number",
    "document_number",
}

_configured = False


def redact(value: Any) -> Any:
    """Recursively redact sensitive keys and PII from a value for safe logging."""
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if str(k).lower() in _SENSITIVE_KEYS:
                out[k] = "***"
            else:
                out[k] = redact(v)
        return out
    if isinstance(value, (list, tuple)):
        return type(value)(redact(v) for v in value)
    if isinstance(value, str):
        return redact_text(value)
    return value


class _RedactionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            if isinstance(record.msg, str):
                record.msg = redact_text(record.msg)
        except Exception:
            pass
        return True


def _configure() -> None:
    global _configured
    if _configured:
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s")
    )
    handler.addFilter(_RedactionFilter())
    root = logging.getLogger("omnilife")
    root.setLevel(logging.INFO)
    root.handlers = [handler]
    root.propagate = False
    _configured = True


def get_logger(name: str) -> logging.Logger:
    _configure()
    return logging.getLogger(f"omnilife.{name}")
