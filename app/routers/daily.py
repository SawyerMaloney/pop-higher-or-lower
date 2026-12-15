from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.services import daily as daily_service
from app.db import get_db
from app.schemas import (
    DailyAttemptRun,
    DailyAttemptSummary,
    DailyGuessRequest,
    DailyGuessResponse,
    DailyLeaderboardEntry,
    DailyNameRequest,
    DailyNameResponse,
    DailyStartRequest,
    DailyStartResponse,
    DailyStatusResponse,
    DailyThemePublic,
)

router = APIRouter(prefix="/api/game/daily", tags=["daily"])


def _theme_public(theme, pair_count: int) -> DailyThemePublic:
    return DailyThemePublic(
        slug=theme.slug,
        title=theme.title,
        blurb=theme.blurb,
        pair_count=pair_count,
        country_count=pair_count * 2,
    )


@router.get("/status", response_model=DailyStatusResponse)
def daily_status(
    visitor_id: str = Query(min_length=1, max_length=64),
    db: Session = Depends(get_db),
):
    """Today's theme (Eastern) and this visitor's ranked attempt, if any."""
    try:
        info = daily_service.get_daily_status(db, visitor_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    attempt = None
    if info.ranked_attempt is not None:
        s = info.ranked_attempt
        attempt = DailyAttemptSummary(
            attempt_id=s.attempt_id,
            status=s.status,
            correct_count=s.correct_count,
            total_pairs=s.total_pairs,
            ranked=s.is_ranked,
            rank=s.rank,
            attempts_used=s.attempts_used,
        )
    return DailyStatusResponse(
        available=info.available,
        eastern_date=info.eastern_date,
        theme=_theme_public(info.theme, info.pair_count) if info.theme else None,
        attempt=attempt,
    )


@router.post("/start", response_model=DailyStartResponse)
def start_daily(payload: DailyStartRequest, db: Session = Depends(get_db)):
    """Start/resume today's ranked attempt, or start a practice attempt."""
    try:
        info = daily_service.start_daily_attempt(
            db,
            payload.visitor_id,
            session_id=payload.session_id,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return DailyStartResponse(
        attempt_id=info.attempt.id,
        session_id=info.attempt.session_id or "",
        eastern_date=date.fromisoformat(info.attempt.eastern_date),
        theme=_theme_public(info.theme, info.total_pairs),
        ranked=info.attempt.is_ranked,
        attempts_used=info.attempts_used,
        pair_index=info.attempt.current_index,
        total_pairs=info.total_pairs,
        slots=list(info.pair),
    )


@router.post("/guess", response_model=DailyGuessResponse)
def submit_daily_guess(payload: DailyGuessRequest, db: Session = Depends(get_db)):
    """Guess the current pair of a daily attempt (server owns the pair)."""
    try:
        outcome = daily_service.submit_daily_guess(
            db,
            payload.attempt_id,
            payload.visitor_id,
            payload.selected_country_id,
        )
    except daily_service.AttemptFinishedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return DailyGuessResponse(
        correct=outcome.correct,
        selected=outcome.selected,
        other=outcome.other,
        score=outcome.score,
        total_pairs=outcome.total_pairs,
        pair_index=outcome.pair_index,
        next_pair=list(outcome.next_pair) if outcome.next_pair else None,
        finished=outcome.finished,
        perfect=outcome.perfect,
        ranked=outcome.ranked,
        rank=outcome.rank,
        better_than_pct=outcome.better_than_pct,
        duration_seconds=outcome.duration_seconds,
        attempts_used=outcome.attempts_used,
        attempt_rows=[
            DailyAttemptRun(
                correct_count=r.correct_count,
                total_pairs=r.total_pairs,
                perfect=r.perfect,
            )
            for r in outcome.attempt_rows
        ],
    )


@router.post("/{attempt_id}/name", response_model=DailyNameResponse)
def claim_daily_name(
    attempt_id: int,
    payload: DailyNameRequest,
    db: Session = Depends(get_db),
):
    """Attach a display name to a perfect ranked run for the leaderboard."""
    try:
        attempt, rank = daily_service.claim_daily_name(
            db, attempt_id, payload.visitor_id, payload.player_name
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return DailyNameResponse(
        attempt_id=attempt.id,
        player_name=attempt.player_name or "",
        rank=rank,
    )


@router.get("/leaderboard", response_model=list[DailyLeaderboardEntry])
def daily_leaderboard(
    eastern_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
):
    """Solved ranked records for a date (default: today, Eastern), fewest attempts first."""
    entries = daily_service.daily_leaderboard(db, eastern_date)
    return [
        DailyLeaderboardEntry(
            attempt_id=e.attempt.id,
            player_name=e.attempt.player_name,
            correct_count=e.attempt.correct_count,
            total_pairs=len(e.attempt.pairs),
            attempts_used=e.attempts_used,
            duration_seconds=e.duration_seconds,
            finished_at=e.attempt.finished_at,
        )
        for e in entries
    ]
