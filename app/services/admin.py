"""Internal-admin operations: player/score search, detail, edit, delete."""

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


# --- internal admin (players & scores) -------------------------------------

MAX_PAGE_LIMIT = 200


def _validate_pagination(limit: int, offset: int) -> tuple[int, int]:
    if limit < 1:
        raise ValueError("limit must be >= 1")
    if offset < 0:
        raise ValueError("offset must be >= 0")
    return min(limit, MAX_PAGE_LIMIT), offset


@dataclass(frozen=True)
class PlayerSummary:
    player: Player
    games: int
    best_streak: int


@dataclass(frozen=True)
class PlayerDetail:
    player: Player
    scores: list[Score]  # newest first
    best_streak: int


def search_players(
    db: Session, query: str | None = None, limit: int = 50, offset: int = 0
) -> tuple[list[PlayerSummary], int]:
    limit, offset = _validate_pagination(limit, offset)
    players = dao.search_players(db, query, limit=limit, offset=offset)
    total = dao.count_players(db, query)
    summaries = [
        PlayerSummary(
            player=p,
            games=len(p.scores),
            best_streak=max((s.streak for s in p.scores), default=0),
        )
        for p in players
    ]
    return summaries, total


def get_player_detail(db: Session, player_id: int) -> PlayerDetail | None:
    player = dao.get_player(db, player_id)
    if player is None:
        return None
    scores = dao.list_scores_for_player(db, player_id)
    return PlayerDetail(
        player=player,
        scores=scores,
        best_streak=max((s.streak for s in scores), default=0),
    )


def update_player(db: Session, player_id: int, name: str) -> Player | None:
    try:
        player = dao.update_player(db, player_id, name)
        if player is None:
            return None
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ValueError("a player with that name already exists") from None
    except Exception:
        db.rollback()
        raise
    return player


def delete_player(db: Session, player_id: int) -> bool:
    try:
        deleted = dao.delete_player(db, player_id)
        if deleted:
            db.commit()
    except Exception:
        db.rollback()
        raise
    return deleted


def search_scores(
    db: Session,
    *,
    query: str | None = None,
    player_id: int | None = None,
    min_streak: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Score], int]:
    limit, offset = _validate_pagination(limit, offset)
    if min_streak is not None and min_streak < 0:
        raise ValueError("min_streak must be >= 0")
    scores = dao.search_scores(
        db, query=query, player_id=player_id, min_streak=min_streak,
        limit=limit, offset=offset,
    )
    total = dao.count_scores(db, query=query, player_id=player_id, min_streak=min_streak)
    return scores, total


def get_score_detail(db: Session, score_id: int) -> Score | None:
    return dao.get_score(db, score_id)


def update_score(db: Session, score_id: int, streak: int) -> Score | None:
    try:
        score = dao.update_score(db, score_id, streak)
        if score is None:
            return None
        db.commit()
    except Exception:
        db.rollback()
        raise
    return score


def delete_score(db: Session, score_id: int) -> bool:
    try:
        deleted = dao.delete_score(db, score_id)
        if deleted:
            db.commit()
    except Exception:
        db.rollback()
        raise
    return deleted


