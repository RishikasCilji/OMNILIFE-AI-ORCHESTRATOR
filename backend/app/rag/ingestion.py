"""Knowledge-base loader + vector-store ingestion.

``load_schemes`` upserts the curated JSON knowledge base (``data/knowledge_base/
schemes.json``) into the ``schemes`` table — idempotent by ``scheme_code``, so it
is safe to run on every startup and leaves user data untouched. The app calls it
during startup and the ``scripts/ingest_knowledge_base.py`` CLI wraps it, so a
fresh database always has schemes to evaluate.

``ingest_schemes`` embeds every scheme for the ``chroma`` backend; for the
``keyword`` backend it is a no-op (the retriever reads the DB directly), so it is
always safe to call.
"""
from __future__ import annotations

import json
import os
from datetime import date, datetime
from typing import Dict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.scheme import Scheme
from app.rag import embeddings
from app.rag.retriever import scheme_document, scheme_retriever
from app.utils.logging import get_logger

logger = get_logger(__name__)

KB_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "data", "knowledge_base", "schemes.json",
)

_DATE_FIELDS = ("last_verified", "last_reviewed")


def _parse_date(value):
    if not value:
        return None
    if isinstance(value, date):
        return value
    try:
        return datetime.strptime(str(value), "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


def load_schemes(db: Session, path: str = KB_PATH) -> Dict[str, int]:
    """Upsert the knowledge base from JSON. Unknown keys are ignored on purpose."""
    if not os.path.exists(path):
        logger.warning("Scheme knowledge base not found at %s.", path)
        return {"inserted": 0, "updated": 0, "total": 0, "skipped": 0}
    with open(path, "r", encoding="utf-8") as fh:
        payload = json.load(fh)

    columns = set(Scheme.__table__.columns.keys())
    inserted = updated = skipped = 0
    for raw in payload.get("schemes", []):
        data = {k: v for k, v in raw.items() if k in columns and k not in ("id",)}
        if not data.get("scheme_code"):
            skipped += 1
            continue
        for field in _DATE_FIELDS:
            if field in data:
                data[field] = _parse_date(data[field])
        existing = db.scalar(select(Scheme).where(Scheme.scheme_code == data["scheme_code"]))
        if existing is None:
            db.add(Scheme(**data))
            inserted += 1
        else:
            for key, value in data.items():
                setattr(existing, key, value)
            updated += 1
    db.commit()
    return {"inserted": inserted, "updated": updated, "total": inserted + updated, "skipped": skipped}


def ingest_schemes(db: Session) -> Dict[str, object]:
    """(Re)build the vector index from the Scheme table."""
    schemes = list(db.execute(select(Scheme)).scalars().all())
    if scheme_retriever.backend != "chroma":
        logger.info("Keyword backend active; no vector ingestion needed (%d schemes).", len(schemes))
        return {"backend": scheme_retriever.backend, "indexed": 0, "total": len(schemes)}

    try:  # pragma: no cover - requires chroma installed
        from app.rag.retriever import _get_chroma_collection

        collection = _get_chroma_collection()
        ids = [s.scheme_code for s in schemes]
        docs = [scheme_document(s) for s in schemes]
        vectors = embeddings.embed_texts(docs)
        metadatas = [
            {"scheme_name": s.scheme_name, "category": s.category or "", "state": s.state or ""}
            for s in schemes
        ]
        collection.upsert(ids=ids, documents=docs, embeddings=vectors, metadatas=metadatas)
        logger.info("Ingested %d schemes into Chroma.", len(ids))
        return {"backend": "chroma", "indexed": len(ids), "total": len(schemes)}
    except Exception as exc:  # noqa: BLE001
        logger.warning("Vector ingestion failed (%s); keyword retrieval still works.", type(exc).__name__)
        return {"backend": "keyword", "indexed": 0, "total": len(schemes), "error": type(exc).__name__}
