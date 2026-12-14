"""Data-access functions for players and scores.

Flush-only policy: writes are flushed (so generated ids/timestamps are
populated) but never committed here. The caller owns the transaction and
commits once, e.g. a game-over handler doing get_or_create_player +
add_score_for_player atomically.
"""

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
) -> list[Country]:
    """Random countries, optionally excluding ids (e.g. current pair).

    `population_range` restricts to an inclusive [low, high] band.
    `continent` restricts to one continent slug (None = all countries).
    """
    stmt = select(Country)
    if exclude_ids:
        stmt = stmt.where(Country.id.notin_(list(exclude_ids)))
    if population_range is not None:
        low, high = population_range
        stmt = stmt.where(Country.population >= low, Country.population <= high)
    if continent is not None:
        stmt = stmt.where(Country.continent == continent)
    stmt = stmt.order_by(func.random()).limit(limit)
    return list(db.scalars(stmt))


# --- daily attempts --------------------------------------------------------

def add_daily_attempt(
    db: Session,
    *,
    eastern_date: str,
    theme_slug: str,
    visitor_id: str,
    session_id: str | None,
    is_ranked: bool,
    pairs: list[dict],
) -> DailyAttempt:
    """Insert a daily attempt and flush. `pairs` is list[CountryPair] dumps."""
    attempt = DailyAttempt(
        eastern_date=eastern_date,
        theme_slug=theme_slug,
        visitor_id=visitor_id.strip(),
        session_id=session_id.strip() if session_id else None,
        is_ranked=is_ranked,
        pairs=pairs,
    )
    db.add(attempt)
    db.flush()
    return attempt


def get_daily_attempt(db: Session, attempt_id: int) -> DailyAttempt | None:
    return db.scalars(select(DailyAttempt).where(DailyAttempt.id == attempt_id)).first()


def get_ranked_daily_attempt(
    db: Session, eastern_date: str, visitor_id: str
) -> DailyAttempt | None:
    stmt = select(DailyAttempt).where(
        DailyAttempt.eastern_date == eastern_date,
        DailyAttempt.visitor_id == visitor_id.strip(),
        DailyAttempt.is_ranked.is_(True),
    )
    return db.scalars(stmt).first()


def update_daily_progress(
    db: Session,
    attempt: DailyAttempt,
    *,
    current_index: int,
    correct_count: int,
    status: str,
    finished_at=None,
) -> DailyAttempt:
    attempt.current_index = current_index
    attempt.correct_count = correct_count
    attempt.status = status
    if finished_at is not None:
        attempt.finished_at = finished_at
    db.flush()
    return attempt


def set_daily_player_name(
    db: Session, attempt_id: int, player_name: str
) -> DailyAttempt | None:
    cleaned = player_name.strip()
    if not cleaned:
        raise ValueError("player_name must not be blank")
    attempt = get_daily_attempt(db, attempt_id)
    if attempt is None:
        return None
    attempt.player_name = cleaned
    db.flush()
    return attempt


def list_daily_perfects(db: Session, eastern_date: str) -> list[DailyAttempt]:
    """Ranked perfect attempts for a date, fastest duration first."""
    duration = func.julianday(DailyAttempt.finished_at) - func.julianday(DailyAttempt.started_at)
    stmt = (
        select(DailyAttempt)
        .where(
            DailyAttempt.eastern_date == eastern_date,
            DailyAttempt.is_ranked.is_(True),
            DailyAttempt.status == "perfect",
            DailyAttempt.finished_at.is_not(None),
        )
        .order_by(duration.asc(), DailyAttempt.finished_at.asc(), DailyAttempt.id.asc())
    )
    return list(db.scalars(stmt))


def list_daily_finished_ranked(db: Session, eastern_date: str) -> list[DailyAttempt]:
    """Finished (perfect or lost) ranked attempts for a date."""
    stmt = (
        select(DailyAttempt)
        .where(
            DailyAttempt.eastern_date == eastern_date,
            DailyAttempt.is_ranked.is_(True),
            DailyAttempt.status.in_(["perfect", "lost"]),
        )
        .order_by(DailyAttempt.id.asc())
    )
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


def list_events_for_session(db: Session, session_id: str) -> list[Event]:
    """All events for one session, chronological (insertion) order."""
    stmt = (
        select(Event)
        .where(Event.session_id == session_id)
        .order_by(Event.id.asc())
    )
    return list(db.scalars(stmt))


def list_events_since(db: Session, since=None) -> list[Event]:
    """Events at/after `since` (naive UTC), chronological order."""
    stmt = select(Event).options(selectinload(Event.player), selectinload(Event.score))
    if since is not None:
        stmt = stmt.where(Event.created_at >= since)
    stmt = stmt.order_by(Event.id.asc())
    return list(db.scalars(stmt))


def list_event_types(db: Session) -> list[str]:
    return list(db.scalars(select(Event.event_type).distinct().order_by(Event.event_type)))


# --- players ---------------------------------------------------------------

def get_player(db: Session, player_id: int) -> Player | None:
    return db.scalars(select(Player).where(Player.id == player_id)).first()


def get_player_by_name(db: Session, name: str) -> Player | None:
    return db.scalars(select(Player).where(Player.name == name.strip())).first()


