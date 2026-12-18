"""RAG (Retrieval-Augmented Generation) package.

Provides trusted, curated knowledge retrieval over the government-scheme
knowledge base. RAG supplies *context* only — eligibility decisions are made
deterministically from structured fields, never invented by the LLM.

Backends (selected via ``VECTOR_BACKEND``):
  * ``chroma``  — ChromaDB + sentence-transformer embeddings (semantic search)
  * ``keyword`` — pure-Python keyword/overlap scoring over the DB (zero deps)
  * ``auto``    — use chroma if importable, else fall back to keyword
"""
