"""Africa game data layer: seed backfill, DAO lookups, service helpers."""

import json
from pathlib import Path

from app import dao, services
from app.seed import backfill_africa

COUNTRIES_JSON = Path(__file__).parent.parent / "countries.json"


def _seed_all_db(db_session):
    data = json.loads(COUNTRIES_JSON.read_text(encoding="utf-8"))
    for name, values in data.items():
        dao.add_country(
            db_session,
            name,
            values["population"],
            values["flag_file_path"],
            continent=values["continent"],
        )
    db_session.commit()


def test_backfill_africa_is_idempotent_and_seeds_hints(db_session):
    _seed_all_db(db_session)
    assert backfill_africa(db_session) == 54
    assert backfill_africa(db_session) == 0

    algeria = dao.get_country_by_name(db_session, "Algeria")
    assert algeria.area_km2 == 2381741
    hint = dao.get_africa_hint(db_session, algeria.id)
    assert hint is not None
    assert hint.region == "Northern Africa"
    assert hint.neighbors_a == ["Morocco", "Tunisia", "Libya"]
    assert hint.neighbors_b == ["Niger", "Mali", "Mauritania"]

    # Non-African countries stay untouched.
    france = dao.get_country_by_name(db_session, "France")
    assert france.area_km2 is None
    assert dao.get_africa_hint(db_session, france.id) is None


def test_dao_area_ordering(db_session):
    _seed_all_db(db_session)
    backfill_africa(db_session)

    countries = dao.list_africa_countries_by_area(db_session)
    assert len(countries) == 54
    assert countries[0].name == "Algeria"
    assert countries[-1].name == "Seychelles"
    areas = [c.area_km2 for c in countries]
    assert areas == sorted(areas, reverse=True)
    assert len(dao.list_africa_hints(db_session)) == 54


def test_service_list_returns_all_hints_ranked(db_session):
    _seed_all_db(db_session)
    backfill_africa(db_session)

    countries = services.list_africa_countries(db_session)
    assert len(countries) == 54
    assert [c.area_rank for c in countries] == list(range(1, 55))

    nigeria = countries[13]
    assert nigeria.name == "Nigeria"
    assert nigeria.area_rank == 14
    assert nigeria.area_km2 == 923768
    assert nigeria.region == "Western Africa"
    assert nigeria.geography == "Gulf of Guinea, Niger Delta"
    assert nigeria.neighbors_a == ["Benin", "Niger"]
    assert nigeria.neighbors_b == ["Chad", "Cameroon"]
    assert nigeria.nearest is None

    madagascar = services.get_africa_country_by_name(db_session, "madagascar")
    assert madagascar is not None
    assert madagascar.neighbors_a == []
    assert madagascar.neighbors_b == []
    assert madagascar.nearest == ["Mozambique"]

    morocco = services.get_africa_country_by_name(db_session, "Morocco")
    assert morocco is not None
    assert morocco.neighbors_a == ["Algeria"]
    assert morocco.neighbors_b == []


def test_service_rank_name_and_next_lookups(db_session):
    _seed_all_db(db_session)
    backfill_africa(db_session)

    first = services.get_africa_country_by_rank(db_session, 1)
    assert first is not None and first.name == "Algeria"
    last = services.get_africa_country_by_rank(db_session, 54)
    assert last is not None and last.name == "Seychelles"
    assert services.get_africa_country_by_rank(db_session, 55) is None
    assert services.get_africa_country_by_rank(db_session, 0) is None

    by_name = services.get_africa_country_by_name(db_session, "  nIgErIa ")
    assert by_name is not None and by_name.name == "Nigeria"
    assert services.get_africa_country_by_name(db_session, "France") is None

    nxt = services.get_next_country(db_session, "Algeria")
    assert nxt is not None and nxt.name == "DR Congo"
    assert services.get_next_country(db_session, "Seychelles") is None
    assert services.get_next_country(db_session, "Atlantis") is None


def test_is_correct_next_guess(db_session):
    _seed_all_db(db_session)
    backfill_africa(db_session)

    assert services.is_correct_next_guess(db_session, "Algeria", "DR Congo") is True
    assert services.is_correct_next_guess(db_session, "Algeria", "dr congo") is True
    assert services.is_correct_next_guess(db_session, "Algeria", "Sudan") is False
    assert services.is_correct_next_guess(db_session, "Seychelles", "Seychelles") is False
    assert services.is_correct_next_guess(db_session, "France", "Algeria") is False


def _seeded(db_session):
    _seed_all_db(db_session)
    backfill_africa(db_session)
    return {c.name: c for c in services.list_africa_countries(db_session)}


def test_africa_game_flow_wrong_hint_correct(db_session):
    by_name = _seeded(db_session)
    state = services.start_africa_game(db_session, "visitor-g1")
    assert state.status == "in_progress"
    assert state.current_rank == 1
    assert state.total_countries == 54
    assert state.correct_countries == []
    assert state.current_step.hint_level == 0
    assert state.current_step.hints == {}
    assert state.last_guess is None

    # Hint 1 reveals region + population only.
    state = services.reveal_next_africa_hint(db_session, state.game_id, "visitor-g1")
    assert state.current_step.hints == {"region": "Northern Africa", "population": "46.8M"}

    # Wrong guess (Sudan): recorded on this step, target not revealed.
    state = services.submit_africa_guess(
        db_session, state.game_id, "visitor-g1", by_name["Sudan"].country_id
    )
    assert state.current_rank == 1
    # The miss auto-revealed the next hint (level 1 -> 2: geography).
    assert state.current_step.hint_level == 2
    assert state.current_step.hints["geography"]
    assert state.current_step.wrong_guesses == ["Sudan"]
    assert state.last_guess is not None
    assert state.last_guess.guessed_country == "Sudan" and state.last_guess.correct is False

    # Correct guess (Algeria): advances, resets hints/wrongs, echoes guess.
    state = services.submit_africa_guess(
        db_session, state.game_id, "visitor-g1", by_name["Algeria"].country_id
    )
    assert state.current_rank == 2
    assert state.correct_countries == ["Algeria"]
    assert state.current_step.hint_level == 0
    assert state.current_step.wrong_guesses == []
    assert state.last_guess is not None and state.last_guess.correct is True

    # Resume via status reproduces the same state.
    resumed = services.get_africa_game_state(db_session, state.game_id, "visitor-g1")
    assert resumed == state