def list_players(db: Session) -> list[Player]:
    return list(db.scalars(select(Player).order_by(Player.name)))


def search_players(
    db: Session, query: str | None = None, limit: int = 50, offset: int = 0
) -> list[Player]:
    """Players whose name contains `query` (case-insensitive), name order.

    Scores are eager-loaded so callers can summarise games/best streak.
    """
    stmt = select(Player)
    if query and query.strip():
        stmt = stmt.where(func.lower(Player.name).contains(query.strip().lower()))
    stmt = (
        stmt.order_by(Player.name)
        .limit(limit)
        .offset(offset)
        .options(selectinload(Player.scores))
    )
    return list(db.scalars(stmt))


def count_players(db: Session, query: str | None = None) -> int:
    stmt = select(func.count()).select_from(Player)
    if query and query.strip():
        stmt = stmt.where(func.lower(Player.name).contains(query.strip().lower()))
    return db.scalars(stmt).one()


def update_player(db: Session, player_id: int, name: str) -> Player | None:
    """Rename a player and flush. None if missing; IntegrityError if name taken."""
    player = get_player(db, player_id)
    if player is None:
        return None
    cleaned = name.strip()
    if not cleaned:
        raise ValueError("player name must not be blank")
    player.name = cleaned
    db.flush()
    return player


def delete_player(db: Session, player_id: int) -> bool:
    """Delete a player (scores cascade via ORM; events null out via FK)."""
    player = get_player(db, player_id)
    if player is None:
        return False
    db.delete(player)
    db.flush()
    return True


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


def add_score_for_player(
    db: Session, player: Player, streak: int, set_slug: str | None = None
) -> Score:
    """Append a score through the relationship (back_populates) and flush."""
    score = Score(streak=streak, set_slug=set_slug)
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


def list_scores_for_player(
    db: Session, player_id: int, limit: int | None = None
) -> list[Score]:
    """One player's scores, newest first."""
    stmt = (
        select(Score)
        .where(Score.player_id == player_id)
        .order_by(Score.created_at.desc(), Score.id.desc())
        .options(selectinload(Score.player))
    )
    if limit is not None:
        stmt = stmt.limit(limit)
    return list(db.scalars(stmt))


def _score_filters(query, player_id, min_streak):
    filters = []
    join_player = False
    if query and query.strip():
        join_player = True
        filters.append(func.lower(Player.name).contains(query.strip().lower()))
    if player_id is not None:
        filters.append(Score.player_id == player_id)
    if min_streak is not None:
        filters.append(Score.streak >= min_streak)
    return filters, join_player


def search_scores(
    db: Session,
    *,
    query: str | None = None,
    player_id: int | None = None,
    min_streak: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Score]:
    """Scores filtered by player-name substring / player / minimum streak.

    Newest first, with the player eager-loaded.
    """
    filters, join_player = _score_filters(query, player_id, min_streak)
    stmt = select(Score).options(selectinload(Score.player))
    if join_player:
        stmt = stmt.join(Score.player)
    stmt = (
        stmt.where(*filters)
        .order_by(Score.created_at.desc(), Score.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(db.scalars(stmt))


def count_scores(
    db: Session,
    *,
    query: str | None = None,
    player_id: int | None = None,
    min_streak: int | None = None,
) -> int:
    filters, join_player = _score_filters(query, player_id, min_streak)
    stmt = select(func.count()).select_from(Score)
    if join_player:
        stmt = stmt.join(Player, Score.player_id == Player.id)
    stmt = stmt.where(*filters)
    return db.scalars(stmt).one()


def update_score(db: Session, score_id: int, streak: int) -> Score | None:
    """Change a score's streak and flush. None if missing."""
    if streak < 0:
        raise ValueError("streak must be >= 0")
    score = get_score(db, score_id)
    if score is None:
        return None
    score.streak = streak
    db.flush()
    return score


def delete_score(db: Session, score_id: int) -> bool:
    """Delete a score (linked events null out via FK)."""
    score = get_score(db, score_id)
    if score is None:
        return False
    db.delete(score)
    db.flush()
    return True


def top_scores(
    db: Session, limit: int = 10, *, since=None, until=None, set_slug: str | None = None
) -> list[Score]:
    """Leaderboard: highest individual streaks first.

    Ties go to the earlier run. One player can occupy multiple rows.
    The player is eager-loaded so templates can read score.player.name
    without extra queries. `since`/`until` are naive-UTC bounds on created_at.
    `set_slug` scopes to one set: "world" means untagged (NULL) scores,
    a continent slug matches that tag, None means no set filter.
    """
    stmt = select(Score)
    if since is not None:
        stmt = stmt.where(Score.created_at >= since)
    if until is not None:
        stmt = stmt.where(Score.created_at < until)
    if set_slug == "world":
        stmt = stmt.where(Score.set_slug.is_(None))
    elif set_slug is not None:
        stmt = stmt.where(Score.set_slug == set_slug)
    stmt = (
        stmt.order_by(Score.streak.desc(), Score.created_at.asc(), Score.id.asc())
        .limit(limit)
        .options(selectinload(Score.player))
    )
    return list(db.scalars(stmt))
