"""Africa game: area-ranked countries with hints, plus the
server-held game state (games/guesses) the frontend bootstraps from.

Lookups derive from countries/africa_hints (seeded from
africa_hints.json). Mutations (start/guess/hint) record rows and
commit once per call, per the DAO flush-only policy.
"""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app import dao


@dataclass(frozen=True)
class AfricaCountryData:
    country_id: int
    name: str
    flag_file_path: str
    population: int
    area_km2: int
    area_rank: int
    region: str
    geography: str
    neighbors_a: list[str]
    neighbors_b: list[str]
    nearest: list[str] | None


def list_africa_countries(db: Session) -> list[AfricaCountryData]:
    """All Africa-game countries with hints, largest area first.

    `area_rank` is the 1-based position in this ordering.
    """
    out: list[AfricaCountryData] = []
    for rank, hint in enumerate(dao.list_africa_hints(db), start=1):
        country = hint.country
        out.append(
            AfricaCountryData(
                country_id=country.id,
                name=country.name,
                flag_file_path=country.flag_file_path,
                population=country.population,
                area_km2=country.area_km2 or 0,
                area_rank=rank,
                region=hint.region,
                geography=hint.geography,
                neighbors_a=list(hint.neighbors_a or []),
                neighbors_b=list(hint.neighbors_b or []),
                nearest=list(hint.nearest) if hint.nearest is not None else None,
            )
        )
    return out


def get_africa_country_by_rank(
    db: Session, area_rank: int
) -> AfricaCountryData | None:
    """The country at a 1-based area rank, or None if out of range."""
    if area_rank < 1:
        return None
    countries = list_africa_countries(db)
    if area_rank > len(countries):
        return None
    return countries[area_rank - 1]


def get_africa_country_by_name(
    db: Session, name: str
) -> AfricaCountryData | None:
    """Case-insensitive exact-name lookup within the Africa pool."""
    wanted = name.strip().casefold()
    for country in list_africa_countries(db):
        if country.name.casefold() == wanted:
            return country
    return None


def get_next_country(db: Session, current_name: str) -> AfricaCountryData | None:
    """The next-smaller country after `current_name`, or None at the end
    of the ranking (or for an unknown name)."""
    current = get_africa_country_by_name(db, current_name)
    if current is None:
        return None
    return get_africa_country_by_rank(db, current.area_rank + 1)


def is_correct_next_guess(
    db: Session, current_name: str, guessed_name: str
) -> bool:
    """Stateless check: is `guessed_name` the immediate next country
    after `current_name` in area order? (No recording — see module
    docstring.)"""
    nxt = get_next_country(db, current_name)
    return nxt is not None and nxt.name.casefold() == guessed_name.strip().casefold()


# --- game state --------------------------------------------------------

MAX_HINT_LEVEL = 4


@dataclass(frozen=True)
class AfricaLastGuessData:
    guessed_country: str
    correct: bool


@dataclass(frozen=True)
class AfricaStepData:
    hint_level: int
    wrong_guesses: list[str]
    hints: dict[str, object]


@dataclass(frozen=True)
class AfricaGameStateData:
    game_id: str
    status: str
    current_rank: int
    total_countries: int
    correct_countries: list[str]
    current_step: AfricaStepData
    last_guess: AfricaLastGuessData | None


def _hints_for_level(country: AfricaCountryData, hint_level: int) -> dict[str, object]:
    """Revealed hint fields up to `hint_level`: 1 region+population,
    2 geography, 3 neighbors_a, 4 neighbors_b (islands: nearest)."""
    hints: dict[str, object] = {}
    if hint_level >= 1:
        hints["region"] = country.region
        hints["population"] = f"{country.population / 1e6:.1f}M"
    if hint_level >= 2:
        hints["geography"] = country.geography
    if hint_level >= 3 and country.neighbors_a:
        hints["neighbors_a"] = list(country.neighbors_a)
    if hint_level >= 4:
        if country.neighbors_b:
            hints["neighbors_b"] = list(country.neighbors_b)
        elif country.nearest:
            hints["nearest"] = list(country.nearest)
    return hints


