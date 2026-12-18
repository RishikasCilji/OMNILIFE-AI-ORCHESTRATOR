"""Service layer.

Services wrap external or cross-cutting concerns (LLM, OCR, market data,
audit, recommendations) behind small, testable interfaces. Every service that
touches an optional dependency degrades gracefully so the prototype runs with
the minimal ``requirements-core.txt`` install and no API keys.
"""
