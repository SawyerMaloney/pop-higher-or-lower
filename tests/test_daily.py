import json
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from app import dao
from app.services import daily
from app.services.daily import DailyThemeDefinition, NamedCountryPair
from app.schemas import CountryPair

FIXED_DATE = min(daily.DAILY_SCHEDULE)  # 2026-12-14, wwii


def _load_dataset():
    path = Path(__file__).parent.parent / "countries.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _seed_all_db(db_session):
    by_name = {}
    for name, values in _load_dataset().items():
        by_name[name] = dao.add_country(
            db_session, name, values["population"], values["flag_file_path"]
        )
    db_session.commit()
    return by_name


def _seed_all(session_factory):
    db = session_factory()
    try:
        return _seed_all_db(db)
    finally:
        db.close()


def _play(db, outcome_attempt_id, visitor, *, correct=True):
    """Drive an attempt to its end picking the higher (or lower) country."""
    outcome = None
    while True:
        attempt = dao.get_daily_attempt(db, outcome_attempt_id)
        pair = daily._pairs_of(attempt)[attempt.current_index]
        a = dao.get_country(db, pair.country_a_id)
        b = dao.get_country(db, pair.country_b_id)
        higher, lower = (a, b) if a.population >= b.population else (b, a)
        pick = higher if correct else lower
        outcome = daily.submit_daily_guess(db, attempt.id, visitor, pick.id)
        if outcome.finished:
            return outcome


# --- typed models --------------------------------------------------------------

def test_country_pair_requires_distinct_countries():
    with pytest.raises(ValidationError):
        CountryPair(country_a_id=1, country_b_id=1)
    pair = CountryPair(country_a_id=1, country_b_id=2)
    assert pair.model_dump() == {"country_a_id": 1, "country_b_id": 2}


def test_named_pair_requires_distinct_countries():
    with pytest.raises(ValidationError):
        NamedCountryPair(country_a="France", country_b="France")


def test_theme_definition_shape_validation():
    base = {"slug": "test-theme", "title": "T", "blurb": "B"}
    with pytest.raises(ValidationError):  # both shapes set
        DailyThemeDefinition(**base, pairing="proximity", side_a=["France"],
                             side_b=["Germany"],
                             pairs=[NamedCountryPair(country_a="Spain", country_b="Italy")])
    with pytest.raises(ValidationError):  # overlapping sides
        DailyThemeDefinition(**base, pairing="proximity", side_a=["France"],
                             side_b=["France"])
    with pytest.raises(ValidationError):  # country repeated across explicit pairs
        DailyThemeDefinition(**base, pairing="explicit", pairs=[
            NamedCountryPair(country_a="France", country_b="Germany"),
            NamedCountryPair(country_a="France", country_b="Spain"),
        ])


# --- registry, schedule, generation ---------------------------------------------

def test_registry_references_only_real_countries(db_session):
    by_name = _seed_all_db(db_session)
    assert daily.registry_problems(by_name) == []


def test_schedule_lookup_and_unscheduled_day():
    assert daily.theme_for_date(FIXED_DATE).slug == "wwii"
    assert daily.theme_for_date(date(2026, 12, 25)) is None


def test_generation_is_deterministic_disjoint_and_sized(db_session):
    by_name = _seed_all_db(db_session)
    for d in sorted(daily.DAILY_SCHEDULE):
        theme = daily.theme_for_date(d)
        pairs1 = daily.generate_pairs(theme, d, by_name)
        pairs2 = daily.generate_pairs(theme, d, by_name)
        assert pairs1 == pairs2
        assert len(pairs1) == daily.expected_pair_count(theme)
        ids = [c for p in pairs1 for c in (p.country_a_id, p.country_b_id)]
        assert len(ids) == len(set(ids))  # disjoint: no country twice in a day
    # Different date, same theme -> different day's list.
    theme = daily.theme_for_date(FIXED_DATE)
    other = daily.generate_pairs(theme, date(2026, 12, 20), by_name)
    assert other != daily.generate_pairs(theme, FIXED_DATE, by_name)


# --- service lifecycle -----------------------------------------------------------

