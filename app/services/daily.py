"""Daily challenge engine: themed, disjoint country pairs, one per Eastern day.

Deliberately separate from the free-play engine in services/game.py, sharing
only the pair/guess resolution (`resolve_pair`, in services/core.py) and the response protocol
(`next_pair`). Theme definitions and the date schedule are data in
daily_themes.json (repo root), validated into DailyThemeDefinition
models at import; there is no CLI, admin editor, or schedule table —
editing that file (in git) is how a day gets its theme. If a date has no
schedule entry, there is no daily that day and the frontend hides it.
"""

import hashlib
import json
import random
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from app import dao
from app.models import Country, DailyAttempt
from app.schemas import CountryPair, ThemeSlug
from app.services.core import EASTERN, resolve_pair


class NamedCountryPair(BaseModel):
    """An explicit theme pairing, by country name (as displayed in the DB)."""

    model_config = ConfigDict(frozen=True)

    country_a: str = Field(min_length=1)
    country_b: str = Field(min_length=1)

    @model_validator(mode="after")
    def _distinct(self):
        if self.country_a.strip() == self.country_b.strip():
            raise ValueError("a pair needs two different countries")
        return self


class DailyThemeDefinition(BaseModel):
    """One themed daily challenge. Exactly one pairing shape must be set."""

    slug: ThemeSlug
    title: str = Field(min_length=1)
    blurb: str = Field(min_length=1)
    target_pairs: Annotated[int, Field(ge=1, le=50)] = 10
    pairing: Literal["proximity", "explicit", "mixed"]
    side_a: list[str] | None = None
    side_b: list[str] | None = None
    pairs: list[NamedCountryPair] | None = None

    @model_validator(mode="after")
    def _shape(self):
        if self.pairing == "proximity":
            if not self.side_a or not self.side_b or self.pairs:
                raise ValueError("proximity themes need side_a and side_b, and no pairs")
            if set(self.side_a) & set(self.side_b):
                raise ValueError("side_a and side_b must be disjoint")
        elif self.pairing == "explicit":
            if not self.pairs or self.side_a or self.side_b:
                raise ValueError("explicit themes need pairs, and no side pools")
            flat = [n for p in self.pairs for n in (p.country_a, p.country_b)]
            if len(flat) != len(set(flat)):
                raise ValueError("explicit pairs must not repeat a country within the day")
        else:  # mixed
            if self.side_a or self.side_b or self.pairs:
                raise ValueError("mixed themes take no side pools or explicit pairs")
        return self


# Theme definitions and the date schedule live in daily_themes.json (repo
# root) — data only, validated into DailyThemeDefinition models at import so
# a malformed file fails fast at startup. The schedule starts 2026-12-14
# (the Dec 13 wwii slot never ran); an unlisted date has no daily.
DAILY_THEMES_PATH = Path(__file__).resolve().parent.parent.parent / "daily_themes.json"


