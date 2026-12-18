"""API integration tests through FastAPI's TestClient.

Exercises the real HTTP surface against the isolated test database: auth,
RBAC, the deterministic EMI endpoint, the dashboard aggregate, and the
multi-agent orchestrator entry point.
"""
import uuid

from app.tools.finance_tools import calculate_emi


def _email(prefix="api"):
    return f"{prefix}-{uuid.uuid4().hex[:10]}@test.local"


# ------------------------------ meta --------------------------------------- #
def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "healthy"


def test_root_carries_disclaimer(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "not" in r.json()["disclaimer"].lower()


def test_disclaimer_states_not_advice(client):
    r = client.get("/api/disclaimer")
    assert r.status_code == 200
    assert "advice" in r.json()["disclaimer"].lower()


# ------------------------------ auth --------------------------------------- #
def test_register_login_me_roundtrip(client):
    email = _email()
    reg = client.post("/api/auth/register",
                      json={"email": email, "password": "Passw0rd!", "full_name": "Jane Doe"})
    assert reg.status_code == 201, reg.text
    body = reg.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["email"] == email

    token = body["access_token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["role"] == "user"


def test_duplicate_registration_rejected(client):
    email = _email()
    payload = {"email": email, "password": "Passw0rd!", "full_name": "Dup"}
    assert client.post("/api/auth/register", json=payload).status_code == 201
    assert client.post("/api/auth/register", json=payload).status_code == 400


def test_login_with_wrong_password_is_401(client):
    email = _email()
    client.post("/api/auth/register",
                json={"email": email, "password": "Passw0rd!", "full_name": "X"})
    r = client.post("/api/auth/login", json={"email": email, "password": "nope"})
    assert r.status_code == 401


def test_me_requires_authentication(client):
    assert client.get("/api/auth/me").status_code == 401


# ------------------------------ RBAC --------------------------------------- #
def test_pending_review_enforces_role(client, auth_header, make_user):
    headers, _ = auth_header  # a normal user

    # unauthenticated -> 401
    assert client.get("/api/recommendations/pending-review").status_code == 401
    # normal user -> 403
    assert client.get("/api/recommendations/pending-review", headers=headers).status_code == 403

    # reviewer -> 200
    reviewer, pw = make_user(role="reviewer")
    login = client.post("/api/auth/login", json={"email": reviewer.email, "password": pw})
    assert login.status_code == 200
    rtoken = login.json()["access_token"]
    ok = client.get("/api/recommendations/pending-review",
                    headers={"Authorization": f"Bearer {rtoken}"})
    assert ok.status_code == 200
    assert isinstance(ok.json(), list)


# --------------------------- deterministic EMI ----------------------------- #
def test_emi_calculator_matches_pure_function(client, auth_header):
    headers, _ = auth_header
    payload = {"principal": 500000, "annual_rate": 10.5, "tenure_months": 60}
    r = client.post("/api/loans/emi-calculator", json=payload, headers=headers)
    assert r.status_code == 200
    body = r.json()
    # The API must return exactly what the deterministic tool computes.
    assert body["emi"] == calculate_emi(500000, 10.5, 60)
    assert body["total_payment"] > 500000
    assert body["total_interest"] > 0


# --------------------------- per-loan analysis ----------------------------- #
def test_loan_analysis_returns_amortization_and_options(client, auth_header):
    headers, _ = auth_header
    created = client.post(
        "/api/loans",
        json={"loan_type": "personal", "principal": 500000,
              "interest_rate": 10.5, "tenure_months": 60},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    loan_id = created.json()["id"]

    r = client.get(f"/api/loans/{loan_id}/analysis", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    for key in ("loan", "amortization", "repayment_options", "schedule", "disclaimer"):
        assert key in body
    # Amortization comes straight from the deterministic tool.
    assert body["amortization"]["emi"] == calculate_emi(500000, 10.5, 60)
    # What-if options: a base plan plus alternatives that each save interest.
    opts = body["repayment_options"]
    assert opts["base"]["payoff_months"] == 60
    assert len(opts["alternatives"]) >= 1
    assert all(a["interest_saved"] > 0 for a in opts["alternatives"])
    # A repayment schedule was generated at creation time.
    assert body["schedule"]["total_installments"] == 60
    assert body["schedule"]["remaining"] == 60


def test_loan_analysis_404_for_foreign_or_missing_loan(client, auth_header, make_user):
    headers, _ = auth_header

    # A loan that does not exist at all.
    assert client.get("/api/loans/999999/analysis", headers=headers).status_code == 404

    # A loan owned by a different user must not be visible.
    other, pw = make_user()
    login = client.post("/api/auth/login", json={"email": other.email, "password": pw})
    other_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    created = client.post(
        "/api/loans",
        json={"principal": 100000, "interest_rate": 9, "tenure_months": 24},
        headers=other_headers,
    )
    foreign_id = created.json()["id"]
    assert client.get(f"/api/loans/{foreign_id}/analysis", headers=headers).status_code == 404


# ------------------------------ dashboard ---------------------------------- #
def test_dashboard_aggregate_shape(client, auth_header):
    headers, _ = auth_header
    r = client.get("/api/dashboard", headers=headers)
    assert r.status_code == 200
    body = r.json()
    for key in ("banking", "recommendations", "notifications", "cashflow_series", "disclaimer"):
        assert key in body


# ------------------------- multi-agent orchestrator ------------------------ #
def test_orchestrate_routes_and_runs_agents(client, auth_header):
    headers, _ = auth_header
    r = client.post("/api/orchestrate",
                    json={"query": "Can I afford a personal loan EMI right now?"},
                    headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert "lending" in body["intents"]
    assert "lending" in body["agents"]
    assert body["disclaimer"]
    assert 0.0 <= body["overall_confidence"] <= 1.0


def test_orchestrate_empty_query_runs_full_sweep(client, auth_header):
    headers, _ = auth_header
    r = client.post("/api/orchestrate", json={}, headers=headers)
    assert r.status_code == 200
    # No query => all agents participate.
    assert len(r.json()["agents"]) >= 1


# ------------------------- investment trade history ------------------------ #
def test_trade_history_lists_paper_orders(client, auth_header):
    headers, _ = auth_header

    # A fresh portfolio has no trades yet.
    empty = client.get("/api/investment/trades", headers=headers)
    assert empty.status_code == 200
    assert empty.json() == []

    # Buy one unit of the first available demo instrument.
    quotes = client.get("/api/investment/quotes", headers=headers).json()
    symbol = quotes[0]["symbol"]
    placed = client.post(
        "/api/investment/trade",
        json={"symbol": symbol, "side": "buy", "quantity": 1},
        headers=headers,
    )
    assert placed.status_code == 201, placed.text

    # The history now reflects that order.
    hist = client.get("/api/investment/trades", headers=headers)
    assert hist.status_code == 200
    rows = hist.json()
    assert len(rows) == 1
    assert rows[0]["symbol"] == symbol
    assert rows[0]["side"] == "buy"
    assert rows[0]["quantity"] == 1
