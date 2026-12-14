from datetime import datetime, timedelta, timezone

from app import dao
from app.models import Event

PASSWORD = "metrics-test-password"
AUTH = ("any", PASSWORD)


def _seed(session_factory):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    db = session_factory()
    try:
        sam = dao.add_player(db, "Sam")
        score = dao.add_score_for_player(db, sam, streak=1)
        db.commit()

        def ev(etype, sid, days_ago, visitor=None, streak=None, details=None, **kw):
            db.add(Event(
                event_type=etype,
                session_id=sid,
                created_at=now - timedelta(days=days_ago),
                streak=streak,
                details={**({"visitor_id": visitor} if visitor else {}), **(details or {})},
                **kw,
            ))

        # Today: session A (visitor v1) plays, guesses right, saves.
        ev("page_viewed", "sess-a", 0, "v1", details={"viewport": "desktop"})
        ev("game_started", "sess-a", 0, "v1")
        ev("guess_made", "sess-a", 0, "v1", streak=1,
           details={"selected_country": "Beta", "other_country": "Alpha", "correct": True})
        ev("score_saved", "sess-a", 0, "v1", streak=1,
           player_id=sam.id, score_id=score.id)
        # Yesterday: session B (same visitor v1) guesses wrong.
        ev("page_viewed", "sess-b", 1, "v1", details={"viewport": "desktop"})
        ev("game_started", "sess-b", 1, "v1")
        ev("guess_made", "sess-b", 1, "v1", streak=0,
           details={"selected_country": "Alpha", "other_country": "Beta", "correct": False})
        ev("game_over", "sess-b", 1, "v1", streak=0)
        # 2 days ago: session C (visitor v2, mobile) bounces at the page.
        ev("page_viewed", "sess-c", 2, "v2", details={"viewport": "mobile"})
        # 10 days ago (previous 7d window): one old session.
        ev("page_viewed", "sess-old", 10, "v-old", details={"viewport": "desktop"})
        ev("game_started", "sess-old", 10, "v-old")
        db.commit()
    finally:
        db.close()


def test_metrics_json_totals_and_deltas(client, session_factory, monkeypatch):
    monkeypatch.setenv("INTERNAL_PASSWORD", PASSWORD)
    _seed(session_factory)

    resp = client.get("/internal/metrics.json", params={"days": 7}, auth=AUTH)
    assert resp.status_code == 200
    m = resp.json()

    t = m["totals"]
    assert t["visitors"] == 2
    assert t["sessions"] == 3
    assert t["games_started"] == 2
    assert t["guesses"] == 2
    assert t["correct_rate"] == 50.0
    assert t["scores_saved"] == 1
    assert t["distinct_players"] == 1
    assert t["best_streak"] == 1

    # Previous 7-day window had the one old session.
    assert m["previous"]["sessions"] == 1
    assert m["previous"]["visitors"] == 1
    assert m["deltas"]["sessions"] == 2

    assert m["visitors"] == {"total_in_window": 2, "new": 2, "returning": 0}
    spv = {b["label"]: b["count"] for b in m["sessions_per_visitor"]}
    assert spv["1"] == 1 and spv["2"] == 1

    funnel = {f["label"]: f["count"] for f in m["funnel"]}
    assert funnel == {
        "Page viewed": 3, "Game started": 2, "Made a guess": 2,
        "Game over": 1, "Score saved": 1,
    }

    hist = {b["label"]: b["count"] for b in m["guesses_histogram"]}
    assert hist["0"] == 1 and hist["1–2"] == 2

    devices = {d["label"]: d["count"] for d in m["device_split"]}
    assert devices["desktop"] == 2 and devices["mobile"] == 1

    assert len(m["daily"]) == 7
    assert m["daily"][-1]["sessions"] == 1  # today: session A
    assert m["recent_sessions"][0]["session_id"] == "sess-a"
    assert m["recent_sessions"][0]["outcome"] == "saved"


def test_metrics_page_requires_auth_and_renders(client, session_factory, monkeypatch):
    monkeypatch.setenv("INTERNAL_PASSWORD", PASSWORD)
    _seed(session_factory)
    assert client.get("/internal/metrics").status_code == 401
    page = client.get("/internal/metrics", params={"days": 7}, auth=AUTH)
    assert page.status_code == 200
    assert "Metrics dashboard" in page.text
    assert "Longest streaks" not in page.text  # dashboard doesn't reuse that heading
    assert "Activity per day" in page.text
    assert "Funnel" in page.text


def test_metrics_fails_closed_without_password(client, monkeypatch):
    monkeypatch.delenv("INTERNAL_PASSWORD", raising=False)
    assert client.get("/internal/metrics").status_code == 404
    assert client.get("/internal/metrics.json").status_code == 404
    assert client.get("/internal").status_code == 404
