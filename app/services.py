"""Service layer: game-level operations over the DAO.

The service owns transactions. DAO functions flush only (see AGENTS.md);
services commit once per operation and roll back on error. No HTTP types
here — routers translate ValueError into status codes.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import math
import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import dao
from app.models import Country, Event, Player, Score
from app.sets import CONTINENTS, WORLD_SLUG, normalize_set_slug

MAX_LEADERBOARD_LIMIT = 100
RECENTLY_DEPARTED_COOLDOWN = 20

# Difficulty scaling: the replacement is drawn within a symmetric
# population-ratio band around the surviving country. The band starts at
# +Infinity (any country) and shrinks with the streak toward +/-12%
# (ratio 0.88..1.12) along an exponential curve, so early rounds have a
# wide pool of candidates and late rounds force close calls.
DIFFICULTY_MIN_RATIO = 0.12
DIFFICULTY_DECAY = 0.12
# Minimum number of in-band candidates required before accepting a draw;
# below this the band widens x1.5 and retries (up to MAX_BAND_WIDENINGS).
# Kept small: at the +/-12% floor the real 207-country pool has a median
# of only ~6 in-band neighbours per anchor (14 anchors have none), so a
# larger minimum would widen almost every late draw and defeat the floor.
DIFFICULTY_MIN_CANDIDATES = 4
DIFFICULTY_MAX_WIDENINGS = 6


def record_game_over(
    db: Session,
    player_name: str,
    streak: int,
    session_id: str | None = None,
    visitor_id: str | None = None,
    set_slug: str | None = None,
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
    slug = normalize_set_slug(set_slug)
    stored_slug = None if slug == WORLD_SLUG else slug

    try:
        player = dao.get_or_create_player(db, cleaned)
        score = dao.add_score_for_player(db, player, streak, set_slug=stored_slug)
        dao.add_event(
            db,
            "score_saved",
            session_id=session_id,
            player_id=player.id,
            score_id=score.id,
            streak=streak,
            details={"player_name": cleaned, **({"visitor_id": visitor_id} if visitor_id else {}), **({"set_slug": stored_slug} if stored_slug else {})},
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    return score


def get_leaderboard(
    db: Session, limit: int = 10, set_slug: str | None = None
) -> list[Score]:
    """Top individual streaks, highest first (earlier run wins ties).

    Scoped to one set (default World) via normalize_set_slug.
    """
    if limit < 1:
        raise ValueError("limit must be >= 1")
    slug = normalize_set_slug(set_slug)
    return dao.top_scores(
        db, limit=min(limit, MAX_LEADERBOARD_LIMIT), set_slug=slug
    )


EASTERN = ZoneInfo("America/New_York")
LEADERBOARD_WINDOWS = ("daily", "weekly", "all_time")


def leaderboard_window_start(window: str, now: datetime | None = None) -> datetime | None:
    """Naive-UTC start instant for a reset window (midnight Eastern).

    daily: today 00:00 America/New_York. weekly: this Monday 00:00.
    all_time: None (unbounded).
    """
    if window not in LEADERBOARD_WINDOWS:
        raise ValueError(f"unknown leaderboard window: {window!r}")
    if window == "all_time":
        return None
    now_utc = now or datetime.now(timezone.utc)
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    local = now_utc.astimezone(EASTERN)
    if window == "daily":
        start_date = local.date()
    else:  # weekly: Monday of this week
        start_date = local.date() - timedelta(days=local.weekday())
    start_local = datetime.combine(start_date, datetime.min.time(), tzinfo=EASTERN)
    return start_local.astimezone(timezone.utc).replace(tzinfo=None)


def get_leaderboard_window(
    db: Session,
    window: str = "all_time",
    limit: int = 10,
    *,
    now: datetime | None = None,
    set_slug: str | None = None,
) -> list[Score]:
    """Top individual streaks within a reset window, scoped to one set."""
    if limit < 1:
        raise ValueError("limit must be >= 1")
    slug = normalize_set_slug(set_slug)
    since = leaderboard_window_start(window, now)
    return dao.top_scores(
        db, limit=min(limit, MAX_LEADERBOARD_LIMIT), since=since, set_slug=slug
    )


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


# --- game ------------------------------------------------------------------

@dataclass(frozen=True)
class ResolvedPair:
    """A validated pair with the guess resolved against DB populations."""

    selected: Country
    other: Country

    @property
    def correct(self) -> bool:
        return self.selected.population >= self.other.population


def resolve_pair(db: Session, selected_id: int, other_id: int) -> ResolvedPair:
    """Load and validate a guessed pair (shared by free play and daily)."""
    if selected_id == other_id:
        raise ValueError("selected and other countries must differ")
    selected = dao.get_country(db, selected_id)
    if selected is None:
        raise LookupError(f"country {selected_id} not found")
    other = dao.get_country(db, other_id)
    if other is None:
        raise LookupError(f"country {other_id} not found")
    return ResolvedPair(selected=selected, other=other)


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


def difficulty_band_width(streak: int) -> float:
    """Symmetric ratio width at a streak: inf at 0, -> DIFFICULTY_MIN_RATIO.

    Exponential decay (half-life ~5.8 guesses) floored at the minimum:
    s=1 -> 0.89, s=5 -> 0.55, s=10 -> 0.30, s=20 -> 0.12 (floor).
    """
    if streak <= 0:
        return math.inf
    return max(DIFFICULTY_MIN_RATIO, math.exp(-DIFFICULTY_DECAY * streak))


def _draw_replacement(
    db: Session,
    anchor: Country,
    exclude: set[int],
    streak: int,
    continent: str | None = None,
) -> Country | None:
    """Draw within the difficulty band around `anchor`'s population.

    Widens the band (x1.5 per retry) when fewer than
    DIFFICULTY_MIN_CANDIDATES in-band, non-excluded countries exist, so
    the same close countries are not redrawn forever. Final fallback:
    the plain cooldown draw.
    """
    width = difficulty_band_width(streak)
    if math.isinf(width):
        candidates = dao.get_random_countries(
            db, limit=1, exclude_ids=exclude, continent=continent
        )
        return candidates[0] if candidates else None

    widens = 0
    while widens <= DIFFICULTY_MAX_WIDENINGS:
        low = int(anchor.population / (1.0 + width))
        high = int(anchor.population * (1.0 + width)) + 1
        pool = dao.get_random_countries(
            db, limit=1, exclude_ids=exclude, population_range=(low, high),
            continent=continent,
        )
        if pool:
            # Count probe: keep any in-band hit, but if the band is nearly
            # empty the same few countries would recur; widen instead.
            in_band = dao.get_random_countries(
                db, limit=DIFFICULTY_MIN_CANDIDATES, exclude_ids=exclude,
                population_range=(low, high), continent=continent,
            )
            if len(in_band) >= DIFFICULTY_MIN_CANDIDATES or widens == DIFFICULTY_MAX_WIDENINGS:
                return pool[0]
        width *= 1.5
        widens += 1

    candidates = dao.get_random_countries(
        db, limit=1, exclude_ids=exclude, continent=continent
    )
    return candidates[0] if candidates else None


def list_sets(db: Session) -> list[dict]:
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
    return out


def start_game(db: Session, set_slug: str | None = None) -> list[Country]:
    """Two distinct random countries for the opening pair."""
    slug = normalize_set_slug(set_slug)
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
    countries = start_game(db, set_slug=set_slug)
    sid = session_id.strip() if session_id and session_id.strip() else str(uuid.uuid4())
    try:
        dao.add_event(
            db,
            "game_started",
            session_id=sid,
            details={
                "set_slug": normalize_set_slug(set_slug),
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
    countries cannot immediately resurface. The draw is also difficulty-
    scaled: it comes from a population-ratio band around the staying
    country that narrows as the streak grows (see difficulty_band_width),
    widening back out if too few in-band candidates remain. Ties in time
    on screen go to the loser. On a wrong guess, None.
    """
    if selected_rounds_on_screen < 0 or other_rounds_on_screen < 0:
        raise ValueError("rounds on screen must be >= 0")
    if streak_before < 0:
        raise ValueError("streak must be >= 0")

    slug = normalize_set_slug(set_slug)
    continent = None if slug == WORLD_SLUG else slug
    resolved = resolve_pair(db, selected_id, other_id)
    selected, other = resolved.selected, resolved.other
    if continent is not None and (
        selected.continent != continent or other.continent != continent
    ):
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
        # The country that stays anchors the difficulty band for the draw.
        anchor = other if longest_on_screen is selected else selected
        # Session cooldown: don't resurrect recently departed countries.
        # In a continent set the pool may be smaller than the cooldown,
        # so cap it at pool_size // 3 (world pool keeps the full 20).
        if continent is not None:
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
            db, anchor, exclude, streak_before + 1, continent=continent
        )
        if replacement is None:
            candidates = dao.get_random_countries(
                db, limit=1, exclude_ids={selected.id, other.id},
                continent=continent,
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


# --- internal admin (players & scores) -------------------------------------

MAX_PAGE_LIMIT = 200


def _validate_pagination(limit: int, offset: int) -> tuple[int, int]:
    if limit < 1:
        raise ValueError("limit must be >= 1")
    if offset < 0:
        raise ValueError("offset must be >= 0")
    return min(limit, MAX_PAGE_LIMIT), offset


@dataclass(frozen=True)
class PlayerSummary:
    player: Player
    games: int
    best_streak: int


@dataclass(frozen=True)
class PlayerDetail:
    player: Player
    scores: list[Score]  # newest first
    best_streak: int


def search_players(
    db: Session, query: str | None = None, limit: int = 50, offset: int = 0
) -> tuple[list[PlayerSummary], int]:
    limit, offset = _validate_pagination(limit, offset)
    players = dao.search_players(db, query, limit=limit, offset=offset)
    total = dao.count_players(db, query)
    summaries = [
        PlayerSummary(
            player=p,
            games=len(p.scores),
            best_streak=max((s.streak for s in p.scores), default=0),
        )
        for p in players
    ]
    return summaries, total


def get_player_detail(db: Session, player_id: int) -> PlayerDetail | None:
    player = dao.get_player(db, player_id)
    if player is None:
        return None
    scores = dao.list_scores_for_player(db, player_id)
    return PlayerDetail(
        player=player,
        scores=scores,
        best_streak=max((s.streak for s in scores), default=0),
    )


def update_player(db: Session, player_id: int, name: str) -> Player | None:
    try:
        player = dao.update_player(db, player_id, name)
        if player is None:
            return None
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ValueError("a player with that name already exists") from None
    except Exception:
        db.rollback()
        raise
    return player


def delete_player(db: Session, player_id: int) -> bool:
    try:
        deleted = dao.delete_player(db, player_id)
        if deleted:
            db.commit()
    except Exception:
        db.rollback()
        raise
    return deleted


def search_scores(
    db: Session,
    *,
    query: str | None = None,
    player_id: int | None = None,
    min_streak: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Score], int]:
    limit, offset = _validate_pagination(limit, offset)
    if min_streak is not None and min_streak < 0:
        raise ValueError("min_streak must be >= 0")
    scores = dao.search_scores(
        db, query=query, player_id=player_id, min_streak=min_streak,
        limit=limit, offset=offset,
    )
    total = dao.count_scores(db, query=query, player_id=player_id, min_streak=min_streak)
    return scores, total


