"""Privacy & security integration tests (spec sections 13, 14, 15, 27).

Covers the four privacy-by-design guarantees:
  * consent enforcement — no analysis without explicit, purpose-scoped consent;
  * right to erasure — deleting an account removes ALL of the user's data;
  * encryption-at-rest — stored KYC fields are masked *and* encrypted;
  * audit redaction — agent-run traces never retain raw PII.

Everything runs against the isolated test DB with the app's zero-key fallbacks.
"""
from __future__ import annotations

import uuid

from sqlalchemy import func, select

from app.models.audit import AgentRun
from app.models.consent import Consent
from app.models.document import DocumentMetadata
from app.models.financial import Loan
from app.models.user import User
from app.security.encryption import decrypt
from app.security.masking import mask_last_four, mask_name
from scripts.generate_sample_documents import SAMPLE_PAN

DEMO_PASSWORD = "Passw0rd!"


def _register_bare(client, prefix: str = "bare"):
    """Register a user WITHOUT granting any consent; return (headers, user_id)."""
    email = f"{prefix}-{uuid.uuid4().hex[:10]}@test.local"
    resp = client.post(
        "/api/auth/register",
        json={"email": email, "password": DEMO_PASSWORD, "full_name": "Bare User"},
    )
    assert resp.status_code == 201, resp.text
    token = resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    uid = resp.json()["user"]["id"]
    return headers, uid


def _grant(client, headers, purpose: str) -> None:
    r = client.post("/api/consent", json={"purpose": purpose, "granted": True}, headers=headers)
    assert r.status_code == 200, r.text


# --------------------------- consent enforcement --------------------------- #
def test_analysis_endpoints_require_consent(client):
    """A consent-less user is refused analysis; the umbrella grant unlocks it."""
    headers, _ = _register_bare(client)

    # No consent yet -> every analysis/processing endpoint is forbidden.
    assert client.post("/api/orchestrate", json={}, headers=headers).status_code == 403
    assert client.get("/api/banking/analyze", headers=headers).status_code == 403
    assert client.get("/api/loans/analyze", headers=headers).status_code == 403
    assert client.get("/api/investment/analyze", headers=headers).status_code == 403
    assert client.get("/api/insurance/analyze", headers=headers).status_code == 403
    assert client.get("/api/schemes/match", headers=headers).status_code == 403

    # The umbrella purpose satisfies every per-domain check.
    _grant(client, headers, "data_processing")
    assert client.post("/api/orchestrate", json={}, headers=headers).status_code == 200
    assert client.get("/api/banking/analyze", headers=headers).status_code == 200
    assert client.get("/api/schemes/match", headers=headers).status_code == 200


def test_consent_is_purpose_scoped(client):
    """A per-domain grant unlocks only that domain, not the umbrella purposes."""
    headers, _ = _register_bare(client)

    # Granting only financial_analysis unlocks banking analysis...
    _grant(client, headers, "financial_analysis")
    assert client.get("/api/banking/analyze", headers=headers).status_code == 200
    # ...but NOT the orchestrator (which requires data_processing) or scheme match.
    assert client.post("/api/orchestrate", json={}, headers=headers).status_code == 403
    assert client.get("/api/schemes/match", headers=headers).status_code == 403


def test_revoking_consent_re_locks_the_endpoint(client):
    """Consent is revocable and re-checked on every request."""
    headers, _ = _register_bare(client)
    _grant(client, headers, "financial_analysis")
    assert client.get("/api/banking/analyze", headers=headers).status_code == 200

    # Revoke -> immediately forbidden again.
    r = client.post(
        "/api/consent", json={"purpose": "financial_analysis", "granted": False}, headers=headers
    )
    assert r.status_code == 200, r.text
    assert client.get("/api/banking/analyze", headers=headers).status_code == 403


