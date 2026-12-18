"""Scheme matching: deterministic eligibility + rule-based relevance ranking.

Two deliberately separate concerns (TASKS.txt tasks 5 & 6):

**Eligibility** (:func:`evaluate`) checks a scheme's *own* structured criteria —
age, income, gender, state, social category, targeted occupation/beneficiary
group — against the user's saved profile. It never decides on retrieval score
and never uses an LLM. Every criterion lands in ``matched``, ``failed``,
``needs_user_info`` (a profile field the user can fill in) or
``requires_official_verification`` (a condition no profile can prove, e.g. "BPL
household"). Nothing is ever reported as a confident "you are eligible": a
scheme whose only positive signal is unverifiable conditions is a *potential*
match, not a confirmed one.

**Relevance** (:func:`relevance`) ranks the schemes a user might care about from
the occupations they entered and the toggles they switched ON. It is a stated,
transparent weighting — never presented as a probability of eligibility.
"""
from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Set, Tuple

from app.services import occupation_map, scheme_knowledge

# Four-bucket eligibility taxonomy (order = strength of the positive signal).
ELIGIBILITY_POTENTIAL = "potentially_eligible"        # meets the rules we can verify
ELIGIBILITY_POSSIBLE = "possibly_eligible"            # no failure, but some profile data is missing
ELIGIBILITY_CONDITIONAL = "eligible_if_verified"      # only unverifiable conditions remain
ELIGIBILITY_INSUFFICIENT = "not_enough_information"   # nothing could be confirmed either way
ELIGIBILITY_UNLIKELY = "likely_not_eligible"          # at least one hard criterion fails

STATUS_ORDER = {
    ELIGIBILITY_POTENTIAL: 0,
    ELIGIBILITY_POSSIBLE: 1,
    ELIGIBILITY_CONDITIONAL: 2,
    ELIGIBILITY_INSUFFICIENT: 3,
    ELIGIBILITY_UNLIKELY: 4,
}

# Profile fields the user can supply that a criterion may depend on.
_FIELD_LABELS = {
    "age": "age", "annual_income": "annual income", "gender": "gender", "state": "state",
    "occupations": "occupation(s)", "social_category": "social category",
    "occupation/target-group": "occupation(s)",
}

# Toggle → the beneficiary tag it proves, and the profile field the criterion reads.
OCCUPATION_FLAGS = (
    ("farmer", "farmer"),
    ("student_status", "student"),
    ("gig_worker", "gig_worker"),
    ("business_owner", "business_owner"),
    ("disability_status", "person_with_disability"),
)

_PROFILE_FIELD_FOR_TAG = {
    "farmer": "farmer", "student": "student_status", "gig_worker": "gig_worker",
    "business_owner": "business_owner", "person_with_disability": "disability_status",
}


# --------------------------------------------------------------------------- #
# Profile snapshot
# --------------------------------------------------------------------------- #
def profile_snapshot(profile) -> Dict[str, object]:
    """The saved profile as a flat dict, with an audit of which fields are filled."""
    occupations = [str(o) for o in (getattr(profile, "occupations", None) or []) if o]
    if not occupations and getattr(profile, "occupation", None):
        occupations = [profile.occupation]
    snapshot: Dict[str, object] = {
        "age": getattr(profile, "age", None),
        "gender": (getattr(profile, "gender", None) or "").lower() or None,
        "occupation": (getattr(profile, "occupation", None) or "").lower() or None,
        "occupations": [o.lower() for o in occupations],
        "employment_type": (getattr(profile, "employment_type", None) or "").lower() or None,
        "annual_income": getattr(profile, "annual_income", None),
        "state": getattr(profile, "state", None) or None,
        "social_category": (getattr(profile, "social_category", None) or "").lower() or None,
        "student_status": bool(getattr(profile, "student_status", False)),
        "farmer": bool(getattr(profile, "farmer", False)),
        "gig_worker": bool(getattr(profile, "gig_worker", False)),
        "business_owner": bool(getattr(profile, "business_owner", False)),
        "disability_status": bool(getattr(profile, "disability_status", False)),
    }
    snapshot["present_fields"] = [
        f for f in ("age", "gender", "state", "annual_income", "social_category")
        if snapshot.get(f) not in (None, "", 0)
    ] + (["occupations"] if occupations else [])
    snapshot["toggles"] = {
        field: snapshot.get(field) for field, _ in OCCUPATION_FLAGS
    }
    return snapshot


# --------------------------------------------------------------------------- #
# Eligibility
# --------------------------------------------------------------------------- #
def _social_categories(scheme) -> Set[str]:
    return {str(c).lower() for c in (getattr(scheme, "social_categories", None) or []) if c}


def _beneficiary_tags(scheme) -> Set[str]:
    return {str(t).lower() for t in (getattr(scheme, "beneficiary_groups", None) or []) if t}


