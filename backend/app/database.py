"""Database engine, session factory and declarative base.

Supports both SQLite (local demo) and PostgreSQL (Docker/production) through a
single ``DATABASE_URL``. Provides a FastAPI dependency ``get_db``.
"""
from typing import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker, Session

from app.config import settings


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


# SQLite needs a special connect arg for multi-threaded FastAPI usage.
_connect_args = (
    {"check_same_thread": False} if settings.is_sqlite else {}
)

engine = create_engine(
    settings.DATABASE_URL,
    connect_args=_connect_args,
    pool_pre_ping=True,
    echo=False,
)

SessionLocal = sessionmaker(
    autocommit=False, autoflush=False, bind=engine, class_=Session
)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency that yields a database session and always closes it."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _ensure_columns() -> None:
    """Lightweight in-place migration for existing databases.

    ``create_all`` creates missing *tables* but never alters existing ones. When
    the models gain new (nullable) columns — e.g. the structured-extraction,
    reconciliation and scheme-provenance fields — this adds them to an existing
    database via ``ALTER TABLE ADD COLUMN`` so it upgrades without losing data.
    Works on SQLite and PostgreSQL (every added column is nullable).
    """
    from sqlalchemy import inspect, text

    insp = inspect(engine)
    existing_tables = set(insp.get_table_names())
    with engine.begin() as conn:
        for table_name, table in Base.metadata.tables.items():
            if table_name not in existing_tables:
                continue  # a brand-new table — create_all already made it
            present = {c["name"] for c in insp.get_columns(table_name)}
            for col in table.columns:
                if col.name in present:
                    continue
                coltype = col.type.compile(dialect=engine.dialect)
                conn.execute(
                    text(f'ALTER TABLE "{table_name}" ADD COLUMN "{col.name}" {coltype}')
                )
                if col.index:
                    conn.execute(
                        text(
                            f'CREATE INDEX IF NOT EXISTS "ix_{table_name}_{col.name}" '
                            f'ON "{table_name}" ("{col.name}")'
                        )
                    )


def init_db() -> None:
    """Create all tables. Import models so they register with ``Base.metadata``."""
    from app import models  # noqa: F401  (side-effect import registers models)

    Base.metadata.create_all(bind=engine)
    _ensure_columns()
