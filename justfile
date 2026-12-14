set shell := ["bash", "-cu"]

port := env_var_or_default("POP_TEST_PORT", "8001")

# Build the frontend and serve it from a throwaway backend whose DB is a
# freshly seeded temp file (all countries + demo scores/daily attempts).
# The live app.db is never touched. Ctrl-C stops the server and deletes
# the temp DB. Override the port with POP_TEST_PORT=xxxx.
test-frontend:
    set -e; tmpdb=$(mktemp /tmp/pop-test-XXXXXX.db); \
    trap 'kill $pid 2>/dev/null || true; rm -f "$tmpdb"' EXIT INT TERM; \
    echo "Seeding throwaway DB at $tmpdb ..."; \
    .venv/bin/python scripts/seed_test_db.py "$tmpdb"; \
    echo "Building frontend ..."; \
    (cd frontend && npm run build); \
    echo "Test instance: http://127.0.0.1:{{port}} (Ctrl-C to stop)"; \
    DATABASE_URL="sqlite:///$tmpdb" INTERNAL_PASSWORD="" .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port {{port}} & pid=$!; \
    wait $pid