def test_africa_game_visitor_and_pool_guards(db_session):
    by_name = _seeded(db_session)
    state = services.start_africa_game(db_session, "visitor-g2")

    try:
        services.get_africa_game_state(db_session, state.game_id, "someone-else")
    except LookupError:
        pass
    else:
        raise AssertionError("mismatched visitor must not load the game")

    france = dao.get_country_by_name(db_session, "France")
    try:
        services.submit_africa_guess(db_session, state.game_id, "visitor-g2", france.id)
    except ValueError:
        pass
    else:
        raise AssertionError("non-pool guess must be rejected")

    for fn in (services.start_africa_game,):
        try:
            fn(db_session, "  ")
        except ValueError:
            pass
        else:
            raise AssertionError("blank visitor must be rejected")


def test_africa_game_completion(db_session):
    by_name = _seeded(db_session)
    state = services.start_africa_game(db_session, "visitor-g3")
    ordered = sorted(by_name.values(), key=lambda c: c.area_rank)
    for country in ordered:
        state = services.submit_africa_guess(
            db_session, state.game_id, "visitor-g3", country.country_id
        )
    assert state.status == "complete"
    assert state.correct_countries == [c.name for c in ordered]
    # Guesses after completion are no-ops.
    again = services.submit_africa_guess(
        db_session, state.game_id, "visitor-g3", ordered[0].country_id
    )
    assert again == state


def test_wrong_guesses_auto_reveal_hints_to_cap_then_answer(db_session):
    by_name = _seeded(db_session)
    state = services.start_africa_game(db_session, "visitor-g4")
    wrong_names = ["Sudan", "Libya", "Chad", "Niger", "Mali"]
    for i, name in enumerate(wrong_names, start=1):
        state = services.submit_africa_guess(
            db_session, state.game_id, "visitor-g4", by_name[name].country_id
        )
        assert state.current_step.hint_level == min(i, 4)
    assert state.current_step.wrong_guesses == wrong_names
    assert services.reveal_africa_answer(db_session, state.game_id, "visitor-g4") == "Algeria"

    # Fresh game: answer unavailable before all hints revealed.
    fresh = services.start_africa_game(db_session, "visitor-g5")
    try:
        services.reveal_africa_answer(db_session, fresh.game_id, "visitor-g5")
    except ValueError:
        pass
    else:
        raise AssertionError("answer must be gated on full hint reveal")


def test_africa_api_flow(db_session, client):
    by_name = _seeded(db_session)

    pool = client.get("/api/africa/countries")
    assert pool.status_code == 200
    assert len(pool.json()) == 54
    assert all(set(o) == {"country_id", "name"} for o in pool.json())

    created = client.post("/api/africa/games", json={"visitor_id": "api-v1"})
    assert created.status_code == 201
    body = created.json()
    assert body["current_rank"] == 1
    assert body["current_step"] == {"hint_level": 0, "wrong_guesses": [], "hints": {}}
    game_id = body["game_id"]

    hinted = client.post(
        f"/api/africa/games/{game_id}/hint", json={"visitor_id": "api-v1"}
    )
    assert hinted.status_code == 200
    assert hinted.json()["current_step"]["hints"]["region"] == "Northern Africa"

    wrong = client.post(
        f"/api/africa/games/{game_id}/guess",
        json={"visitor_id": "api-v1", "guessed_country_id": by_name["Sudan"].country_id},
    )
    assert wrong.status_code == 200
    assert wrong.json()["current_step"]["wrong_guesses"] == ["Sudan"]

    right = client.post(
        f"/api/africa/games/{game_id}/guess",
        json={"visitor_id": "api-v1", "guessed_country_id": by_name["Algeria"].country_id},
    )
    assert right.status_code == 200
    assert right.json()["correct_countries"] == ["Algeria"]

    status = client.get(f"/api/africa/games/{game_id}", params={"visitor_id": "api-v1"})
    assert status.status_code == 200
    assert status.json() == right.json()

    # Answer is gated until all four hints are revealed.
    early = client.post(
        f"/api/africa/games/{game_id}/answer", json={"visitor_id": "api-v1"}
    )
    assert early.status_code == 422
    for _ in range(4):
        client.post(f"/api/africa/games/{game_id}/hint", json={"visitor_id": "api-v1"})
    revealed = client.post(
        f"/api/africa/games/{game_id}/answer", json={"visitor_id": "api-v1"}
    )
    assert revealed.status_code == 200
    assert revealed.json() == {"answer": "DR Congo"}

    missing = client.get(f"/api/africa/games/{game_id}", params={"visitor_id": "nope"})
    assert missing.status_code == 404

    bad = client.post(
        f"/api/africa/games/{game_id}/guess",
        json={"visitor_id": "api-v1", "guessed_country_id": 999999},
    )
    assert bad.status_code == 422
