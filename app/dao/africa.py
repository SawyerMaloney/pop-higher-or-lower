"""Africa game lookups: area-ranked countries and their hint cards.

Read-mostly; the one write (upsert_africa_hint) follows the DAO
flush-only policy — callers (the seeder) own the commit.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import AfricaHint, Country


def list_africa_countries_by_area(db: Session) -> list[Country]:
    """Countries with an area (the Africa game pool), largest first."""
    stmt = (
        select(Country)
        .where(Country.area_km2.is_not(None))
        .order_by(Country.area_km2.desc(), Country.name.asc())
    )
    return list(db.scalars(stmt))


def get_africa_hint(db: Session, country_id: int) -> AfricaHint | None:
    return db.get(AfricaHint, country_id)


def list_africa_hints(db: Session) -> list[AfricaHint]:
    """All hint cards (country eager-loaded), ordered by country area desc."""
    stmt = (
        select(AfricaHint)
        .join(Country, Country.id == AfricaHint.country_id)
        .options(selectinload(AfricaHint.country))
        .order_by(Country.area_km2.desc(), Country.name.asc())
    )
    return list(db.scalars(stmt))


def upsert_africa_hint(
    db: Session,
    country_id: int,
    *,
    region: str,
    geography: str,
    neighbors_a: list[str],
    neighbors_b: list[str],
    nearest: list[str] | None = None,
) -> AfricaHint:
    """Insert or update a hint card and flush (never commits)."""
    hint = db.get(AfricaHint, country_id)
    if hint is None:
        hint = AfricaHint(country_id=country_id)
        db.add(hint)
    hint.region = region
    hint.geography = geography
    hint.neighbors_a = list(neighbors_a)
    hint.neighbors_b = list(neighbors_b)
    hint.nearest = list(nearest) if nearest is not None else None
    db.flush()
    return hint
