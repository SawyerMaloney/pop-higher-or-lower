"""Telemetry: allowlisted client beacons and the internal event log."""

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


# --- telemetry -------------------------------------------------------------

CLIENT_EVENT_TYPES = frozenset({"page_viewed", "session_ended", "client_error"})


def record_client_event(
    db: Session,
    event_type: str,
    *,
    session_id: str | None = None,
    visitor_id: str | None = None,
    details: dict | None = None,
) -> Event:
    """Persist a client-originated beacon event (allowlisted types only)."""
    if event_type not in CLIENT_EVENT_TYPES:
        raise ValueError(f"unsupported client event type: {event_type!r}")
    merged_details = {**(details or {}), **({"visitor_id": visitor_id} if visitor_id else {})}
    try:
        event = dao.add_event(
            db, event_type, session_id=session_id, details=merged_details or None
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    return event


def get_event_log(
    db: Session,
    *,
    event_type: str | None = None,
    session_id: str | None = None,
    player_id: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Event], int]:
    """One page of the event log (newest first) plus the total match count."""
    if limit < 1:
        raise ValueError("limit must be >= 1")
    if offset < 0:
        raise ValueError("offset must be >= 0")
    limit = min(limit, 200)
    events = dao.list_events(
        db,
        event_type=event_type or None,
        session_id=session_id or None,
        player_id=player_id,
        limit=limit,
        offset=offset,
    )
    total = dao.count_events(
        db, event_type=event_type or None, session_id=session_id or None, player_id=player_id
    )
    return events, total


def list_event_types(db: Session) -> list[str]:
    return dao.list_event_types(db)


