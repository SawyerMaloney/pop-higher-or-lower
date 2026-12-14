"""Internal dashboard metrics computed from the event log."""

import math
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import dao
from app.models import Country, Event, Player, Score
from app.sets import CONTINENTS, WORLD_SLUG, normalize_set_slug


# --- internal dashboard ------------------------------------------------------

def internal_counts(db: Session) -> dict:
    """Headline counts for the internal landing page."""
    return {
        "players": dao.count_players(db),
        "scores": dao.count_scores(db),
        "events": dao.count_events(db),
        "countries": dao.count_countries(db),
    }


def _event_visitor(event) -> str | None:
    if event.details:
        v = event.details.get("visitor_id")
        return v if v else None
    return None


def _window_stats(events: list) -> dict:
    sessions = {e.session_id for e in events if e.session_id}
    visitors = {v for e in events if (v := _event_visitor(e))}
    started = {e.session_id for e in events if e.event_type == "game_started" and e.session_id}
    guesses = [e for e in events if e.event_type == "guess_made"]
    saved = [e for e in events if e.event_type == "score_saved"]
    players = {e.player_id for e in saved if e.player_id is not None}
    return {
        "visitors": len(visitors),
        "sessions": len(sessions),
        "games_started": len(started),
        "guesses": len(guesses),
        "correct_rate": round(
            100 * sum(1 for g in guesses if (g.details or {}).get("correct")) / len(guesses), 1
        ) if guesses else 0,
        "scores_saved": len(saved),
        "distinct_players": len(players),
        "best_streak": max((e.streak or 0 for e in saved), default=0),
    }


def _bucket_counts(values: list[int]) -> list[dict]:
    buckets = [("0", 0, 0), ("1–2", 1, 2), ("3–5", 3, 5), ("6–10", 6, 10), ("11–20", 11, 20), ("21+", 21, None)]
    out = []
    for label, lo, hi in buckets:
        n = sum(1 for v in values if v >= lo and (hi is None or v <= hi))
        out.append({"label": label, "count": n})
    return out


