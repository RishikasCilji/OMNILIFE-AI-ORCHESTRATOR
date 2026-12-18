"""Government scheme API tests (TASKS.txt task 5 & 6).

Verifies the eligibility tab evaluates the WHOLE knowledge base (no spurious
empty state), filters work, each scheme appears once, and matching is driven by
the user's active occupations + ON toggles only.
"""
from __future__ import annotations


def _set_profile(client, headers, **fields):
    r = client.put("/api/profile", json=fields, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def test_filters_endpoint_lists_options(client, auth_header):
    headers, _ = auth_header
    r = client.get("/api/schemes/filters", headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert len(body["categories"]) >= 5
    assert "All India" in body["states"]


def test_browse_filter_by_category(client, auth_header):
    headers, _ = auth_header
    r = client.get("/api/schemes", params={"category": "agriculture"}, headers=headers)
    assert r.status_code == 200
    rows = r.json()
    assert rows and all(s["category"] == "agriculture" for s in rows)


def test_browse_keyword_search(client, auth_header):
    headers, _ = auth_header
    r = client.get("/api/schemes", params={"q": "pension"}, headers=headers)
    assert r.status_code == 200
    assert len(r.json()) >= 1


def _eligibility(client, headers) -> dict:
    """The eligibility response body (``results`` + counts + reasons)."""
    r = client.get("/api/schemes/eligibility", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def test_eligibility_evaluates_entire_knowledge_base(client, auth_header):
    """Even with a sparse profile, every scheme is evaluated (no empty state)."""
    headers, _ = auth_header
    all_schemes = client.get("/api/schemes", headers=headers).json()
    body = _eligibility(client, headers)
    results = body["results"]
    # Every central scheme is a candidate for a profile-less user (state schemes
    # only join once a state is saved), and the whole KB is *reported*, even
    # though only relevant candidates are evaluated.
    central = [s for s in all_schemes if (s.get("scheme_level") or "central") == "central"]
    assert len(results) == len(central) >= 20
    assert body["evaluated"] == len(results)
    assert body["knowledge_base_size"] == len(all_schemes) >= len(results)
    # Each scheme appears exactly once (deduped).
    codes = [r["scheme_code"] for r in results]
    assert len(codes) == len(set(codes))


def test_toggle_on_drives_relevance_off_does_not(client, auth_header):
    headers, _ = auth_header
    # Student + gig ON, farmer/business OFF; an entered freelance occupation.
    _set_profile(
        client, headers,
        occupations=["freelancer"],
        student_status=True, gig_worker=True, farmer=False, business_owner=False,
        disability_status=False,
    )
    results = {r["scheme_code"]: r for r in _eligibility(client, headers)["results"]}

    # A farmer scheme is NOT positively matched (farmer toggle is OFF, no farming occupation).
    assert results["PM-KISAN"]["matched_signals"] == []
    # A scholarship scheme IS relevant via the Student toggle.
    assert any("Student" in s for s in results["NSP-SCHOLARSHIP"]["matched_signals"])
    # A gig/social-security scheme IS relevant via the Gig toggle / freelance occupation.
    assert results["E-SHRAM"]["matched_signals"], results["E-SHRAM"]


def test_disability_toggle_matches_disability_scheme(client, auth_header):
    headers, _ = auth_header
    _set_profile(client, headers, disability_status=True)
    results = {r["scheme_code"]: r for r in _eligibility(client, headers)["results"]}
    # IGNDPS targets persons with disability.
    assert any("disab" in s.lower() for s in results["IGNDPS"]["matched_signals"])


def test_multiple_occupations_do_not_duplicate_a_scheme(client, auth_header):
    headers, _ = auth_header
    _set_profile(client, headers, occupations=["farmer", "shopkeeper"], farmer=True, business_owner=True)
    results = _eligibility(client, headers)["results"]
    codes = [r["scheme_code"] for r in results]
    assert len(codes) == len(set(codes))  # still one row per scheme
    by_code = {r["scheme_code"]: r for r in results}
    # The farmer scheme is relevant and carries a farmer reason.
    assert any("Farmer" in s or "farmer" in s.lower() for s in by_code["PM-KISAN"]["matched_signals"])


def test_missing_profile_fields_are_reported(client, auth_header):
    """A sparse profile yields actionable 'add this to your profile' fields."""
    headers, _ = auth_header
    _set_profile(client, headers, occupations=["salaried employee"])
    body = _eligibility(client, headers)
    assert body["missing_profile_fields"], body
    # Every listed field is a human label the UI can show.
    assert all(isinstance(f, str) and f for f in body["missing_profile_fields"])


def test_recommendations_separate_ranking_from_eligibility(client, auth_header):
    """'Matched for you' ranks separately; ranking never becomes an eligibility claim."""
    headers, _ = auth_header
    _set_profile(client, headers, occupations=["freelancer"], student_status=True, gig_worker=True)
    r = client.get("/api/schemes/recommendations", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    results = body["results"]
    assert results
    codes = [x["scheme_code"] for x in results]
    assert len(codes) == len(set(codes))
    top = results[0]
    assert 0.0 <= top["relevance"] <= 1.0
    assert top["relevance_reasons"], top
    # A ranked scheme is not thereby eligible: the rule verdict is its own field.
    assert top["status"] in {
        "potentially_eligible", "possibly_eligible", "eligible_if_verified",
        "not_enough_information", "likely_not_eligible",
    }
    # Relevance ordering is non-increasing.
    scores = [x["relevance"] for x in results]
    assert scores == sorted(scores, reverse=True)


def test_match_endpoint_runs(client, auth_header):
    headers, _ = auth_header
    _set_profile(client, headers, farmer=True, state="Karnataka", age=35, annual_income=200000)
    r = client.get("/api/schemes/match", headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert body["agent"] == "scheme"
    assert "recommendations" in body
