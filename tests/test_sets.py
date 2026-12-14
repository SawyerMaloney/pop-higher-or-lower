import json
from collections import Counter
from pathlib import Path

import pytest

from app import dao, services

COUNTRIES_JSON = Path(__file__).parent.parent / "countries.json"
CONTINENT_BY_NAME = {
    name: values["continent"]
    for name, values in json.loads(COUNTRIES_JSON.read_text(encoding="utf-8")).items()
}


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


def test_list_sets_counts(db_session):
    _seed_all_db(db_session)
    sets = services.list_sets(db_session)
    assert sets[0] == {"slug": "world", "label": "World", "country_count": 207}
    counts = {s["slug"]: s["country_count"] for s in sets[1:]}
    assert counts == dict(Counter(CONTINENT_BY_NAME.values()))


def test_start_game_restricts_to_set(db_session):
    _seed_all_db(db_session)
    _, countries = services.start_game_with_session(db_session, set_slug="africa")
    assert len(countries) == 2
    assert all(c.continent == "africa" for c in countries)

    with pytest.raises(ValueError):
        services.start_game_with_session(db_session, set_slug="mars")


def test_guess_replacements_stay_in_set(db_session):
    _seed_all_db(db_session)
    sid, pair = services.start_game_with_session(
        db_session, session_id="set-session", set_slug="south-america"
    )
    seen = list(pair)
    for streak in range(5):
        a, b = pair
        higher, lower = (a, b) if a.population >= b.population else (b, a)
        result = services.make_guess(
            db_session,
            higher.id,
            lower.id,
            session_id=sid,
            streak_before=streak,
            set_slug="south-america",
        )
        assert result.correct
        assert result.next_pair is not None
        assert all(c.continent == "south-america" for c in result.next_pair)
        seen.extend(result.next_pair)
        pair = result.next_pair
    assert all(c.continent == "south-america" for c in seen)


def test_guess_rejects_pair_outside_set(db_session):
    _seed_all_db(db_session)
    _, pair = services.start_game_with_session(db_session, set_slug="africa")
    european = dao.get_country_by_name(db_session, "France")
    with pytest.raises(ValueError):
        services.make_guess(
            db_session,
            pair[0].id,
            european.id,
            set_slug="africa",
        )


def test_cooldown_cap_for_small_pools(db_session):
    _seed_all_db(db_session)
    for cid in range(1, 11):
        dao.add_event(
            db_session,
            "guess_made",
            session_id="cool-session",
            details={"replaced_country_id": cid},
        )
    db_session.commit()
    assert services._recently_departed_ids(db_session, "cool-session") == list(range(1, 11))
    assert services._recently_departed_ids(db_session, "cool-session", 4) == [7, 8, 9, 10]
    assert services._recently_departed_ids(db_session, "cool-session", 0) == []


def test_score_set_slug_tagging(db_session):
    _seed_all_db(db_session)
    tagged = services.record_game_over(db_session, "Sam", 5, set_slug="asia")
    assert tagged.set_slug == "asia"
    world = services.record_game_over(db_session, "Sam", 3, set_slug="world")
    assert world.set_slug is None
    with pytest.raises(ValueError):
        services.record_game_over(db_session, "Sam", 1, set_slug="mars")


def test_sets_api_and_invalid_slug(client, session_factory):
    db = session_factory()
    try:
        _seed_all_db(db)
    finally:
        db.close()

    resp = client.get("/api/game/sets")
    assert resp.status_code == 200
    sets = resp.json()
    assert sets[0]["slug"] == "world"
    assert {s["slug"] for s in sets} == {
        "world", "africa", "asia", "europe",
        "north-america", "south-america", "oceania",
    }

    resp = client.get("/api/game/start", params={"set_slug": "europe"})
    assert resp.status_code == 200
    names = [c["name"] for c in resp.json()["countries"]]
    assert all(CONTINENT_BY_NAME[n] == "europe" for n in names)

    resp = client.get("/api/game/start", params={"set_slug": "mars"})
    assert resp.status_code == 422


def test_leaderboard_scoped_by_set(db_session):
    _seed_all_db(db_session)
    services.record_game_over(db_session, "Sam", 5)
    services.record_game_over(db_session, "Sam", 9, set_slug="asia")
    services.record_game_over(db_session, "Kim", 2, set_slug="asia")
    services.record_game_over(db_session, "Sam", 7, set_slug="europe")

    world = services.get_leaderboard_window(db_session, "all_time", 10)
    assert [s.streak for s in world] == [5]

    asia = services.get_leaderboard_window(db_session, "all_time", 10, set_slug="asia")
    assert [(s.player.name, s.streak) for s in asia] == [("Sam", 9), ("Kim", 2)]

    europe = services.get_leaderboard_window(db_session, "all_time", 10, set_slug="europe")
    assert [s.streak for s in europe] == [7]

    with pytest.raises(ValueError):
        services.get_leaderboard_window(db_session, "all_time", 10, set_slug="mars")


def test_leaderboard_api_set_filter(client, session_factory):
    db = session_factory()
    try:
        _seed_all_db(db)
        services.record_game_over(db, "Sam", 5)
        services.record_game_over(db, "Sam", 9, set_slug="asia")
    finally:
        db.close()

    resp = client.get("/api/scores/leaderboard", params={"window": "all_time"})
    assert resp.status_code == 200
    rows = resp.json()
    assert [r["streak"] for r in rows] == [5]
    assert rows[0]["set_slug"] == "world"

    resp = client.get(
        "/api/scores/leaderboard", params={"window": "all_time", "set_slug": "asia"}
    )
    assert resp.status_code == 200
    rows = resp.json()
    assert [r["streak"] for r in rows] == [9]
    assert rows[0]["set_slug"] == "asia"

    resp = client.get("/api/scores/leaderboard", params={"set_slug": "mars"})
    assert resp.status_code == 422

    resp = client.get("/api/scores/top", params={"set_slug": "asia"})
    assert resp.status_code == 200
    assert [r["streak"] for r in resp.json()] == [9]
