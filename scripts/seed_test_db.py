"""Seed a throwaway test database (see `just test-frontend`).

Usage: .venv/bin/python scripts/seed_test_db.py <path-to-db-file>

Creates the schema, seeds all countries (with continents) from
countries.json via the normal startup seeder, then adds demo players,
scores (mixed sets), and daily attempts for today (if a theme is
scheduled) so leaderboards and the daily board are populated.
Everything is prefixed "Demo" / "demo-" so test data is obvious.
"""

import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Running as a script puts scripts/ on sys.path, not the repo root.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Demo (player name, streak, set slug or None for World)
DEMO_SCORES = [
    ("Demo Ada", 12, None),
    ("Demo Hal", 15, None),
    ("Demo Ben", 9, "africa"),
    ("Demo Cleo", 9, "africa"),
    ("Demo Dan", 21, "asia"),
    ("Demo Eve", 4, "europe"),
    ("Demo Finn", 7, "south-america"),
    ("Demo Gia", 3, "oceania"),
]


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: seed_test_db.py <path-to-db-file>")
    db_path = Path(sys.argv[1]).resolve()
    # Must be set before importing app.db (it reads DATABASE_URL at import).
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"

    from app import services
    from app.services import daily
    from app.db import SessionLocal, init_db
    from app.models import Country, DailyAttempt
    from app.seed import backfill_africa, backfill_continents, seed_countries_if_empty

    init_db()
    db = SessionLocal()
    try:
        seeded = seed_countries_if_empty(db)
        backfilled = backfill_continents(db)
        africa_backfilled = backfill_africa(db)
        print(f"countries seeded: {seeded}, continents backfilled: {backfilled}, africa backfilled: {africa_backfilled}")

        for name, streak, set_slug in DEMO_SCORES:
            services.record_game_over(db, name, streak, set_slug=set_slug)
        print(f"demo scores recorded: {len(DEMO_SCORES)}")

        today = daily.eastern_today()
        theme = daily.theme_for_date(today)
        if theme is None:
            print(f"no daily theme scheduled for {today}; skipping daily demo attempts")
            return
        countries_by_name = {c.name: c for c in db.query(Country).all()}
        pairs = daily.generate_pairs(theme, today, countries_by_name)
        total = len(pairs)
        pair_dicts = [p.model_dump() for p in pairs]
        now = datetime.now(timezone.utc).replace(tzinfo=None)

        # (visitor_id, player_name, correct_count, current_index, status, duration_s)
        specs = [
            ("demo-daily-ada", "Demo Ada", total, total, "perfect", 65),
            ("demo-daily-anon", None, total, total, "perfect", 95),
        ]
        if total > 4:
            specs.append(("demo-daily-ben", "Demo Ben", 4, 4, "lost", 40))
        for visitor_id, player_name, correct, index, status, duration in specs:
            db.add(
                DailyAttempt(
                    eastern_date=today.isoformat(),
                    theme_slug=theme.slug,
                    visitor_id=visitor_id,
                    is_ranked=True,
                    player_name=player_name,
                    pairs=pair_dicts,
                    correct_count=correct,
                    current_index=index,
                    status=status,
                    started_at=now - timedelta(seconds=duration),
                    finished_at=now,
                )
            )
        db.commit()
        print(f"daily demo attempts for {today} ({theme.slug}, {total} pairs): {len(specs)}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