def test_status_available_and_unavailable(db_session):
    _seed_all_db(db_session)
    info = daily.get_daily_status(db_session, "visitor-1", eastern_date=FIXED_DATE)
    assert info.available is True
    assert info.theme.slug == "wwii"
    assert info.pair_count == 9
    assert info.ranked_attempt is None

    off = daily.get_daily_status(db_session, "visitor-1", eastern_date=date(2026, 12, 25))
    assert off.available is False
    assert off.theme is None


def test_failed_run_starts_next_ranked_attempt_until_solved(db_session):
    _seed_all_db(db_session)
    first = daily.start_daily_attempt(db_session, "visitor-1", eastern_date=FIXED_DATE)
    assert first.attempt.is_ranked is True
    assert first.attempts_used == 1
    assert first.total_pairs == 9

    resumed = daily.start_daily_attempt(db_session, "visitor-1", eastern_date=FIXED_DATE)
    assert resumed.attempt.id == first.attempt.id

    outcome = _play(db_session, first.attempt.id, "visitor-1", correct=False)
    assert outcome.finished is True and outcome.perfect is False
    assert outcome.attempts_used == 1
    assert outcome.better_than_pct is None  # not solved yet: no percentile

    second = daily.start_daily_attempt(db_session, "visitor-1", eastern_date=FIXED_DATE)
    assert second.attempt.id != first.attempt.id
    assert second.attempt.is_ranked is True  # unlimited ranked tries until solved
    assert second.attempts_used == 2
    assert second.attempt.pairs == first.attempt.pairs  # identical day list

    solved = _play(db_session, second.attempt.id, "visitor-1", correct=True)
    assert solved.perfect is True
    assert solved.attempts_used == 2
    assert [r.correct_count for r in solved.attempt_rows] == [0, 9]
    assert [r.perfect for r in solved.attempt_rows] == [False, True]

    practice = daily.start_daily_attempt(db_session, "visitor-1", eastern_date=FIXED_DATE)
    assert practice.attempt.id != second.attempt.id
    assert practice.attempt.is_ranked is False  # solved: record locked, practice only


def test_perfect_run_leaderboard_and_name_claim(db_session):
    _seed_all_db(db_session)
    info = daily.start_daily_attempt(db_session, "visitor-1", eastern_date=FIXED_DATE)
    outcome = _play(db_session, info.attempt.id, "visitor-1", correct=True)
    assert outcome.perfect is True
    assert outcome.score == outcome.total_pairs == 9
    assert outcome.rank == 1

    with pytest.raises(daily.AttemptFinishedError):
        daily.submit_daily_guess(db_session, info.attempt.id, "visitor-1", info.pair[0].id)

    board = daily.daily_leaderboard(db_session, FIXED_DATE)
    assert [e.attempt.id for e in board] == [info.attempt.id]
    assert board[0].attempt.player_name is None

    claimed, rank = daily.claim_daily_name(
        db_session, info.attempt.id, "visitor-1", "  Sam  "
    )
    assert claimed.player_name == "Sam"
    assert rank == 1
    board = daily.daily_leaderboard(db_session, FIXED_DATE)
    assert board[0].attempt.player_name == "Sam"


def test_name_claim_requires_perfect_run(db_session):
    _seed_all_db(db_session)
    info = daily.start_daily_attempt(db_session, "visitor-2", eastern_date=FIXED_DATE)
    _play(db_session, info.attempt.id, "visitor-2", correct=False)
    with pytest.raises(ValueError):
        daily.claim_daily_name(db_session, info.attempt.id, "visitor-2", "Sam")


def test_guess_guards(db_session):
    by_name = _seed_all_db(db_session)
    info = daily.start_daily_attempt(db_session, "visitor-3", eastern_date=FIXED_DATE)
    pair_ids = {c.id for c in info.pair}
    outsider = next(c for c in by_name.values() if c.id not in pair_ids)
    with pytest.raises(ValueError):
        daily.submit_daily_guess(db_session, info.attempt.id, "visitor-3", outsider.id)
    with pytest.raises(LookupError):
        daily.submit_daily_guess(db_session, info.attempt.id, "someone-else", info.pair[0].id)
    with pytest.raises(LookupError):
        daily.submit_daily_guess(db_session, 99999, "visitor-3", info.pair[0].id)


