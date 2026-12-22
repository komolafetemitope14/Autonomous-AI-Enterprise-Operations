# Event Driven Architecture

## Overview

The Autonomous AI Enterprise Operations platform uses
event driven architecture to process enterprise incidents
asynchronously, reliably and independently of the original
API request.

When an incident is reported, the platform stores the incident
and creates an event that schedules an investigation.

## Architecture

```mermaid
flowchart TD
    A[Incident submitted] --> B[FastAPI]
    B --> C[PostgreSQL incident record]
    B --> D[Transactional outbox]
    D --> E[Dispatcher worker]
    E --> F[RabbitMQ exchange]
    F --> G[Investigation queue]
    G --> H[Consumer worker]
    H --> I[Duplicate event protection]
    I --> J[Investigation job]
    H -->|Processing failure| K[Persistent retry]
    K --> G
    K -->|Retry limit reached| L[Dead letter queue]
    J -.-> M[Infrastructure diagnostics]
```

## Components

| Component | Responsibility |
|---|---|
| FastAPI | Receives incident requests |
| PostgreSQL | Stores incidents, events and investigation jobs |
| SQLAlchemy | Manages database operations |
| Alembic | Manages database schema migrations |
| Pydantic | Validates event structures |
| RabbitMQ | Routes and queues incident events |
| Pika | Connects Python workers to RabbitMQ |
| Dispatcher | Publishes pending outbox events |
| Consumer | Processes messages and creates investigation jobs |
| Pytest | Verifies system behavior |

## Transactional Outbox Pattern

An incident and its corresponding event are stored within
the same database transaction.

If incident creation fails, the event is not committed.
If event creation fails, the incident is not committed.

This prevents inconsistencies between the incident database
and the messaging system.

If RabbitMQ becomes temporarily unavailable, pending events
remain in PostgreSQL until the dispatcher can publish them.

## RabbitMQ Topology

Virtual host:

- enterprise_operations

Application exchanges:

- ao.incidents
- ao.incidents.dead_letter

Application queues:

- ao.incidents.investigation
- ao.incidents.investigation.dead_letter

Routing keys:

- incident.created
- incident.investigation.failed

## Event Processing

Each event contains a unique event identifier, event type,
version, timestamp and incident identifier.

The dispatcher publishes pending events to RabbitMQ.

The consumer validates incoming messages and records
successfully processed event identifiers.

Duplicate deliveries are detected to prevent the creation
of multiple investigation jobs for the same incident.

## Failure Handling

Temporary processing failures are retried using persistent
retry information stored in PostgreSQL.

Messages that exceed the configured consumer retry limit
are rejected and routed to the dead letter queue.

Invalid messages are rejected rather than processed.

The platform uses at least once delivery with idempotent
database effects. It does not guarantee exactly once
message delivery.

## Database Tables

| Table | Purpose |
|---|---|
| incidents | Enterprise incident records |
| outbox_events | Pending and published events |
| processed_events | Duplicate event protection |
| consumer_failures | Persistent consumer failure information |
| investigation_jobs | Scheduled investigation tasks |
| alembic_version | Database migration tracking |

## Running the Workers

Start PostgreSQL and RabbitMQ:

```bash
docker compose up -d --wait postgres rabbitmq
```

Apply database migrations:

```bash
uv run --locked alembic upgrade head
```

Start the dispatcher in a separate terminal:

```bash
uv run --locked python -m backend.app.messaging.worker dispatcher
```

Start the consumer in another terminal:

```bash
uv run --locked python -m backend.app.messaging.worker consumer
```

The workers operate independently of the FastAPI process.

## Validation

Phase 3 was verified using:

- 208 standard automated tests.
- 8 PostgreSQL integration tests.
- 3 live event pipeline integration tests.
- 219 successful tests across all suites.

Integration testing covers duplicate delivery, persistent
retries, dead letter handling, database persistence and
background worker restarts.

```bash
AO_RUN_POSTGRES_TESTS=0 AO_RUN_EVENT_TESTS=0 \
    uv run --locked python -m pytest backend/tests -q

./scripts/test-postgresql.sh

./scripts/test-event-pipeline.sh
```

## Current Limitations

- The infrastructure runs in a local development environment.
- Investigation jobs are created but diagnostic execution
  is not yet implemented.
- AI reasoning and automated remediation are not yet available.
- Production authentication, monitoring, broker availability
  and deployment hardening require further implementation.
- Dead letter handling uses classic queues and is not a
  guarantee against every possible broker failure.

## Next Phase

Infrastructure diagnostics and evidence collection.

The platform will execute controlled, read only diagnostic
tools to investigate service availability and collect
evidence for subsequent AI analysis.
