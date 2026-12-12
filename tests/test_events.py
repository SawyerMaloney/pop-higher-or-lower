import pytest

from app import dao, services

COUNTRIES = [
    ("Alpha", 100, "flags/alpha.svg"),
    ("Beta", 1_000_000, "flags/beta.svg"),
    ("Gamma", 50_000, "flags/gamma.svg"),
]

PASSWORD = "test-password-123"


def _seed(session_factory):
    db = session_factory()
    try:
        by_name = {}
        for name, pop, flag in COUNTRIES:
            by_name[name] = dao.add_country(db, name, pop, flag)
        db.commit()
        return by_name
    finally:
        db.close()


def _events(session_factory, **filters):
    db = session_factory()
    try:
        return dao.list_events(db, **filters)
    finally:
        db.close()


# --- game instrumentation ----------------------------------------------------

def test_start_logs_game_started_with_client_session(client, session_factory):
    _seed(session_factory)
    resp = client.get("/api/game/start", params={"session_id": "sess-1"})
    assert resp.status_code == 200
    assert resp.json()["session_id"] == "sess-1"

    events = _events(session_factory, event_type="game_started", session_id="sess-1")
    assert len(events) == 1
    assert events[0].details["source"] == "initial"
    assert events[0].details["countries"]


def test_start_mints_session_when_none_given(client, session_factory):
    _seed(session_factory)
    resp = client.get("/api/game/start")
    assert resp.json()["session_id"]


def test_wrong_guess_logs_guess_made_and_game_over(client, session_factory):
    by_name = _seed(session_factory)
    client.get("/api/game/start", params={"session_id": "sess-2"})
    resp = client.post(
        "/api/game/guess",
        json={
            "selected_country_id": by_name["Alpha"].id,
            "other_country_id": by_name["Beta"].id,
            "session_id": "sess-2",
            "streak_before": 2,
        },
    )
    assert resp.json()["correct"] is False

    events = _events(session_factory, session_id="sess-2")
    types = [e.event_type for e in events]  # newest first
    assert types == ["game_over", "guess_made", "game_started"]
    guess = next(e for e in events if e.event_type == "guess_made")
    assert guess.streak == 2  # unchanged on a loss
    assert guess.details["selected_country"] == "Alpha"
    assert guess.details["correct"] is False


def test_correct_guess_logs_streak_after(client, session_factory):
    by_name = _seed(session_factory)
    client.post(
        "/api/game/guess",
        json={
            "selected_country_id": by_name["Beta"].id,
            "other_country_id": by_name["Alpha"].id,
            "session_id": "sess-3",
            "streak_before": 2,
        },
    )
    events = _events(session_factory, event_type="guess_made", session_id="sess-3")
    assert len(events) == 1
    assert events[0].streak == 3
    assert events[0].details["correct"] is True
    assert _events(session_factory, event_type="game_over", session_id="sess-3") == []


def test_score_saved_event_links_score_and_session(client, session_factory):
    _seed(session_factory)
    client.get("/api/game/start", params={"session_id": "sess-4"})
    resp = client.post(
        "/api/scores/game-over",
        json={"player_name": "Sam", "streak": 4, "session_id": "sess-4"},
    )
    assert resp.status_code == 201

    events = _events(session_factory, event_type="score_saved", session_id="sess-4")
    assert len(events) == 1
    assert events[0].score_id == resp.json()["id"]
    assert events[0].player_id == resp.json()["player_id"]
    assert events[0].streak == 4


# --- telemetry beacon ---------------------------------------------------------

def test_page_viewed_and_session_ended_beacons(client, session_factory):
    resp = client.post(
        "/api/telemetry",
        json={
            "event_type": "page_viewed",
            "session_id": "sess-5",
            "details": {"viewport": "mobile"},
        },
    )
    assert resp.status_code == 201
    assert resp.json()["event_type"] == "page_viewed"

    resp = client.post(
        "/api/telemetry",
        json={
            "event_type": "session_ended",
            "session_id": "sess-5",
            "details": {"streak": 3, "guesses": 5},
        },
    )
    assert resp.status_code == 201
    events = _events(session_factory, session_id="sess-5")
    assert {e.event_type for e in events} == {"page_viewed", "session_ended"}


def test_telemetry_rejects_unknown_event_type(client):
    resp = client.post("/api/telemetry", json={"event_type": "bogus"})
    assert resp.status_code == 422


def test_record_client_event_rejects_unknown_type(db_session):
    with pytest.raises(ValueError):
        services.record_client_event(db_session, "bogus")


# --- internal page auth --------------------------------------------------------

def test_internal_fails_closed_without_password(client, monkeypatch):
    monkeypatch.delenv("INTERNAL_PASSWORD", raising=False)
    assert client.get("/internal/events").status_code == 404


def test_internal_requires_correct_password(client, monkeypatch):
    monkeypatch.setenv("INTERNAL_PASSWORD", PASSWORD)
    assert client.get("/internal/events").status_code == 401
    assert (
        client.get("/internal/events", auth=("any", "wrong")).status_code == 401
    )
    ok = client.get("/internal/events", auth=("any", PASSWORD))
    assert ok.status_code == 200


def test_internal_page_shows_and_filters_events(client, session_factory, monkeypatch):
    monkeypatch.setenv("INTERNAL_PASSWORD", PASSWORD)
    client.post(
        "/api/telemetry",
        json={
            "event_type": "page_viewed",
            "session_id": "sess-6",
            "details": {"marker": "only-page-viewed"},
        },
    )
    client.post(
        "/api/telemetry",
        json={
            "event_type": "client_error",
            "session_id": "sess-6",
            "details": {"marker": "only-client-error"},
        },
    )
    auth = ("any", PASSWORD)

    page = client.get("/internal/events", params={"event_type": "page_viewed"}, auth=auth)
    assert page.status_code == 200
    assert "only-page-viewed" in page.text
    assert "only-client-error" not in page.text

    by_session = client.get(
        "/internal/events", params={"session_id": "sess-6"}, auth=auth
    )
    assert "only-page-viewed" in by_session.text
    assert "only-client-error" in by_session.text
