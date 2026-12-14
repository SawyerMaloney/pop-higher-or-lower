"""Score persistence and leaderboard queries (flush-only)."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import Country, DailyAttempt, Event, Player, Score
from .players import get_player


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
