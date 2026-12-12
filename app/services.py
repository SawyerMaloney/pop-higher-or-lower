"""Service layer: game-level operations over the DAO.

The service owns transactions. DAO functions flush only (see AGENTS.md);
services commit once per operation and roll back on error. No HTTP types
here — routers translate ValueError into status codes.
"""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app import dao
from app.models import Country, Score

MAX_LEADERBOARD_LIMIT = 100


def record_game_over(db: Session, player_name: str, streak: int) -> Score:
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


def make_guess(
    db: Session,
    selected_id: int,
    other_id: int,
    selected_rounds_on_screen: int = 0,
    other_rounds_on_screen: int = 0,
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

    return GuessResult(
        selected=selected,
        other=other,
        correct=correct,
        replacement=replacement,
        replaced_country_id=replaced_country_id,
    )
