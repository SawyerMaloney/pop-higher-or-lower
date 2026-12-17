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

- **Country dataset** (`countries.json`, `flags/`) — 207 entries with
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
- **DAO** (`app/dao/`, one module per table) — player/score/country data-access functions,
  including `get_or_create_player`, `add_score_for_player`, random-country
  picks, and a `top_scores` leaderboard query. DAO functions flush but never
  commit; callers own the transaction (see `AGENTS.md`).
- **Service layer** (`app/services/`) — `record_game_over` (atomic
  player+score write) and `get_leaderboard`; game logic (`start_game`,
  server-side guess validation with replacement-country draws).
- **Game** (`frontend/src/App.tsx`, `app/routers/game.py`) — full-viewport
  play surface on both mobile and desktop: two flag tiles fill the screen
  (side-by-side on landscape, stacked on portrait) under a slim
  title/score HUD; pick the higher-population one. The server reveals
  both populations after each guess, the country on screen the longest is
  replaced by a new country (ties go to the loser), so no country can stay
  indefinitely. Replacements are drawn outside a per-session cooldown: the
  last 20 countries to leave the screen in that session cannot be redrawn
  (derived from the session's telemetry; falls back to excluding only the
  current pair if the pool is too small). Difficulty also scales with the
  streak: replacements are drawn from a population-ratio band around the
  surviving country that narrows exponentially from unrestricted toward
  +/-12% (widening again when too few in-band candidates remain), so late
  rounds are close calls. A wrong guess ends the game with
  an overlay holding the
  name entry (`POST /api/scores/game-over`), the leaderboard tabs
  (daily / weekly / all-time via `GET /api/scores/leaderboard`; daily and
  weekly windows reset at midnight Eastern, weeks start Monday), and
  Play Again. A
  first-time "How to play" modal (reopenable via the `?` HUD button)
  explains the loop; the HUD tracks the current streak. Visual theme:
  Field Atlas (sage/moss/clay, Instrument Serif + Sans, dotted tile
  borders).
- **Daily mode** (`app/services/daily.py`, `app/routers/daily.py`) — themed daily
  challenges, live by default (`VITE_DAILY_ENABLED=false` is the kill
  switch; the Daily pill renders only on scheduled Eastern dates). Each
  Eastern date has at
  most one theme from the schedule in `daily_themes.json` (repo root —
  themes + schedule as data, validated into typed models at import;
  unlisted dates have no daily). The day's list is deterministic (seeded
  by date + theme), pairs disjoint, server state in `daily_attempts`:
  unlimited ranked tries until solved (each run ends at its first
  miss), practice thereafter; perfect runs rank by fewest tries, then
  the successful run's duration. Shares the free-play pair protocol
  (`next_pair`) and guess resolution; generation engines stay separate.
- **Continent sets** — free play can be restricted to a continent pool
  (World/Africa/Asia/Europe/North America/South America/Oceania) via the
  hamburger button beside the streak pill; the picker lists each set as a
  tile with its continent outline (`GET /api/game/sets` for counts,
  outlines served from `frontend/public/continents/`). The pool filters
  the flat-random draw and caps the session cooldown at pool_size//3;
  set runs are tagged `set_slug` on scores/events but share the
  leaderboards. Continents are assigned per country in `countries.json`
  (`continent` field, carried forward by `build_countries.py`). A
  per-visitor "Second Looks" pseudo-set (both countries from missed
  pairs, minus any since answered correctly) appears in the picker once
  its pool reaches 10 countries; its scores are tagged but unranked —
  it has no leaderboard.
- **Africa game (data layer)** — same DB: `countries.area_km2` plus an
  `africa_hints` table (region, geography, split neighbor lists, nearest
  for islands), seeded on startup from `africa_hints.json` (54 rows,
  area-descending). DAO in `app/dao/africa.py`, stateless service
  lookups in `app/services/africa.py` (ranked list with all hints,
  by-rank/by-name, next-country, next-guess check). Game state is
  server-held (`africa_games`/`africa_guesses`): `POST /api/africa/games`,
  `GET /api/africa/games/{id}` (bootstrap), `.../guess`, `.../hint`.
  Basic frontend at `/africa`: previous correct guesses, progressive
  hints, dropdown guess entry.
- **Countries table** — seeded from `countries.json` on startup when empty
  (`app/seed.py`).
