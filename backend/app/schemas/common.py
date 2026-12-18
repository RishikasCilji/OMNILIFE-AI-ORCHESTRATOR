"""Shared schema primitives and validators."""
from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

DISCLAIMER = (
    "OMNILIFE is an educational prototype. All outputs are general information "
    "for demonstration only — not financial, legal, investment, tax, or "
    "insurance advice. No real accounts or transactions are involved."
)


class ORMModel(BaseModel):
    """Base for response models read from SQLAlchemy ORM objects."""

    model_config = ConfigDict(from_attributes=True)


class Message(BaseModel):
    message: str


def validate_email(value: str) -> str:
    value = (value or "").strip().lower()
    if not _EMAIL_RE.match(value):
        raise ValueError("invalid email address")
    return value