def _build_state(db: Session, game) -> AfricaGameStateData:
    countries = list_africa_countries(db)
    by_id = {c.country_id: c for c in countries}
    guesses = dao.list_africa_guesses(db, game.game_id)
    correct = [
        by_id[g.target_country_id].name
        for g in guesses
        if g.correct and g.target_country_id in by_id
    ]
    current = by_id.get(game.current_country_id)
    wrong = (
        [
            by_id[g.guessed_country_id].name
            for g in guesses
            if not g.correct
            and g.target_country_id == game.current_country_id
            and g.guessed_country_id in by_id
        ]
        if game.status == "in_progress"
        else []
    )
    last = None
    if guesses:
        g = guesses[-1]
        guessed = by_id.get(g.guessed_country_id)
        if guessed is not None:
            last = AfricaLastGuessData(guessed_country=guessed.name, correct=g.correct)
    return AfricaGameStateData(
        game_id=game.game_id,
        status=game.status,
        current_rank=current.area_rank if current else len(countries),
        total_countries=len(countries),
        correct_countries=correct,
        current_step=AfricaStepData(
            hint_level=game.hint_level,
            wrong_guesses=wrong,
            hints=_hints_for_level(current, game.hint_level) if current else {},
        ),
        last_guess=last,
    )


def _load_game(db: Session, game_id: str, visitor_id: str):
    visitor = visitor_id.strip()
    if not visitor:
        raise ValueError("visitor_id must not be blank")
    game = dao.get_africa_game(db, game_id)
    if game is None or game.visitor_id != visitor:
        raise LookupError("africa game not found")
    return game


def start_africa_game(db: Session, visitor_id: str) -> AfricaGameStateData:
    """Create a game at rank 1 (largest country) and return its state."""
    visitor = visitor_id.strip()
    if not visitor:
        raise ValueError("visitor_id must not be blank")
    first = get_africa_country_by_rank(db, 1)
    if first is None:
        raise ValueError("africa game countries are not seeded")
    try:
        game = dao.add_africa_game(db, visitor, first.country_id)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return _build_state(db, game)


def get_africa_game_state(
    db: Session, game_id: str, visitor_id: str
) -> AfricaGameStateData:
    """Bootstrap/resume state for a game (visitor must match)."""
    game = _load_game(db, game_id, visitor_id)
    return _build_state(db, game)


def submit_africa_guess(
    db: Session, game_id: str, visitor_id: str, guessed_country_id: int
) -> AfricaGameStateData:
    """Record a guess for the current target. Correct guesses advance
    to the next-smaller country (resetting hints/wrongs); the final
    correct guess completes the game. Wrong guesses never reveal the
    target. Guesses on a completed game are no-ops returning state."""
    game = _load_game(db, game_id, visitor_id)
    if game.status == "complete":
        return _build_state(db, game)
    countries = list_africa_countries(db)
    by_id = {c.country_id: c for c in countries}
    guessed = by_id.get(guessed_country_id)
    if guessed is None:
        raise ValueError("guessed_country_id is not in the africa game pool")
    current = by_id.get(game.current_country_id)
    if current is None:
        raise LookupError("africa game not found")
    correct = guessed_country_id == game.current_country_id
    try:
        dao.add_africa_guess(
            db,
            game_id=game.game_id,
            target_country_id=game.current_country_id,
            guessed_country_id=guessed_country_id,
            correct=correct,
            hint_level=game.hint_level,
        )
        if not correct and game.hint_level < MAX_HINT_LEVEL:
            # A miss automatically uncovers the next hint.
            dao.update_africa_game_progress(
                db, game, current_country_id=game.current_country_id,
                hint_level=game.hint_level + 1, status=game.status,
            )
        if correct:
            nxt = get_africa_country_by_rank(db, current.area_rank + 1)
            if nxt is None:
                dao.update_africa_game_progress(
                    db, game, current_country_id=game.current_country_id,
                    hint_level=game.hint_level, status="complete",
                )
            else:
                dao.update_africa_game_progress(
                    db, game, current_country_id=nxt.country_id,
                    hint_level=0, status="in_progress",
                )
        db.commit()
    except Exception:
        db.rollback()
        raise
    return _build_state(db, game)


def reveal_africa_answer(db: Session, game_id: str, visitor_id: str) -> str:
    """The current target's name — only once every hint is uncovered.

    Peeking doesn't record anything or advance the game; the player
    still submits the name as a guess to move on.
    """
    game = _load_game(db, game_id, visitor_id)
    if game.status == "complete" or game.hint_level < MAX_HINT_LEVEL:
        raise ValueError("the answer is available only after all hints are revealed")
    for country in list_africa_countries(db):
        if country.country_id == game.current_country_id:
            return country.name
    raise LookupError("africa game not found")


def reveal_next_africa_hint(
    db: Session, game_id: str, visitor_id: str
) -> AfricaGameStateData:
    """Advance the current step's hint level by one (capped at 4)."""
    game = _load_game(db, game_id, visitor_id)
    if game.status != "complete" and game.hint_level < MAX_HINT_LEVEL:
        try:
            dao.update_africa_game_progress(
                db, game, current_country_id=game.current_country_id,
                hint_level=game.hint_level + 1, status=game.status,
            )
            db.commit()
        except Exception:
            db.rollback()
            raise
    return _build_state(db, game)
