"""Password-gated internal admin pages (event log, players, scores).

Authentication is HTTP Basic against the INTERNAL_PASSWORD env var.
Fail-closed: if the env var is unset the routes respond 404, revealing
nothing. Set INTERNAL_PASSWORD in the environment (never in the repo).
"""

import os
import secrets
from pathlib import Path
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app import services
from app.db import get_db

templates = Jinja2Templates(directory=Path(__file__).resolve().parent.parent / "templates")
security = HTTPBasic(auto_error=False)


def require_internal(
    credentials: HTTPBasicCredentials | None = Depends(security),
) -> bool:
    password = os.environ.get("INTERNAL_PASSWORD", "")
    if not password:
        raise HTTPException(status_code=404)
    if credentials is None or not secrets.compare_digest(credentials.password, password):
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing credentials",
            headers={"WWW-Authenticate": "Basic"},
        )
    return True


router = APIRouter(
    prefix="/internal", tags=["internal"], dependencies=[Depends(require_internal)]
)


def _page_url(path: str, params: dict) -> str:
    items = [(k, v) for k, v in params.items() if v is not None and v != ""]
    return path + ("?" + urlencode(items) if items else "")


def _pager(path: str, base_params: dict, *, limit: int, offset: int, shown: int, total: int):
    prev_url = (
        _page_url(path, {**base_params, "limit": limit, "offset": max(0, offset - limit)})
        if offset > 0
        else None
    )
    next_url = (
        _page_url(path, {**base_params, "limit": limit, "offset": offset + limit})
        if offset + shown < total
        else None
    )
    return prev_url, next_url


@router.get("")
@router.get("/")
def internal_home(request: Request, db: Session = Depends(get_db)):
    return templates.TemplateResponse(
        request=request,
        name="internal/index.html",
        context={"counts": services.internal_counts(db)},
    )


@router.get("/metrics")
def metrics_page(
    request: Request,
    db: Session = Depends(get_db),
    days: int = Query(default=30, ge=1, le=365),
):
    return templates.TemplateResponse(
        request=request,
        name="internal/metrics.html",
        context={"metrics": services.get_dashboard_metrics(db, days=days), "days": days},
    )


@router.get("/metrics.json")
def metrics_json(
    db: Session = Depends(get_db),
    days: int = Query(default=30, ge=1, le=365),
):
    return services.get_dashboard_metrics(db, days=days)


# --- event log ---------------------------------------------------------------


