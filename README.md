# pop-higher-or-lower

A "higher or lower" population guessing game: given one country's
population, guess whether the next country's is higher or lower. Streaks are
saved as high scores.

**Status: early skeleton.** The dataset, web-app skeleton, database layer,
and data-access layer are in place. Gameplay, CRUD pages, and the leaderboard
UI are not built yet.

## What's built

- **Country dataset** (`countries.json`, `flags/`) — 206 entries with
  populations and local SVG flags (see below).
- **FastAPI app** (`app/main.py`) — `GET /` renders a Jinja template
  (`app/templates/index.html`).
- **Database layer** (`app/db.py`, `app/models.py`) — SQLAlchemy 2.0 (sync)
  over a single-file SQLite database (`app.db`, created automatically on
  startup and gitignored). Tables: `players` (unique name) and `scores`
  (`player_id` FK with `ON DELETE CASCADE`, `streak >= 0`, `created_at`
  defaulting to `CURRENT_TIMESTAMP`).
- **DAO** (`app/dao.py`) — player/score data-access functions, including
  `get_or_create_player`, `add_score_for_player`, and a `top_scores`
  leaderboard query. DAO functions flush but never commit; callers own the
  transaction (see `AGENTS.md`).

## Running locally

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Then visit http://127.0.0.1:8000/. The SQLite file `app.db` is created at
the project root on first startup; set `DATABASE_URL` to override the
location.

## Tests

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
```

Tests cover the DAO (`tests/test_dao.py`), service layer
(`tests/test_services.py`), and scores API (`tests/test_scores_api.py`).
Fixtures in `tests/conftest.py` give every test a fresh SQLite file in a
temp directory (via `tmp_path`) and override the `get_db` dependency, so
tests never touch the real `app.db`.

## Dataset

`countries.json` maps each country name to its population and flag path:

```json
"Afghanistan": {
  "population": 42647492,
  "flag_file_path": "flags/afghanistan.svg"
}
```

Composition (206): the 195 widely recognized sovereign states, plus Taiwan,
Kosovo, Puerto Rico, Hong Kong, Macau, Greenland, Guam, the U.S. Virgin
Islands, Aruba, Bonaire, and Curaçao.

Populations are World Bank 2024 mid-year estimates, with three manual
supplements where the World Bank doesn't publish figures: Vatican City
(882 residents, official count 31 Dec 2024), Taiwan (23,400,220, Dec 2024
household registration), and Bonaire (25,133, CBS 1 Jan 2024). Flags are
SVGs from [flagcdn](https://flagcdn.com), stored locally in `flags/` so the
app needs no internet at runtime.

Regenerate the dataset (requires internet; standard library only):

```bash
python3 build_countries.py
```

## Project structure

```
app/
  main.py            FastAPI app, lifespan (init_db), GET /, router wiring
  db.py              engine/session/Base/get_db/init_db
  models.py          Player, Score tables
  dao.py             data-access functions (flush-only)
  services.py        record_game_over, get_leaderboard (owns transactions)
  schemas.py         Pydantic request/response models
  routers/           scores.py — POST /api/scores/game-over, GET /api/scores/top
  templates/         Jinja templates
tests/               pytest suite (fresh temp SQLite DB per test)
countries.json       206-country dataset
flags/               206 SVG flags
build_countries.py   dataset builder (World Bank + flagcdn)
AGENTS.md            recorded design decisions
```

## Planned next

- `countries` table + seeding from `countries.json`
- CRUD pages for countries (with flag upload)
- The higher/lower game itself, with server-side guess validation
- High-score entry at game over in the UI and a `/scores` leaderboard page
  (the JSON API at `/api/scores/top` already exists)