def _occupation_hit(scheme, profile: Dict[str, object]) -> Optional[bool]:
    """True/False when the scheme targets a group we can check, else None.

    ``None`` means the scheme is open to everyone (``occupation`` = all/any or the
    target group carries no matching tag), so there is nothing to check.
    """
    tags = _beneficiary_tags(scheme)
    occ = (getattr(scheme, "occupation", None) or "").lower()
    if occ and occ not in ("all", "any"):
        for token in ("farmer", "student", "gig", "business", "disab"):
            if token in occ:
                tags.add({"disab": "person_with_disability", "gig": "gig_worker",
                          "business": "business_owner"}.get(token, token))
    checkable = tags & set(_PROFILE_FIELD_FOR_TAG)
    if not checkable:
        return None
    if any(profile.get(_PROFILE_FIELD_FOR_TAG[t]) for t in checkable):
        return True
    # An entered occupation can also satisfy an occupation-targeted scheme.
    if occ and occ not in ("all", "any"):
        entered = [str(o).lower() for o in (profile.get("occupations") or [])]
        single = profile.get("occupation")
        if single:
            entered.append(str(single))
        if any(o and (o in occ or occ in o) for o in entered):
            return True
    return False


def evaluate(scheme, profile: Dict[str, object]) -> Dict[str, object]:
    """Check one scheme's structured criteria against the saved profile."""
    matched: List[str] = []          # human-readable criteria that pass
    failed: List[str] = []
    needs_info: List[str] = []       # profile fields the user can fill in
    unverifiable: List[str] = list(getattr(scheme, "conditions_to_verify", None) or [])

    low_age, high_age = getattr(scheme, "minimum_age", None), getattr(scheme, "maximum_age", None)
    if low_age or high_age:
        age = profile.get("age")
        lo, hi = low_age or 0, high_age or 200
        if age is None:
            needs_info.append("age")
        elif lo <= age <= hi:
            matched.append(f"age {age} within {lo}-{hi}")
        else:
            failed.append(f"age must be {lo}-{hi} (yours: {age})")

    if getattr(scheme, "income_limit", None):
        income = profile.get("annual_income")
        basis = (getattr(scheme, "income_limit_basis", None) or "annual_family").replace("_", " ")
        limit_text = f"₹{scheme.income_limit:,.0f} {basis}"
        if income is None:
            needs_info.append("annual_income")
        elif income <= scheme.income_limit:
            matched.append(f"annual income within {limit_text}")
        else:
            failed.append(f"income limit is {limit_text} (yours: ₹{income:,.0f})")

    gender_req = (getattr(scheme, "gender_requirement", None) or "all").lower()
    if gender_req not in ("all", "any", ""):
        gender = profile.get("gender")
        if gender is None:
            needs_info.append("gender")
        elif gender == gender_req or (gender_req == "female" and gender == "other"):
            matched.append(f"gender: {scheme.gender_requirement}")
        else:
            failed.append(f"scheme is for {scheme.gender_requirement} applicants")

    state_req = getattr(scheme, "state", None)
    if state_req and state_req != "All India":
        state = profile.get("state")
        if state is None:
            needs_info.append("state")
        elif state == state_req:
            matched.append(f"state: {state_req}")
        else:
            failed.append(f"scheme applies to {state_req}")

    cats = _social_categories(scheme)
    if cats:
        user_cat = profile.get("social_category")
        if not user_cat:
            needs_info.append("social_category")
        elif user_cat in cats:
            matched.append(f"social category: {user_cat.upper()}")
        else:
            failed.append(f"scheme is for {'/'.join(sorted(c.upper() for c in cats))} applicants")

    occ_hit = _occupation_hit(scheme, profile)
    if occ_hit is True:
        matched.append(f"target group: {getattr(scheme, 'target_group', None) or getattr(scheme, 'occupation', '')}")
    elif occ_hit is False:
        # Unconfirmed, not failed: the user may still belong to the target group.
        needs_info.append("occupation/target-group")
        needs_info.extend(sorted(_beneficiary_tags(scheme) & set(_PROFILE_FIELD_FOR_TAG))[:1])

    status = classify(matched, failed, needs_info, unverifiable)
    return {
        "eligible": not failed,
        "status": status,
        "matched": matched,
        "failed": failed,
        "unmet": failed,                  # legacy key kept for API/UI compatibility
        "needs_info": sorted(set(needs_info)),
        "unknown": sorted(set(needs_info)),  # legacy key kept for API/UI compatibility
        "unverifiable": unverifiable,
    }