def get_score_detail(db: Session, score_id: int) -> Score | None:
    return dao.get_score(db, score_id)


def update_score(db: Session, score_id: int, streak: int) -> Score | None:
    try:
        score = dao.update_score(db, score_id, streak)
        if score is None:
            return None
        db.commit()
    except Exception:
        db.rollback()
        raise
    return score


def delete_score(db: Session, score_id: int) -> bool:
    try:
        deleted = dao.delete_score(db, score_id)
        if deleted:
            db.commit()
    except Exception:
        db.rollback()
        raise
    return deleted


# --- internal dashboard ------------------------------------------------------

def internal_counts(db: Session) -> dict:
    """Headline counts for the internal landing page."""
    return {
        "players": dao.count_players(db),
        "scores": dao.count_scores(db),
        "events": dao.count_events(db),
        "countries": dao.count_countries(db),
    }


def _event_visitor(event) -> str | None:
    if event.details:
        v = event.details.get("visitor_id")
        return v if v else None
    return None


def _window_stats(events: list) -> dict:
    sessions = {e.session_id for e in events if e.session_id}
    visitors = {v for e in events if (v := _event_visitor(e))}
    started = {e.session_id for e in events if e.event_type == "game_started" and e.session_id}
    guesses = [e for e in events if e.event_type == "guess_made"]
    saved = [e for e in events if e.event_type == "score_saved"]
    players = {e.player_id for e in saved if e.player_id is not None}
    return {
        "visitors": len(visitors),
        "sessions": len(sessions),
        "games_started": len(started),
        "guesses": len(guesses),
        "correct_rate": round(
            100 * sum(1 for g in guesses if (g.details or {}).get("correct")) / len(guesses), 1
        ) if guesses else 0,
        "scores_saved": len(saved),
        "distinct_players": len(players),
        "best_streak": max((e.streak or 0 for e in saved), default=0),
    }


