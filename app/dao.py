"""Data-access functions for players and scores.

Flush-only policy: writes are flushed (so generated ids/timestamps are
populated) but never committed here. The caller owns the transaction and
commits once, e.g. a game-over handler doing get_or_create_player +
add_score_for_player atomically.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Player, Score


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
