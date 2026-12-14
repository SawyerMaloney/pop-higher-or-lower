"""Daily challenge engine: themed, disjoint country pairs, one per Eastern day.

Deliberately separate from the free-play engine in app/services.py, sharing
only the pair/guess resolution (`resolve_pair`) and the response protocol
(`next_pair`). Theme definitions and the date schedule are hand-authored
data in this module; there is no CLI, admin editor, or schedule table —
editing this file (in git) is how a day gets its theme. If a date has no
schedule entry, there is no daily that day and the frontend hides it.
"""

import hashlib
import random
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from app import dao
from app.models import Country, DailyAttempt
from app.schemas import CountryPair, ThemeSlug
from app.services import EASTERN, resolve_pair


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


WWII_THEME = DailyThemeDefinition(
    slug="wwii",
    title="Axis vs. Allies",
    blurb="World War II — every pair is one Axis power against one Allied power.",
    target_pairs=10,
    pairing="proximity",
    side_a=["Germany", "Italy", "Japan", "Hungary", "Romania", "Bulgaria", "Finland", "Croatia", "Slovakia"],
    side_b=[
        "United States", "United Kingdom", "France", "Russia", "China", "Canada",
        "Australia", "Poland", "Netherlands", "Belgium", "Norway", "Greece",
        "South Africa", "New Zealand", "India", "Brazil", "Mexico", "Philippines",
    ],
)

COLD_WAR_THEME = DailyThemeDefinition(
    slug="cold-war",
    title="Cold War Blocs",
    blurb="Cold War standoff — every pair is one NATO member against one former Warsaw Pact / Soviet successor state.",
    target_pairs=10,
    pairing="proximity",
    side_a=[
        "United States", "Canada", "United Kingdom", "France", "Germany", "Italy",
        "Spain", "Poland", "Netherlands", "Belgium", "Norway", "Denmark", "Greece",
        "Portugal", "Türkiye", "Iceland", "Luxembourg", "Albania",
    ],
    side_b=[
        "Russia", "Belarus", "Ukraine", "Kazakhstan", "Uzbekistan", "Armenia",
        "Azerbaijan", "Georgia", "Moldova", "Kyrgyzstan", "Tajikistan", "Turkmenistan",
    ],
)

NEIGHBOURS_THEME = DailyThemeDefinition(
    slug="neighbours",
    title="Bordering Countries",
    blurb="Every pair shares a land border.",
    target_pairs=10,
    pairing="explicit",
    pairs=[
        NamedCountryPair(country_a="France", country_b="Germany"),
        NamedCountryPair(country_a="India", country_b="Pakistan"),
        NamedCountryPair(country_a="Spain", country_b="Portugal"),
        NamedCountryPair(country_a="Poland", country_b="Ukraine"),
        NamedCountryPair(country_a="Brazil", country_b="Argentina"),
        NamedCountryPair(country_a="Norway", country_b="Sweden"),
        NamedCountryPair(country_a="Thailand", country_b="Vietnam"),
        NamedCountryPair(country_a="Kenya", country_b="Ethiopia"),
        NamedCountryPair(country_a="Egypt", country_b="Libya"),
        NamedCountryPair(country_a="Mexico", country_b="United States"),
        NamedCountryPair(country_a="China", country_b="Russia"),
        NamedCountryPair(country_a="South Korea", country_b="North Korea"),
        NamedCountryPair(country_a="Iran", country_b="Iraq"),
    ],
)

MONARCHIES_THEME = DailyThemeDefinition(
    slug="monarchies",
    title="Kingdoms vs. Republics",
    blurb="Every pair is one monarchy against one republic.",
    target_pairs=10,
    pairing="proximity",
    side_a=[
        "United Kingdom", "Spain", "Netherlands", "Belgium", "Denmark", "Sweden",
        "Norway", "Japan", "Thailand", "Cambodia", "Morocco", "Saudi Arabia",
        "Jordan", "Eswatini", "Bhutan", "Malaysia", "Tonga", "Brunei", "Lesotho",
        "Qatar", "Oman", "Kuwait", "Bahrain", "Luxembourg", "Monaco", "Liechtenstein",
    ],
    side_b=[
        "United States", "France", "Germany", "Italy", "Poland", "India", "Brazil",
        "Mexico", "Egypt", "Türkiye", "Argentina", "Indonesia", "Philippines",
        "Vietnam", "Kenya", "Nigeria", "Chile", "Peru", "Colombia", "Finland",
    ],
)

