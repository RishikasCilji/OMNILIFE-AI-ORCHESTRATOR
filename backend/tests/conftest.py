"""Shared pytest fixtures.

A throwaway SQLite database is configured via environment variables *before*
any application module is imported, so the whole suite runs in isolation and
never touches the developer's real ``omnilife.db``. No API keys, no network,
no external services — the app's built-in fallbacks (keyword RAG, rule-based
LLM, sequential orchestrator) keep everything deterministic.
"""
from __future__ import annotations

import os
import shutil
import tempfile
import uuid

# --------------------------------------------------------------------------- #
# Configure the environment BEFORE importing the app (settings are cached).
# --------------------------------------------------------------------------- #
_TMP_DIR = tempfile.mkdtemp(prefix="omnilife_tests_")
_DB_PATH = os.path.join(_TMP_DIR, "test.db")

os.environ["DATABASE_URL"] = "sqlite:///" + _DB_PATH.replace("\\", "/")
os.environ.setdefault("JWT_SECRET", "test-secret-not-for-production-0123456789")
os.environ["LLM_PROVIDER"] = "none"
os.environ["VECTOR_BACKEND"] = "keyword"
os.environ["APP_ENV"] = "test"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import SessionLocal, engine, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models.user import User  # noqa: E402
from app.security.auth import hash_password  # noqa: E402

DEMO_PASSWORD = "Passw0rd!"


def unique_email(prefix: str = "user") -> str:
    """A fresh, collision-free email (the test DB persists across a session)."""
    return f"{prefix}-{uuid.uuid4().hex[:10]}@test.local"


@pytest.fixture(scope="session", autouse=True)
def _prepare_database():
    """Create the schema and load the scheme knowledge base once per session."""
    init_db()
    from app.rag.ingestion import ingest_schemes
    from scripts.ingest_knowledge_base import load_schemes

    with SessionLocal() as db:
        load_schemes(db)          # populate the Scheme table (synthetic KB)
        ingest_schemes(db)        # no-op for the keyword backend
    yield
    engine.dispose()
    shutil.rmtree(_TMP_DIR, ignore_errors=True)


@pytest.fixture()
def client() -> TestClient:
    """A TestClient bound to the isolated test database.

    Used without the context-manager form on purpose: the session fixture
    already created the schema and loaded schemes, so we skip the startup
    hook and keep each test fast.
    """
    return TestClient(app)


@pytest.fixture()
def db_session():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture()
def make_user(db_session):
    """Factory that inserts a user with an arbitrary role directly in the DB."""

    def _make(role: str = "user", password: str = DEMO_PASSWORD,
              full_name: str = "Test User", email: str | None = None):
        user = User(
            email=email or unique_email(role),
            password_hash=hash_password(password),
            full_name=full_name,
            role=role,
        )
        db_session.add(user)
        db_session.commit()
        db_session.refresh(user)
        return user, password

    return _make


@pytest.fixture()
def auth_header(client):
    """Register a fresh normal user via the API and grant standard consents.

    The consent grants mirror what a real user does on first login, so the
    analysis endpoints (which are consent-gated) are reachable. Tests that need
    a consent-less user should register one directly (see the consent tests).
    """
    email = unique_email()
    resp = client.post(
        "/api/auth/register",
        json={"email": email, "password": DEMO_PASSWORD, "full_name": "API User"},
    )
    assert resp.status_code == 201, resp.text
    token = resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    for purpose in ("data_processing", "financial_analysis", "scheme_matching"):
        client.post("/api/consent", json={"purpose": purpose, "granted": True}, headers=headers)
    return headers, email
