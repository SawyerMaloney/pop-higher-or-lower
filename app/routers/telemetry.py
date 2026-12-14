from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import services
from app.db import get_db
from app.schemas import EventRead, TelemetryCreate

router = APIRouter(prefix="/api/telemetry", tags=["telemetry"])


@router.post("", response_model=EventRead, status_code=201)
def record_client_event(payload: TelemetryCreate, db: Session = Depends(get_db)):
    """Persist an allowlisted client beacon event."""
    try:
        return services.record_client_event(
            db,
            payload.event_type,
            session_id=payload.session_id,
            visitor_id=payload.visitor_id,
            details=payload.details,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
