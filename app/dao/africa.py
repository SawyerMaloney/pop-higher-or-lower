"""Africa game lookups: area-ranked countries and their hint cards.

Read-mostly; the one write (upsert_africa_hint) follows the DAO
flush-only policy — callers (the seeder) own the commit.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import AfricaGame, AfricaGuess, AfricaHint, Country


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


# --- game state (record layer; flush-only, services own commits) ------


def add_africa_game(db: Session, visitor_id: str, current_country_id: int) -> AfricaGame:
    """Start a game row with a minted game_id and flush."""
    game = AfricaGame(
        game_id=str(uuid.uuid4()),
        visitor_id=visitor_id.strip(),
        current_country_id=current_country_id,
    )
    db.add(game)
    db.flush()
    return game


def get_africa_game(db: Session, game_id: str) -> AfricaGame | None:
    return db.get(AfricaGame, game_id)


def update_africa_game_progress(
    db: Session,
    game: AfricaGame,
    *,
    current_country_id: int,
    hint_level: int,
    status: str,
) -> AfricaGame:
    game.current_country_id = current_country_id
    game.hint_level = hint_level
    game.status = status
    db.flush()
    return game


def add_africa_guess(
    db: Session,
    *,
    game_id: str,
    target_country_id: int,
    guessed_country_id: int,
    correct: bool,
    hint_level: int,
) -> AfricaGuess:
    guess = AfricaGuess(
        game_id=game_id,
        target_country_id=target_country_id,
        guessed_country_id=guessed_country_id,
        correct=correct,
        hint_level=hint_level,
    )
    db.add(guess)
    db.flush()
    return guess


def list_africa_guesses(db: Session, game_id: str) -> list[AfricaGuess]:
    """All guesses for a game, chronological (insertion) order."""
    stmt = (
        select(AfricaGuess)
        .where(AfricaGuess.game_id == game_id)
        .order_by(AfricaGuess.id.asc())
    )
    return list(db.scalars(stmt))
