"""Orchestration package.

Coordinates the specialised agents. Uses LangGraph when installed for an
explicit agent graph; otherwise falls back to a deterministic sequential
runner. Both paths honour the same agent contract and produce the same
aggregated response — so the system works with or without LangGraph.
"""
