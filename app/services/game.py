"""Free-play engine: session start, guesses, flat-random replacement
draws (departed-country cooldown only), continent sets."""

import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import dao
from app.models import Country, Event, Player, Score
from app.sets import (
    CONTINENTS,
    MISSED_LABEL,
    MISSED_MIN_COUNTRIES,
    MISSED_SLUG,
    WORLD_SLUG,
    normalize_set_slug,
)
from app.services.core import resolve_pair

RECENTLY_DEPARTED_COOLDOWN = 20


@dataclass(frozen=True)
class GuessResult:
    selected: Country
    other: Country
    correct: bool
    replacement: Country | None  # only when correct
    replaced_country_id: int | None  # country the replacement takes over from
    score: int = 0  # streak after this guess
    next_pair: tuple[Country, Country] | None = None  # (staying, incoming) when correct


def _recently_departed_ids(
    db: Session, session_id: str | None, cooldown: int = RECENTLY_DEPARTED_COOLDOWN
) -> list[int]:
    """Ids replaced out of this session, most recent last (from telemetry)."""
    if not session_id:
        return []
    departed: list[int] = []
    for event in dao.list_events_for_session(db, session_id):
        if event.event_type == "guess_made" and event.details:
            replaced_id = event.details.get("replaced_country_id")
            if replaced_id is not None:
                departed.append(int(replaced_id))
    if cooldown <= 0:
        return []
    return departed[-cooldown:]


def missed_country_ids(db: Session, visitor_id: str | None) -> list[int]:
    """The visitor's Second Looks pool: both countries from every pair
    they guessed wrong, minus any involved in a pair guessed correctly
    since. Chronological over their guess_made events."""
    if not visitor_id:
        return []
    pool: set[int] = set()
    for event in dao.list_guess_events_for_visitor(db, visitor_id):
        details = event.details or {}
        selected_id = details.get("selected_country_id")
        other_id = details.get("other_country_id")
        if selected_id is None or other_id is None:
            continue
        pair = {int(selected_id), int(other_id)}
        if details.get("correct"):
            pool -= pair
        else:
            pool |= pair
    return sorted(pool)


def _draw_replacement(
    db: Session,
    exclude: set[int],
    continent: str | None = None,
    country_ids: list[int] | None = None,
) -> Country | None:
    """Flat random draw from the pool (continent / explicit ids),
    excluding `exclude`. No difficulty band: the population scale
    should move freely round to round instead of orbiting the staying
    country. """
    candidates = dao.get_random_countries(
        db, limit=1, exclude_ids=exclude, continent=continent,
        country_ids=country_ids,
    )
    return candidates[0] if candidates else None


def list_sets(db: Session, visitor_id: str | None = None) -> list[dict]:
    """Playable sets for the picker: World plus each continent, with counts."""
    out = [
        {"slug": WORLD_SLUG, "label": "World", "country_count": dao.count_countries(db)}
    ]
    for slug, label in CONTINENTS.items():
        out.append(
            {
                "slug": slug,
                "label": label,
                "country_count": dao.count_countries_by_continent(db, slug),
            }
        )
    missed = missed_country_ids(db, visitor_id)
    if len(missed) >= MISSED_MIN_COUNTRIES:
        out.append(
            {
                "slug": MISSED_SLUG,
                "label": MISSED_LABEL,
                "country_count": len(missed),
            }
        )
    return out


def start_game(
    db: Session,
    set_slug: str | None = None,
    visitor_id: str | None = None,
) -> list[Country]:
    """Two distinct random countries for the opening pair."""
    slug = normalize_set_slug(set_slug, allow_missed=True)
    if slug == MISSED_SLUG:
        pool_ids = missed_country_ids(db, visitor_id)
        if len(pool_ids) < 2:
            raise ValueError("not enough missed countries yet")
        countries = dao.get_random_countries(db, limit=2, country_ids=pool_ids)
    else:
        continent = None if slug == WORLD_SLUG else slug
        countries = dao.get_random_countries(db, limit=2, continent=continent)
    if len(countries) < 2:
        raise ValueError("not enough countries to start a game")
    return countries


