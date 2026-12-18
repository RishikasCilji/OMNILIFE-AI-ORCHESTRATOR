"""KYC document router: upload → process (extract + mask + purge) → confirm →
reclassify → reconcile (duplicate-safe financial update) → profile update → delete.

Privacy model (spec section 14):
  * Raw uploads are stored ONLY transiently, encrypted, under a server-chosen
    name. They are purged after successful processing; an unreadable upload is
    kept encrypted with an expiry so the user can retry.
  * Processing runs REAL content-based extraction, extracts and validates fields,
    MASKS sensitive values, stores only masked metadata (+ encrypted raw values
    for reconciliation), then purges the raw file.
  * Processing requires explicit ``document_processing`` consent; applying a
    financial effect additionally requires ``financial_analysis``; and the file's
    selected *purpose* decides which modules a document may ever touch.
  * Nothing about a document's content is logged — only ids, statuses and counts.
"""
from __future__ import annotations

import os
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import has_consent
from app.config import settings
from app.database import get_db
from app.models.document import Document, DocumentMetadata
from app.models.user import User
from app.schemas.document import (
    DocumentDetailOut,
    DocumentMetadataOut,
    DocumentOut,
    DocumentProcessResult,
    ImportOut,
    ProfileCandidateOut,
    ProfileUpdateFromDocumentIn,
    ProfileUpdateResultOut,
    PurgeResultOut,
    ReclassifyIn,
    ReconcileApplyIn,
    ReconcilePreviewOut,
    SupportedFormatsOut,
)
from app.security.auth import get_current_user
from app.services import (
    audit_service,
    document_purpose,
    extraction,
    field_extraction,
    kyc_service,
    profile_service,
    reconciliation_service,
)
from app.utils.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/documents", tags=["documents"])

# The Document Type dropdown, built from the extractor's own taxonomy.
_DOC_TYPES = [
    ("auto", "Detect automatically"),
    ("pan", "PAN card"), ("aadhaar", "Aadhaar"), ("passport", "Passport"),
    ("driving_license", "Driving licence"), ("voter_id", "Voter ID"),
    ("address_proof", "Address proof"),
    ("bank_statement", "Bank statement"), ("salary_slip", "Salary slip"),
    ("electricity_bill", "Electricity bill"), ("water_bill", "Water bill"),
    ("gas_bill", "Gas bill"), ("internet_bill", "Internet / broadband bill"),
    ("telephone_bill", "Telephone / mobile bill"),
    ("payment_receipt", "Payment receipt"), ("rent_receipt", "Rent receipt"),
    ("invoice", "Invoice"),
    ("emi_statement", "EMI statement / loan repayment receipt"),
    ("insurance", "Insurance premium notice / receipt"),
    ("insurance_policy", "Insurance policy document"),
    ("income_certificate", "Income certificate"),
    ("other", "Other document"),
]
_KNOWN_DOC_TYPES = {key for key, _ in _DOC_TYPES}


def _require_consent(db: Session, user_id: int, purpose: str) -> None:
    if not has_consent(db, user_id, purpose):
        raise HTTPException(
            403, f"Consent required for '{purpose}'. Grant it under Consent settings first."
        )


def _get_owned(db: Session, user_id: int, document_id: int) -> Document:
    document = db.get(Document, document_id)
    if document is None or document.user_id != user_id or document.status == "deleted":
        raise HTTPException(404, "Document not found.")
    return document


def _validate_upload(content: bytes, filename: str) -> str:
    """Validate size, extension AND actual content. Returns the container.

    Raises ``HTTPException`` with a clear message for empty, oversized,
    wrong-extension, corrupt, or unsupported files. The client-supplied MIME
    type is never trusted, and the file's true container must match its
    extension so a renamed file cannot smuggle a different format through.
    """
    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    if not content:
        raise HTTPException(400, "The file is empty — there is nothing to extract.")

    ext = extraction.ext_of(filename)
    allowed = settings.allowed_extensions_set
    if not ext:
        raise HTTPException(415, f"The file has no extension. Supported: {', '.join(sorted(allowed))}.")
    if ext not in allowed:
        raise HTTPException(415, f"Unsupported file type '.{ext}'. Supported: "
                                 f"{', '.join(sorted(allowed))}.")
    supported = extraction.available_extensions()
    if ext not in supported:
        raise HTTPException(
            415,
            f"'.{ext}' files cannot be processed by this installation (a required reader is missing). "
            f"Currently supported here: {', '.join(sorted(supported))}.",
        )
    if len(content) > max_bytes:
        raise HTTPException(413, f"File exceeds the {settings.MAX_UPLOAD_MB} MB limit.")

    container = extraction.sniff_container(content, filename)
    if container in ("unknown", "legacy_office") or container not in (
        "pdf", "docx", "xlsx", "xls", "image", "text"
    ):
        raise HTTPException(
            415,
            "The file content is not a supported document (expected PDF, DOCX, XLSX, CSV/TXT or an "
            "image). Legacy .doc/.xls is not supported — save it as PDF, DOCX or XLSX.",
        )
    expected = extraction.expected_container(ext)
    if expected and container != expected:
        raise HTTPException(
            415,
            f"This file is named '.{ext}' but its contents are {container}. Rename it correctly or "
            "upload the original file.",
        )
    probe_error = extraction.probe(content, container)
    if probe_error:
        raise HTTPException(422, probe_error)
    return container


