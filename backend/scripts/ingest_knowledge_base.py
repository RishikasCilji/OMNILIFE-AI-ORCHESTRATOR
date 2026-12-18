"""Load the government-scheme knowledge base (JSON) into the database.

Run:  python scripts/ingest_knowledge_base.py

Idempotent: existing schemes (by scheme_code) are updated, new ones inserted.
After loading it (re)builds the vector index (a no-op for the keyword backend).
"""
from __future__ import annotations

import json
import os
import sys
from datetime import date, datetime
from typing import Dict

# Make ``app`` importable when run as a plain script from the backend dir.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.database import SessionLocal, init_db  # noqa: E402
from app.models.scheme import Scheme  # noqa: E402
from app.rag.ingestion import ingest_schemes  # noqa: E402

_KB_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data",
    "knowledge_base",
    "schemes.json",
)

_DATE_FIELDS = {"last_verified"}


def _parse_date(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


def load_schemes(db: Session, path: str = _KB_PATH) -> Dict[str, int]:
    with open(path, "r", encoding="utf-8") as fh:
        payload = json.load(fh)
    schemes = payload.get("schemes", [])

    inserted = updated = 0
    for raw in schemes:
        data = dict(raw)
        for field in _DATE_FIELDS:
            data[field] = _parse_date(data.get(field))
        # Records without an explicit level take it from their scope.
        if not data.get("scheme_level"):
            data["scheme_level"] = "central" if data.get("state", "All India") == "All India" else "state"
        existing = db.scalar(
            select(Scheme).where(Scheme.scheme_code == data["scheme_code"])
        )
        if existing is None:
            db.add(Scheme(**data))
            inserted += 1
        else:
            for key, value in data.items():
                setattr(existing, key, value)
            updated += 1
    db.commit()
    return {"inserted": inserted, "updated": updated, "total": len(schemes)}


def main() -> None:
    init_db()
    with SessionLocal() as db:
        report = load_schemes(db)
        index_report = ingest_schemes(db)
    print(f"[knowledge-base] {report}")
    print(f"[vector-index]   {index_report}")


if __name__ == "__main__":
    main()
