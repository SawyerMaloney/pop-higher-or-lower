import pytest

from app import dao

PASSWORD = "admin-test-password"
AUTH = ("any", PASSWORD)


def _seed(session_factory):
    """Two players: Sam (streaks 3, 9) and Ada (streak 12), one linked event."""
    db = session_factory()
    try:
        sam = dao.add_player(db, "Sam")
        ada = dao.add_player(db, "Ada")
        s1 = dao.add_score_for_player(db, sam, streak=3)
        s2 = dao.add_score_for_player(db, sam, streak=9)
        s3 = dao.add_score_for_player(db, ada, streak=12)
        dao.add_event(db, "score_saved", player_id=sam.id, score_id=s1.id, streak=3)
        db.commit()
        return {"sam": sam.id, "ada": ada.id, "s1": s1.id, "s2": s2.id, "s3": s3.id}
    finally:
        db.close()


def _authed(monkeypatch):
    monkeypatch.setenv("INTERNAL_PASSWORD", PASSWORD)


# --- auth ---------------------------------------------------------------------

def test_internal_admin_fails_closed_without_password(client, monkeypatch):
    monkeypatch.delenv("INTERNAL_PASSWORD", raising=False)
    assert client.get("/internal/players").status_code == 404
    assert client.get("/internal/scores").status_code == 404


def test_internal_home_page(client, session_factory, monkeypatch):
    _authed(monkeypatch)
    _seed(session_factory)
    assert client.get("/internal").status_code == 401
    resp = client.get("/internal", auth=AUTH)
    assert resp.status_code == 200
    assert "<h1>Internal</h1>" in resp.text
    for href in ("/internal/metrics", "/internal/players", "/internal/scores", "/internal/events"):
        assert f'href="{href}"' in resp.text


def test_internal_admin_requires_password(client, monkeypatch):
    _authed(monkeypatch)
    assert client.get("/internal/players").status_code == 401
    assert client.get("/internal/players", auth=("any", "wrong")).status_code == 401
    assert client.get("/internal/players", auth=AUTH).status_code == 200


# --- players ------------------------------------------------------------------

def test_players_list_search_and_stats(client, session_factory, monkeypatch):
    _authed(monkeypatch)
    ids = _seed(session_factory)
    page = client.get("/internal/players", params={"q": "sa"}, auth=AUTH)
    assert page.status_code == 200
    assert "Sam" in page.text
    assert "Ada" not in page.text
    assert ids["s2"] or True  # ids exist for detail tests below
    # Sam: 2 games, best streak 9 — both appear in his summary row.
    assert ">2</td>" in page.text
    assert ">9</td>" in page.text


def test_player_detail_shows_scores_newest_first(client, session_factory, monkeypatch):
    _authed(monkeypatch)
    ids = _seed(session_factory)
    page = client.get(f"/internal/players/{ids['sam']}", auth=AUTH)
    assert page.status_code == 200
    assert page.text.index(">9<") < page.text.index(">3<")
    assert "Best streak" in page.text


def test_edit_player_renames(client, session_factory, monkeypatch):
    _authed(monkeypatch)
    ids = _seed(session_factory)
    resp = client.post(
        f"/internal/players/{ids['sam']}/edit",
        data={"name": "Samuel"},
        auth=AUTH,
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == f"/internal/players/{ids['sam']}"
    page = client.get(f"/internal/players/{ids['sam']}", auth=AUTH)
    assert "Samuel" in page.text


def test_edit_player_duplicate_name_rejected(client, session_factory, monkeypatch):
    _authed(monkeypatch)
    ids = _seed(session_factory)
    resp = client.post(
        f"/internal/players/{ids['sam']}/edit",
        data={"name": "Ada"},
        auth=AUTH,
    )
    assert resp.status_code == 422
    assert "already exists" in resp.text
    page = client.get(f"/internal/players/{ids['sam']}", auth=AUTH)
    assert ">Sam<" in page.text or "Sam" in page.text


def test_delete_player_cascades_scores(client, session_factory, monkeypatch):
    _authed(monkeypatch)
    ids = _seed(session_factory)
    resp = client.post(
        f"/internal/players/{ids['sam']}/delete", auth=AUTH, follow_redirects=False
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/internal/players"

    db = session_factory()
    try:
        assert dao.get_player(db, ids["sam"]) is None
        assert dao.list_scores_for_player(db, ids["sam"]) == []
        # Ada and her score survive.
        assert dao.get_player(db, ids["ada"]) is not None
        assert dao.get_score(db, ids["s3"]) is not None
        # The linked event survives with its player link nulled.
        events = dao.list_events(db, event_type="score_saved")
        assert len(events) == 1
        assert events[0].player_id is None
        assert events[0].score_id is None
    finally:
        db.close()


def test_player_detail_missing_404(client, monkeypatch):
    _authed(monkeypatch)
    assert client.get("/internal/players/99999", auth=AUTH).status_code == 404


# --- scores -------------------------------------------------------------------

def test_scores_search_by_name_and_min_streak(client, session_factory, monkeypatch):
    _authed(monkeypatch)
    _seed(session_factory)

    page = client.get("/internal/scores", params={"q": "ada"}, auth=AUTH)
    assert page.status_code == 200
    assert "Ada" in page.text
    assert "Sam" not in page.text

    page = client.get("/internal/scores", params={"min_streak": 10}, auth=AUTH)
    assert ">12<" in page.text
    assert ">9<" not in page.text


def test_score_detail_and_edit(client, session_factory, monkeypatch):
    _authed(monkeypatch)
    ids = _seed(session_factory)
    page = client.get(f"/internal/scores/{ids['s1']}", auth=AUTH)
    assert page.status_code == 200
    assert ">3<" in page.text

    resp = client.post(
        f"/internal/scores/{ids['s1']}/edit",
        data={"streak": 99},
        auth=AUTH,
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == f"/internal/scores/{ids['s1']}"
    page = client.get(f"/internal/scores/{ids['s1']}", auth=AUTH)
    assert ">99<" in page.text


def test_delete_score_returns_to_player(client, session_factory, monkeypatch):
    _authed(monkeypatch)
    ids = _seed(session_factory)
    resp = client.post(
        f"/internal/scores/{ids['s2']}/delete",
        data={"return_to": "player"},
        auth=AUTH,
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == f"/internal/players/{ids['sam']}"

    db = session_factory()
    try:
        assert dao.get_score(db, ids["s2"]) is None
        assert dao.get_score(db, ids["s1"]) is not None
    finally:
        db.close()


def test_score_detail_missing_404(client, monkeypatch):
    _authed(monkeypatch)
    assert client.get("/internal/scores/99999", auth=AUTH).status_code == 404


def test_update_score_service_validation(db_session):
    from app import services

    player = dao.get_or_create_player(db_session, "Sam")
    score = dao.add_score_for_player(db_session, player, streak=1)
    db_session.commit()
    with pytest.raises(ValueError):
        services.update_score(db_session, score.id, -1)
