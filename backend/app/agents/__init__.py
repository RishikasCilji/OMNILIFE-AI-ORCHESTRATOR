"""Agent framework.

Every specialised agent returns a standardised :class:`AgentResult` so the
orchestrator can compose them uniformly and the audit trail is consistent.
Agents follow the three-intelligence separation:

  * deterministic **tools** compute all numbers,
  * the **rule engine** decides what is noteworthy,
  * the **LLM** (optional) only rewords findings for humans.
"""
