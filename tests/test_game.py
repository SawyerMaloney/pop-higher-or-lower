import pytest

import app.main as main_module
from app import dao, services

COUNTRIES = [
    ("Alpha", 100, "flags/alpha.svg"),
    ("Beta", 1_000_000, "flags/beta.svg"),
    ("Gamma", 50_000, "flags/gamma.svg"),
    ("Delta", 10_000_000, "flags/delta.svg"),
]


def _seed(db):
    countries = [
        dao.add_country(db, name, population, flag) for name, population, flag in COUNTRIES
    ]
    db.commit()
    return {c.name: c for c in countries}


# --- service layer -----------------------------------------------------------

def test_start_game_returns_two_distinct(db_session):
    _seed(db_session)
    pair = services.start_game(db_session)
    assert len(pair) == 2
    assert pair[0].id != pair[1].id


def test_make_guess_correct_returns_replacement(db_session):
    by_name = _seed(db_session)
    result = services.make_guess(
        db_session, by_name["Beta"].id, by_name["Alpha"].id
    )
    assert result.correct is True
    assert result.replacement is not None
    assert result.replacement.id not in {by_name["Beta"].id, by_name["Alpha"].id}
    # Equal time on screen: the loser is replaced; Beta stays.
    assert result.replaced_country_id == by_name["Alpha"].id
    assert result.next_pair is not None
    assert {c.id for c in result.next_pair} == {by_name["Beta"].id, result.replacement.id}
    assert result.score == 1


def test_make_guess_replaces_longest_on_screen_even_if_it_won(db_session):
    by_name = _seed(db_session)
    # Beta wins on population but has been on screen longest, so Beta
    # (not the loser, Alpha) is the one replaced.
    result = services.make_guess(
        db_session,
        by_name["Beta"].id,
        by_name["Alpha"].id,
        selected_rounds_on_screen=3,
        other_rounds_on_screen=0,
    )
    assert result.correct is True
    assert result.replaced_country_id == by_name["Beta"].id
    assert result.replacement.id not in {by_name["Beta"].id, by_name["Alpha"].id}
    # Alpha (the loser) is the one that stays this time.
    assert {c.id for c in result.next_pair} == {by_name["Alpha"].id, result.replacement.id}


def test_make_guess_wrong_has_no_replacement(db_session):
    by_name = _seed(db_session)
    result = services.make_guess(
        db_session, by_name["Alpha"].id, by_name["Delta"].id
    )
    assert result.correct is False
    assert result.replacement is None
    assert result.next_pair is None
    assert result.score == 0


def test_make_guess_same_country_rejected(db_session):
    by_name = _seed(db_session)
    with pytest.raises(ValueError):
        services.make_guess(db_session, by_name["Alpha"].id, by_name["Alpha"].id)


def test_make_guess_unknown_country(db_session):
    by_name = _seed(db_session)
    with pytest.raises(LookupError):
        services.make_guess(db_session, by_name["Alpha"].id, 99999)


# --- API ---------------------------------------------------------------------

def _seed_via_factory(session_factory):
    db = session_factory()
    try:
        return _seed(db)
    finally:
        db.close()


def test_start_endpoint_hides_populations(client, session_factory):
    _seed_via_factory(session_factory)
    resp = client.get("/api/game/start")
    assert resp.status_code == 200
    body = resp.json()
    assert body["session_id"]
    rows = body["countries"]
    assert len(rows) == 2
    assert all("population" not in row for row in rows)


def test_guess_endpoint_reveals_populations(client, session_factory):
    by_name = _seed_via_factory(session_factory)
    resp = client.post(
        "/api/game/guess",
        json={
            "selected_country_id": by_name["Delta"].id,
            "other_country_id": by_name["Alpha"].id,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["correct"] is True
    assert body["selected"]["population"] == 10_000_000
    assert body["other"]["population"] == 100
    assert body["finished"] is False
    assert body["score"] == 1
    assert body["next_pair"] is not None
    assert len(body["next_pair"]) == 2
    assert all("population" not in row for row in body["next_pair"])
    # Delta won and stayed; one new country joined it.
    assert by_name["Delta"].id in {row["id"] for row in body["next_pair"]}


def test_guess_endpoint_replaces_oldest(client, session_factory):
    by_name = _seed_via_factory(session_factory)
    resp = client.post(
        "/api/game/guess",
        json={
            "selected_country_id": by_name["Delta"].id,
            "other_country_id": by_name["Alpha"].id,
            "selected_rounds_on_screen": 4,
            "other_rounds_on_screen": 1,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["correct"] is True
    # Delta was longest on screen, so Alpha stays and Delta is gone.
    next_ids = {row["id"] for row in body["next_pair"]}
    assert by_name["Alpha"].id in next_ids
    assert by_name["Delta"].id not in next_ids


def test_guess_endpoint_errors(client, session_factory):
    by_name = _seed_via_factory(session_factory)
    same = client.post(
        "/api/game/guess",
        json={
            "selected_country_id": by_name["Alpha"].id,
            "other_country_id": by_name["Alpha"].id,
        },
    )
    unknown = client.post(
        "/api/game/guess",
        json={"selected_country_id": by_name["Alpha"].id, "other_country_id": 99999},
    )
    assert same.status_code == 422
    assert unknown.status_code == 404


def test_home_page_renders_game(client, session_factory, monkeypatch, tmp_path):
    # Force the no-build fallback (Jinja page) regardless of any local
    # frontend/dist build present on the developer's machine.
    monkeypatch.setattr(main_module, "FRONTEND_DIST", tmp_path)
    _seed_via_factory(session_factory)
    resp = client.get("/")
    assert resp.status_code == 200
    assert "Higher or Lower?" in resp.text
    assert "Game over" in resp.text  # hidden section markup is present
    assert any(name in resp.text for name, _, _ in COUNTRIES)


def test_home_serves_frontend_build_when_present(client, monkeypatch, tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<div id=\"root\">SPA SHELL</div>", encoding="utf-8")
    monkeypatch.setattr(main_module, "FRONTEND_DIST", dist)
    resp = client.get("/")
    assert resp.status_code == 200
    assert "SPA SHELL" in resp.text


def test_flag_files_are_served(client):
    resp = client.get("/flags/france.svg")
    assert resp.status_code == 200
    assert "svg" in resp.headers["content-type"]