def start_game_with_session(
    db: Session,
    *,
    session_id: str | None = None,
    visitor_id: str | None = None,
    source: str = "initial",
    set_slug: str | None = None,
) -> tuple[str, list[Country]]:
    """Start a game and log `game_started` under a session id.

    Uses the client's session id when supplied (so page_viewed and later
    guesses correlate), otherwise mints one. Returns (session_id, pair).
    """
    countries = start_game(db, set_slug=set_slug, visitor_id=visitor_id)
    sid = session_id.strip() if session_id and session_id.strip() else str(uuid.uuid4())
    try:
        dao.add_event(
            db,
            "game_started",
            session_id=sid,
            details={
                "set_slug": normalize_set_slug(set_slug, allow_missed=True),
                "source": source,
                "country_ids": [c.id for c in countries],
                "countries": [c.name for c in countries],
                **({"visitor_id": visitor_id} if visitor_id else {}),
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
    visitor_id: str | None = None,
    streak_before: int = 0,
    set_slug: str | None = None,
) -> GuessResult:
    """Validate a guess server-side against the stored populations.

    Correct means the selected population is the higher of the two (ties
    count as correct — the current dataset has no tied populations).

    On a correct guess, a replacement country (neither of the pair, and
    not one of the last 20 countries to leave this session) is drawn to
    take the place of the country that has been on screen the longest, so
    a high-population incumbent cannot stay indefinitely and departed
    countries cannot immediately resurface. The draw is flat random
    from the pool (no difficulty band). Ties in time on screen go to
    the loser. On a wrong guess, None.
    """
    if selected_rounds_on_screen < 0 or other_rounds_on_screen < 0:
        raise ValueError("rounds on screen must be >= 0")
    if streak_before < 0:
        raise ValueError("streak must be >= 0")

    slug = normalize_set_slug(set_slug, allow_missed=True)
    continent = None if slug in (WORLD_SLUG, MISSED_SLUG) else slug
    missed_ids = (
        missed_country_ids(db, visitor_id) if slug == MISSED_SLUG else None
    )
    resolved = resolve_pair(db, selected_id, other_id)
    selected, other = resolved.selected, resolved.other
    if continent is not None and (
        selected.continent != continent or other.continent != continent
    ):
        raise ValueError("selected countries are not in the chosen set")
    if missed_ids is not None and not {selected.id, other.id} <= set(missed_ids):
        raise ValueError("selected countries are not in the chosen set")
    correct = resolved.correct
    replacement = None
    replaced_country_id = None
    next_pair = None
    if correct:
        if selected_rounds_on_screen > other_rounds_on_screen:
            longest_on_screen = selected
        elif other_rounds_on_screen > selected_rounds_on_screen:
            longest_on_screen = other
        else:
            longest_on_screen = other  # tie: the loser is replaced
        replaced_country_id = longest_on_screen.id
        # The country that stays; the incoming one is drawn flat-random.
        anchor = other if longest_on_screen is selected else selected
        # Session cooldown: don't resurrect recently departed countries.
        # In a continent set the pool may be smaller than the cooldown,
        # so cap it at pool_size // 3 (world pool keeps the full 20).
        if missed_ids is not None:
            effective_cooldown = min(
                RECENTLY_DEPARTED_COOLDOWN, max(0, len(missed_ids) // 3)
            )
        elif continent is not None:
            pool_size = dao.count_countries_by_continent(db, continent)
            effective_cooldown = min(
                RECENTLY_DEPARTED_COOLDOWN, max(0, pool_size // 3)
            )
        else:
            effective_cooldown = RECENTLY_DEPARTED_COOLDOWN
        exclude = {selected.id, other.id} | set(
            _recently_departed_ids(db, session_id, effective_cooldown)
        )
        replacement = _draw_replacement(
            db, exclude, continent=continent, country_ids=missed_ids
        )
        if replacement is None:
            candidates = dao.get_random_countries(
                db, limit=1, exclude_ids={selected.id, other.id},
                continent=continent, country_ids=missed_ids,
            )
            replacement = candidates[0] if candidates else None
        if replacement is not None:
            next_pair = (anchor, replacement)

    streak_after = streak_before + 1 if correct else streak_before
    details = {
        "set_slug": slug,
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
        **({"visitor_id": visitor_id} if visitor_id else {}),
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
        score=streak_after,
        next_pair=next_pair,
    )


