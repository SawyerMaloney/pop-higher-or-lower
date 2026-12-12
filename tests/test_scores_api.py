def test_record_game_over_returns_201_with_player(client):
    resp = client.post(
        "/api/scores/game-over", json={"player_name": "Sam", "streak": 5}
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["streak"] == 5
    assert body["player"]["name"] == "Sam"
    assert body["player_id"] == body["player"]["id"]


def test_same_name_reuses_player(client):
    first = client.post(
        "/api/scores/game-over", json={"player_name": "Sam", "streak": 3}
    ).json()
    second = client.post(
        "/api/scores/game-over", json={"player_name": "Sam", "streak": 8}
    ).json()
    assert first["player_id"] == second["player_id"]


def test_top_endpoint_orders_and_limits(client):
    client.post("/api/scores/game-over", json={"player_name": "Sam", "streak": 5})
    client.post("/api/scores/game-over", json={"player_name": "Ada", "streak": 12})
    client.post("/api/scores/game-over", json={"player_name": "Sam", "streak": 9})

    resp = client.get("/api/scores/top", params={"limit": 2})
    assert resp.status_code == 200
    rows = resp.json()
    assert [(r["streak"], r["player"]["name"]) for r in rows] == [(12, "Ada"), (9, "Sam")]


def test_top_endpoint_empty_initially(client):
    assert client.get("/api/scores/top").json() == []


def test_validation_errors(client):
    blank = client.post(
        "/api/scores/game-over", json={"player_name": "   ", "streak": 3}
    )
    negative = client.post(
        "/api/scores/game-over", json={"player_name": "Sam", "streak": -1}
    )
    missing = client.post("/api/scores/game-over", json={"player_name": "Sam"})
    bad_limit = client.get("/api/scores/top", params={"limit": 0})

    assert blank.status_code == 422
    assert negative.status_code == 422
    assert missing.status_code == 422
    assert bad_limit.status_code == 422
    # Nothing was recorded by the failed posts.
    assert client.get("/api/scores/top").json() == []