def classify(matched: List[str], failed: List[str], needs_info: List[str],
             unverifiable: List[str]) -> str:
    """Map criterion outcomes onto the five-bucket taxonomy (pure function)."""
    if failed:
        return ELIGIBILITY_UNLIKELY
    if needs_info:
        # Something this user could supply is missing — ask rather than guess.
        return ELIGIBILITY_POSSIBLE if matched else ELIGIBILITY_INSUFFICIENT
    if matched:
        return ELIGIBILITY_CONDITIONAL if unverifiable else ELIGIBILITY_POTENTIAL
    # Nothing failed and nothing could be checked: open scheme, or unverifiable-only.
    if unverifiable:
        return ELIGIBILITY_CONDITIONAL
    return ELIGIBILITY_POTENTIAL


def missing_profile_fields(results: Iterable[dict]) -> List[str]:
    """Profile fields, human-labelled, that would resolve open questions."""
    fields: Set[str] = set()
    for r in results:
        if r.get("status") in (ELIGIBILITY_POSSIBLE, ELIGIBILITY_INSUFFICIENT):
            fields |= set(r.get("needs_info") or [])
    return sorted({_FIELD_LABELS.get(f, f) for f in fields})


def resolve_needs_info(field: str) -> Optional[str]:
    """Map a needs-info token back to the profile field the user must edit."""
    for key, label in _FIELD_LABELS.items():
        if field == label or field == key:
            return key
        if field in ("farmer", "student", "gig_worker", "business_owner", "person_with_disability"):
            return _PROFILE_FIELD_FOR_TAG.get(field, field)
    return field


# --------------------------------------------------------------------------- #
# Relevance (ranked separately from eligibility)
# --------------------------------------------------------------------------- #
def relevance(scheme, profile: Dict[str, object], retrieval_score: float = 0.0) -> Dict[str, object]:
    """Ranking signals for a scheme, with the reasons that produced them.

    Never a probability of eligibility — a transparent sum of stated weights.
    """
    reasons: List[str] = []
    categories = occupation_map.relevant_categories(profile)
    targets = occupation_map.relevant_targets(profile)
    score = 0.0

    if scheme.category and scheme.category in categories:
        score += 0.50
        reasons.append(f"matches your profile category '{scheme.category.replace('_', ' ')}'")
    tag_hits = sorted(_beneficiary_tags(scheme) & targets)
    if tag_hits:
        score += 0.25
        reasons.append("targets " + ", ".join(t.replace("_", " ") for t in tag_hits))

    sig_reasons = occupation_map.match_reasons(scheme.category, scheme.occupation or "", profile)
    for label in sig_reasons:
        if label not in reasons:
            reasons.append(label)

    present, total = len(profile.get("present_fields") or []), 7
    score += 0.15 * min(1.0, present / total)
    if retrieval_score:
        score += 0.10 * max(0.0, min(1.0, float(retrieval_score)))
    return {"score": round(min(1.0, score), 3), "reasons": reasons, "category_hits": sorted(categories & {scheme.category})}


# --------------------------------------------------------------------------- #
# Candidate selection + deduplication
# --------------------------------------------------------------------------- #
def candidate_schemes(db, profile: Dict[str, object], limit: Optional[int] = None) -> List:
    """Every scheme that can apply to the user: all central schemes plus state schemes.

    Central (All India) schemes are always evaluated, so the Eligibility tab can
    show what matches, what needs more information and what does not. State
    schemes join for the user's own state; with no state saved, only state
    schemes relevant to an active signal are surfaced (``evaluate`` then asks
    for the state). Scope is read from ``state``, not ``scheme_level``, so
    records without a level are not silently dropped. A scheme appears once.
    """
    categories = occupation_map.relevant_categories(profile)
    targets = occupation_map.relevant_targets(profile)
    state = profile.get("state")

    chosen: Dict[str, object] = {}
    for scheme in scheme_knowledge.all_schemes(db):
        scope = scheme.state or "All India"
        if scope == "All India":
            chosen[scheme.scheme_code] = scheme
        elif state:
            if scope == state:
                chosen[scheme.scheme_code] = scheme
        elif scheme.category in categories or (_beneficiary_tags(scheme) & targets):
            chosen[scheme.scheme_code] = scheme

    results = sorted(chosen.values(), key=lambda s: (s.category, s.scheme_name))
    return results[:limit] if limit else results


def ranked_candidates(db, profile: Dict[str, object], retrieval_scores: Optional[Dict[str, float]] = None,
                      limit: Optional[int] = None) -> List[Tuple[object, dict]]:
    """Candidate schemes with their relevance detail, strongest relevance first."""
    scores = retrieval_scores or {}
    rows = [
        (scheme, relevance(scheme, profile, scores.get(scheme.scheme_code, 0.0)))
        for scheme in candidate_schemes(db, profile)
    ]
    rows.sort(key=lambda pair: (-pair[1]["score"], pair[0].scheme_name))
    return rows[:limit] if limit else rows
