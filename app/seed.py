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
AFRICA_HINTS_JSON = PROJECT_ROOT / "africa_hints.json"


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


def backfill_africa(db: Session) -> int:
    """Fill country areas and hint cards from africa_hints.json.

    Idempotent (upserts by country name); covers databases created
    before the Africa game columns/table existed. Returns the number
    of countries whose area or hint changed. Owns its transaction
    like the other seeders.
    """
    data = json.loads(AFRICA_HINTS_JSON.read_text(encoding="utf-8"))
    by_name = {c.name: c for c in dao.list_countries(db)}
    changed = 0
    try:
        for entry in data:
            country = by_name.get(entry["country"])
            if country is None:
                continue
            country_changed = country.area_km2 != entry["area_km2"]
            if country_changed:
                country.area_km2 = entry["area_km2"]
            hint = dao.get_africa_hint(db, country.id)
            want = (
                entry["region"],
                entry["geography"],
                list(entry["neighbors_a"]),
                list(entry["neighbors_b"]),
                list(entry["nearest"]) if entry.get("nearest") is not None else None,
            )
            have = (
                (hint.region, hint.geography, list(hint.neighbors_a), list(hint.neighbors_b), list(hint.nearest) if hint.nearest is not None else None)
                if hint is not None
                else None
            )
            if have != want:
                dao.upsert_africa_hint(
                    db,
                    country.id,
                    region=entry["region"],
                    geography=entry["geography"],
                    neighbors_a=entry["neighbors_a"],
                    neighbors_b=entry["neighbors_b"],
                    nearest=entry.get("nearest"),
                )
                hint_changed = True
            else:
                hint_changed = False
            if country_changed or hint_changed:
                changed += 1
        if changed:
            db.commit()
    except Exception:
        db.rollback()
        raise
    return changed
