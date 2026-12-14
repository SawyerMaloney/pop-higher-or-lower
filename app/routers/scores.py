from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app import services
from app.db import get_db
from app.schemas import ScoreCreate, ScoreRead

router = APIRouter(prefix="/api/scores", tags=["scores"])


@router.post("/game-over", response_model=ScoreRead, status_code=201)
def record_game_over(payload: ScoreCreate, db: Session = Depends(get_db)):
    """Save a finished game's streak (creating the player if new)."""
    try:
        return services.record_game_over(
            db, payload.player_name, payload.streak,
            session_id=payload.session_id, visitor_id=payload.visitor_id,
            set_slug=payload.set_slug,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/leaderboard", response_model=list[ScoreRead])
def leaderboard_window(
    window: Literal["daily", "weekly", "all_time"] = Query(default="daily"),
    limit: int = Query(default=10, ge=1, le=100),
    set_slug: str | None = Query(default=None, max_length=32),
    db: Session = Depends(get_db),
):
    """Top streaks for a reset window and set (default World)."""
    try:
        return services.get_leaderboard_window(
            db, window=window, limit=limit, set_slug=set_slug
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/top", response_model=list[ScoreRead])
def leaderboard(
    limit: int = Query(default=10, ge=1, le=100),
    set_slug: str | None = Query(default=None, max_length=32),
    db: Session = Depends(get_db),
):
    """Highest individual streaks, highest first, scoped to one set."""
    try:
        return services.get_leaderboard(db, limit=limit, set_slug=set_slug)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