# ------------------------------ right to erasure --------------------------- #
def test_erase_account_removes_all_user_data(client, auth_header, db_session):
    headers, _ = auth_header
    uid = client.get("/api/auth/me", headers=headers).json()["id"]

    # Create data across several tables owned by this user.
    loan = client.post(
        "/api/loans",
        json={"loan_type": "personal", "principal": 200000,
              "interest_rate": 11.0, "tenure_months": 36},
        headers=headers,
    )
    assert loan.status_code == 201, loan.text
    quotes = client.get("/api/investment/quotes", headers=headers).json()
    client.post(
        "/api/investment/trade",
        json={"symbol": quotes[0]["symbol"], "side": "buy", "quantity": 1},
        headers=headers,
    )
    # Orchestrate -> writes agent_runs (user has data_processing via auth_header).
    assert client.post("/api/orchestrate", json={}, headers=headers).status_code == 200

    # Sanity: rows exist before erasure.
    assert db_session.scalar(select(func.count()).select_from(Loan).where(Loan.user_id == uid)) >= 1
    assert db_session.scalar(
        select(func.count()).select_from(AgentRun).where(AgentRun.user_id == uid)
    ) >= 1

    # Erase.
    resp = client.request("DELETE", "/api/profile", headers=headers)
    assert resp.status_code == 200, resp.text
    deleted = resp.json()["deleted"]
    assert deleted["users"] == 1
    assert deleted["loans"] >= 1
    assert deleted["consents"] >= 1
    assert deleted["agent_runs"] >= 1

    # The token no longer resolves to a user, and the account cannot log in.
    assert client.get("/api/auth/me", headers=headers).status_code == 401
    login = client.post(
        "/api/auth/login",
        json={"email": auth_header[1], "password": DEMO_PASSWORD},
    )
    assert login.status_code == 401

    # And nothing is left in the database for that user.
    db_session.rollback()  # end our read txn so we see the erasure's committed state
    assert db_session.get(User, uid) is None
    for model in (Loan, AgentRun, Consent):
        remaining = db_session.scalar(
            select(func.count()).select_from(model).where(model.user_id == uid)
        )
        assert remaining == 0, f"{model.__tablename__} rows survived erasure"


# ---------------------------- encryption at rest --------------------------- #
def test_document_fields_are_masked_and_encrypted_at_rest(client, auth_header, db_session):
    headers, _ = auth_header
    _grant(client, headers, "document_processing")

    # Upload a REAL (synthetic) PAN document — extraction reads its actual text.
    up = client.post(
        "/api/documents/upload",
        files={"file": ("pan.txt", SAMPLE_PAN.encode("utf-8"), "text/plain")},
        data={"doc_type": "pan", "purpose": "kyc"},
        headers=headers,
    )
    assert up.status_code == 201, up.text
    doc_id = up.json()["id"]

    proc = client.post(f"/api/documents/{doc_id}/process", headers=headers)
    assert proc.status_code == 200, proc.text
    meta = proc.json()["metadata"]
    masked = meta["extracted_fields"]

    # Fields come from THIS document's content, surfaced MASKED only.
    assert meta["extraction_status"] == "extracted"
    assert masked["name"] == mask_name("PRIYA MENON")
    assert masked["pan"] == mask_last_four("ABCPM1234K")
    # No raw PII in what the API returns.
    for raw in ("PRIYA", "MENON", "ABCPM1234K", "1992"):
        assert raw not in str(masked)

    # What is actually stored is Fernet ciphertext, not the masked plaintext.
    stored = db_session.scalar(
        select(DocumentMetadata).where(DocumentMetadata.document_id == doc_id)
    ).extracted_fields
    for key, masked_value in masked.items():
        token = stored[key]
        assert token != masked_value, f"{key} stored in plaintext"
        assert token.startswith("gAAAAA"), f"{key} is not a Fernet token"
        assert decrypt(token) == masked_value  # round-trips back to the masked value
    # The raw document PII never appears anywhere in the stored (masked) ciphertext.
    blob = " ".join(stored.values())
    for raw in ("PRIYA", "ABCPM1234K", "RAVI", "1992"):
        assert raw not in blob


# ------------------------------ audit redaction ---------------------------- #
def test_agent_run_input_summary_is_redacted(client, auth_header):
    headers, _ = auth_header
    query = (
        "My email is john@example.com, PAN ABCDE1234F and phone 9876543210 "
        "— can I afford a personal loan EMI?"
    )
    assert client.post("/api/orchestrate", json={"query": query}, headers=headers).status_code == 200

    runs = client.get("/api/audit/agent-runs", headers=headers).json()
    assert runs, "orchestration should have recorded at least one agent run"
    summaries = " ".join((r.get("input_summary") or "") for r in runs)
    # The stored trace echoes the query but with every raw PII value masked.
    for raw in ("john@example.com", "ABCDE1234F", "9876543210"):
        assert raw not in summaries, f"raw PII leaked into audit trail: {raw}"