@router.get("/events")
def event_log_page(
    request: Request,
    db: Session = Depends(get_db),
    event_type: str | None = Query(default=None),
    session_id: str | None = Query(default=None, max_length=64),
    player_id: int | None = Query(default=None, ge=1),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    events, total = services.get_event_log(
        db,
        event_type=event_type,
        session_id=session_id,
        player_id=player_id,
        limit=limit,
        offset=offset,
    )
    prev_url, next_url = _pager(
        "/internal/events",
        {"event_type": event_type, "session_id": session_id, "player_id": player_id},
        limit=limit, offset=offset, shown=len(events), total=total,
    )
    return templates.TemplateResponse(
        request=request,
        name="internal/events.html",
        context={
            "events": events,
            "total": total,
            "limit": limit,
            "offset": offset,
            "event_type": event_type or "",
            "session_id": session_id or "",
            "player_id": player_id or "",
            "filter_types": [
                "page_viewed", "game_started", "guess_made", "game_over",
                "score_saved", "session_ended", "client_error",
            ],
            "prev_url": prev_url,
            "next_url": next_url,
        },
    )


# --- players -----------------------------------------------------------------


@router.get("/players")
def players_page(
    request: Request,
    db: Session = Depends(get_db),
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    summaries, total = services.search_players(db, q, limit=limit, offset=offset)
    prev_url, next_url = _pager(
        "/internal/players", {"q": q}, limit=limit, offset=offset,
        shown=len(summaries), total=total,
    )
    return templates.TemplateResponse(
        request=request,
        name="internal/players.html",
        context={
            "summaries": summaries,
            "total": total,
            "q": q or "",
            "limit": limit,
            "offset": offset,
            "prev_url": prev_url,
            "next_url": next_url,
        },
    )


def _render_player_detail(request, db, player_id, *, error=None, status_code=200):
    detail = services.get_player_detail(db, player_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="player not found")
    return templates.TemplateResponse(
        request=request,
        name="internal/player_detail.html",
        context={"detail": detail, "error": error},
        status_code=status_code,
    )


@router.get("/players/{player_id}")
def player_detail_page(player_id: int, request: Request, db: Session = Depends(get_db)):
    return _render_player_detail(request, db, player_id)


@router.post("/players/{player_id}/edit")
def edit_player(
    player_id: int,
    request: Request,
    db: Session = Depends(get_db),
    name: str = Form(..., max_length=100),
):
    try:
        updated = services.update_player(db, player_id, name)
    except ValueError as exc:
        return _render_player_detail(request, db, player_id, error=str(exc), status_code=422)
    if updated is None:
        raise HTTPException(status_code=404, detail="player not found")
    return RedirectResponse(f"/internal/players/{player_id}", status_code=303)


@router.post("/players/{player_id}/delete")
def delete_player(player_id: int, db: Session = Depends(get_db)):
    if not services.delete_player(db, player_id):
        raise HTTPException(status_code=404, detail="player not found")
    return RedirectResponse("/internal/players", status_code=303)


# --- scores ------------------------------------------------------------------


@router.get("/scores")
def scores_page(
    request: Request,
    db: Session = Depends(get_db),
    q: str | None = Query(default=None, max_length=100),
    player_id: int | None = Query(default=None, ge=1),
    min_streak: int | None = Query(default=None, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    scores, total = services.search_scores(
        db, query=q, player_id=player_id, min_streak=min_streak,
        limit=limit, offset=offset,
    )
    prev_url, next_url = _pager(
        "/internal/scores",
        {"q": q, "player_id": player_id, "min_streak": min_streak},
        limit=limit, offset=offset, shown=len(scores), total=total,
    )
    return templates.TemplateResponse(
        request=request,
        name="internal/scores.html",
        context={
            "scores": scores,
            "total": total,
            "q": q or "",
            "player_id": player_id or "",
            "min_streak": min_streak if min_streak is not None else "",
            "limit": limit,
            "offset": offset,
            "prev_url": prev_url,
            "next_url": next_url,
        },
    )


def _render_score_detail(request, db, score_id, *, error=None, status_code=200):
    score = services.get_score_detail(db, score_id)
    if score is None:
        raise HTTPException(status_code=404, detail="score not found")
    return templates.TemplateResponse(
        request=request,
        name="internal/score_detail.html",
        context={"score": score, "error": error},
        status_code=status_code,
    )


@router.get("/scores/{score_id}")
def score_detail_page(score_id: int, request: Request, db: Session = Depends(get_db)):
    return _render_score_detail(request, db, score_id)


@router.post("/scores/{score_id}/edit")
def edit_score(
    score_id: int,
    request: Request,
    db: Session = Depends(get_db),
    streak: int = Form(..., ge=0),
):
    try:
        updated = services.update_score(db, score_id, streak)
    except ValueError as exc:
        return _render_score_detail(request, db, score_id, error=str(exc), status_code=422)
    if updated is None:
        raise HTTPException(status_code=404, detail="score not found")
    return RedirectResponse(f"/internal/scores/{score_id}", status_code=303)


@router.post("/scores/{score_id}/delete")
def delete_score(
    score_id: int,
    db: Session = Depends(get_db),
    return_to: str | None = Form(default=None),
):
    score = services.get_score_detail(db, score_id)
    if score is None:
        raise HTTPException(status_code=404, detail="score not found")
    player_id = score.player_id
    services.delete_score(db, score_id)
    if return_to == "player":
        return RedirectResponse(f"/internal/players/{player_id}", status_code=303)
    return RedirectResponse("/internal/scores", status_code=303)
