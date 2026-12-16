"""Country lookups and random draws."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import Country, DailyAttempt, Event, Player, Score


# --- countries -----------------------------------------------------------

def count_countries(db: Session) -> int:
    return db.scalars(select(func.count()).select_from(Country)).one()


def count_countries_by_continent(db: Session, continent: str) -> int:
    stmt = (
        select(func.count())
        .select_from(Country)
        .where(Country.continent == continent)
    )
    return db.scalars(stmt).one()


def get_country(db: Session, country_id: int) -> Country | None:
    return db.scalars(select(Country).where(Country.id == country_id)).first()


def get_country_by_name(db: Session, name: str) -> Country | None:
    return db.scalars(select(Country).where(Country.name == name.strip())).first()


def list_countries(db: Session) -> list[Country]:
    return list(db.scalars(select(Country).order_by(Country.name)))


def add_country(
    db: Session,
    name: str,
    population: int,
    flag_file_path: str,
    continent: str | None = None,
    area_km2: int | None = None,
) -> Country:
    """Insert a country and flush. Raises IntegrityError if name is taken."""
    cleaned = name.strip()
    if not cleaned:
        raise ValueError("country name must not be blank")
    if population <= 0:
        raise ValueError("population must be > 0")
    if not flag_file_path.strip():
        raise ValueError("flag_file_path must not be blank")

    country = Country(
        name=cleaned,
        population=population,
        flag_file_path=flag_file_path.strip(),
        continent=continent.strip() if continent else None,
        area_km2=area_km2,
    )
    db.add(country)
    db.flush()
    return country


def get_random_countries(
    db: Session,
    limit: int = 2,
    exclude_ids: set[int] | list[int] | tuple[int, ...] = (),
    *,
    population_range: tuple[int, int] | None = None,
    continent: str | None = None,
    country_ids: list[int] | tuple[int, ...] | set[int] | None = None,
) -> list[Country]:
    """Random countries, optionally excluding ids (e.g. current pair).

    `population_range` restricts to an inclusive [low, high] band.
    `continent` restricts to one continent slug (None = all countries).
    `country_ids` restricts to an explicit id pool (the missed set).
    """
    stmt = select(Country)
    if country_ids is not None:
        stmt = stmt.where(Country.id.in_(list(country_ids)))
    if exclude_ids:
        stmt = stmt.where(Country.id.notin_(list(exclude_ids)))
    if population_range is not None:
        low, high = population_range
        stmt = stmt.where(Country.population >= low, Country.population <= high)
    if continent is not None:
        stmt = stmt.where(Country.continent == continent)
    stmt = stmt.order_by(func.random()).limit(limit)
    return list(db.scalars(stmt))


