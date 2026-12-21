#!/usr/bin/env bash

set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

if [ ! -f .env ]; then
    echo "ERROR: Local .env configuration is missing."
    exit 1
fi

TEST_DB="ao_test_$(date +%Y%m%d%H%M%S)_$$_${RANDOM}"

echo "=== PostgreSQL container status ==="

docker compose ps

echo "=== Creating isolated test database ==="

docker compose exec -T postgres \
    createdb -U ao_app "$TEST_DB"

cleanup() {
    local result=$?

    trap - EXIT

    echo "=== Removing temporary test database ==="

    if docker compose exec -T postgres \
        dropdb -U ao_app --if-exists "$TEST_DB"
    then
        echo "Temporary test database removed."
    else
        echo "Temporary database cleanup failed."

        if [ "$result" -eq 0 ]; then
            result=1
        fi
    fi

    exit "$result"
}

trap cleanup EXIT

export AO_DB_NAME="$TEST_DB"
export AO_DB_HOST=127.0.0.1
export AO_DB_PORT=55432
export AO_DB_USER=ao_app
export AO_ENVIRONMENT=test
export AO_RUN_POSTGRES_TESTS=1

echo "Test database: $AO_DB_NAME"

echo "=== Applying migrations ==="

uv run --locked alembic upgrade head

echo "=== Migration revision ==="

uv run --locked alembic current

echo "=== Migration consistency ==="

uv run --locked alembic check

echo "=== PostgreSQL integration tests ==="

uv run --locked python -m pytest \
    backend/tests/integration/test_postgresql.py -v

echo "=== POSTGRESQL INTEGRATION TESTS PASSED ==="
