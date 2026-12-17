# TODO — deferred work

Open threads that are scoped and ready to build, parked by choice.
Tick off / delete items as they land.

## Google OAuth identity (no passwords) — parked 2026-12-17

Goal: unique per-person identity across deignan.dev subdomains via
Google sign-in, replacing the limits of the localStorage `visitor_id`.

Agreed shape (not yet built):
- Same backend serves all hostnames; no separate auth service yet.
- `users` table: `google_sub` unique (identity key — never email),
  email, display name, avatar URL. `sessions` table: hashed token → user.
- Routes: `GET /auth/google` (Authlib redirect, PKCE + state),
  `GET /auth/callback` (verify ID token, upsert by `sub`, set HttpOnly
  `Secure` cookie `Domain=.deignan.dev`, `SameSite=Lax`, redirect back
  to originating game), `GET /auth/me`, `POST /auth/logout`.
- Fail-closed when Google credentials are unset (same pattern as
  internal auth 404s without `INTERNAL_PASSWORD`).
- Later phase: link an account to existing `visitor_id` history
  (scores, daily attempts, Africa games).
- Tests mock Google userinfo; suite needs no real credentials.

User-owned step (do not ask for the secret in chat):
1. Google Cloud Console: project + External consent screen.
2. Web-application OAuth client with redirect URIs:
   `https://population.deignan.dev/auth/callback`,
   `https://africa.deignan.dev/auth/callback`,
   `https://deignan.dev/auth/callback`,
   `http://localhost:8000/auth/callback` (dev).
3. Scopes `openid email profile` only; add self as test user or publish.
4. Put client ID/secret in `.env` (gitignored).

Context: `players` table today is only a leaderboard name registry
(`id`, `name`, `created_at`) — no auth. First build step after
credentials exist: backend + tests, then one live login round-trip
through the tunnel.

## Postgres + Alembic migration — parked 2026-12-17

Goal: move from single-file SQLite to Postgres with proper migrations.
User wants to do this by hand for the learning value — assistant
should guide step-by-step (one stage at a time, user runs commands)
rather than writing it all.

Audit findings (2026-12-17): codebase is portable already —
`DATABASE_URL` env-driven, SQLite FK pragma conditional, no raw SQL
outside `_ensure_columns`, `func.random()`/JSON/check constraints all
work on Postgres. Machine currently has no Docker or `psql`.

Plan:
1. Install Docker; `docker compose version` works.
2. `docker-compose.yml`: postgres:16-alpine, named volume,
   healthcheck, localhost-only port; `just db-up/db-down` recipes.
3. Add `psycopg[binary]` + `alembic`; `.env.example`.
4. Alembic wired to `Base.metadata` + env `DATABASE_URL`;
   autogenerate baseline migration; prove empty-DB upgrade/downgrade.
5. Remove `_ensure_columns()`; migrations run as explicit step
   (`just migrate`), not at startup.
6. Test harness: `TEST_DATABASE_URL` support — SQLite temp-file suite
   stays default, Postgres suite via scratch DB + truncate;
   GitHub Actions Postgres service.
7. Copy script sqlite→postgres in FK order; reset identity sequences
   with `setval` (the classic gotcha); verify per-table counts/checksums.
8. Cutover: backup `app.db`, migrate, point `DATABASE_URL` at PG,
   smoke-test through the domain; rollback = restore SQLite URL.
9. Follow-ups: nightly `pg_dump` cron, leaderboard `EXPLAIN`,
   pool sizing.
