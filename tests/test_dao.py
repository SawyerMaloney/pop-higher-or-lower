import pytest
from sqlalchemy.exc import IntegrityError

from app import dao


def test_get_or_create_player_is_idempotent(db_session):
    first = dao.get_or_create_player(db_session, "Sam")
    second = dao.get_or_create_player(db_session, "  Sam  ")
    assert first.id == second.id
    assert [p.name for p in dao.list_players(db_session)] == ["Sam"]


def test_add_player_blank_name_rejected(db_session):
    with pytest.raises(ValueError):
        dao.add_player(db_session, "   ")
    db_session.rollback()


def test_add_player_duplicate_name_raises(db_session):
    dao.add_player(db_session, "Sam")
    db_session.commit()
    with pytest.raises(IntegrityError):
        dao.add_player(db_session, "Sam")
        db_session.flush()
    db_session.rollback()


def test_get_player_by_id_and_name(db_session):
    ada = dao.add_player(db_session, "Ada")
    db_session.commit()
    assert dao.get_player(db_session, ada.id).name == "Ada"
    assert dao.get_player_by_name(db_session, "Ada").id == ada.id
    assert dao.get_player(db_session, 99999) is None
    assert dao.get_player_by_name(db_session, "Nobody") is None


def test_add_score_paths(db_session):
    sam = dao.get_or_create_player(db_session, "Sam")

    via_relationship = dao.add_score_for_player(db_session, sam, streak=5)
    via_player_id = dao.add_score(db_session, sam.id, streak=9)
    missing = dao.add_score(db_session, 99999, streak=3)

    assert missing is None
    assert via_relationship.player_id == sam.id
    assert via_player_id.player_id == sam.id
    assert [s.streak for s in sam.scores] == [5, 9]
    assert dao.get_score(db_session, via_player_id.id).streak == 9


def test_top_scores_individual_streaks_and_tie_order(db_session):
    sam = dao.get_or_create_player(db_session, "Sam")
    ada = dao.get_or_create_player(db_session, "Ada")
    dao.add_score_for_player(db_session, sam, streak=5)
    dao.add_score_for_player(db_session, ada, streak=12)
    dao.add_score_for_player(db_session, sam, streak=12)
    db_session.commit()

    top = dao.top_scores(db_session, limit=3)
    # Ada's 12 inserted before Sam's 12, so Ada wins the tie.
    assert [(s.streak, s.player.name) for s in top] == [
        (12, "Ada"),
        (12, "Sam"),
        (5, "Sam"),
    ]


def test_list_scores_newest_first_with_limit(db_session):
    sam = dao.get_or_create_player(db_session, "Sam")
    for streak in (1, 2, 3):
        dao.add_score_for_player(db_session, sam, streak=streak)
    db_session.commit()

    assert [s.streak for s in dao.list_scores(db_session)] == [3, 2, 1]
    assert [s.streak for s in dao.list_scores(db_session, limit=2)] == [3, 2]
