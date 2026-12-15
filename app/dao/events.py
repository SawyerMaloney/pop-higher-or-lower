"""Telemetry/event-log persistence (flush-only)."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import Country, DailyAttempt, Event, Player, Score


# --- events (telemetry) ----------------------------------------------------

def add_event(
    db: Session,
    event_type: str,
    *,
    session_id: str | None = None,
    player_id: int | None = None,
    score_id: int | None = None,
    streak: int | None = None,
    details: dict | None = None,
) -> Event:
    """Insert an event row and flush (caller commits, per flush-only policy)."""
    cleaned = event_type.strip()
    if not cleaned:
        raise ValueError("event_type must not be blank")
    event = Event(
        event_type=cleaned,
        session_id=session_id.strip() if session_id else None,
        player_id=player_id,
        score_id=score_id,
        streak=streak,
        details=details,
    )
    db.add(event)
    db.flush()
    return event


def _event_filters(event_type, session_id, player_id):
    filters = []
    if event_type:
        filters.append(Event.event_type == event_type)
    if session_id:
        filters.append(Event.session_id == session_id)
    if player_id is not None:
        filters.append(Event.player_id == player_id)
    return filters


def list_events(
    db: Session,
    *,
    event_type: str | None = None,
    session_id: str | None = None,
    player_id: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Event]:
    """Events newest first, with player/score eager-loaded for display."""
    stmt = select(Event).where(*_event_filters(event_type, session_id, player_id))
    stmt = (
        stmt.order_by(Event.created_at.desc(), Event.id.desc())
        .limit(limit)
        .offset(offset)
        .options(selectinload(Event.player), selectinload(Event.score))
    )
    return list(db.scalars(stmt))


def count_events(
    db: Session,
    *,
    event_type: str | None = None,
    session_id: str | None = None,
    player_id: int | None = None,
) -> int:
    stmt = (
        select(func.count())
        .select_from(Event)
        .where(*_event_filters(event_type, session_id, player_id))
    )
    return db.scalars(stmt).one()


def list_events_for_session(db: Session, session_id: str) -> list[Event]:
    """All events for one session, chronological (insertion) order."""
    stmt = (
        select(Event)
        .where(Event.session_id == session_id)
        .order_by(Event.id.asc())
    )
    return list(db.scalars(stmt))


def list_events_since(db: Session, since=None) -> list[Event]:
    """Events at/after `since` (naive UTC), chronological order."""
    stmt = select(Event).options(selectinload(Event.player), selectinload(Event.score))
    if since is not None:
        stmt = stmt.where(Event.created_at >= since)
    stmt = stmt.order_by(Event.id.asc())
    return list(db.scalars(stmt))


def list_guess_events_for_visitor(db: Session, visitor_id: str) -> list[Event]:
    """All guess_made events for a visitor, chronological (insertion) order.

    Visitor id lives in details JSON, so this filters in Python; fine at
    current scale and avoids JSON dialect assumptions.
    """
    stmt = (
        select(Event)
        .where(Event.event_type == "guess_made")
        .order_by(Event.id.asc())
    )
    return [
        e
        for e in db.scalars(stmt)
        if e.details and e.details.get("visitor_id") == visitor_id
    ]


def list_event_types(db: Session) -> list[str]:
    return list(db.scalars(select(Event.event_type).distinct().order_by(Event.event_type)))