# --- API ------------------------------------------------------------------------

def test_daily_api_flow(client, session_factory, monkeypatch):
    monkeypatch.setattr(daily, "eastern_today", lambda now_utc=None: FIXED_DATE)
    by_name = _seed_all(session_factory)

    status = client.get("/api/game/daily/status", params={"visitor_id": "api-visitor"})
    assert status.status_code == 200
    body = status.json()
    assert body["available"] is True
    assert body["eastern_date"] == FIXED_DATE.isoformat()
    assert body["theme"]["slug"] == "wwii"
    assert body["theme"]["pair_count"] == 9
    assert body["theme"]["country_count"] == 18
    assert body["attempt"] is None

    start = client.post(
        "/api/game/daily/start", json={"visitor_id": "api-visitor"}
    )
    assert start.status_code == 200
    start_body = start.json()
    assert start_body["ranked"] is True
    assert start_body["total_pairs"] == 9
    assert all("population" not in row for row in start_body["slots"])
    attempt_id = start_body["attempt_id"]

    # Play perfectly through the API.
    outcome = None
    for _ in range(9):
        db = session_factory()
        try:
            attempt = dao.get_daily_attempt(db, attempt_id)
            pair = daily._pairs_of(attempt)[attempt.current_index]
            a = dao.get_country(db, pair.country_a_id)
            b = dao.get_country(db, pair.country_b_id)
        finally:
            db.close()
        pick = a if a.population >= b.population else b
        resp = client.post(
            "/api/game/daily/guess",
            json={
                "attempt_id": attempt_id,
                "visitor_id": "api-visitor",
                "selected_country_id": pick.id,
            },
        )
        assert resp.status_code == 200
        outcome = resp.json()
        assert "population" in outcome["selected"]
        if outcome["next_pair"]:
            assert all("population" not in row for row in outcome["next_pair"])
    assert outcome["finished"] is True
    assert outcome["perfect"] is True
    assert outcome["rank"] == 1
    assert outcome["attempts_used"] == 1
    assert [r["correct_count"] for r in outcome["attempt_rows"]] == [9]

    again = client.post(
        "/api/game/daily/guess",
        json={
            "attempt_id": attempt_id,
            "visitor_id": "api-visitor",
            "selected_country_id": pick.id,
        },
    )
    assert again.status_code == 409

    board = client.get(
        "/api/game/daily/leaderboard", params={"eastern_date": FIXED_DATE.isoformat()}
    )
    assert board.status_code == 200
    assert [e["attempt_id"] for e in board.json()] == [attempt_id]
    assert board.json()[0]["attempts_used"] == 1

    claimed = client.post(
        f"/api/game/daily/{attempt_id}/name",
        json={"visitor_id": "api-visitor", "player_name": "API Sam"},
    )
    assert claimed.status_code == 200
    assert claimed.json()["player_name"] == "API Sam"
    assert claimed.json()["rank"] == 1


def test_daily_api_unknown_attempt(client, monkeypatch):
    monkeypatch.setattr(daily, "eastern_today", lambda now_utc=None: FIXED_DATE)
    resp = client.post(
        "/api/game/daily/guess",
        json={"attempt_id": 99999, "visitor_id": "v", "selected_country_id": 1},
    )
    assert resp.status_code == 404


