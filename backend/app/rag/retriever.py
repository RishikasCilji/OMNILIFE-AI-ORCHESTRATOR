"""Scheme retriever with ChromaDB and keyword backends.

The retriever returns *candidate* schemes ranked by relevance to the user's
query/profile. It does NOT decide eligibility — that is done deterministically
by the rules layer against structured fields (see ``scheme_agent``).
"""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models.scheme import Scheme
from app.rag import embeddings
from app.utils.logging import get_logger

logger = get_logger(__name__)

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = {
    "the", "a", "an", "for", "and", "or", "of", "to", "in", "is", "are", "on",
    "with", "my", "me", "i", "can", "do", "any", "get", "am", "what", "which",
    "scheme", "schemes", "government", "govt", "help", "benefit", "benefits",
}


def _tokenize(text: str) -> List[str]:
    return [t for t in _TOKEN_RE.findall((text or "").lower()) if t not in _STOPWORDS]


def scheme_document(scheme: Scheme) -> str:
    """Build the searchable text blob for a scheme (one definition, shared)."""
    from app.services.scheme_knowledge import searchable_text

    return searchable_text(scheme)


def _result(scheme: Scheme, score: float) -> Dict[str, object]:
    return {
        "scheme_code": scheme.scheme_code,
        "scheme_name": scheme.scheme_name,
        "category": scheme.category,
        "state": scheme.state,
        "score": round(float(score), 4),
        "snippet": (scheme.benefits or scheme.eligibility_text or "")[:240],
        "source": scheme.official_source or "curated knowledge base",
        "last_verified": scheme.last_verified.isoformat() if scheme.last_verified else None,
    }


class SchemeRetriever:
    """Retrieves candidate schemes using the best available backend."""

    def __init__(self) -> None:
        self.backend = self._select_backend()
        logger.info("SchemeRetriever backend: %s", self.backend)

    def _select_backend(self) -> str:
        pref = settings.VECTOR_BACKEND.lower().strip()
        if pref == "keyword":
            return "keyword"
        # chroma or auto -> try chroma
        try:
            import chromadb  # noqa: F401,WPS433

            if embeddings.get_embedder() is not None:
                return "chroma"
            if pref == "chroma":
                logger.info("Chroma requested but embeddings unavailable; using keyword.")
        except Exception:  # noqa: BLE001
            if pref == "chroma":
                logger.info("Chroma requested but not installed; using keyword.")
        return "keyword"

    # ---- keyword backend ---------------------------------------------------
    def _retrieve_keyword(
        self, db: Session, query: str, top_k: int, filters: Optional[dict]
    ) -> List[Dict[str, object]]:
        schemes = list(db.execute(select(Scheme)).scalars().all())
        q_tokens = set(_tokenize(query))
        scored: List[tuple] = []
        for scheme in schemes:
            if not _passes_filters(scheme, filters):
                continue
            doc_tokens = _tokenize(scheme_document(scheme))
            if not doc_tokens:
                continue
            doc_set = set(doc_tokens)
            overlap = q_tokens & doc_set
            if not overlap and q_tokens:
                continue
            # Score: overlap ratio + keyword-field boost.
            base = len(overlap) / (len(q_tokens) or 1)
            kw_tokens = set(_tokenize(scheme.keywords or ""))
            boost = 0.25 * len(q_tokens & kw_tokens)
            score = min(1.0, base + boost) if q_tokens else 0.5
            scored.append((score, scheme))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [_result(s, sc) for sc, s in scored[:top_k]]

    # ---- chroma backend ----------------------------------------------------
    def _retrieve_chroma(
        self, db: Session, query: str, top_k: int, filters: Optional[dict]
    ) -> List[Dict[str, object]]:
        try:
            collection = _get_chroma_collection()
            q_vec = embeddings.embed_texts([query])
            if not q_vec:
                raise RuntimeError("no embedding")
            res = collection.query(query_embeddings=q_vec, n_results=max(top_k * 2, top_k))
            codes = res.get("ids", [[]])[0]
            distances = res.get("distances", [[]])[0] or [0.0] * len(codes)
            out: List[Dict[str, object]] = []
            for code, dist in zip(codes, distances):
                scheme = db.execute(
                    select(Scheme).where(Scheme.scheme_code == code)
                ).scalar_one_or_none()
                if scheme is None or not _passes_filters(scheme, filters):
                    continue
                score = 1.0 / (1.0 + float(dist))  # distance -> similarity
                out.append(_result(scheme, score))
                if len(out) >= top_k:
                    break
            return out
        except Exception as exc:  # noqa: BLE001 - fall back to keyword
            logger.warning("Chroma retrieval failed (%s); using keyword.", type(exc).__name__)
            return self._retrieve_keyword(db, query, top_k, filters)

    # ---- public API --------------------------------------------------------
    def retrieve(
        self,
        db: Session,
        query: str,
        top_k: int = 5,
        filters: Optional[dict] = None,
    ) -> List[Dict[str, object]]:
        """Return up to ``top_k`` candidate schemes ranked by relevance."""
        if self.backend == "chroma":
            return self._retrieve_chroma(db, query, top_k, filters)
        return self._retrieve_keyword(db, query, top_k, filters)


def _passes_filters(scheme: Scheme, filters: Optional[dict]) -> bool:
    """Optional coarse pre-filtering (state / category)."""
    if not filters:
        return True
    state = filters.get("state")
    if state and scheme.state not in (state, "All India"):
        return False
    category = filters.get("category")
    if category and scheme.category and category.lower() != scheme.category.lower():
        return False
    return True


@lru_cache(maxsize=1)
def _get_chroma_collection():  # pragma: no cover - requires chroma installed
    import chromadb

    client = chromadb.PersistentClient(path=settings.VECTOR_DB_PATH)
    return client.get_or_create_collection("schemes")


# Shared singleton
scheme_retriever = SchemeRetriever()
