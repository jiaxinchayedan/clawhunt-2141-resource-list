#!/usr/bin/env bash
# End-to-end self-check: migrate, pytest, seed 2,000 fictional rows, start the
# API, run the 50-concurrency load test, stop the API.
#
# Required environment:
#   DATABASE_URL          postgresql+psycopg://...
#   MEMBER_AUTH_SECRET    any non-empty value (same value for server and bench)
# Optional:
#   TEST_DATABASE_URL     defaults to conftest's clawhunt_test on localhost:5432
set -euo pipefail

: "${DATABASE_URL:?DATABASE_URL is required}"
: "${MEMBER_AUTH_SECRET:?MEMBER_AUTH_SECRET is required}"

PORT="${PORT:-8014}"
PYTHON="${PYTHON:-python}"

"$PYTHON" -m alembic upgrade head
"$PYTHON" -m pytest -q
"$PYTHON" scripts/seed_resources.py --count 2000 --reset

"$PYTHON" -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT" --workers 4 &
SERVER_PID=$!
trap 'kill "$SERVER_PID" 2>/dev/null || true' EXIT

for _ in $(seq 1 30); do
  if curl -fsS "http://127.0.0.1:${PORT}/healthz" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done
curl -fsS "http://127.0.0.1:${PORT}/healthz" >/dev/null

"$PYTHON" scripts/bench_resources.py \
  --base-url "http://127.0.0.1:${PORT}" \
  --requests 1000 --concurrency 50 --scenario all
