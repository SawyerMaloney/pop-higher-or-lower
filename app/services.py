"""Service layer: game-level operations over the DAO.

The service owns transactions. DAO functions flush only (see AGENTS.md);
services commit once per operation and roll back on error. No HTTP types
here — routers translate ValueError into status codes.
"""

from dataclasses import dataclass
import uuid

from sqlalchemy.orm import Session

from app import dao
from app.models import Country, Event, Score

MAX_LEADERBOARD_LIMIT = 100


def record_game_over(
    db: Session, player_name: str, streak: int, session_id: str | None = None
) -> Score:
    """Record a finished game's streak for a player, atomically.

    Creates the player on first sight (get-or-create by name), appends the
    score through the relationship, and commits both writes together.
    """
    cleaned = player_name.strip()
    if not cleaned:
        raise ValueError("player_name must not be blank")
    if streak < 0:
        raise ValueError("streak must be >= 0")

    try:
        player = dao.get_or_create_player(db, cleaned)
        score = dao.add_score_for_player(db, player, streak)
        dao.add_event(
            db,
            "score_saved",
            session_id=session_id,
            player_id=player.id,
            score_id=score.id,
            streak=streak,
            details={"player_name": cleaned},
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    return score


def get_leaderboard(db: Session, limit: int = 10) -> list[Score]:
    """Top individual streaks, highest first (earlier run wins ties)."""
    if limit < 1:
        raise ValueError("limit must be >= 1")
    return dao.top_scores(db, limit=min(limit, MAX_LEADERBOARD_LIMIT))


# --- telemetry -------------------------------------------------------------

CLIENT_EVENT_TYPES = frozenset({"page_viewed", "session_ended", "client_error"})


def record_client_event(
    db: Session,
    event_type: str,
    *,
    session_id: str | None = None,
    details: dict | None = None,
) -> Event:
    """Persist a client-originated beacon event (allowlisted types only)."""
    if event_type not in CLIENT_EVENT_TYPES:
        raise ValueError(f"unsupported client event type: {event_type!r}")
    try:
        event = dao.add_event(db, event_type, session_id=session_id, details=details)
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


# --- game ------------------------------------------------------------------

@dataclass(frozen=True)
class GuessResult:
    selected: Country
    other: Country
    correct: bool
    replacement: Country | None  # only when correct
    replaced_country_id: int | None  # country the replacement takes over from


def start_game(db: Session) -> list[Country]:
    """Two distinct random countries for the opening pair."""
    countries = dao.get_random_countries(db, limit=2)
    if len(countries) < 2:
        raise ValueError("not enough countries to start a game")
    return countries


def start_game_with_session(
    db: Session, *, session_id: str | None = None, source: str = "initial"
) -> tuple[str, list[Country]]:
    """Start a game and log `game_started` under a session id.

    Uses the client's session id when supplied (so page_viewed and later
    guesses correlate), otherwise mints one. Returns (session_id, pair).
    """
    countries = start_game(db)
    sid = session_id.strip() if session_id and session_id.strip() else str(uuid.uuid4())
    try:
        dao.add_event(
            db,
            "game_started",
            session_id=sid,
            details={
                "source": source,
                "country_ids": [c.id for c in countries],
                "countries": [c.name for c in countries],
            },
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    return sid, countries


def make_guess(
    db: Session,
    selected_id: int,
    other_id: int,
    selected_rounds_on_screen: int = 0,
    other_rounds_on_screen: int = 0,
    *,
    session_id: str | None = None,
    streak_before: int = 0,
) -> GuessResult:
    """Validate a guess server-side against the stored populations.

    Correct means the selected population is the higher of the two (ties
    count as correct — the current dataset has no tied populations).

    On a correct guess, a replacement country (neither of the pair) is
    drawn to take the place of the country that has been on screen the
    longest, so a high-population incumbent cannot stay indefinitely.
    Ties in time on screen go to the loser. On a wrong guess, None.
    """
    if selected_id == other_id:
        raise ValueError("selected and other countries must differ")
    if selected_rounds_on_screen < 0 or other_rounds_on_screen < 0:
        raise ValueError("rounds on screen must be >= 0")
    if streak_before < 0:
        raise ValueError("streak must be >= 0")

    selected = dao.get_country(db, selected_id)
    if selected is None:
        raise LookupError(f"country {selected_id} not found")
    other = dao.get_country(db, other_id)
    if other is None:
        raise LookupError(f"country {other_id} not found")

    correct = selected.population >= other.population
    replacement = None
    replaced_country_id = None
    if correct:
        if selected_rounds_on_screen > other_rounds_on_screen:
            longest_on_screen = selected
        elif other_rounds_on_screen > selected_rounds_on_screen:
            longest_on_screen = other
        else:
            longest_on_screen = other  # tie: the loser is replaced
        replaced_country_id = longest_on_screen.id
        candidates = dao.get_random_countries(
            db, limit=1, exclude_ids={selected.id, other.id}
        )
        replacement = candidates[0] if candidates else None

    streak_after = streak_before + 1 if correct else streak_before
    details = {
        "selected_country_id": selected.id,
        "selected_country": selected.name,
        "selected_population": selected.population,
        "other_country_id": other.id,
        "other_country": other.name,
        "other_population": other.population,
        "selected_rounds_on_screen": selected_rounds_on_screen,
        "other_rounds_on_screen": other_rounds_on_screen,
        "correct": correct,
        "streak_before": streak_before,
        "streak_after": streak_after,
        "replacement_country_id": replacement.id if replacement else None,
        "replacement_country": replacement.name if replacement else None,
        "replaced_country_id": replaced_country_id,
    }
    try:
        dao.add_event(
            db, "guess_made", session_id=session_id, streak=streak_after, details=details
        )
        if not correct:
            dao.add_event(
                db,
                "game_over",
                session_id=session_id,
                streak=streak_after,
                details=details,
            )
        db.commit()
    except Exception:
        db.rollback()
        raise

    return GuessResult(
        selected=selected,
        other=other,
        correct=correct,
        replacement=replacement,
        replaced_country_id=replaced_country_id,
    )
