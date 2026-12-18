"""KYC document schemas."""
from __future__ import annotations

from datetime import date, datetime
from typing import Dict, List, Optional

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class DocumentOut(ORMModel):
    id: int
    user_id: int
    filename: str
    doc_type: str
    detected_type: Optional[str] = None
    purpose: str
    content_type: Optional[str] = None
    size_bytes: Optional[int] = None
    page_count: Optional[int] = None
    status: str
    raw_purged: bool
    raw_expires_at: Optional[datetime] = None
    created_at: datetime


class FieldLocation(BaseModel):
    page: Optional[int] = None
    line: Optional[int] = None
    row: Optional[int] = None


class DocumentMetadataOut(ORMModel):
    """The user-facing (masked) metadata view.

    ``extracted_fields`` holds already-masked values; ``field_validation`` holds
    per-field validity; ``missing_fields`` lists what this document type should
    contain but does not. Raw values, transaction candidates and any OCR
    confidence score are deliberately absent — they are internal only.
    """

    id: int
    document_id: int
    extracted_fields: Optional[Dict[str, str]] = None
    field_labels: Optional[Dict[str, str]] = None
    pii_detected: Optional[List[str]] = None
    detected_type: Optional[str] = None
    effective_type: Optional[str] = None
    document_category: Optional[str] = None
    suggested_type: Optional[str] = None
    extraction_status: Optional[str] = None
    error: Optional[str] = None
    field_validation: Optional[Dict[str, str]] = None
    field_sources: Optional[Dict[str, FieldLocation]] = None
    missing_fields: Optional[List[str]] = None
    source_meta: Optional[Dict[str, object]] = None
    ocr_used: bool = False
    created_at: Optional[datetime] = None


class ProfileCandidateOut(BaseModel):
    field: str
    value: object
    basis: str
    estimate: bool = False


class ImportOut(BaseModel):
    id: int
    document_id: int
    module: str
    status: str
    transaction_id: Optional[int] = None
    amount: Optional[float] = None
    biller: Optional[str] = None
    reference_masked: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


class DocumentProcessResult(BaseModel):
    document: DocumentOut
    metadata: DocumentMetadataOut
    profile_candidates: List[ProfileCandidateOut] = []
    import_state: Optional[ImportOut] = None
    raw_retained_for_retry: bool = False
    note: str = (
        "Processed temporarily for the selected purpose: real content extracted, sensitive values "
        "masked, and the raw upload purged. Only masked metadata is stored."
    )


class DocumentDetailOut(BaseModel):
    document: DocumentOut
    metadata: Optional[DocumentMetadataOut] = None
    imports: List[ImportOut] = []
    profile_candidates: List[ProfileCandidateOut] = []
    raw_available: bool = False


class ReclassifyIn(BaseModel):
    doc_type: str = Field(description="The document type to extract against")


class ReconcileApplyIn(BaseModel):
    """Request body for applying a document's financial effect."""

    module: Optional[str] = None       # banking | lending | insurance (defaults to detected)
    confirm: bool = False              # user confirmed an uncertain completed payment
    target_id: Optional[int] = None    # which loan/policy (0 = explicitly none)
    link_existing: bool = False        # for a confirmed duplicate: link, never re-import


class ReconcilePreviewOut(BaseModel):
    action: str
    module: Optional[str] = None
    reason: str
    candidate: Optional[dict] = None
    matches: List[dict] = []
    confirmations: List[str] = []
    association: Optional[dict] = None
    statement: Optional[dict] = None
    lines: Optional[List[dict]] = None
    import_id: Optional[int] = None
    transaction_id: Optional[int] = None
    simulation_note: Optional[str] = None


class SupportedFormatsOut(BaseModel):
    extensions: List[str]
    max_upload_mb: int
    groups: List[dict] = []
    purposes: List[dict] = []
    document_types: List[dict] = []
    ocr_available: bool = False
    scanned_pdf_ocr: bool = False
    notes: List[str] = []
    retention_hours: int = 24


class ProfileUpdateFromDocumentIn(BaseModel):
    """Apply user-confirmed attributes (evidenced by a document) to the profile."""

    document_id: int
    fields: Dict[str, object] = Field(default_factory=dict)


class ProfileUpdateResultOut(BaseModel):
    profile: dict
    applied: Dict[str, object] = {}
    rejected: Dict[str, str] = {}
    sourced_from_document: int


class PurgeResultOut(BaseModel):
    purged: int
    message: str