class DailyThemesFile(BaseModel):
    """Shape of daily_themes.json: the theme list plus date -> slug schedule."""

    model_config = ConfigDict(extra="forbid")

    themes: list[DailyThemeDefinition] = Field(min_length=1)
    schedule: dict[date, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _references(self):
        slugs = [t.slug for t in self.themes]
        if len(slugs) != len(set(slugs)):
            raise ValueError("daily_themes.json: duplicate theme slug")
        unknown = sorted(set(self.schedule.values()) - set(slugs))
        if unknown:
            raise ValueError(
                f"daily_themes.json: schedule references unknown theme(s) {unknown}"
            )
        return self


def _load_daily_themes(path: Path = DAILY_THEMES_PATH) -> DailyThemesFile:
    return DailyThemesFile.model_validate(json.loads(path.read_text(encoding="utf-8")))


_themes_file = _load_daily_themes()
THEMES = _themes_file.themes
THEMES_BY_SLUG = {t.slug: t for t in THEMES}
DAILY_SCHEDULE: dict[date, str] = _themes_file.schedule


def eastern_today(now_utc: datetime | None = None) -> date:
    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.astimezone(EASTERN).date()


def theme_for_date(eastern_date: date) -> DailyThemeDefinition | None:
    slug = DAILY_SCHEDULE.get(eastern_date)
    return THEMES_BY_SLUG.get(slug) if slug else None


def expected_pair_count(theme: DailyThemeDefinition) -> int:
    if theme.pairing == "proximity":
        return min(theme.target_pairs, len(theme.side_a or []), len(theme.side_b or []))
    if theme.pairing == "explicit":
        return min(theme.target_pairs, len(theme.pairs or []))
    return theme.target_pairs


def generate_pairs(
    theme: DailyThemeDefinition,
    eastern_date: date,
    countries_by_name: Mapping[str, Country],
) -> list[CountryPair]:
    """Deterministically build the day's disjoint pairs (same for everyone)."""
    seed = int.from_bytes(
        hashlib.sha256(f"daily:{eastern_date.isoformat()}:{theme.slug}".encode()).digest()[:8],
        "big",
    )
    rng = random.Random(seed)

    def resolve(name: str) -> Country:
        try:
            return countries_by_name[name]
        except KeyError:
            raise LookupError(f"theme country not in dataset: {name!r}") from None

    pairs: list[CountryPair]
    if theme.pairing == "proximity":
        side_a = [resolve(n) for n in (theme.side_a or [])]
        side_b = [resolve(n) for n in (theme.side_b or [])]
        k = min(theme.target_pairs, len(side_a), len(side_b))
        rng.shuffle(side_a)
        rng.shuffle(side_b)
        # Closest-population matching: nearest ranks face each other.
        a_sel = sorted(side_a[:k], key=lambda c: c.population)
        b_sel = sorted(side_b[:k], key=lambda c: c.population)
        pairs = [
            CountryPair(country_a_id=a.id, country_b_id=b.id)
            for a, b in zip(a_sel, b_sel)
        ]
    elif theme.pairing == "explicit":
        resolved = [
            (resolve(p.country_a), resolve(p.country_b)) for p in (theme.pairs or [])
        ]
        rng.shuffle(resolved)
        k = min(theme.target_pairs, len(resolved))
        pairs = [
            CountryPair(country_a_id=a.id, country_b_id=b.id) for a, b in resolved[:k]
        ]
    else:  # mixed: shuffle the whole pool, chunk into consecutive pairs
        pool = list(countries_by_name.values())
        rng.shuffle(pool)
        k = min(theme.target_pairs, len(pool) // 2)
        pairs = [
            CountryPair(country_a_id=pool[i].id, country_b_id=pool[i + 1].id)
            for i in range(0, 2 * k, 2)
        ]

    rng.shuffle(pairs)
    oriented: list[CountryPair] = []
    for pair in pairs:
        if rng.random() < 0.5:
            pair = CountryPair(
                country_a_id=pair.country_b_id, country_b_id=pair.country_a_id
            )
        oriented.append(pair)
    return oriented


def registry_problems(countries_by_name: Mapping[str, Country]) -> list[str]:
    """Human-readable problems with the registry/schedule (CLI/tests/manual checks)."""
    problems: list[str] = []
    for theme in THEMES:
        names: list[str] = []
        if theme.side_a:
            names += theme.side_a
        if theme.side_b:
            names += theme.side_b
        if theme.pairs:
            names += [n for p in theme.pairs for n in (p.country_a, p.country_b)]
        for name in names:
            if name not in countries_by_name:
                problems.append(f"theme {theme.slug!r} references unknown country {name!r}")
    for d, slug in sorted(DAILY_SCHEDULE.items()):
        if slug not in THEMES_BY_SLUG:
            problems.append(f"schedule {d.isoformat()} references unknown theme {slug!r}")
    return problems


class AttemptFinishedError(ValueError):
    """Raised when guessing on an attempt that is already lost/perfect."""


@dataclass(frozen=True)
class DailyAttemptSummaryData:
    attempt_id: int
    status: str
    correct_count: int
    total_pairs: int
    is_ranked: bool
    rank: int | None
    attempts_used: int = 0


@dataclass(frozen=True)
class DailyStatusInfo:
    available: bool
    eastern_date: date
    theme: DailyThemeDefinition | None
    pair_count: int
    ranked_attempt: DailyAttemptSummaryData | None


@dataclass(frozen=True)
class DailyStartInfo:
    attempt: DailyAttempt
    theme: DailyThemeDefinition
    pair: tuple[Country, Country]
    total_pairs: int
    attempts_used: int = 1


@dataclass(frozen=True)
class DailyRunSummary:
    correct_count: int
    total_pairs: int
    perfect: bool


@dataclass(frozen=True)
class DailyGuessOutcome:
    attempt: DailyAttempt
    selected: Country
    other: Country
    correct: bool
    score: int
    total_pairs: int
    pair_index: int  # index of the pair just answered
    next_pair: tuple[Country, Country] | None
    finished: bool
    perfect: bool
    ranked: bool
    rank: int | None
    better_than_pct: int | None = None
    duration_seconds: float | None = None
    attempts_used: int = 0
    attempt_rows: tuple[DailyRunSummary, ...] = ()


@dataclass(frozen=True)
class DailyLeaderboardEntryData:
    attempt: DailyAttempt
    duration_seconds: float
    attempts_used: int = 1


def _pairs_of(attempt: DailyAttempt) -> list[CountryPair]:
    return [CountryPair.model_validate(p) for p in attempt.pairs]


def _pair_countries(db: Session, pair: CountryPair) -> tuple[Country, Country]:
    a = dao.get_country(db, pair.country_a_id)
    b = dao.get_country(db, pair.country_b_id)
    if a is None or b is None:
        raise LookupError("daily pair references a missing country")
    return a, b


def _duration_seconds(attempt: DailyAttempt) -> float:
    if attempt.started_at and attempt.finished_at:
        return max(0.0, (attempt.finished_at - attempt.started_at).total_seconds())
    return 0.0


@dataclass(frozen=True)
class _DailyRecord:
    """One visitor's ranked record for a day, across all their runs."""

    visitor_id: str
    ranked_attempts: list[DailyAttempt]
    solved_attempt: DailyAttempt | None
    attempts_to_solve: int | None
    solved_duration_seconds: float | None
    best_correct_count: int


def _record_for_rows(visitor_id: str, rows: list[DailyAttempt]) -> _DailyRecord:
    solved_index = next(
        (i for i, a in enumerate(rows) if a.status == "perfect"), None
    )
    solved = rows[solved_index] if solved_index is not None else None
    return _DailyRecord(
        visitor_id=visitor_id,
        ranked_attempts=rows,
        solved_attempt=solved,
        attempts_to_solve=solved_index + 1 if solved_index is not None else None,
        solved_duration_seconds=_duration_seconds(solved) if solved else None,
        best_correct_count=max((a.correct_count for a in rows), default=0),
    )


def _ranked_record(db: Session, eastern_date: str, visitor_id: str) -> _DailyRecord:
    rows = dao.list_attempts_for_visitor(
        db, eastern_date, visitor_id, ranked_only=True
    )
    return _record_for_rows(visitor_id, rows)


def _solved_records(db: Session, eastern_date: str) -> list[_DailyRecord]:
    """Solved ranked records for a date, in leaderboard order.

    Fewest attempts to solve first; ties by the successful run's duration.
    """
    by_visitor: dict[str, list[DailyAttempt]] = {}
    for row in dao.list_attempts_for_date(db, eastern_date, ranked_only=True):
        by_visitor.setdefault(row.visitor_id, []).append(row)
    records = [
        rec
        for visitor, rows in by_visitor.items()
        if (rec := _record_for_rows(visitor, rows)).solved_attempt is not None
    ]
    return sorted(
        records,
        key=lambda r: (
            r.attempts_to_solve or 0,
            r.solved_duration_seconds or 0.0,
            r.solved_attempt.finished_at or datetime.max,
            r.solved_attempt.id,
        ),
    )


def _attempts_used_for(db: Session, attempt: DailyAttempt) -> int:
    """1-based position of this run among the visitor's ranked runs today."""
    if not attempt.is_ranked:
        return 1
    record = _ranked_record(db, attempt.eastern_date, attempt.visitor_id)
    for i, row in enumerate(record.ranked_attempts, start=1):
        if row.id == attempt.id:
            return i
    return len(record.ranked_attempts) or 1


def _attempt_rows(db: Session, attempt: DailyAttempt) -> tuple[DailyRunSummary, ...]:
    """Per-run summaries up to and including this run, oldest first."""
    def summarize(row: DailyAttempt) -> DailyRunSummary:
        return DailyRunSummary(
            correct_count=row.correct_count,
            total_pairs=len(_pairs_of(row)),
            perfect=row.status == "perfect",
        )

    if not attempt.is_ranked:
        return (summarize(attempt),)
    record = _ranked_record(db, attempt.eastern_date, attempt.visitor_id)
    rows = []
    for row in record.ranked_attempts:
        rows.append(summarize(row))
        if row.id == attempt.id:
            break
    return tuple(rows)


def _rank_for(db: Session, attempt: DailyAttempt) -> int | None:
    if attempt.status != "perfect" or not attempt.is_ranked:
        return None
    for i, record in enumerate(_solved_records(db, attempt.eastern_date), start=1):
        if record.solved_attempt and record.solved_attempt.id == attempt.id:
            return i
    return None


def _summary(db: Session, attempt: DailyAttempt) -> DailyAttemptSummaryData:
    return DailyAttemptSummaryData(
        attempt_id=attempt.id,
        status=attempt.status,
        correct_count=attempt.correct_count,
        total_pairs=len(_pairs_of(attempt)),
        is_ranked=attempt.is_ranked,
        rank=_rank_for(db, attempt),
        attempts_used=_attempts_used_for(db, attempt),
    )


def get_daily_status(
    db: Session, visitor_id: str, eastern_date: date | None = None
) -> DailyStatusInfo:
    if not visitor_id.strip():
        raise ValueError("visitor_id must not be blank")
    d = eastern_date or eastern_today()
    theme = theme_for_date(d)
    if theme is None:
        return DailyStatusInfo(False, d, None, 0, None)
    record = _ranked_record(db, d.isoformat(), visitor_id)
    ranked = record.solved_attempt
    if ranked is None and record.ranked_attempts:
        ranked = next(
            (a for a in reversed(record.ranked_attempts) if a.status == "in_progress"),
            record.ranked_attempts[-1],
        )
    return DailyStatusInfo(
        available=True,
        eastern_date=d,
        theme=theme,
        pair_count=expected_pair_count(theme),
        ranked_attempt=_summary(db, ranked) if ranked else None,
    )


def start_daily_attempt(
    db: Session,
    visitor_id: str,
    session_id: str | None = None,
    eastern_date: date | None = None,
) -> DailyStartInfo:
    """Start or resume today's daily for a visitor.

    Ranked runs repeat until solved: restarting while a run is in
    progress resumes it, restarting after a failed run starts the next
    ranked attempt, and restarting after a solve creates a practice
    attempt with the identical pairs.
    """
    visitor = visitor_id.strip()
    if not visitor:
        raise ValueError("visitor_id must not be blank")
    d = eastern_date or eastern_today()
    theme = theme_for_date(d)
    if theme is None:
        raise LookupError(f"no daily challenge scheduled for {d.isoformat()}")

    by_name = {c.name: c for c in dao.list_countries(db)}
    pairs = generate_pairs(theme, d, by_name)
    if not pairs:
        raise LookupError(f"daily theme {theme.slug!r} produced no pairs")
    sid = session_id.strip() if session_id and session_id.strip() else str(uuid.uuid4())
    pair_dicts = [p.model_dump() for p in pairs]

    record = _ranked_record(db, d.isoformat(), visitor)
    in_progress = next(
        (a for a in reversed(record.ranked_attempts) if a.status == "in_progress"),
        None,
    )
    attempts_used = 1
    try:
        if in_progress is not None:
            attempt = in_progress
            attempts_used = _attempts_used_for(db, attempt)
            dao.add_event(
                db,
                "game_started",
                session_id=attempt.session_id or sid,
                details={
                    "mode": "daily",
                    "theme_slug": theme.slug,
                    "source": "daily_resume",
                    "attempt_id": attempt.id,
                    "ranked": True,
                    "attempt_number": attempts_used,
                    "visitor_id": visitor,
                },
            )
        else:
            is_ranked = record.solved_attempt is None
            if is_ranked:
                attempts_used = len(record.ranked_attempts) + 1
            attempt = dao.add_daily_attempt(
                db,
                eastern_date=d.isoformat(),
                theme_slug=theme.slug,
                visitor_id=visitor,
                session_id=sid,
                is_ranked=is_ranked,
                pairs=pair_dicts,
            )
            dao.add_event(
                db,
                "game_started",
                session_id=sid,
                details={
                    "mode": "daily",
                    "theme_slug": theme.slug,
                    "source": "daily_start" if is_ranked else "daily_practice",
                    "attempt_id": attempt.id,
                    "ranked": is_ranked,
                    "attempt_number": attempts_used if is_ranked else 1,
                    "visitor_id": visitor,
                },
            )
        db.commit()
    except Exception:
        db.rollback()
        raise

    attempt_pairs = _pairs_of(attempt)
    pair = _pair_countries(db, attempt_pairs[attempt.current_index])
    return DailyStartInfo(
        attempt=attempt,
        theme=theme,
        pair=pair,
        total_pairs=len(attempt_pairs),
        attempts_used=attempts_used if attempt.is_ranked else 1,
    )


def _better_than_pct(db: Session, attempt: DailyAttempt) -> int | None:
    """Percentage of today's other solved ranked records this solve beat.

    Worse = more attempts to solve, or same attempts but a slower
    successful run. Only meaningful for a solved ranked attempt; None
    when no other visitor has solved today yet.
    """
    if attempt.status != "perfect" or not attempt.is_ranked:
        return None
    mine = _ranked_record(db, attempt.eastern_date, attempt.visitor_id)
    if mine.attempts_to_solve is None:
        return None
    others = [
        r
        for r in _solved_records(db, attempt.eastern_date)
        if r.visitor_id != attempt.visitor_id
    ]
    if not others:
        return None
    worse = sum(
        1
        for o in others
        if (o.attempts_to_solve or 0) > (mine.attempts_to_solve or 0)
        or (
            o.attempts_to_solve == mine.attempts_to_solve
            and (o.solved_duration_seconds or 0.0) > (mine.solved_duration_seconds or 0.0)
        )
    )
    return int(100 * worse / len(others) + 0.5)


def submit_daily_guess(
    db: Session, attempt_id: int, visitor_id: str, selected_country_id: int
) -> DailyGuessOutcome:
    """Resolve one daily guess against the attempt's current pair (server state)."""
    visitor = visitor_id.strip()
    if not visitor:
        raise ValueError("visitor_id must not be blank")
    attempt = dao.get_daily_attempt(db, attempt_id)
    if attempt is None or attempt.visitor_id != visitor:
        raise LookupError("daily attempt not found")
    if attempt.status != "in_progress":
        raise AttemptFinishedError("daily attempt is already finished")

    attempt_pairs = _pairs_of(attempt)
    answered_index = attempt.current_index
    if answered_index >= len(attempt_pairs):
        raise AttemptFinishedError("daily attempt is already finished")
    pair = attempt_pairs[answered_index]
    if selected_country_id not in (pair.country_a_id, pair.country_b_id):
        raise ValueError("selected_country_id is not in the current pair")
    other_id = (
        pair.country_b_id
        if selected_country_id == pair.country_a_id
        else pair.country_a_id
    )

    resolved = resolve_pair(db, selected_country_id, other_id)
    correct = resolved.correct
    score = attempt.correct_count + (1 if correct else 0)
    is_last = answered_index == len(attempt_pairs) - 1
    finished = (not correct) or is_last
    perfect = finished and correct and is_last
    status = "perfect" if perfect else "lost" if finished else "in_progress"
    new_index = answered_index + 1 if correct and not is_last else answered_index
    finished_at = (
        datetime.now(timezone.utc).replace(tzinfo=None) if finished else None
    )

    attempts_used = _attempts_used_for(db, attempt)
    details = {
        "mode": "daily",
        "attempt_number": attempts_used,
        "theme_slug": attempt.theme_slug,
        "attempt_id": attempt.id,
        "ranked": attempt.is_ranked,
        "pair_index": answered_index,
        "selected_country_id": resolved.selected.id,
        "selected_country": resolved.selected.name,
        "selected_population": resolved.selected.population,
        "other_country_id": resolved.other.id,
        "other_country": resolved.other.name,
        "other_population": resolved.other.population,
        "correct": correct,
        "score_after": score,
        "visitor_id": visitor,
    }
    try:
        dao.update_daily_progress(
            db,
            attempt,
            current_index=new_index,
            correct_count=score,
            status=status,
            finished_at=finished_at,
        )
        dao.add_event(
            db,
            "guess_made",
            session_id=attempt.session_id,
            streak=score,
            details=details,
        )
        if finished and not correct:
            dao.add_event(
                db,
                "game_over",
                session_id=attempt.session_id,
                streak=score,
                details=details,
            )
        if perfect:
            dao.add_event(
                db,
                "daily_perfect",
                session_id=attempt.session_id,
                player_id=None,
                streak=score,
                details={
                    **details,
                    "duration_seconds": _duration_seconds(attempt),
                },
            )
        db.commit()
    except Exception:
        db.rollback()
        raise

    next_pair = None
    if not finished:
        next_pair = _pair_countries(db, attempt_pairs[new_index])

    return DailyGuessOutcome(
        attempt=attempt,
        selected=resolved.selected,
        other=resolved.other,
        correct=correct,
        score=score,
        total_pairs=len(attempt_pairs),
        pair_index=answered_index,
        next_pair=next_pair,
        finished=finished,
        perfect=perfect,
        ranked=attempt.is_ranked,
        rank=_rank_for(db, attempt) if perfect else None,
        better_than_pct=(
            _better_than_pct(db, attempt) if perfect and attempt.is_ranked else None
        ),
        duration_seconds=_duration_seconds(attempt) if finished else None,
        attempts_used=attempts_used,
        attempt_rows=_attempt_rows(db, attempt) if finished else (),
    )


def claim_daily_name(
    db: Session, attempt_id: int, visitor_id: str, player_name: str
) -> tuple[DailyAttempt, int | None]:
    """Attach the leaderboard display name to a perfect ranked attempt."""
    visitor = visitor_id.strip()
    if not visitor:
        raise ValueError("visitor_id must not be blank")
    attempt = dao.get_daily_attempt(db, attempt_id)
    if attempt is None or attempt.visitor_id != visitor:
        raise LookupError("daily attempt not found")
    if attempt.status != "perfect":
        raise ValueError("a name can only be claimed on a perfect daily run")
    try:
        updated = dao.set_daily_player_name(db, attempt_id, player_name)
        if updated is None:
            raise LookupError("daily attempt not found")
        db.commit()
    except Exception:
        db.rollback()
        raise
    return updated, _rank_for(db, updated)


def daily_leaderboard(
    db: Session, eastern_date: date | None = None
) -> list[DailyLeaderboardEntryData]:
    d = eastern_date or eastern_today()
    return [
        DailyLeaderboardEntryData(
            attempt=record.solved_attempt,
            duration_seconds=record.solved_duration_seconds or 0.0,
            attempts_used=record.attempts_to_solve or 1,
        )
        for record in _solved_records(db, d.isoformat())
        if record.solved_attempt is not None
    ]
