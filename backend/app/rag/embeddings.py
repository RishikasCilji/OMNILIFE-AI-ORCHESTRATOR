"""Embedding helpers with a graceful fallback.

When ``sentence-transformers`` is installed, :func:`get_embedder` returns a
model whose ``.encode`` produces dense vectors for semantic search. When it is
not installed, embeddings are unavailable and callers fall back to keyword
retrieval — so the RAG pipeline still works with zero heavy dependencies.
"""
from __future__ import annotations

import math
from functools import lru_cache
from typing import List, Optional

from app.config import settings
from app.utils.logging import get_logger

logger = get_logger(__name__)


@lru_cache(maxsize=1)
def get_embedder() -> Optional[object]:
    """Return a sentence-transformer model, or ``None`` if unavailable."""
    try:
        from sentence_transformers import SentenceTransformer  # noqa: WPS433

        model = SentenceTransformer(settings.EMBEDDING_MODEL)
        logger.info("Loaded embedding model '%s'.", settings.EMBEDDING_MODEL)
        return model
    except Exception as exc:  # noqa: BLE001 - optional dependency
        logger.info("Embeddings unavailable (%s); keyword retrieval will be used.", type(exc).__name__)
        return None


def embed_texts(texts: List[str]) -> Optional[List[List[float]]]:
    """Embed a list of texts, or return ``None`` if no embedder is available."""
    model = get_embedder()
    if model is None:
        return None
    vectors = model.encode(list(texts), normalize_embeddings=True)
    return [list(map(float, v)) for v in vectors]


def cosine_similarity(a: List[float], b: List[float]) -> float:
    """Cosine similarity between two equal-length vectors."""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)