def _metadata_out(meta: Optional[DocumentMetadata]) -> Optional[DocumentMetadataOut]:
    """Response model, decrypting the at-rest masked values for display."""
    if meta is None:
        return None
    out = DocumentMetadataOut.model_validate(meta)
    out.extracted_fields = kyc_service.decrypt_fields(meta.extracted_fields)
    out.field_labels = {k: kyc_service.FIELD_LABELS.get(k, k.replace("_", " ").title())
                        for k in (out.extracted_fields or {})}
    out.ocr_used = bool(meta.ocr_engine and "tesseract" in meta.ocr_engine)
    return out


def _import_state(db: Session, user_id: int, document_id: int) -> Optional[ImportOut]:
    rows = reconciliation_service.import_history(db, user_id, document_id)
    return ImportOut(**rows[0]) if rows else None


def _process_payload(db: Session, user: User, document: Document, meta: DocumentMetadata) -> DocumentProcessResult:
    db.commit()
    db.refresh(document)
    db.refresh(meta)
    audit_service.log_action(
        db, user_id=user.id, action="document.process",
        detail={"status": meta.extraction_status, "type": meta.effective_type,
                "category": meta.document_category, "pii_types": meta.pii_detected,
                "engine": meta.ocr_engine, "pages": document.page_count,
                "ocr_pages": (meta.source_meta or {}).get("ocr_pages", 0)},
    )
    db.commit()
    return DocumentProcessResult(
        document=DocumentOut.model_validate(document),
        metadata=_metadata_out(meta),
        profile_candidates=[ProfileCandidateOut(**c) for c in kyc_service.profile_candidates(meta)],
        import_state=_import_state(db, user.id, document.id),
        raw_retained_for_retry=kyc_service.raw_available(document),
    )


# --------------------------------------------------------------------------- #
# Metadata / capabilities
# --------------------------------------------------------------------------- #
@router.get("/supported-formats", response_model=SupportedFormatsOut)
def supported_formats(_: User = Depends(get_current_user)) -> SupportedFormatsOut:
    """Everything the UI needs to describe what can be uploaded and what happens next."""
    available = extraction.available_extensions()
    caps = extraction.capabilities()
    configured = settings.allowed_extensions_set
    groups = [
        {**group, "extensions": [e for e in group["extensions"] if e in available and e in configured],
         "available": any(e in available and e in configured for e in group["extensions"])}
        for group in extraction.FORMAT_GROUPS
    ]
    notes = [
        "Text is read from the document itself — nothing is generated or guessed.",
        "Sensitive identifiers (name, PAN, Aadhaar, account, policy, reference ids) are masked in the UI.",
        "The raw upload is purged after processing; only masked metadata is kept.",
    ]
    if not caps["ocr_available"]:
        notes.append(
            "Scanned images and scanned PDFs need the Tesseract OCR engine, which is not installed here — "
            "those files are marked 'needs manual review' instead of being given invented text."
        )
    if not caps["xls_supported"]:
        notes.append("Legacy .xls is not supported here — save it as .xlsx and upload again.")
    return SupportedFormatsOut(
        extensions=sorted(e for e in configured if e in available),
        max_upload_mb=settings.MAX_UPLOAD_MB,
        groups=groups,
        purposes=document_purpose.as_options(),
        document_types=[{"value": key, "label": label} for key, label in _DOC_TYPES],
        ocr_available=caps["ocr_available"],
        scanned_pdf_ocr=caps["scanned_pdf_ocr"],
        notes=notes,
        retention_hours=settings.UPLOAD_RETENTION_HOURS,
    )


