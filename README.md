# pop-higher-or-lower

A "higher or lower" population guessing game: given one country's
population, guess whether the next country's is higher or lower. Streaks are
saved as high scores.

**Status: playable.** The dataset, FastAPI backend, React frontend,
database/service/DAO layers, scores/game APIs, and telemetry with a
password-gated internal event log are in place. Country CRUD pages and a
separate leaderboard page are not built yet (top scores appear in the
game-over overlay).

## What's built

- **Country dataset** (`countries.json`, `flags/`) — 206 entries with
  populations and local SVG flags (see below).
- **FastAPI app** (`app/main.py`) — JSON APIs under `/api/...`; at `/` it
  serves the built React app (`frontend/dist`) when present, falling back
  to a Jinja page (`app/templates/index.html`).
- **React frontend** (`frontend/`) — Vite + React + TypeScript SPA
  (`src/App.tsx`). API types are generated from the backend's OpenAPI
  schema into `src/api/schema.d.ts` (`npm run typegen`, backend must be
  running). In development Vite proxies `/api` and `/flags` to uvicorn.
- **Database layer** (`app/db.py`, `app/models.py`) — SQLAlchemy 2.0 (sync)
  over a single-file SQLite database (`app.db`, created automatically on
  startup and gitignored). Tables: `countries`, `players` (unique name),
  and `scores` (`player_id` FK with `ON DELETE CASCADE`, `streak >= 0`,
  `created_at` defaulting to `CURRENT_TIMESTAMP`).
- **DAO** (`app/dao.py`) — player/score/country data-access functions,
  including `get_or_create_player`, `add_score_for_player`, random-country
  picks, and a `top_scores` leaderboard query. DAO functions flush but never
  commit; callers own the transaction (see `AGENTS.md`).
- **Service layer** (`app/services.py`) — `record_game_over` (atomic
  player+score write) and `get_leaderboard`; game logic (`start_game`,
  server-side guess validation with replacement-country draws).
- **Game** (`frontend/src/App.tsx`, `app/routers/game.py`) — full-viewport
  play surface on both mobile and desktop: two flag tiles fill the screen
  (side-by-side on landscape, stacked on portrait) under a slim
  title/score HUD; pick the higher-population one. The server reveals
  both populations after each guess, the country on screen the longest is
  replaced by a new country (ties go to the loser), so no country can stay
  indefinitely, and a wrong guess ends the game with an overlay holding the
  name entry (`POST /api/scores/game-over`), the top-10 leaderboard
  (`GET /api/scores/top`, refreshed after a save), and Play Again.
- **Countries table** — seeded from `countries.json` on startup when empty
  (`app/seed.py`).
- **Telemetry** (`app/models.py` `Event`, `app/routers/telemetry.py`) — an
  `events` table records `game_started`, `guess_made`, `game_over`, and
  `score_saved` from the service layer, plus allowlisted client beacons
  (`page_viewed`, `session_ended`, `client_error` via
  `POST /api/telemetry`). A client-generated session id correlates a run
  across start → guesses → score. `/internal/events` shows the log
  (filterable by type/session/player) behind HTTP Basic auth against the
  `INTERNAL_PASSWORD` env var; unset, it fails closed with 404.

## Running locally

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Then visit http://127.0.0.1:8000/. The SQLite file `app.db` is created at
the project root on first startup; set `DATABASE_URL` to override the
location, and `INTERNAL_PASSWORD` to enable `/internal/events`.

Frontend development (second terminal; proxies API/flags to :8000):

```bash
cd frontend
npm install
npm run dev        # http://127.0.0.1:5173/
npm run build      # production build into frontend/dist (served by FastAPI at /)
npm run typegen    # regenerate src/api/schema.d.ts from the backend OpenAPI schema
```

Restart the backend after building the frontend so it mounts `/assets`.

## Tests

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
```

Tests cover the DAO (`tests/test_dao.py`), service layer
(`tests/test_services.py`), scores API (`tests/test_scores_api.py`), the
game (`tests/test_game.py`), and telemetry/internal auth
(`tests/test_events.py`) — 43 tests.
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
  models.py          Country, Player, Score, Event tables
  dao.py             data-access functions (flush-only)
  services.py        record_game_over, get_leaderboard, game logic
  schemas.py         Pydantic request/response models
  seed.py            seed countries table from countries.json if empty
  routers/           scores.py, game.py, telemetry.py (JSON APIs),
                     internal.py (/internal/events page, basic auth)
  templates/         Jinja fallback page (used when frontend/dist is absent)
frontend/            Vite + React + TS app (src/App.tsx, src/api/)
tests/               pytest suite (fresh temp SQLite DB per test)
countries.json       206-country dataset
flags/               206 SVG flags
build_countries.py   dataset builder (World Bank + flagcdn)
AGENTS.md            recorded design decisions
```

## Planned next

- Country CRUD pages (with flag upload)
- A separate `/scores` leaderboard page (the game-over overlay has the top-10 list)