def get_dashboard_metrics(db: Session, days: int = 30) -> dict:
    """Aggregate the event log into dashboard-ready metrics (JSON-safe dict)."""
    if days < 1:
        raise ValueError("days must be >= 1")
    days = min(days, 365)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    today = now.date()
    window_start_dt = datetime.combine(today - timedelta(days=days - 1), datetime.min.time())
    prev_start_dt = window_start_dt - timedelta(days=days)

    all_events = dao.list_events_since(db, None)
    window = [e for e in all_events if e.created_at >= window_start_dt]
    previous = [e for e in all_events if prev_start_dt <= e.created_at < window_start_dt]
    cur = _window_stats(window)
    prev = _window_stats(previous)
    deltas = {k: cur[k] - prev[k] for k in cur if k != "correct_rate"}

    # Daily series (zero-filled) for the activity chart.
    by_day: dict[str, list] = {}
    for e in window:
        by_day.setdefault(e.created_at.date().isoformat(), []).append(e)
    daily = []
    for i in range(days):
        d = today - timedelta(days=days - 1 - i)
        evts = by_day.get(d.isoformat(), [])
        daily.append({
            "date": d.isoformat(),
            "label": d.strftime("%b %-d"),
            "sessions": len({e.session_id for e in evts if e.session_id}),
            "games": len({e.session_id for e in evts if e.event_type == "game_started" and e.session_id}),
            "guesses": sum(1 for e in evts if e.event_type == "guess_made"),
        })
    daily_max = max((max(d["sessions"], d["games"]) for d in daily), default=0) or 1

    # Session-funnel: distinct sessions reaching each stage.
    def stage_sessions(etype):
        return {e.session_id for e in window if e.event_type == etype and e.session_id}
    funnel_stages = [
        ("Page viewed", stage_sessions("page_viewed")),
        ("Game started", stage_sessions("game_started")),
        ("Made a guess", stage_sessions("guess_made")),
        ("Game over", stage_sessions("game_over")),
        ("Score saved", stage_sessions("score_saved")),
    ]
    funnel = []
    prev_count = None
    for label, sess in funnel_stages:
        count = len(sess)
        funnel.append({
            "label": label,
            "count": count,
            "pct_of_first": round(100 * count / funnel_stages[0][1].__len__(), 1) if funnel_stages[0][1] else 0,
            "step_pct": round(100 * count / prev_count, 1) if prev_count else None,
        })
        prev_count = count

    # Guesses per session (sessions with no guesses included as 0).
    guess_counts = Counter(e.session_id for e in window if e.event_type == "guess_made" and e.session_id)
    all_sessions = {e.session_id for e in window if e.session_id}
    guesses_hist = _bucket_counts([guess_counts.get(s, 0) for s in all_sessions])

    # Streak distribution of saved scores.
    streak_hist = _bucket_counts([e.streak or 0 for e in window if e.event_type == "score_saved"])

    # Visitor behaviour: first-ever-seen (from all history) + sessions/visitor.
    first_seen: dict[str, datetime] = {}
    visitor_sessions: dict[str, set] = {}
    for e in all_events:
        v = _event_visitor(e)
        if not v:
            continue
        first_seen.setdefault(v, e.created_at)
        if e.created_at >= window_start_dt and e.session_id:
            visitor_sessions.setdefault(v, set()).add(e.session_id)
    new_visitors = sum(1 for v in visitor_sessions if first_seen.get(v, window_start_dt) >= window_start_dt)
    returning_visitors = len(visitor_sessions) - new_visitors
    sessions_per_visitor = _bucket_counts([len(s) for s in visitor_sessions.values()])
    # _bucket_counts buckets by value ranges; sessions-per-visitor wants 1/2/3/4+
    spv_counts = Counter(len(s) for s in visitor_sessions.values())
    sessions_per_visitor = [
        {"label": "1", "count": spv_counts.get(1, 0)},
        {"label": "2", "count": spv_counts.get(2, 0)},
        {"label": "3", "count": spv_counts.get(3, 0)},
        {"label": "4+", "count": sum(n for k, n in spv_counts.items() if k >= 4)},
    ]

    # Device split (first page_viewed viewport per session in window).
    device_by_session: dict[str, str] = {}
    for e in window:
        if e.event_type == "page_viewed" and e.session_id:
            device_by_session.setdefault(e.session_id, (e.details or {}).get("viewport") or "unknown")
    device_counts = Counter(device_by_session.values())
    device_total = sum(device_counts.values()) or 1
    device_split = [
        {"label": label, "count": device_counts.get(label, 0),
         "pct": round(100 * device_counts.get(label, 0) / device_total, 1)}
        for label in ("mobile", "desktop", "unknown")
    ]

    # Country exposure (appearances in guesses; start pairs for guess-less sessions).
    exposure: Counter = Counter()
    guessed_sessions = set(guess_counts)
    for e in window:
        if e.event_type == "guess_made" and e.details:
            for key in ("selected_country", "other_country"):
                if e.details.get(key):
                    exposure[e.details[key]] += 1
    for e in window:
        if e.event_type == "game_started" and e.session_id not in guessed_sessions:
            for name in (e.details or {}).get("countries") or []:
                exposure[name] += 1
    top_countries = [{"name": n, "count": c} for n, c in exposure.most_common(10)]

    # Selected-country record (most misleading flags first).
    record: dict[str, dict] = {}
    for e in window:
        if e.event_type == "guess_made" and e.details and e.details.get("selected_country"):
            name = e.details["selected_country"]
            rec = record.setdefault(name, {"name": name, "total": 0, "correct": 0})
            rec["total"] += 1
            if e.details.get("correct"):
                rec["correct"] += 1
    country_record = [
        {**r, "correct_pct": round(100 * r["correct"] / r["total"], 1) if r["total"] else 0}
        for r in record.values() if r["total"] >= 3
    ]
    country_record.sort(key=lambda r: (r["correct_pct"], -r["total"]))
    country_record = country_record[:10]

    # Recent sessions summary.
    by_session: dict[str, list] = {}
    for e in window:
        if e.session_id:
            by_session.setdefault(e.session_id, []).append(e)
    recent = []
    for sid, evts in by_session.items():
        types = {e.event_type for e in evts}
        saved = next((e for e in evts if e.event_type == "score_saved"), None)
        outcome = "saved" if saved else ("game over" if "game_over" in types else "in progress")
        recent.append({
            "session_id": sid,
            "first_at": evts[0].created_at.isoformat(),
            "last_at": evts[-1].created_at.isoformat(),
            "guesses": sum(1 for e in evts if e.event_type == "guess_made"),
            "streak": (saved.streak if saved else max((e.streak or 0 for e in evts), default=0)),
            "player": (saved.player.name if saved and saved.player else None),
            "outcome": outcome,
        })
    recent.sort(key=lambda r: r["last_at"], reverse=True)
    recent = recent[:10]

    return {
        "days": days,
        "totals": {**cur, "events": len(window)},
        "previous": prev,
        "deltas": deltas,
        "daily": daily,
        "daily_max": daily_max,
        "funnel": funnel,
        "guesses_histogram": guesses_hist,
        "streak_histogram": streak_hist,
        "visitors": {
            "total_in_window": len(visitor_sessions),
            "new": new_visitors,
            "returning": returning_visitors,
        },
        "sessions_per_visitor": sessions_per_visitor,
        "device_split": device_split,
        "top_countries": top_countries,
        "country_record": country_record,
        "recent_sessions": recent,
    }
