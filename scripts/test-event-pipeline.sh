#!/usr/bin/env bash

set -euo pipefail

PROJECT_ROOT=$(
    cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
    pwd
)

cd "$PROJECT_ROOT"

echo "=== Docker configuration validation ==="

docker compose config --quiet

echo "=== Infrastructure service status ==="

docker compose ps

run_test() (
    set -euo pipefail

    TEST_CASE="$1"

    TEST_NAME="ao_pipeline_test_$(date +%s)_$$_${RANDOM}"

    VHOST_CREATED=0

    echo
    echo "=== Test case: $TEST_CASE ==="

    echo "=== Creating isolated PostgreSQL database ==="

    docker compose exec -T postgres \
        createdb -U ao_app "$TEST_NAME"

    cleanup() {
        local result=$?

        trap - EXIT

        echo "=== Cleaning temporary resources ==="

        if [ "$VHOST_CREATED" -eq 1 ]; then

            if ! docker compose exec -T rabbitmq \
                rabbitmqctl -q delete_vhost "$TEST_NAME"
            then
                result=1
            fi

        fi

        if ! docker compose exec -T postgres \
            dropdb -U ao_app --if-exists "$TEST_NAME"
        then
            result=1
        fi

        exit "$result"
    }

    trap cleanup EXIT

    echo "=== Creating isolated RabbitMQ virtual host ==="

    docker compose exec -T rabbitmq \
        rabbitmqctl -q add_vhost "$TEST_NAME"

    VHOST_CREATED=1

    docker compose exec -T rabbitmq \
        rabbitmqctl -q set_permissions \
        -p "$TEST_NAME" \
        ao_rabbit_admin '.*' '.*' '.*'

    export AO_DB_NAME="$TEST_NAME"
    export AO_DB_HOST=127.0.0.1
    export AO_DB_PORT=55432
    export AO_DB_USER=ao_app
    export AO_ENVIRONMENT=test

    export AO_RABBITMQ_VHOST="$TEST_NAME"

    export AO_RUN_EVENT_TESTS=1
    export AO_RUN_POSTGRES_TESTS=0

    echo "=== Applying database migrations ==="

    uv run --locked alembic upgrade head

    uv run --locked alembic check

    echo "=== Running integration test ==="

    uv run --locked python -m pytest \
        "backend/tests/integration/test_event_pipeline.py::${TEST_CASE}" \
        -v

    echo "=== Verifying RabbitMQ queues ==="

    QUEUE_STATE=$(
        docker compose exec -T rabbitmq \
            rabbitmqctl -q list_queues \
            -p "$TEST_NAME" \
            name messages_ready messages_unacknowledged
    )

    printf '%s\n' "$QUEUE_STATE"

    printf '%s\n' "$QUEUE_STATE" | awk '
        $2 ~ /^[0-9]+$/ && $3 ~ /^[0-9]+$/ {
            queues++

            if ($2 != 0 || $3 != 0) {
                failed = 1
            }
        }

        END {
            exit !(queues == 2 && !failed)
        }
    '

    echo "Test case passed: $TEST_CASE"
)

run_test test_event_pipeline_and_duplicate_delivery

run_test test_persistent_retries_dead_letter_and_recovery

run_test test_background_worker_restart

echo
echo "=== ALL EVENT PIPELINE INTEGRATION TESTS PASSED ==="
