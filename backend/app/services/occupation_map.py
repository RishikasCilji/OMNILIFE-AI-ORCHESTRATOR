"""Occupation / profile-category → scheme-matching map (maintainable, deterministic).

Translates the user's *explicitly provided* signals — the occupations they
entered and the toggles they switched ON — into the scheme categories and
target-groups those signals are relevant to, plus a human-readable reason.

Rules (TASKS.txt task 6):
  * Only ON toggles and entered occupations contribute positive matches.
  * An OFF toggle never qualifies the user and never overrides an ON toggle or
    an entered occupation.
  * These are *relevance* signals, not guarantees — the scheme's own age/income/
    state rules are still applied separately by ``evaluate_eligibility``.
"""
from __future__ import annotations

from typing import Dict, List, Set

# Toggle field name → (label, scheme categories, occupation target keywords).
# Categories must exist in the knowledge base (see data/knowledge_base/schemes.json).
TOGGLE_SIGNALS: Dict[str, dict] = {
    "student_status": {"label": "Student", "categories": {"scholarship", "employment"}, "targets": {"student"}},
    "farmer": {"label": "Farmer", "categories": {"agriculture"}, "targets": {"farmer"}},
    "gig_worker": {"label": "Gig / informal worker",
                   "categories": {"social_security", "pension", "insurance", "health", "welfare"},
                   "targets": {"gig_worker", "unorganised_worker"}},
    "business_owner": {"label": "Business owner", "categories": {"business_loan"}, "targets": {"business_owner"}},
    "disability_status": {"label": "Person with disability", "categories": {"disability"},
                          "targets": {"person_with_disability"}},
}

# Free-text occupation keyword groups → (categories, target keywords, reason label).
_OCCUPATION_KEYWORDS: List[tuple] = [
    (("student", "scholar", "college", "university", "school", "intern", "pupil"),
     {"scholarship", "employment"}, {"student"}, "student"),
    (("farmer", "agri", "cultivat", "crop", "dairy", "kisan", "horticult", "plantation", "livestock"),
     {"agriculture"}, {"farmer"}, "farmer"),
    (("freelanc", "gig", "delivery", "driver", "cab", "courier", "platform", "rider", "swiggy",
      "zomato", "uber", "ola", "salesman", "security guard", "housekeep", "domestic"),
     {"social_security", "pension", "insurance", "welfare"}, {"gig_worker", "unorganised_worker"},
     "gig/informal worker"),
    (("business", "shop", "entrepreneur", "self employ", "self-employ", "vendor",
      "trader", "owner", "startup", "artisan", "craft", "weaver", "merchant", "hawker", "contractor"),
     {"business_loan"}, {"business_owner"}, "business/self-employed"),
    (("retire", "pension", "senior", "pensioner"),
     {"pension", "savings"}, {"senior_citizen"}, "retiree"),
    (("labour", "labor", "worker", "daily wage", "construction", "mason", "informal", "helper",
      "tailor", "carpenter", "plumber", "electrician", "mechanic"),
     {"social_security", "pension", "employment"}, {"unorganised_worker"}, "informal worker"),
    (("teacher", "professor", "lecturer", "tutor", "nurse", "doctor", "engineer", "accountant",
      "clerk", "manager", "salaried", "employee", "government servant"),
     {"savings", "pension"}, set(), "salaried professional"),
    (("homemaker", "housewife", "household"),
     {"welfare", "savings", "health"}, {"women"}, "homemaker"),
]


def active_signals(profile: Dict[str, object]) -> List[dict]:
    """Return the user's active matching signals (ON toggles + entered occupations).

    Each signal is ``{label, categories, targets, source}`` where ``source`` is
    ``"toggle"`` or ``"occupation"``. OFF toggles contribute nothing, and never
    cancel an ON toggle or an entered occupation.
    """
    signals: List[dict] = []

    for field, spec in TOGGLE_SIGNALS.items():
        if profile.get(field):
            signals.append({
                "label": spec["label"], "categories": set(spec["categories"]),
                "targets": set(spec["targets"]), "source": "toggle",
            })

    for occ in _occupation_list(profile):
        matched = _classify_occupation(occ)
        if matched:
            categories, targets, label = matched
            signals.append({
                "label": f"Occupation: {occ}", "categories": set(categories),
                "targets": set(targets), "source": "occupation", "reason": label,
            })
    return signals


def _classify_occupation(occupation: str):
    low = occupation.lower()
    for keywords, categories, targets, label in _OCCUPATION_KEYWORDS:
        if any(k in low for k in keywords):
            return categories, targets, label
    return None


def _occupation_list(profile: Dict[str, object]) -> List[str]:
    occupations = profile.get("occupations")
    if isinstance(occupations, (list, tuple)) and occupations:
        return [str(o) for o in occupations if o]
    single = profile.get("occupation")
    return [str(single)] if single else []


def relevant_categories(profile: Dict[str, object]) -> Set[str]:
    """Union of scheme categories relevant to the user's active signals."""
    cats: Set[str] = set()
    for sig in active_signals(profile):
        cats |= sig["categories"]
    return cats


def relevant_targets(profile: Dict[str, object]) -> Set[str]:
    targets: Set[str] = set()
    for sig in active_signals(profile):
        targets |= sig["targets"]
    return targets


def match_reasons(scheme_category: str, scheme_occupation: str, profile: Dict[str, object]) -> List[str]:
    """Which of the user's active signals make this scheme relevant (deduped labels)."""
    category = (scheme_category or "").lower()
    occupation = (scheme_occupation or "").lower()
    reasons: List[str] = []
    for sig in active_signals(profile):
        cat_hit = category in {c.lower() for c in sig["categories"]}
        target_hit = any(t in occupation for t in sig["targets"]) if occupation not in ("", "all", "any") else False
        if cat_hit or target_hit:
            if sig["label"] not in reasons:
                reasons.append(sig["label"])
    return reasons
