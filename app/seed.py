"""Seed the countries table from countries.json (idempotent).

Called on startup: if the table already has rows it does nothing, so the
DB stays the source of truth after first seeding (CRUD edits win). The
seeder owns its transaction and commits — it is a startup/script entry
point, not a DAO function.
"""

import json
from pathlib import Path

from sqlalchemy.orm import Session

from app import dao

PROJECT_ROOT = Path(__file__).resolve().parent.parent
COUNTRIES_JSON = PROJECT_ROOT / "countries.json"


def seed_countries_if_empty(db: Session) -> int:
    """Insert all countries from countries.json if the table is empty.

    Returns the number of rows inserted (0 if already seeded).
    """
    if dao.count_countries(db) > 0:
        return 0

    data = json.loads(COUNTRIES_JSON.read_text(encoding="utf-8"))
    try:
        for name, values in data.items():
            dao.add_country(
                db,
                name=name,
                population=values["population"],
                flag_file_path=values["flag_file_path"],
                continent=values.get("continent"),
            )
        db.commit()
    except Exception:
        db.rollback()
        raise
    return len(data)


def backfill_continents(db: Session) -> int:
    """Fill/update country continents from countries.json (idempotent).

    Covers databases seeded before the continent column existed. Like
    the seeder, this startup entry point owns its transaction.
    """
    data = json.loads(COUNTRIES_JSON.read_text(encoding="utf-8"))
    updated = 0
    try:
        for country in dao.list_countries(db):
            want = data.get(country.name, {}).get("continent")
            if want and country.continent != want:
                country.continent = want
                updated += 1
        if updated:
            db.commit()
    except Exception:
        db.rollback()
        raise
    return updated
