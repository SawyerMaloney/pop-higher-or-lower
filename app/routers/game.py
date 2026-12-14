from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app import services
from app.db import get_db
from app.schemas import GuessRequest, GuessResponse, StartResponse

router = APIRouter(prefix="/api/game", tags=["game"])


@router.get("/start", response_model=StartResponse)
def start_game(
    session_id: str | None = Query(default=None, max_length=64),
    visitor_id: str | None = Query(default=None, max_length=64),
    source: Literal["initial", "play_again", "retry"] = Query(default="initial"),
    db: Session = Depends(get_db),
):
    """Opening pair for a new game (populations not included).

    Logs a `game_started` event under the given (or a minted) session id.
    """
    try:
        sid, countries = services.start_game_with_session(
            db, session_id=session_id, visitor_id=visitor_id, source=source
        )
    except ValueError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return StartResponse(session_id=sid, countries=countries)


@router.post("/guess", response_model=GuessResponse)
def make_guess(payload: GuessRequest, db: Session = Depends(get_db)):
    """Check a guess against the DB; reveal both populations.

    On a correct guess, `next_pair` is the next two countries to show
    (populations hidden): the staying country (its population is already
    revealed) plus a replacement for the country on screen the longest.
    On a wrong guess, `next_pair` is null — game over.
    """
    try:
        result = services.make_guess(
            db,
            payload.selected_country_id,
            payload.other_country_id,
            selected_rounds_on_screen=payload.selected_rounds_on_screen,
            other_rounds_on_screen=payload.other_rounds_on_screen,
            session_id=payload.session_id,
            visitor_id=payload.visitor_id,
            streak_before=payload.streak_before,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return GuessResponse(
        correct=result.correct,
        selected=result.selected,
        other=result.other,
        score=result.score,
        finished=not result.correct,
        perfect=False,
        next_pair=list(result.next_pair) if result.next_pair else None,
    )
