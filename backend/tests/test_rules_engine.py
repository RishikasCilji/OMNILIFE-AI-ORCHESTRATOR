"""Rule engine: deterministic, domain-scoped, and crash-proof."""
from app.rules.engine import RuleEngine


def _rule(rid, domain, condition, severity="info", weight=1.0):
    return {
        "id": rid,
        "domain": domain,
        "severity": severity,
        "weight": weight,
        "message": f"message for {rid}",
        "action": f"action for {rid}",
        "condition": condition,
    }


def test_evaluate_triggers_matching_rules():
    engine = RuleEngine([_rule("r1", "banking", lambda c: c.get("x", 0) > 5)])
    triggered = engine.evaluate({"x": 10})
    assert len(triggered) == 1 and triggered[0]["rule_id"] == "r1"
    assert engine.evaluate({"x": 1}) == []


def test_evaluate_filters_by_domain():
    engine = RuleEngine([
        _rule("b", "banking", lambda c: True),
        _rule("l", "lending", lambda c: True),
    ])
    got = engine.evaluate({}, domain="lending")
    assert [t["rule_id"] for t in got] == ["l"]


def test_a_failing_rule_never_crashes_the_workflow():
    def boom(_context):
        raise ValueError("rule blew up")

    engine = RuleEngine([
        _rule("bad", "banking", boom),
        _rule("good", "banking", lambda c: True),
    ])
    triggered = engine.evaluate({})
    # The exploding rule is skipped; the good one still fires.
    assert [t["rule_id"] for t in triggered] == ["good"]


def test_rule_match_strength():
    engine = RuleEngine([])
    assert engine.rule_match_strength([], "banking") == 0.75  # neutral, no hits
    strength = engine.rule_match_strength(
        [{"domain": "banking"}, {"domain": "banking"}], "banking"
    )
    assert 0.75 <= strength <= 1.0


def test_triggered_rule_exposes_full_metadata():
    engine = RuleEngine([_rule("r1", "lending", lambda c: True, severity="warning")])
    t = engine.evaluate({})[0]
    assert set(t) >= {"rule_id", "domain", "severity", "weight", "message", "action"}
    assert t["severity"] == "warning"