@router.get("", response_model=List[DocumentOut])
def list_documents(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The user's documents. Expired uploads are purged as a side effect."""
    kyc_service.purge_expired(db, user.id)
    db.commit()
    return list(
        db.execute(
            select(Document)
            .where(Document.user_id == user.id, Document.status != "deleted")
            .order_by(Document.created_at.desc())
        ).scalars().all()
    )


# --------------------------------------------------------------------------- #
# Upload / process
# --------------------------------------------------------------------------- #
@router.post("/upload", response_model=DocumentOut, status_code=201)
def upload_document(
    file: UploadFile = File(...),
    doc_type: str = Form("auto"),
    purpose: str = Form("kyc_verification"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if doc_type not in _KNOWN_DOC_TYPES:
        raise HTTPException(422, f"Unknown document type '{doc_type}'. Use 'auto' to auto-detect.")
    if document_purpose.normalize_purpose(purpose) is None:
        raise HTTPException(
            422,
            f"Unknown purpose '{purpose}'. Choose one of: "
            f"{', '.join(o['value'] for o in document_purpose.as_options())}.",
        )
    content = file.file.read()
    container = _validate_upload(content, file.filename or "upload")

    document = Document(
        user_id=user.id,
        filename=os.path.basename(file.filename or "upload")[:255],
        doc_type=doc_type,
        purpose=document_purpose.normalize_purpose(purpose),
        content_type=None,           # never trust the client-supplied MIME type
        size_bytes=len(content),
        status="uploaded",
        raw_purged=False,
    )
    db.add(document)
    db.flush()  # obtain id
    try:
        kyc_service.store_raw(document, content)
    except OSError as exc:
        db.rollback()
        logger.warning("Could not store upload: %s", type(exc).__name__)
        raise HTTPException(500, "The upload could not be stored. Please try again.")
    db.commit()
    db.refresh(document)
    audit_service.log_action(
        db, user_id=user.id, action="document.upload",
        detail={"doc_type": doc_type, "purpose": document.purpose, "container": container,
                "size_bytes": len(content)},
    )
    db.commit()
    return document


@router.post("/{document_id}/process", response_model=DocumentProcessResult)
def process_document(
    document_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Extract the real content, mask sensitive values, then purge the raw file."""
    document = _get_owned(db, user_id=user.id, document_id=document_id)
    _require_consent(db, user.id, "document_processing")
    kyc_service.purge_expired(db, user.id)

    meta = kyc_service.process_document(db, document)
    return _process_payload(db, user, document, meta)


@router.post("/{document_id}/reclassify", response_model=DocumentProcessResult)
def reclassify_document(
    document_id: int,
    payload: ReclassifyIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Re-extract fields against a corrected document type (no re-upload needed)."""
    if payload.doc_type not in _KNOWN_DOC_TYPES:
        raise HTTPException(422, f"Unknown document type '{payload.doc_type}'.")
    document = _get_owned(db, user_id=user.id, document_id=document_id)
    _require_consent(db, user.id, "document_processing")
    try:
        meta = kyc_service.reclassify(db, document, payload.doc_type)
    except LookupError as exc:
        raise HTTPException(409, str(exc))
    audit_service.log_action(db, user_id=user.id, action="document.reclassify",
                             detail={"doc_type": payload.doc_type})
    return _process_payload(db, user, document, meta)


@router.post("/{document_id}/confirm", response_model=DocumentOut)
def confirm_document(
    document_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Confirm the extracted metadata, which ends the type-correction window."""
    document = _get_owned(db, user_id=user.id, document_id=document_id)
    document.status = "confirmed"
    kyc_service.release_retained(kyc_service.get_metadata(db, document.id))
    db.commit()
    db.refresh(document)
    audit_service.log_action(db, user_id=user.id, action="document.confirm")
    db.commit()
    return document


@router.get("/{document_id}/metadata", response_model=DocumentMetadataOut)
def get_metadata(
    document_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    document = _get_owned(db, user_id=user.id, document_id=document_id)
    meta = kyc_service.get_metadata(db, document.id)
    if meta is None:
        raise HTTPException(404, "Document has not been processed yet.")
    return _metadata_out(meta)


@router.get("/{document_id}", response_model=DocumentDetailOut)
def get_document(
    document_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """One document with its masked metadata, import ledger and profile candidates."""
    document = _get_owned(db, user_id=user.id, document_id=document_id)
    meta = kyc_service.get_metadata(db, document.id)
    return DocumentDetailOut(
        document=DocumentOut.model_validate(document),
        metadata=_metadata_out(meta),
        imports=[ImportOut(**row) for row in reconciliation_service.import_history(db, user.id, document.id)],
        profile_candidates=[ProfileCandidateOut(**c) for c in kyc_service.profile_candidates(meta)],
        raw_available=kyc_service.raw_available(document),
    )


# --------------------------------------------------------------------------- #
# Reconciliation
# --------------------------------------------------------------------------- #
@router.get("/{document_id}/reconcile/preview", response_model=ReconcilePreviewOut)
def reconcile_preview(
    document_id: int,
    target_id: Optional[int] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Preview the financial effect of a document (duplicate check; no changes)."""
    document = _get_owned(db, user_id=user.id, document_id=document_id)
    _require_consent(db, user.id, "document_processing")
    return reconciliation_service.preview_import(db, user.id, document, target_id=target_id)


@router.post("/{document_id}/reconcile/apply")
def reconcile_apply(
    document_id: int,
    payload: ReconcileApplyIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Idempotently apply a document's financial effect. Enforced in the backend."""
    document = _get_owned(db, user_id=user.id, document_id=document_id)
    _require_consent(db, user.id, "document_processing")
    _require_consent(db, user.id, "financial_analysis")
    return reconciliation_service.apply_import(
        db, user.id, document, module=payload.module, confirm=payload.confirm,
        target_id=payload.target_id, link_existing=payload.link_existing,
    )


@router.get("/{document_id}/imports", response_model=List[ImportOut])
def document_imports(
    document_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Source, time, status and result of every import attempted for this document."""
    document = _get_owned(db, user_id=user.id, document_id=document_id)
    return [ImportOut(**row) for row in reconciliation_service.import_history(db, user.id, document.id)]


# --------------------------------------------------------------------------- #
# Profile updates evidenced by a document (always user-confirmed)
# --------------------------------------------------------------------------- #
@router.get("/{document_id}/profile-candidates", response_model=List[ProfileCandidateOut])
def profile_candidates(
    document_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    document = _get_owned(db, user_id=user.id, document_id=document_id)
    return [ProfileCandidateOut(**c) for c in kyc_service.profile_candidates(kyc_service.get_metadata(db, document.id))]


@router.post("/{document_id}/profile-update", response_model=ProfileUpdateResultOut)
def apply_profile_update(
    document_id: int,
    payload: ProfileUpdateFromDocumentIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Apply the profile attributes the user explicitly confirmed for this document.

    A document never overwrites the profile on its own: only the fields the user
    sends here are applied, and each is recorded as document-sourced so an
    uncertain extraction can never silently replace a user-confirmed value.
    """
    document = _get_owned(db, user_id=user.id, document_id=document_id)
    _require_consent(db, user.id, "document_processing")
    meta = kyc_service.get_metadata(db, document.id)
    result = profile_service.apply_document_attributes(db, user.id, document, meta, payload.fields)
    audit_service.log_action(db, user_id=user.id, action="profile.update_from_document",
                             detail={"document_id": document.id, "fields": sorted(result["applied"])})
    db.commit()
    return ProfileUpdateResultOut(**result)


# --------------------------------------------------------------------------- #
# Retention / deletion
# --------------------------------------------------------------------------- #
@router.post("/purge-expired", response_model=PurgeResultOut)
def purge_expired(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> PurgeResultOut:
    """Manually purge raw uploads and retained text past their retention window."""
    count = kyc_service.purge_expired(db, user.id)
    db.commit()
    return PurgeResultOut(purged=count, message=f"Purged {count} retained item(s).")


@router.delete("/{document_id}", status_code=204)
def delete_document(
    document_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    document = db.get(Document, document_id)
    if document is None or document.user_id != user.id:
        raise HTTPException(404, "Document not found.")
    # Remove any residual raw file, then the masked metadata (and its retained text).
    kyc_service.purge_raw(document)
    meta = kyc_service.get_metadata(db, document.id)
    if meta is not None:
        db.delete(meta)
    document.status = "deleted"
    document.raw_purged = True
    document.raw_expires_at = None
    db.commit()
    audit_service.log_action(db, user_id=user.id, action="document.delete",
                             detail={"document_id": document.id})
    db.commit()
