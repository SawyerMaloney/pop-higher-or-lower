"""Africa game endpoints: country pool, game start/status, guesses, hints.

State is server-held (africa_games/africa_guesses); the frontend only
stores the game_id and mirrors the state responses.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app import services
from app.db import get_db
from app.schemas import (
    AfricaAnswerResponse,
    AfricaCountryOption,
    AfricaGameStateResponse,
    AfricaGuessRequest,
    AfricaHintRequest,
    AfricaStartRequest,
)
from app.services.africa import AfricaGameStateData

router = APIRouter(prefix="/api/africa", tags=["africa"])


def _to_state(data: AfricaGameStateData) -> AfricaGameStateResponse:
    return AfricaGameStateResponse(
        game_id=data.game_id,
        status=data.status,
        current_rank=data.current_rank,
        total_countries=data.total_countries,
        correct_countries=list(data.correct_countries),
        current_step={
            "hint_level": data.current_step.hint_level,
            "wrong_guesses": list(data.current_step.wrong_guesses),
            "hints": dict(data.current_step.hints),
        },
        last_guess=(
            {
                "guessed_country": data.last_guess.guessed_country,
                "correct": data.last_guess.correct,
            }
            if data.last_guess is not None
            else None
        ),
    )


@router.get("/countries", response_model=list[AfricaCountryOption])
def list_countries(db: Session = Depends(get_db)):
    """Guessable pool (id + name only — no ranks or hints)."""
    return [
        AfricaCountryOption(country_id=c.country_id, name=c.name)
        for c in services.list_africa_countries(db)
    ]


@router.post("/games", response_model=AfricaGameStateResponse, status_code=201)
def start_game(payload: AfricaStartRequest, db: Session = Depends(get_db)):
    try:
        data = services.start_africa_game(db, payload.visitor_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _to_state(data)


@router.get("/games/{game_id}", response_model=AfricaGameStateResponse)
def get_game_state(
    game_id: str,
    visitor_id: str = Query(max_length=64),
    db: Session = Depends(get_db),
):
    try:
        data = services.get_africa_game_state(db, game_id, visitor_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _to_state(data)


@router.post("/games/{game_id}/guess", response_model=AfricaGameStateResponse)
def submit_guess(
    game_id: str, payload: AfricaGuessRequest, db: Session = Depends(get_db)
):
    try:
        data = services.submit_africa_guess(
            db, game_id, payload.visitor_id, payload.guessed_country_id
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _to_state(data)


@router.post("/games/{game_id}/answer", response_model=AfricaAnswerResponse)
def reveal_answer(
    game_id: str, payload: AfricaHintRequest, db: Session = Depends(get_db)
):
    try:
        answer = services.reveal_africa_answer(db, game_id, payload.visitor_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return AfricaAnswerResponse(answer=answer)


@router.post("/games/{game_id}/hint", response_model=AfricaGameStateResponse)
def reveal_hint(
    game_id: str, payload: AfricaHintRequest, db: Session = Depends(get_db)
):
    try:
        data = services.reveal_next_africa_hint(db, game_id, payload.visitor_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _to_state(data)
