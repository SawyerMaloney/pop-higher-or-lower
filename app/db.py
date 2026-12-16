import os
from collections.abc import Generator
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Local secrets/config (gitignored .env at the project root). Real
# environment variables take precedence (override=False).
load_dotenv(PROJECT_ROOT / ".env", override=False)

DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite:///{PROJECT_ROOT / 'app.db'}")

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(DATABASE_URL, connect_args=connect_args)


@event.listens_for(engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, connection_record):
    # SQLite ignores foreign keys unless asked, per connection.
    if DATABASE_URL.startswith("sqlite"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


SessionLocal = sessionmaker(
    autocommit=False, autoflush=False, bind=engine, expire_on_commit=False
)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency: one session per request, always closed."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _ensure_columns() -> None:
    """Add columns introduced after a table was first created.

    create_all never alters existing tables, so columns added to models
    later (e.g. countries.continent, scores.set_slug) are appended here.
    Nullable VARCHARs only; SQLite ADD COLUMN is metadata-only.
    """
    from sqlalchemy import inspect, text

    wanted = {
        "countries": {"continent": "VARCHAR(32)", "area_km2": "INTEGER"},
        "scores": {"set_slug": "VARCHAR(32)"},
    }
    insp = inspect(engine)
    with engine.begin() as conn:
        for table, cols in wanted.items():
            if not insp.has_table(table):
                continue
            existing = {c["name"] for c in insp.get_columns(table)}
            for col, typ in cols.items():
                if col not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {typ}"))


def init_db() -> None:
    """Create tables that don't exist yet (idempotent)."""
    from app import models  # noqa: F401  (registers tables on Base)

    Base.metadata.create_all(bind=engine)
    _ensure_columns()