def _bucket_counts(values: list[int]) -> list[dict]:
    buckets = [("0", 0, 0), ("1–2", 1, 2), ("3–5", 3, 5), ("6–10", 6, 10), ("11–20", 11, 20), ("21+", 21, None)]
    out = []
    for label, lo, hi in buckets:
        n = sum(1 for v in values if v >= lo and (hi is None or v <= hi))
        out.append({"label": label, "count": n})
    return out


def get_dashboard_metrics(db: Session, days: int = 30) -> dict:
    """Aggregate the event log into dashboard-ready metrics (JSON-safe dict)."""
    if days < 1:
        raise ValueError("days must be >= 1")
    days = min(days, 365)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    today = now.date()
    window_start_dt = datetime.combine(today - timedelta(days=days - 1), datetime.min.time())
    prev_start_dt = window_start_dt - timedelta(days=days)

    all_events = dao.list_events_since(db, None)
    window = [e for e in all_events if e.created_at >= window_start_dt]
    previous = [e for e in all_events if prev_start_dt <= e.created_at < window_start_dt]
    cur = _window_stats(window)
    prev = _window_stats(previous)
    deltas = {k: cur[k] - prev[k] for k in cur if k != "correct_rate"}

    # Daily series (zero-filled) for the activity chart.
    by_day: dict[str, list] = {}
    for e in window:
        by_day.setdefault(e.created_at.date().isoformat(), []).append(e)
    daily = []
    for i in range(days):
        d = today - timedelta(days=days - 1 - i)
        evts = by_day.get(d.isoformat(), [])
        daily.append({
            "date": d.isoformat(),
            "label": d.strftime("%b %-d"),
            "sessions": len({e.session_id for e in evts if e.session_id}),
            "games": len({e.session_id for e in evts if e.event_type == "game_started" and e.session_id}),
            "guesses": sum(1 for e in evts if e.event_type == "guess_made"),
        })
    daily_max = max((max(d["sessions"], d["games"]) for d in daily), default=0) or 1

    # Session-funnel: distinct sessions reaching each stage.
    def stage_sessions(etype):
        return {e.session_id for e in window if e.event_type == etype and e.session_id}
    funnel_stages = [
        ("Page viewed", stage_sessions("page_viewed")),
        ("Game started", stage_sessions("game_started")),
        ("Made a guess", stage_sessions("guess_made")),
        ("Game over", stage_sessions("game_over")),
        ("Score saved", stage_sessions("score_saved")),
    ]
    funnel = []
    prev_count = None
    for label, sess in funnel_stages:
        count = len(sess)
        funnel.append({
            "label": label,
            "count": count,
            "pct_of_first": round(100 * count / funnel_stages[0][1].__len__(), 1) if funnel_stages[0][1] else 0,
            "step_pct": round(100 * count / prev_count, 1) if prev_count else None,
        })
        prev_count = count

    # Guesses per session (sessions with no guesses included as 0).
    guess_counts = Counter(e.session_id for e in window if e.event_type == "guess_made" and e.session_id)
    all_sessions = {e.session_id for e in window if e.session_id}
    guesses_hist = _bucket_counts([guess_counts.get(s, 0) for s in all_sessions])

    # Streak distribution of saved scores.
    streak_hist = _bucket_counts([e.streak or 0 for e in window if e.event_type == "score_saved"])

    # Visitor behaviour: first-ever-seen (from all history) + sessions/visitor.
    first_seen: dict[str, datetime] = {}
    visitor_sessions: dict[str, set] = {}
    for e in all_events:
        v = _event_visitor(e)
        if not v:
            continue
        first_seen.setdefault(v, e.created_at)
        if e.created_at >= window_start_dt and e.session_id:
            visitor_sessions.setdefault(v, set()).add(e.session_id)
    new_visitors = sum(1 for v in visitor_sessions if first_seen.get(v, window_start_dt) >= window_start_dt)
    returning_visitors = len(visitor_sessions) - new_visitors
    sessions_per_visitor = _bucket_counts([len(s) for s in visitor_sessions.values()])
    # _bucket_counts buckets by value ranges; sessions-per-visitor wants 1/2/3/4+
    spv_counts = Counter(len(s) for s in visitor_sessions.values())
    sessions_per_visitor = [
        {"label": "1", "count": spv_counts.get(1, 0)},
        {"label": "2", "count": spv_counts.get(2, 0)},
        {"label": "3", "count": spv_counts.get(3, 0)},
        {"label": "4+", "count": sum(n for k, n in spv_counts.items() if k >= 4)},
    ]

    # Device split (first page_viewed viewport per session in window).
    device_by_session: dict[str, str] = {}
    for e in window:
        if e.event_type == "page_viewed" and e.session_id:
            device_by_session.setdefault(e.session_id, (e.details or {}).get("viewport") or "unknown")
    device_counts = Counter(device_by_session.values())
    device_total = sum(device_counts.values()) or 1
    device_split = [
        {"label": label, "count": device_counts.get(label, 0),
         "pct": round(100 * device_counts.get(label, 0) / device_total, 1)}
        for label in ("mobile", "desktop", "unknown")
    ]

    # Country exposure (appearances in guesses; start pairs for guess-less sessions).
    exposure: Counter = Counter()
    guessed_sessions = set(guess_counts)
    for e in window:
        if e.event_type == "guess_made" and e.details:
            for key in ("selected_country", "other_country"):
                if e.details.get(key):
                    exposure[e.details[key]] += 1
    for e in window:
        if e.event_type == "game_started" and e.session_id not in guessed_sessions:
            for name in (e.details or {}).get("countries") or []:
                exposure[name] += 1
    top_countries = [{"name": n, "count": c} for n, c in exposure.most_common(10)]

    # Selected-country record (most misleading flags first).
    record: dict[str, dict] = {}
    for e in window:
        if e.event_type == "guess_made" and e.details and e.details.get("selected_country"):
            name = e.details["selected_country"]
            rec = record.setdefault(name, {"name": name, "total": 0, "correct": 0})
            rec["total"] += 1
            if e.details.get("correct"):
                rec["correct"] += 1
    country_record = [
        {**r, "correct_pct": round(100 * r["correct"] / r["total"], 1) if r["total"] else 0}
        for r in record.values() if r["total"] >= 3
    ]
    country_record.sort(key=lambda r: (r["correct_pct"], -r["total"]))
    country_record = country_record[:10]

    # Recent sessions summary.
    by_session: dict[str, list] = {}
    for e in window:
        if e.session_id:
            by_session.setdefault(e.session_id, []).append(e)
    recent = []
    for sid, evts in by_session.items():
        types = {e.event_type for e in evts}
        saved = next((e for e in evts if e.event_type == "score_saved"), None)
        outcome = "saved" if saved else ("game over" if "game_over" in types else "in progress")
        recent.append({
            "session_id": sid,
            "first_at": evts[0].created_at.isoformat(),
            "last_at": evts[-1].created_at.isoformat(),
            "guesses": sum(1 for e in evts if e.event_type == "guess_made"),
            "streak": (saved.streak if saved else max((e.streak or 0 for e in evts), default=0)),
            "player": (saved.player.name if saved and saved.player else None),
            "outcome": outcome,
        })
    recent.sort(key=lambda r: r["last_at"], reverse=True)
    recent = recent[:10]

    return {
        "days": days,
        "totals": {**cur, "events": len(window)},
        "previous": prev,
        "deltas": deltas,
        "daily": daily,
        "daily_max": daily_max,
        "funnel": funnel,
        "guesses_histogram": guesses_hist,
        "streak_histogram": streak_hist,
        "visitors": {
            "total_in_window": len(visitor_sessions),
            "new": new_visitors,
            "returning": returning_visitors,
        },
        "sessions_per_visitor": sessions_per_visitor,
        "device_split": device_split,
        "top_countries": top_countries,
        "country_record": country_record,
        "recent_sessions": recent,
    }