- **Telemetry** (`app/models.py` `Event`, `app/routers/telemetry.py`) — an
  `events` table records `game_started`, `guess_made`, `game_over`, and
  `score_saved` from the service layer, plus allowlisted client beacons
  (`page_viewed`, `session_ended`, `client_error` via
  `POST /api/telemetry`). A client-generated session id correlates a run
  across start → guesses → score. `/internal/events` shows the log
  (filterable by type/session/player) behind HTTP Basic auth against the
  `INTERNAL_PASSWORD` env var; unset, it fails closed with 404. The same
  auth gates `/internal/players` and `/internal/scores`: searchable lists
  (players by name; scores by player name / player ID / minimum streak),
  detail pages, rename/edit forms, and deletes (player delete cascades to
  scores; linked events keep history with nulled links). `/internal` is a
  landing page linking to the sections, and `/internal/metrics` (plus
  `.json`) is a dashboard: visitors (persistent localStorage browser IDs),
  sessions, games, a session funnel, engagement/streak histograms,
  returning-visitor split, device split, country exposure, most-misleading
  picks, and recent sessions — server-rendered SVG/CSS charts, no JS deps.

## Running locally

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Then visit http://127.0.0.1:8000/. The SQLite file `app.db` is created at
the project root on first startup; set `DATABASE_URL` to override the
location, and `INTERNAL_PASSWORD` to enable the `/internal/...` pages.

Frontend development (second terminal; proxies API/flags to :8000):

```bash
cd frontend
npm install
npm run dev        # http://127.0.0.1:5173/
npm run build      # production build into frontend/dist (served by FastAPI at /)
npm run typegen    # regenerate src/api/schema.d.ts from the backend OpenAPI schema
```

Restart the backend after building the frontend so it mounts `/assets`.

## Hosting

The production instance is this machine: uvicorn on `127.0.0.1:8000`
behind a named Cloudflare Tunnel (`pop-game`), serving
**https://population.deignan.dev** (the apex `deignan.dev` routes to the
same service). **https://africa.deignan.dev** is the same tunnel/service
with the Africa game at its root (also at `/africa` on the main domain). Tunnel config and credentials live in `~/.cloudflared/`
(never commit them); the connector runs as the `pop-tunnel` user systemd
service. This machine must stay on (and someone logged in after a
reboot) for the site to be up.

## Tests

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
```

Tests cover the DAO (`tests/test_dao.py`), service layer
(`tests/test_services.py`), scores API (`tests/test_scores_api.py`), the
game (`tests/test_game.py`), and telemetry/internal auth
(`tests/test_events.py`), and internal admin
(`tests/test_internal_admin.py`), and cooldown selection
(`tests/test_cooldown.py`), and metrics/internal
(`tests/test_metrics.py`), leaderboard windows
(`tests/test_leaderboard_windows.py`), flat replacement draws +
cooldown (`tests/test_flat_draws.py`, `tests/test_cooldown.py`), daily
mode (`tests/test_daily.py`) — 110 tests.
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

Composition (207): the 195 widely recognized sovereign states, plus Taiwan,
Kosovo, Puerto Rico, Hong Kong, Macau, Greenland, Guam, the U.S. Virgin
Islands, Aruba, Bonaire, Curaçao, and Somaliland.

Populations are World Bank 2024 mid-year estimates, with four manual
supplements where the World Bank doesn't publish figures: Vatican City
(882 residents, official count 31 Dec 2024), Taiwan (23,400,220, Dec 2024
household registration), Bonaire (25,133, CBS 1 Jan 2024), and Somaliland
(6,200,000, Somaliland government estimate, Apr 2024). Flags are
SVGs from [flagcdn](https://flagcdn.com) (Somaliland's from Wikimedia
Commons), stored locally in `flags/` so the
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
  dao/               data-access, one module per table (flush-only)
  services/          game.py (free play), daily.py (daily challenge),
                     scores.py, telemetry.py, admin.py, metrics.py,
                     core.py (shared pair resolution); themes/schedule
                     data lives in daily_themes.json (repo root)
  schemas.py         Pydantic request/response models
  seed.py            seed countries table from countries.json if empty
  routers/           scores.py, game.py, daily.py, telemetry.py (JSON APIs),
                     internal.py (/internal events/players/scores, basic auth)
  templates/         Jinja fallback page (used when frontend/dist is absent)
frontend/            Vite + React + TS app (src/App.tsx, src/api/)
tests/               pytest suite (fresh temp SQLite DB per test)
countries.json       207-country dataset
flags/               207 SVG flags
build_countries.py   dataset builder (World Bank + flagcdn)
AGENTS.md            recorded design decisions
```

## Planned next

- Move hosting to AWS (EC2/Lightsail running the same cloudflared
  connector) so the site stays up when this machine is off
- Country CRUD pages (with flag upload)
- A separate `/scores` leaderboard page (the game-over overlay has the top-10 list)
