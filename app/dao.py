"""Data-access functions for players and scores.

Flush-only policy: writes are flushed (so generated ids/timestamps are
populated) but never committed here. The caller owns the transaction and
commits once, e.g. a game-over handler doing get_or_create_player +
add_score_for_player atomically.
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import Country, Event, Player, Score


# --- countries -----------------------------------------------------------

def count_countries(db: Session) -> int:
    return db.scalars(select(func.count()).select_from(Country)).one()


def get_country(db: Session, country_id: int) -> Country | None:
    return db.scalars(select(Country).where(Country.id == country_id)).first()


def get_country_by_name(db: Session, name: str) -> Country | None:
    return db.scalars(select(Country).where(Country.name == name.strip())).first()


def list_countries(db: Session) -> list[Country]:
    return list(db.scalars(select(Country).order_by(Country.name)))


def add_country(
    db: Session, name: str, population: int, flag_file_path: str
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
        name=cleaned, population=population, flag_file_path=flag_file_path.strip()
    )
    db.add(country)
    db.flush()
    return country


def get_random_countries(
    db: Session, limit: int = 2, exclude_ids: set[int] | list[int] | tuple[int, ...] = ()
) -> list[Country]:
    """Random countries, optionally excluding ids (e.g. current pair)."""
    stmt = select(Country)
    if exclude_ids:
        stmt = stmt.where(Country.id.notin_(list(exclude_ids)))
    stmt = stmt.order_by(func.random()).limit(limit)
    return list(db.scalars(stmt))


# --- events (telemetry) ----------------------------------------------------

def add_event(
    db: Session,
    event_type: str,
    *,
    session_id: str | None = None,
    player_id: int | None = None,
    score_id: int | None = None,
    streak: int | None = None,
    details: dict | None = None,
) -> Event:
    """Insert an event row and flush (caller commits, per flush-only policy)."""
    cleaned = event_type.strip()
    if not cleaned:
        raise ValueError("event_type must not be blank")
    event = Event(
        event_type=cleaned,
        session_id=session_id.strip() if session_id else None,
        player_id=player_id,
        score_id=score_id,
        streak=streak,
        details=details,
    )
    db.add(event)
    db.flush()
    return event


def _event_filters(event_type, session_id, player_id):
    filters = []
    if event_type:
        filters.append(Event.event_type == event_type)
    if session_id:
        filters.append(Event.session_id == session_id)
    if player_id is not None:
        filters.append(Event.player_id == player_id)
    return filters


def list_events(
    db: Session,
    *,
    event_type: str | None = None,
    session_id: str | None = None,
    player_id: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Event]:
    """Events newest first, with player/score eager-loaded for display."""
    stmt = select(Event).where(*_event_filters(event_type, session_id, player_id))
    stmt = (
        stmt.order_by(Event.created_at.desc(), Event.id.desc())
        .limit(limit)
        .offset(offset)
        .options(selectinload(Event.player), selectinload(Event.score))
    )
    return list(db.scalars(stmt))


def count_events(
    db: Session,
    *,
    event_type: str | None = None,
    session_id: str | None = None,
    player_id: int | None = None,
) -> int:
    stmt = (
        select(func.count())
        .select_from(Event)
        .where(*_event_filters(event_type, session_id, player_id))
    )
    return db.scalars(stmt).one()


def list_event_types(db: Session) -> list[str]:
    return list(db.scalars(select(Event.event_type).distinct().order_by(Event.event_type)))


# --- players ---------------------------------------------------------------

def get_player(db: Session, player_id: int) -> Player | None:
    return db.scalars(select(Player).where(Player.id == player_id)).first()


def get_player_by_name(db: Session, name: str) -> Player | None:
    return db.scalars(select(Player).where(Player.name == name.strip())).first()


def list_players(db: Session) -> list[Player]:
    return list(db.scalars(select(Player).order_by(Player.name)))


def add_player(db: Session, name: str) -> Player:
    """Insert a player and flush. Raises IntegrityError if name is taken."""
    cleaned = name.strip()
    if not cleaned:
        raise ValueError("player name must not be blank")

    player = Player(name=cleaned)
    db.add(player)
    db.flush()
    return player


def get_or_create_player(db: Session, name: str) -> Player:
    """Return the player with this name, creating (and flushing) if new."""
    cleaned = name.strip()
    if not cleaned:
        raise ValueError("player name must not be blank")

    existing = get_player_by_name(db, cleaned)
    if existing is not None:
        return existing
    return add_player(db, cleaned)


# --- scores ----------------------------------------------------------------

def get_score(db: Session, score_id: int) -> Score | None:
    return db.scalars(select(Score).where(Score.id == score_id)).first()


def add_score_for_player(db: Session, player: Player, streak: int) -> Score:
    """Append a score through the relationship (back_populates) and flush."""
    score = Score(streak=streak)
    player.scores.append(score)
    db.flush()
    return score


def add_score(db: Session, player_id: int, streak: int) -> Score | None:
    """Add a score by player id. Returns None if no such player exists."""
    player = get_player(db, player_id)
    if player is None:
        return None
    return add_score_for_player(db, player, streak)


def list_scores(db: Session, limit: int | None = None) -> list[Score]:
    """All scores, newest first. Player not eager-loaded."""
    stmt = (
        select(Score)
        .order_by(Score.created_at.desc(), Score.id.desc())
        .options(selectinload(Score.player))
    )
    if limit is not None:
        stmt = stmt.limit(limit)
    return list(db.scalars(stmt))


def top_scores(db: Session, limit: int = 10) -> list[Score]:
    """Leaderboard: highest individual streaks first.

    Ties go to the earlier run. One player can occupy multiple rows.
    The player is eager-loaded so templates can read score.player.name
    without extra queries.
    """
    stmt = (
        select(Score)
        .order_by(Score.streak.desc(), Score.created_at.asc(), Score.id.asc())
        .limit(limit)
        .options(selectinload(Score.player))
    )
    return list(db.scalars(stmt))
