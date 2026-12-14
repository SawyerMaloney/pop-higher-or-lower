"""Player persistence (flush-only)."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import Country, DailyAttempt, Event, Player, Score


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


