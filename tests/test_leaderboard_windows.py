from datetime import datetime, timezone

from app import dao, services

# Thursday 12 Jan 2026, 12:00 EST (= 17:00 UTC). Week starts Mon 12 Jan 00:00 EST
# (05:00 UTC); today starts 15 Jan 00:00 EST (05:00 UTC).
NOW = datetime(2026, 1, 15, 17, 0, tzinfo=timezone.utc)


def _seed(db_session):
    """Scores straddling the daily and weekly Eastern boundaries."""
    player = dao.get_or_create_player(db_session, "Sam")
    specs = [
        # (created_at UTC naive, streak, label)
        (datetime(2026, 1, 1, 12, 0), 20, "old-all-time"),
        (datetime(2026, 1, 11, 4, 59), 9, "prev-sunday-2359-est"),
        (datetime(2026, 1, 12, 4, 59), 3, "sunday-2359-est"),
        (datetime(2026, 1, 12, 5, 1), 7, "monday-0001-est"),
        (datetime(2026, 1, 15, 4, 59), 5, "yesterday-2359-est"),
        (datetime(2026, 1, 15, 5, 1), 6, "today-0001-est"),
    ]
    scores = {}
    for created_at, streak, label in specs:
        s = dao.add_score_for_player(db_session, player, streak)
        s.created_at = created_at
        scores[label] = s
    db_session.commit()
    return scores


def test_window_starts_eastern():
    assert services.leaderboard_window_start("daily", NOW) == datetime(2026, 1, 15, 5, 0)
    assert services.leaderboard_window_start("weekly", NOW) == datetime(2026, 1, 12, 5, 0)
    assert services.leaderboard_window_start("all_time", NOW) is None


def test_window_starts_dst():
    # Monday 9 Mar 2026 12:00 EDT (16:00 UTC); DST began Sun 8 Mar.
    now = datetime(2026, 3, 9, 16, 0, tzinfo=timezone.utc)
    assert services.leaderboard_window_start("daily", now) == datetime(2026, 3, 9, 4, 0)
    assert services.leaderboard_window_start("weekly", now) == datetime(2026, 3, 9, 4, 0)


def test_daily_leaderboard_only_today(db_session):
    _seed(db_session)
    rows = services.get_leaderboard_window(db_session, "daily", now=NOW)
    assert [s.streak for s in rows] == [6]


def test_weekly_leaderboard_monday_to_now(db_session):
    _seed(db_session)
    rows = services.get_leaderboard_window(db_session, "weekly", now=NOW)
    # Monday 00:01 EST (7), today 00:01 EST (6), yesterday 23:59 EST (5);
    # Sunday 23:59 EST and New Year excluded.
    assert [s.streak for s in rows] == [7, 6, 5]


def test_all_time_leaderboard(db_session):
    _seed(db_session)
    rows = services.get_leaderboard_window(db_session, "all_time", now=NOW)
    assert [s.streak for s in rows] == [20, 9, 7, 6, 5, 3]


def test_leaderboard_endpoint_windows(client, db_session):
    _seed(db_session)
    daily = client.get("/api/scores/leaderboard", params={"window": "daily"})
    assert daily.status_code == 200
    assert isinstance(daily.json(), list)

    all_time = client.get("/api/scores/leaderboard", params={"window": "all_time"})
    assert all_time.status_code == 200
    assert [r["streak"] for r in all_time.json()] == [20, 9, 7, 6, 5, 3]

    bad = client.get("/api/scores/leaderboard", params={"window": "monthly"})
    assert bad.status_code == 422
