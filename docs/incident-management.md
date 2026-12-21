# Incident Management

## Overview

The incident management component provides the foundation for automated enterprise incident investigation.

Incidents can be created, retrieved, filtered and updated through a REST API. Business rules protect the lifecycle of each incident, while PostgreSQL provides persistent storage.

## Architecture

```mermaid
flowchart TD
    A[HTTP Request] --> B[FastAPI Route]
    B --> C[Pydantic Validation]
    C --> D[Incident Service]
    D --> E[Incident Repository]
    E --> F[SQLAlchemy and Psycopg]
    F --> G[(PostgreSQL)]
    G --> H[Validated API Response]
```

## Database Model

| Field | Purpose |
|---|---|
| id | Unique UUID identifier |
| title | Short incident description |
| description | Detailed incident information |
| severity | Business impact classification |
| status | Current investigation stage |
| affected_service | Infrastructure or application affected |
| source | Origin of the incident |
| created_at | Creation timestamp |
| updated_at | Last update timestamp |
| resolved_at | Resolution timestamp |

## Incident Severity

- Critical
- High
- Medium
- Low
- Info

## Incident Status Transitions

| Current status | Permitted next status |
|---|---|
| Open | Acknowledged |
| Acknowledged | Investigating |
| Investigating | Mitigated or Resolved |
| Mitigated | Investigating or Resolved |
| Resolved | Closed |
| Closed | None |

Repeated requests for the current status are treated as no-op operations.

The resolution timestamp is recorded when an incident first enters the resolved state and retained when the incident is closed.

## API Examples

### Create an incident

```bash
curl -fsS \
    -X POST \
    http://127.0.0.1:8010/api/v1/incidents \
    -H 'Content-Type: application/json' \
    -d '{
        "title": "Payment database unavailable",
        "description": "Synthetic database connectivity incident.",
        "severity": "critical",
        "affected_service": "payment-database",
        "source": "manual-demo"
    }' | python3 -m json.tool
```

The response contains the incident UUID and an initial status of open.

This example creates a persistent synthetic incident in the development database.

### List incidents

```bash
curl -fsS \
    http://127.0.0.1:8010/api/v1/incidents \
    | python3 -m json.tool
```

### Filter incidents

```bash
curl -fsS \
    'http://127.0.0.1:8010/api/v1/incidents?severity=critical&status=open' \
    | python3 -m json.tool
```

### Retrieve a specific incident

Set the incident ID to the UUID returned during creation.

```bash
INCIDENT_ID="replace-with-your-incident-uuid"

curl -fsS \
    "http://127.0.0.1:8010/api/v1/incidents/$INCIDENT_ID" \
    | python3 -m json.tool
```

### Acknowledge an incident

```bash
curl -fsS \
    -X PATCH \
    "http://127.0.0.1:8010/api/v1/incidents/$INCIDENT_ID/status" \
    -H 'Content-Type: application/json' \
    -d '{"status":"acknowledged"}' \
    | python3 -m json.tool
```

Subsequent updates must follow the permitted lifecycle transitions.

## Error Handling

| HTTP status | Meaning |
|---|---|
| 200 | Successful request |
| 201 | Incident created |
| 404 | Incident not found |
| 409 | Invalid lifecycle transition |
| 422 | Request validation failed |
| 500 | Unexpected internal database error |
| 503 | Database unavailable |

Database error responses do not intentionally expose connection credentials or raw exception details.

## Transaction Management

The service layer owns database transactions.

Successful write operations are committed. Failed write operations are rolled back.

PostgreSQL row-level locking protects incident status updates from competing transactions.

```mermaid
sequenceDiagram
    participant A as Worker A
    participant D as PostgreSQL
    participant B as Worker B

    A->>D: Acquire incident row lock
    B->>D: Request incident row lock
    Note over B,D: Worker B waits
    A->>D: Commit resolved status
    D-->>B: Return updated incident
    B->>B: Validate requested transition
    Note over B: Invalid transition rejected
```

## Database Migrations

The initial migration creates the incidents table, constraints and indexes.

Current Phase 2 revision:

```text
0001 (head)
```

Verification:

```bash
uv run --locked alembic current

uv run --locked alembic check
```

## Automated Testing

Standard regression tests use isolated test databases.

PostgreSQL integration tests are opt-in and use a uniquely named temporary database.

```bash
bash scripts/test-postgresql.sh
```

The integration script creates the database, applies migrations, executes the tests and removes the temporary database afterward.

Verified scenarios:

- Migration consistency.
- HTTP incident lifecycle.
- Persistence across application instances.
- Filtering and pagination.
- PostgreSQL constraint enforcement.
- Concurrent transaction protection.

## Security and Operational Boundaries

The application currently runs as a local development system.

Database credentials are maintained outside Git using environment configuration. The PostgreSQL port is bound to the local loopback interface.

Authentication, authorization, restricted production database roles, readiness monitoring and production infrastructure security will be implemented in later phases.

## Integration with Future AI Workflows

Future event consumers will create incidents through controlled application services.

AI agents will use diagnostic tools and operational knowledge to investigate incidents and produce evidence-based recommendations.

Sensitive remediation actions will require human approval and policy validation before execution.