LANDLOCKED_THEME = DailyThemeDefinition(
    slug="landlocked",
    title="Landlocked vs. Coastal",
    blurb="Every pair is one landlocked country against one coastal country.",
    target_pairs=10,
    pairing="proximity",
    side_a=[
        "Afghanistan", "Armenia", "Belarus", "Bhutan", "Bolivia", "Botswana",
        "Burkina Faso", "Burundi", "Central African Republic", "Chad", "Czechia",
        "Eswatini", "Ethiopia", "Hungary", "Kazakhstan", "Kosovo", "Kyrgyzstan",
        "Laos", "Lesotho", "Luxembourg", "Malawi", "Mali", "Moldova", "Mongolia",
        "Nepal", "Niger", "North Macedonia (Greece)", "Paraguay", "Rwanda",
        "Serbia", "Slovakia", "South Sudan", "Switzerland", "Tajikistan",
        "Uganda", "Uzbekistan", "Zambia", "Zimbabwe", "Austria", "Andorra",
        "Liechtenstein", "San Marino", "Vatican City",
    ],
    side_b=[
        "United States", "United Kingdom", "France", "Germany", "Italy", "Spain",
        "Portugal", "Japan", "Australia", "Brazil", "Argentina", "Mexico", "Egypt",
        "India", "China", "Indonesia", "Norway", "Denmark", "Greece", "Türkiye",
    ],
)

ISLANDS_THEME = DailyThemeDefinition(
    slug="islands",
    title="Islands vs. Mainland",
    blurb="Every pair is one island nation against one mainland country.",
    target_pairs=10,
    pairing="proximity",
    side_a=[
        "Japan", "United Kingdom", "Ireland", "Iceland", "Cuba", "Sri Lanka",
        "Philippines", "Indonesia", "Madagascar", "New Zealand", "Taiwan",
        "Cyprus", "Malta", "Jamaica", "Haiti", "Dominican Republic",
        "Trinidad and Tobago", "Mauritius", "Seychelles", "Fiji",
        "Papua New Guinea", "Singapore", "Bahamas", "Barbados",
    ],
    side_b=[
        "United States", "France", "Germany", "Italy", "Spain", "Brazil",
        "Argentina", "Mexico", "Egypt", "India", "China", "Russia", "Thailand",
        "Vietnam", "Kenya", "Nigeria", "Poland", "Ukraine", "Türkiye",
    ],
)

WORLD_THEME = DailyThemeDefinition(
    slug="world",
    title="The World",
    blurb="Anywhere on Earth — twenty countries, drawn blind.",
    target_pairs=10,
    pairing="mixed",
)

THEMES = [
    WWII_THEME,
    COLD_WAR_THEME,
    NEIGHBOURS_THEME,
    MONARCHIES_THEME,
    LANDLOCKED_THEME,
    ISLANDS_THEME,
    WORLD_THEME,
]
THEMES_BY_SLUG = {t.slug: t for t in THEMES}

# Hand-authored schedule: Eastern date -> theme slug. An unlisted date has
# no daily challenge (the frontend hides the Daily button). Editing this
# dict in code review is the entire scheduling workflow.
# Shifted +1 day on 2026-12-14: the Dec 13 (wwii) slot never ran.
DAILY_SCHEDULE: dict[date, str] = {
    date(2026, 12, 14): "wwii",
    date(2026, 12, 15): "cold-war",
    date(2026, 12, 16): "neighbours",
    date(2026, 12, 17): "monarchies",
    date(2026, 12, 18): "landlocked",
    date(2026, 12, 19): "islands",
    date(2026, 12, 20): "world",
}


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


@dataclass(frozen=True)
class DailyLeaderboardEntryData:
    attempt: DailyAttempt
    duration_seconds: float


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


def _rank_for(db: Session, attempt: DailyAttempt) -> int | None:
    if attempt.status != "perfect" or not attempt.is_ranked:
        return None
    for i, entry in enumerate(dao.list_daily_perfects(db, attempt.eastern_date), start=1):
        if entry.id == attempt.id:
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
    ranked = dao.get_ranked_daily_attempt(db, d.isoformat(), visitor_id)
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

    First start creates the ranked attempt; restarting while it is in
    progress resumes it; restarting after it finishes creates a practice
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

    ranked_existing = dao.get_ranked_daily_attempt(db, d.isoformat(), visitor)
    try:
        if ranked_existing is not None and ranked_existing.status == "in_progress":
            attempt = ranked_existing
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
                    "visitor_id": visitor,
                },
            )
        else:
            is_ranked = ranked_existing is None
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
        attempt=attempt, theme=theme, pair=pair, total_pairs=len(attempt_pairs)
    )


def _better_than_pct(db: Session, attempt: DailyAttempt) -> int | None:
    """Percentage of today's other finished ranked attempts this run beat.

    Worse = fewer correct pairs, or same correct count but slower finish
    (equal correct counts only occur between perfect runs). None when
    there are no other finished ranked attempts to compare against.
    """
    others = [
        a
        for a in dao.list_daily_finished_ranked(db, str(attempt.eastern_date))
        if a.id != attempt.id
    ]
    if not others:
        return None
    mine = _duration_seconds(attempt)
    worse = sum(
        1
        for o in others
        if o.correct_count < attempt.correct_count
        or (o.correct_count == attempt.correct_count and _duration_seconds(o) > mine)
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

    details = {
        "mode": "daily",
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
            _better_than_pct(db, attempt) if finished and attempt.is_ranked else None
        ),
        duration_seconds=_duration_seconds(attempt) if finished else None,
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
        DailyLeaderboardEntryData(attempt=a, duration_seconds=_duration_seconds(a))
        for a in dao.list_daily_perfects(db, d.isoformat())
    ]
