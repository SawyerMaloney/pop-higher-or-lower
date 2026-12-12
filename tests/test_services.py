import pytest
from sqlalchemy import func, select

from app import services
from app.models import Player, Score


def _count(db, model) -> int:
    return db.scalars(select(func.count()).select_from(model)).one()


def test_record_game_over_creates_player_and_score(db_session):
    score = services.record_game_over(db_session, "Sam", streak=7)

    assert score.streak == 7
    assert score.player.name == "Sam"
    # Committed by the service, so the rows are in the database.
    assert _count(db_session, Player) == 1
    assert _count(db_session, Score) == 1


def test_record_game_over_reuses_existing_player(db_session):
    first = services.record_game_over(db_session, "Sam", streak=3)
    second = services.record_game_over(db_session, "  Sam  ", streak=8)

    assert first.player_id == second.player_id
    assert _count(db_session, Player) == 1
    assert _count(db_session, Score) == 2


@pytest.mark.parametrize(
    "name,streak",
    [("", 3), ("   ", 3), ("Sam", -1)],
)
def test_record_game_over_validation(db_session, name, streak):
    with pytest.raises(ValueError):
        services.record_game_over(db_session, name, streak=streak)
    assert _count(db_session, Player) == 0
    assert _count(db_session, Score) == 0


def test_get_leaderboard_orders_and_limits(db_session):
    services.record_game_over(db_session, "Sam", streak=5)
    services.record_game_over(db_session, "Ada", streak=12)
    services.record_game_over(db_session, "Sam", streak=9)

    board = services.get_leaderboard(db_session, limit=2)
    assert [(s.streak, s.player.name) for s in board] == [(12, "Ada"), (9, "Sam")]


def test_get_leaderboard_rejects_zero_limit(db_session):
    with pytest.raises(ValueError):
        services.get_leaderboard(db_session, limit=0)
