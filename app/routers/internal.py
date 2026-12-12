"""Password-gated internal pages (event log).

Authentication is HTTP Basic against the INTERNAL_PASSWORD env var.
Fail-closed: if the env var is unset the routes respond 404, revealing
nothing. Set INTERNAL_PASSWORD in the environment (never in the repo).
"""

import os
import secrets
from pathlib import Path
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app import services
from app.db import get_db

router = APIRouter(prefix="/internal", tags=["internal"])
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


def _page_url(*, event_type, session_id, player_id, limit, offset) -> str:
    params = [("limit", limit), ("offset", offset)]
    if event_type:
        params.append(("event_type", event_type))
    if session_id:
        params.append(("session_id", session_id))
    if player_id is not None:
        params.append(("player_id", player_id))
    return "/internal/events?" + urlencode(params)


@router.get("/events", dependencies=[Depends(require_internal)])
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
    prev_url = (
        _page_url(
            event_type=event_type, session_id=session_id, player_id=player_id,
            limit=limit, offset=max(0, offset - limit),
        )
        if offset > 0
        else None
    )
    next_url = (
        _page_url(
            event_type=event_type, session_id=session_id, player_id=player_id,
            limit=limit, offset=offset + limit,
        )
        if offset + len(events) < total
        else None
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
            "event_types": services.list_event_types(db),
            "filter_types": [
                "page_viewed", "game_started", "guess_made", "game_over",
                "score_saved", "session_ended", "client_error",
            ],
            "prev_url": prev_url,
            "next_url": next_url,
        },
    )