def test_better_than_pct_ranks_by_correct_then_duration(db_session):
    _seed_all_db(db_session)
    attempts = []
    for i, secs in enumerate([30, 10, 20]):
        visitor = f"pct-{i}"
        info = daily.start_daily_attempt(db_session, visitor, eastern_date=FIXED_DATE)
        outcome = _play(db_session, info.attempt.id, visitor, correct=True)
        if i == 0:
            assert outcome.better_than_pct is None  # no others to compare yet
        att = dao.get_daily_attempt(db_session, info.attempt.id)
        att.started_at = datetime(2026, 12, 14, 12, 0, 0)
        att.finished_at = att.started_at + timedelta(seconds=secs)
        db_session.commit()
        attempts.append(att)

    # Durations 30s / 10s / 20s among perfects: slowest beats nobody,
    # fastest beats everybody, middle beats only the slowest.
    assert daily._better_than_pct(db_session, attempts[0]) == 0
    assert daily._better_than_pct(db_session, attempts[1]) == 100
    assert daily._better_than_pct(db_session, attempts[2]) == 50

    # A lost run is not a solve: no percentile until they solve it.
    info = daily.start_daily_attempt(db_session, "pct-loser", eastern_date=FIXED_DATE)
    outcome = _play(db_session, info.attempt.id, "pct-loser", correct=False)
    assert outcome.better_than_pct is None
    assert daily._better_than_pct(db_session, outcome.attempt) is None

    # A new fast perfect beats the loser (fewer correct) and all slower
    # perfects: 100% of the field.
    info = daily.start_daily_attempt(db_session, "pct-fast", eastern_date=FIXED_DATE)
    outcome = _play(db_session, info.attempt.id, "pct-fast", correct=True)
    assert outcome.better_than_pct == 100


def test_multi_attempt_solve_ranks_by_attempts_then_successful_duration(db_session):
    _seed_all_db(db_session)

    # slow-solver: miss run 1, solve run 2 with a fast successful run (10s).
    first = daily.start_daily_attempt(db_session, "slow-solver", eastern_date=FIXED_DATE)
    _play(db_session, first.attempt.id, "slow-solver", correct=False)
    second = daily.start_daily_attempt(db_session, "slow-solver", eastern_date=FIXED_DATE)
    assert second.attempts_used == 2
    outcome2 = _play(db_session, second.attempt.id, "slow-solver", correct=True)
    assert outcome2.perfect is True and outcome2.attempts_used == 2
    assert [r.correct_count for r in outcome2.attempt_rows] == [0, 9]
    att2 = dao.get_daily_attempt(db_session, second.attempt.id)
    att2.started_at = datetime(2026, 12, 14, 12, 0, 0)
    att2.finished_at = att2.started_at + timedelta(seconds=10)
    db_session.commit()

    # one-try: solves first try but their successful run took 99s.
    info = daily.start_daily_attempt(db_session, "one-try", eastern_date=FIXED_DATE)
    outcome1 = _play(db_session, info.attempt.id, "one-try", correct=True)
    assert outcome1.perfect is True and outcome1.attempts_used == 1
    att1 = dao.get_daily_attempt(db_session, info.attempt.id)
    att1.started_at = datetime(2026, 12, 14, 12, 0, 0)
    att1.finished_at = att1.started_at + timedelta(seconds=99)
    db_session.commit()

    # Fewest attempts wins even though slow-solver's solving run was faster.
    board = daily.daily_leaderboard(db_session, FIXED_DATE)
    assert [
        (e.attempt.visitor_id, e.attempts_used, e.duration_seconds) for e in board
    ] == [("one-try", 1, 99.0), ("slow-solver", 2, 10.0)]
    assert daily._rank_for(db_session, att2) == 2
    assert daily._better_than_pct(db_session, att2) == 0
    assert daily._better_than_pct(db_session, att1) == 100

    # Solved records are locked: further starts are practice.
    again = daily.start_daily_attempt(db_session, "slow-solver", eastern_date=FIXED_DATE)
    assert again.attempt.is_ranked is False


def test_daily_themes_json_loads_and_matches_module_state():
    loaded = daily._load_daily_themes()
    assert [t.slug for t in loaded.themes] == [t.slug for t in daily.THEMES]
    assert loaded.schedule == daily.DAILY_SCHEDULE
    assert set(loaded.schedule.values()) <= {t.slug for t in loaded.themes}
    assert min(loaded.schedule) == date(2026, 12, 14)


def test_daily_themes_file_rejects_unknown_schedule_slug():
    bad = {
        "themes": [
            {
                "slug": "test-theme",
                "title": "Test",
                "blurb": "Test theme.",
                "pairing": "mixed",
            }
        ],
        "schedule": {"2026-12-14": "nope"},
    }
    with pytest.raises(ValidationError):
        daily.DailyThemesFile.model_validate(bad)
