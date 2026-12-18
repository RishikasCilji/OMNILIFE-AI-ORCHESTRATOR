"""One-shot database seeder for OMNILIFE.

Run:  python scripts/seed_database.py

Does everything needed to demo the system from a clean state:
  1. Creates all tables.
  2. Loads the government-scheme knowledge base + builds the vector index.
  3. Generates synthetic demo users, profiles and financial histories.

Safe to re-run — schemes are upserted and demo users are reset.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database import SessionLocal, init_db  # noqa: E402
from app.rag.ingestion import ingest_schemes  # noqa: E402
from scripts.generate_demo_data import DEMO_PASSWORD, generate  # noqa: E402
from scripts.ingest_knowledge_base import load_schemes  # noqa: E402


def main() -> None:
    print("=" * 64)
    print(" OMNILIFE — seeding database (safe educational prototype)")
    print("=" * 64)

    init_db()
    print("[1/3] Tables created.")

    with SessionLocal() as db:
        kb = load_schemes(db)
        idx = ingest_schemes(db)
        print(f"[2/3] Knowledge base: {kb} | vector index: {idx}")

        demo = generate(db)
        print(f"[3/3] Demo data: {demo}")

    print("-" * 64)
    print(f" Done. Shared demo password: {DEMO_PASSWORD}")
    print(" Accounts: demo@omnilife.ai (user), reviewer@omnilife.ai (reviewer),")
    print("           admin@omnilife.ai (admin)")
    print(" Start the API:  uvicorn app.main:app --reload")
    print("=" * 64)


if __name__ == "__main__":
    main()
