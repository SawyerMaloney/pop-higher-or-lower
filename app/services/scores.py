"""Score recording and leaderboard windows (Eastern daily/weekly)."""

import math
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import dao
from app.models import Country, Event, Player, Score
from app.sets import CONTINENTS, WORLD_SLUG, normalize_set_slug
from app.services.core import EASTERN

MAX_LEADERBOARD_LIMIT = 100


def record_game_over(
    db: Session,
    player_name: str,
    streak: int,
    session_id: str | None = None,
    visitor_id: str | None = None,
    set_slug: str | None = None,
) -> Score:
    """Record a finished game's streak for a player, atomically.

    Creates the player on first sight (get-or-create by name), appends the
    score through the relationship, and commits both writes together.
    """
    cleaned = player_name.strip()
    if not cleaned:
        raise ValueError("player_name must not be blank")
    if streak < 0:
        raise ValueError("streak must be >= 0")
    slug = normalize_set_slug(set_slug, allow_missed=True)
    stored_slug = None if slug == WORLD_SLUG else slug

    try:
        player = dao.get_or_create_player(db, cleaned)
        score = dao.add_score_for_player(db, player, streak, set_slug=stored_slug)
        dao.add_event(
            db,
            "score_saved",
            session_id=session_id,
            player_id=player.id,
            score_id=score.id,
            streak=streak,
            details={"player_name": cleaned, **({"visitor_id": visitor_id} if visitor_id else {}), **({"set_slug": stored_slug} if stored_slug else {})},
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    return score


def get_leaderboard(
    db: Session, limit: int = 10, set_slug: str | None = None
) -> list[Score]:
    """Top individual streaks, highest first (earlier run wins ties).

    Scoped to one set (default World) via normalize_set_slug.
    """
    if limit < 1:
        raise ValueError("limit must be >= 1")
    slug = normalize_set_slug(set_slug)
    return dao.top_scores(
        db, limit=min(limit, MAX_LEADERBOARD_LIMIT), set_slug=slug
    )


LEADERBOARD_WINDOWS = ("daily", "weekly", "all_time")


def leaderboard_window_start(window: str, now: datetime | None = None) -> datetime | None:
    """Naive-UTC start instant for a reset window (midnight Eastern).

    daily: today 00:00 America/New_York. weekly: this Monday 00:00.
    all_time: None (unbounded).
    """
    if window not in LEADERBOARD_WINDOWS:
        raise ValueError(f"unknown leaderboard window: {window!r}")
    if window == "all_time":
        return None
    now_utc = now or datetime.now(timezone.utc)
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    local = now_utc.astimezone(EASTERN)
    if window == "daily":
        start_date = local.date()
    else:  # weekly: Monday of this week
        start_date = local.date() - timedelta(days=local.weekday())
    start_local = datetime.combine(start_date, datetime.min.time(), tzinfo=EASTERN)
    return start_local.astimezone(timezone.utc).replace(tzinfo=None)


def get_leaderboard_window(
    db: Session,
    window: str = "all_time",
    limit: int = 10,
    *,
    now: datetime | None = None,
    set_slug: str | None = None,
) -> list[Score]:
    """Top individual streaks within a reset window, scoped to one set."""
    if limit < 1:
        raise ValueError("limit must be >= 1")
    slug = normalize_set_slug(set_slug)
    since = leaderboard_window_start(window, now)
    return dao.top_scores(
        db, limit=min(limit, MAX_LEADERBOARD_LIMIT), since=since, set_slug=slug
    )


