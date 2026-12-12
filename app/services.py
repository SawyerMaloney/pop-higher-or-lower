"""Service layer: game-level operations over the DAO.

The service owns transactions. DAO functions flush only (see AGENTS.md);
services commit once per operation and roll back on error. No HTTP types
here — routers translate ValueError into status codes.
"""

from sqlalchemy.orm import Session

from app import dao
from app.models import Score

MAX_LEADERBOARD_LIMIT = 100


def record_game_over(db: Session, player_name: str, streak: int) -> Score:
    """Record a finished game's streak for a player, atomically.

    Creates the player on first sight (get-or-create by name), appends the
    score through the relationship, and commits both writes together.
    """
    cleaned = player_name.strip()
    if not cleaned:
        raise ValueError("player_name must not be blank")
    if streak < 0:
        raise ValueError("streak must be >= 0")

    try:
        player = dao.get_or_create_player(db, cleaned)
        score = dao.add_score_for_player(db, player, streak)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return score


def get_leaderboard(db: Session, limit: int = 10) -> list[Score]:
    """Top individual streaks, highest first (earlier run wins ties)."""
    if limit < 1:
        raise ValueError("limit must be >= 1")
    return dao.top_scores(db, limit=min(limit, MAX_LEADERBOARD_LIMIT))
