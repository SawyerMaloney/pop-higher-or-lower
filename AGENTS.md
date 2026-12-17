# AGENTS.md

Project-specific guidance for AI agents working in this repo. User-level
guidance lives in `~/.pi/agent/AGENTS.md`; keep repo-specific decisions here.

Deferred/scoped future work lives in [TODO.md](TODO.md) (Google OAuth
identity, Postgres + Alembic migration) — read it before proposing
either; both are parked by choice, and the Postgres one is hands-on
for the user.

## Decisions

### DAO transaction policy: flush only

`app/dao/` functions **flush but never commit**. Writes call `db.flush()`
so generated ids and `server_default` timestamps (e.g. `created_at`) are
populated, but the transaction boundary belongs to the caller — the route or
service that owns the operation calls `db.commit()` (and `db.rollback()` on
error) exactly once.

Why: multi-write flows must be atomic. The canonical example is game-over
score saving — `get_or_create_player` + `add_score_for_player` should land
together or not at all. If the DAO committed internally, a failure between
the two writes would leave a player row with no score (or vice versa), and
callers would have no way to compose DAO calls into one transaction.

Rule: do not add `db.commit()` inside `app/dao/`. New DAO functions follow
the same policy — flush on write, return the object, let the caller commit.
