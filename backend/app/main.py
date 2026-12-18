"""OMNILIFE AI Orchestrator — FastAPI application entry point.

SAFE EDUCATIONAL PROTOTYPE. No real bank accounts, trading, insurance
purchasing, or government databases are ever contacted. All data is synthetic
and all outputs are general information only — not financial, legal, tax,
investment, or insurance advice.
"""
from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api import (
    audit,
    auth,
    banking,
    consent,
    dashboard,
    documents,
    insurance,
    investment,
    loans,
    notifications,
    orchestrator,
    profile,
    recommendations,
    schemes,
)
from app.config import settings
from app.database import init_db
from app.utils.logging import get_logger

logger = get_logger(__name__)

DISCLAIMER = (
    "OMNILIFE is a safe educational prototype. It uses synthetic data and mock "
    "services only — no real bank accounts, trades, insurance purchases, or "
    "government systems are involved. All outputs are general information for "
    "demonstration and are NOT financial, legal, tax, investment, or insurance advice."
)

app = FastAPI(
    title=settings.APP_NAME,
    version=__version__,
    description=DISCLAIMER,
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---- Routers (all under the configured API prefix, e.g. /api) --------------
_ROUTERS = [
    auth.router,
    profile.router,
    consent.router,
    banking.router,
    loans.router,
    investment.router,
    insurance.router,
    schemes.router,
    documents.router,
    recommendations.router,
    notifications.router,
    audit.router,
    orchestrator.router,
    dashboard.router,
]
for _router in _ROUTERS:
    app.include_router(_router, prefix=settings.API_PREFIX)


@app.on_event("startup")
def _on_startup() -> None:
    logging.getLogger("passlib").setLevel(logging.ERROR)  # silence bcrypt version chatter
    init_db()
    logger.info("Database initialised (%s).", "sqlite" if settings.is_sqlite else "external")
    # Load/refresh the curated scheme knowledge base (idempotent upsert).
    try:
        from app.database import SessionLocal
        from app.rag.ingestion import ingest_schemes, load_schemes

        with SessionLocal() as db:
            loaded = load_schemes(db)
            report = ingest_schemes(db)
        logger.info("Scheme knowledge base: %s", loaded)
        logger.info("Scheme ingestion: %s", report)
    except Exception as exc:  # noqa: BLE001 - never block startup
        logger.warning("Scheme ingestion skipped (%s).", type(exc).__name__)
    logger.info("%s v%s ready. LLM=%s, RAG backend selected at first use.",
                settings.APP_NAME, __version__, settings.LLM_PROVIDER)


@app.get("/", tags=["meta"])
def root() -> dict:
    return {
        "app": settings.APP_NAME,
        "version": __version__,
        "status": "ok",
        "docs": "/docs",
        "api_prefix": settings.API_PREFIX,
        "disclaimer": DISCLAIMER,
    }


@app.get("/health", tags=["meta"])
def health() -> dict:
    return {"status": "healthy", "version": __version__}


@app.get(f"{settings.API_PREFIX}/disclaimer", tags=["meta"])
def disclaimer() -> dict:
    return {"disclaimer": DISCLAIMER}
