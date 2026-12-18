"""KYC document + extracted (masked) metadata models.

Raw documents are NOT stored permanently. The raw upload is held only
transiently (encrypted on disk) and purged after successful processing; it is
retained — still encrypted, with an expiry — only when processing could not
read it yet (e.g. the OCR engine is missing) so the user can retry. Only
minimal, masked structured metadata is retained long-term. Raw extracted values
and transaction candidates are kept encrypted-at-rest and are never surfaced to
the normal metadata view.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, JSON, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin


class Document(Base, TimestampMixin):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    # User-selected type ("auto" = let the system detect it).
    doc_type: Mapped[str] = mapped_column(String(64), default="unknown")
    # Auto-detected content type (from the document's actual text), for display.
    detected_type: Mapped[Optional[str]] = mapped_column(String(64), default=None)
    purpose: Mapped[str] = mapped_column(String(128), default="kyc")
    content_type: Mapped[Optional[str]] = mapped_column(String(128), default=None)
    size_bytes: Mapped[Optional[int]] = mapped_column(Integer, default=None)
    page_count: Mapped[Optional[int]] = mapped_column(Integer, default=None)
    # uploaded | processed | confirmed | deleted
    status: Mapped[str] = mapped_column(String(32), default="uploaded")
    # Whether the temporary raw file has been purged from disk
    raw_purged: Mapped[bool] = mapped_column(Boolean, default=False)
    # When a retained (encrypted) raw upload must be purged at the latest.
    raw_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=None)


class DocumentMetadata(Base, TimestampMixin):
    __tablename__ = "document_metadata"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"), index=True)
    # Masked, structured fields for display (e.g. {"name": "R******", "amount_paid": "2000.00"})
    extracted_fields: Mapped[Optional[dict]] = mapped_column(JSON, default=None)
    # Raw extracted values, ENCRYPTED at rest (restricted; used by reconciliation only).
    raw_fields: Mapped[Optional[dict]] = mapped_column(JSON, default=None)
    # Normalized payment/transaction candidate(s), ENCRYPTED at rest (reconciliation input).
    transaction_candidates: Mapped[Optional[dict]] = mapped_column(JSON, default=None)
    pii_detected: Mapped[Optional[list]] = mapped_column(JSON, default=None)
    # Auto-detected document type and honest extraction status.
    detected_type: Mapped[Optional[str]] = mapped_column(String(64), default=None)
    # The type fields were extracted against (user choice when specific, else detected).
    effective_type: Mapped[Optional[str]] = mapped_column(String(64), default=None)
    # Fine-grained category, e.g. electricity_bill vs electricity_receipt.
    document_category: Mapped[Optional[str]] = mapped_column(String(64), default=None)
    # When the user's chosen type contradicts the content: the type we suggest instead.
    suggested_type: Mapped[Optional[str]] = mapped_column(String(64), default=None)
    # extracted | partial | needs_manual_review | unsupported | empty | failed
    extraction_status: Mapped[Optional[str]] = mapped_column(String(32), default=None)
    error: Mapped[Optional[str]] = mapped_column(String(255), default=None)
    # Per-field validation flags, e.g. {"pan": "valid", "amount_paid": "valid"}
    field_validation: Mapped[Optional[dict]] = mapped_column(JSON, default=None)
    # Where each field was found: {"pan": {"page": 1, "line": 7}} or {"row": 3}.
    field_sources: Mapped[Optional[dict]] = mapped_column(JSON, default=None)
    # Expected fields for this document type that the document does not contain.
    missing_fields: Mapped[Optional[list]] = mapped_column(JSON, default=None)
    # Provenance only (engine/status/pages/char_count) — NEVER the raw text.
    source_meta: Mapped[Optional[dict]] = mapped_column(JSON, default=None)
    # Encrypted extracted text, kept ONLY until the user confirms the document (or
    # it expires) so a mis-detected type can be corrected without re-uploading.
    retained_payload: Mapped[Optional[str]] = mapped_column(Text, default=None)
    retained_until: Mapped[Optional[datetime]] = mapped_column(DateTime, default=None)
    # Internal diagnostics only — never surfaced to the user-facing metadata view.
    ocr_confidence: Mapped[float] = mapped_column(Float, default=0.0)
    ocr_engine: Mapped[Optional[str]] = mapped_column(String(64), default=None)
