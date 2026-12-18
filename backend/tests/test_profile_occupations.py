"""Multiple-occupations + independent-toggles profile tests (TASKS.txt task 6)."""
from __future__ import annotations


def test_multiple_occupations_persist_and_sync_primary(client, auth_header):
    headers, _ = auth_header
    saved = client.put(
        "/api/profile",
        json={"occupations": ["Student", "Freelancer"]},
        headers=headers,
    ).json()
    assert saved["occupations"] == ["Student", "Freelancer"]
    assert saved["occupation"] == "Student"  # legacy field tracks the first

    # Persists across a fresh read.
    fetched = client.get("/api/profile", headers=headers).json()
    assert fetched["occupations"] == ["Student", "Freelancer"]


def test_occupations_are_normalized_and_deduped(client, auth_header):
    headers, _ = auth_header
    saved = client.put(
        "/api/profile",
        json={"occupations": ["Farmer", "  farmer ", "FARMER", "Shopkeeper", ""]},
        headers=headers,
    ).json()
    # Case-insensitive de-duplication; blanks dropped; first spelling kept.
    assert saved["occupations"] == ["Farmer", "Shopkeeper"]


def test_toggles_are_independent(client, auth_header):
    headers, _ = auth_header
    saved = client.put(
        "/api/profile",
        json={
            "student_status": True, "gig_worker": True,
            "farmer": False, "business_owner": False, "disability_status": True,
        },
        headers=headers,
    ).json()
    assert saved["student_status"] is True
    assert saved["gig_worker"] is True
    assert saved["disability_status"] is True
    assert saved["farmer"] is False
    assert saved["business_owner"] is False


def test_legacy_single_occupation_populates_list(client, auth_header):
    headers, _ = auth_header
    saved = client.put("/api/profile", json={"occupation": "teacher"}, headers=headers).json()
    assert saved["occupation"] == "teacher"
    assert "teacher" in (saved["occupations"] or [])


def test_profile_change_refreshes_eligibility(client, auth_header):
    """Saving a toggle changes the scheme relevance on the next evaluation."""
    headers, _ = auth_header
    client.put("/api/profile", json={"farmer": False}, headers=headers)
    before = {
        r["scheme_code"]: r
        for r in client.get("/api/schemes/eligibility", headers=headers).json()["results"]
    }
    assert before["PM-KISAN"]["matched_signals"] == []

    client.put("/api/profile", json={"farmer": True}, headers=headers)
    after = {
        r["scheme_code"]: r
        for r in client.get("/api/schemes/eligibility", headers=headers).json()["results"]
    }
    assert any("Farmer" in s for s in after["PM-KISAN"]["matched_signals"])
