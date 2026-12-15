"""Daily-attempt persistence (flush-only)."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import Country, DailyAttempt, Event, Player, Score


# --- daily attempts --------------------------------------------------------

def add_daily_attempt(
    db: Session,
    *,
    eastern_date: str,
    theme_slug: str,
    visitor_id: str,
    session_id: str | None,
    is_ranked: bool,
    pairs: list[dict],
) -> DailyAttempt:
    """Insert a daily attempt and flush. `pairs` is list[CountryPair] dumps."""
    attempt = DailyAttempt(
        eastern_date=eastern_date,
        theme_slug=theme_slug,
        visitor_id=visitor_id.strip(),
        session_id=session_id.strip() if session_id else None,
        is_ranked=is_ranked,
        pairs=pairs,
    )
    db.add(attempt)
    db.flush()
    return attempt


def get_daily_attempt(db: Session, attempt_id: int) -> DailyAttempt | None:
    return db.scalars(select(DailyAttempt).where(DailyAttempt.id == attempt_id)).first()


def get_ranked_daily_attempt(
    db: Session, eastern_date: str, visitor_id: str
) -> DailyAttempt | None:
    stmt = select(DailyAttempt).where(
        DailyAttempt.eastern_date == eastern_date,
        DailyAttempt.visitor_id == visitor_id.strip(),
        DailyAttempt.is_ranked.is_(True),
    )
    return db.scalars(stmt).first()


def list_attempts_for_visitor(
    db: Session, eastern_date: str, visitor_id: str, *, ranked_only: bool = False
) -> list[DailyAttempt]:
    """All of a visitor's attempts for a date, oldest first (run order)."""
    stmt = select(DailyAttempt).where(
        DailyAttempt.eastern_date == eastern_date,
        DailyAttempt.visitor_id == visitor_id.strip(),
    )
    if ranked_only:
        stmt = stmt.where(DailyAttempt.is_ranked.is_(True))
    return list(db.scalars(stmt.order_by(DailyAttempt.id.asc())))


def list_attempts_for_date(
    db: Session, eastern_date: str, *, ranked_only: bool = False
) -> list[DailyAttempt]:
    """All attempts for a date, oldest first."""
    stmt = select(DailyAttempt).where(DailyAttempt.eastern_date == eastern_date)
    if ranked_only:
        stmt = stmt.where(DailyAttempt.is_ranked.is_(True))
    return list(db.scalars(stmt.order_by(DailyAttempt.id.asc())))


def update_daily_progress(
    db: Session,
    attempt: DailyAttempt,
    *,
    current_index: int,
    correct_count: int,
    status: str,
    finished_at=None,
) -> DailyAttempt:
    attempt.current_index = current_index
    attempt.correct_count = correct_count
    attempt.status = status
    if finished_at is not None:
        attempt.finished_at = finished_at
    db.flush()
    return attempt


def set_daily_player_name(
    db: Session, attempt_id: int, player_name: str
) -> DailyAttempt | None:
    cleaned = player_name.strip()
    if not cleaned:
        raise ValueError("player_name must not be blank")
    attempt = get_daily_attempt(db, attempt_id)
    if attempt is None:
        return None
    attempt.player_name = cleaned
    db.flush()
    return attempt


def list_daily_perfects(db: Session, eastern_date: str) -> list[DailyAttempt]:
    """Ranked perfect attempts for a date, fastest duration first."""
    duration = func.julianday(DailyAttempt.finished_at) - func.julianday(DailyAttempt.started_at)
    stmt = (
        select(DailyAttempt)
        .where(
            DailyAttempt.eastern_date == eastern_date,
            DailyAttempt.is_ranked.is_(True),
            DailyAttempt.status == "perfect",
            DailyAttempt.finished_at.is_not(None),
        )
        .order_by(duration.asc(), DailyAttempt.finished_at.asc(), DailyAttempt.id.asc())
    )
    return list(db.scalars(stmt))


def list_daily_finished_ranked(db: Session, eastern_date: str) -> list[DailyAttempt]:
    """Finished (perfect or lost) ranked attempts for a date."""
    stmt = (
        select(DailyAttempt)
        .where(
            DailyAttempt.eastern_date == eastern_date,
            DailyAttempt.is_ranked.is_(True),
            DailyAttempt.status.in_(["perfect", "lost"]),
        )
        .order_by(DailyAttempt.id.asc())
    )
    return list(db.scalars(stmt))


