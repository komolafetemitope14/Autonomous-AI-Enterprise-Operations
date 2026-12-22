# Autonomous AI Enterprise Operations

An event driven AI operations platform designed to
investigate enterprise infrastructure incidents, collect
diagnostic evidence, identify potential root causes and
support controlled incident remediation.

The project combines enterprise infrastructure engineering,
software development, distributed systems and AI engineering.

## Project Objective

Traditional enterprise incident management requires engineers
to manually investigate alerts, inspect logs, identify root
causes and recommend solutions.

This project aims to automate parts of that process while
maintaining traceability, reliability and human oversight.

## System Architecture

```mermaid
flowchart TD
    A[Enterprise incident] --> B[FastAPI]
    B --> C[(PostgreSQL)]
    B --> D[Transactional outbox]
    D --> E[Dispatcher]
    E --> F[RabbitMQ]
    F --> G[Consumer]
    G --> H[Investigation job]
    H -.-> I[Infrastructure diagnostic tools]
    I -.-> J[Diagnostic evidence]
    J -.-> K[AI investigation and RAG]
    K -.-> L[Root cause recommendation]
    L -.-> M[Human approval]
    M -.-> N[Controlled remediation]
    N -.-> O[Operations dashboard]
```

Solid connections represent implemented workflows.
Dashed connections represent planned capabilities.

## Implemented Features

### Backend Foundation

- Python and FastAPI application.
- Environment based configuration.
- Health endpoint and API documentation.
- Automated testing and code quality checks.

### Incident Management

- PostgreSQL database integration.
- SQLAlchemy models and Alembic migrations.
- Incident creation, retrieval and status management.
- Input validation, filtering and pagination.
- Persistent incident records and transaction management.

### Event Driven Architecture

- RabbitMQ messaging infrastructure.
- Structured incident events.
- Transactional outbox pattern.
- Independent dispatcher and consumer workers.
- Persistent retry handling.
- Duplicate event protection.
- Dead letter queues.
- Automatic investigation job creation.

## Technology Stack

| Technology | Purpose |
|---|---|
| Python 3.12 | Backend development |
| FastAPI | REST API |
| Pydantic | Configuration and data validation |
| PostgreSQL | Persistent data storage |
| SQLAlchemy | Database interaction |
| Alembic | Database migrations |
| RabbitMQ | Asynchronous messaging |
| Pika | RabbitMQ integration |
| Docker Compose | Local infrastructure deployment |
| uv | Python dependency management |
| Pytest | Automated testing |
| Ruff | Code quality and formatting |
| Git and GitHub | Version control and collaboration |

## Getting Started

### Clone the repository

```bash
git clone https://github.com/komolafetemitope14/Autonomous-AI-Enterprise-Operations.git

cd Autonomous-AI-Enterprise-Operations
```

The current development implementation is available
through the development branch and feature branches
until the final release is merged into main.

### Install dependencies

```bash
uv python install 3.12

uv sync --locked
```

### Configure the environment

For a new installation, copy the environment template:

```bash
test -e .env || cp .env.example .env

chmod 600 .env

vi .env
```

Configure the database and RabbitMQ credentials before
starting the infrastructure. Never commit the .env file.

### Start infrastructure

```bash
docker compose up -d --wait postgres rabbitmq

uv run --locked alembic upgrade head
```

### Start the backend

```bash
uv run --locked uvicorn backend.app.main:app \
    --host 127.0.0.1 \
    --port 8010
```

### Start the event workers

Dispatcher:

```bash
uv run --locked python -m backend.app.messaging.worker dispatcher
```

Consumer, in a separate terminal:

```bash
uv run --locked python -m backend.app.messaging.worker consumer
```

## Local Services

| Service | Address |
|---|---|
| FastAPI | http://127.0.0.1:8010 |
| Swagger documentation | http://127.0.0.1:8010/docs |
| Health endpoint | http://127.0.0.1:8010/health |
| Incident API | http://127.0.0.1:8010/api/v1/incidents |
| PostgreSQL | 127.0.0.1:55432 |
| RabbitMQ | 127.0.0.1:5672 |
| RabbitMQ management | http://127.0.0.1:15672 |

## Testing

```bash
uv run --locked ruff check backend

AO_RUN_POSTGRES_TESTS=0 AO_RUN_EVENT_TESTS=0 \
    uv run --locked python -m pytest backend/tests -q

./scripts/test-postgresql.sh

./scripts/test-event-pipeline.sh
```

### Current Validation Results

| Test suite | Passed |
|---|---:|
| Standard automated tests | 208 |
| PostgreSQL integration tests | 8 |
| Event pipeline integration tests | 3 |
| Total | 219 |

## Development Roadmap

- [x] Phase 1: Project foundation
- [x] Phase 2: Database and incident management
- [x] Phase 3: Event driven architecture
- [ ] Phase 4: Infrastructure diagnostics
- [ ] Phase 5: AI and RAG integration
- [ ] Phase 6: LangGraph and MCP integration
- [ ] Phase 7: Human approval and automated remediation
- [ ] Phase 8: Frontend operations dashboard
- [ ] Phase 9: Security, evaluation and observability
- [ ] Phase 10: Deployment and CI/CD

## Technical Documentation

- [Incident Management](docs/incident-management.md)
- [Event Driven Architecture](docs/event-driven-architecture.md)

## Project Status

Active development.

The incident management and event processing foundations
have been implemented and tested locally. AI investigation,
diagnostic execution and remediation are planned capabilities.

## Author

Komolafe Temitope Olumide

- [GitHub](https://github.com/komolafetemitope14)
- [Portfolio](https://komolafetemitope14.github.io/portfolio)
