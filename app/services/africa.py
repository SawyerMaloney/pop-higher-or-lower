"""Africa game lookups: area-ranked countries with all hint fields.

Stateless for now — no guess/game-state recording (that layer comes
later). Every function derives from the countries/africa_hints tables
seeded from africa_hints.json.
"""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app import dao


@dataclass(frozen=True)
class AfricaCountryData:
    country_id: int
    name: str
    flag_file_path: str
    population: int
    area_km2: int
    area_rank: int
    region: str
    geography: str
    neighbors_a: list[str]
    neighbors_b: list[str]
    nearest: list[str] | None


def list_africa_countries(db: Session) -> list[AfricaCountryData]:
    """All Africa-game countries with hints, largest area first.

    `area_rank` is the 1-based position in this ordering.
    """
    out: list[AfricaCountryData] = []
    for rank, hint in enumerate(dao.list_africa_hints(db), start=1):
        country = hint.country
        out.append(
            AfricaCountryData(
                country_id=country.id,
                name=country.name,
                flag_file_path=country.flag_file_path,
                population=country.population,
                area_km2=country.area_km2 or 0,
                area_rank=rank,
                region=hint.region,
                geography=hint.geography,
                neighbors_a=list(hint.neighbors_a or []),
                neighbors_b=list(hint.neighbors_b or []),
                nearest=list(hint.nearest) if hint.nearest is not None else None,
            )
        )
    return out


def get_africa_country_by_rank(
    db: Session, area_rank: int
) -> AfricaCountryData | None:
    """The country at a 1-based area rank, or None if out of range."""
    if area_rank < 1:
        return None
    countries = list_africa_countries(db)
    if area_rank > len(countries):
        return None
    return countries[area_rank - 1]


def get_africa_country_by_name(
    db: Session, name: str
) -> AfricaCountryData | None:
    """Case-insensitive exact-name lookup within the Africa pool."""
    wanted = name.strip().casefold()
    for country in list_africa_countries(db):
        if country.name.casefold() == wanted:
            return country
    return None


def get_next_country(db: Session, current_name: str) -> AfricaCountryData | None:
    """The next-smaller country after `current_name`, or None at the end
    of the ranking (or for an unknown name)."""
    current = get_africa_country_by_name(db, current_name)
    if current is None:
        return None
    return get_africa_country_by_rank(db, current.area_rank + 1)


def is_correct_next_guess(
    db: Session, current_name: str, guessed_name: str
) -> bool:
    """Stateless check: is `guessed_name` the immediate next country
    after `current_name` in area order? (No recording — see module
    docstring.)"""
    nxt = get_next_country(db, current_name)
    return nxt is not None and nxt.name.casefold() == guessed_name.strip().casefold()
