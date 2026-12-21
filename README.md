# Autonomous AI Enterprise Operations

An event-driven enterprise operations platform designed to detect incidents, investigate infrastructure problems, retrieve operational knowledge and coordinate AI-assisted incident resolution.

The project combines software engineering, enterprise infrastructure, artificial intelligence and operational reliability.

Developed by Temitope Komolafe.

## Project Objective

Enterprise support teams often investigate incidents manually across monitoring systems, application logs, databases and technical documentation.

This platform aims to bring these capabilities together through automated incident management, intelligent investigation, evidence-based recommendations and controlled remediation.

Human approval will be required for sensitive remediation operations.

## Architecture

```mermaid
flowchart TD
    A[Monitoring and Enterprise Events] --> B[RabbitMQ Event Processing]
    B --> C[FastAPI Backend]
    U[User and Frontend] --> C
    C --> D[Incident Management Service]
    D --> E[SQLAlchemy Repository]
    E --> F[(PostgreSQL)]
    D --> G[AI Investigation Agents]
    G --> H[Diagnostic Tools]
    G --> I[RAG Knowledge Retrieval]
    I --> J[(Vector Database)]
    G --> K[Evidence and Recommendations]
    K --> L[Human Approval]
    L --> M[Controlled Remediation]
    M --> D
```

This diagram represents the intended final architecture. Components are implemented progressively according to the development roadmap.

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Backend development and automation |
| FastAPI | REST API implementation |
| Pydantic | Data validation and configuration |
| PostgreSQL | Persistent incident storage |
| SQLAlchemy | Database interaction and repository implementation |
| Psycopg | PostgreSQL connectivity |
| Alembic | Database schema migrations |
| Docker Compose | Local infrastructure orchestration |
| Pytest | Automated testing |
| Ruff | Python formatting and code quality |
| uv | Python environment and dependency management |

Planned integrations include RabbitMQ, diagnostic tools, large language models, Retrieval-Augmented Generation, LangGraph, Model Context Protocol, an operational frontend and observability systems.

## Implemented Features

### Project Foundation

- Python 3.12 development environment.
- FastAPI application factory.
- Environment-based configuration.
- Health endpoint.
- Environment-specific API documentation.
- Automated testing and code quality validation.

### Incident Management

- PostgreSQL database with persistent storage.
- Alembic database migrations.
- UUID-based incident identification.
- Incident severity and lifecycle validation.
- Repository and service architecture.
- REST API endpoints.
- Filtering and pagination.
- Automatic resolution timestamps.
- Transaction rollback and concurrent update protection.
- Sanitized database error responses.

## Incident Lifecycle

```mermaid
flowchart LR
    A[Open] --> B[Acknowledged]
    B --> C[Investigating]
    C --> D[Mitigated]
    C --> E[Resolved]
    D --> E
    D --> C
    E --> F[Closed]
```

Incident status transitions are validated through the business logic layer. Invalid transitions are rejected.

Repeating the current status does not unnecessarily modify the incident.

## API Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health` | Application liveness |
| POST | `/api/v1/incidents` | Create an incident |
| GET | `/api/v1/incidents` | List and filter incidents |
| GET | `/api/v1/incidents/{id}` | Retrieve an incident |
| PATCH | `/api/v1/incidents/{id}/status` | Update incident status |

See the [Incident Management Guide](docs/incident-management.md) for API examples and database testing instructions.

## Running Locally

### Requirements

- Python 3.12
- uv
- Docker
- Docker Compose
- Git

### Install dependencies

```bash
uv sync --locked
```

### Configure the environment

For a new installation:

```bash
cp .env.example .env
chmod 600 .env
vi .env
```

Configure the database password and other settings using the environment variable names in `.env.example`.

Do not overwrite an existing `.env` file or commit credentials.

### Start PostgreSQL

```bash
docker compose up -d --wait postgres
```

### Apply database migrations

```bash
uv run --locked alembic upgrade head
```

### Start the backend

```bash
uv run --locked uvicorn backend.app.main:app \
    --host 127.0.0.1 \
    --port 8010
```

- Health: http://127.0.0.1:8010/health
- Swagger API documentation: http://127.0.0.1:8010/docs
- ReDoc: http://127.0.0.1:8010/redoc

## Testing

Run the standard automated tests:

```bash
uv run --locked python -m pytest backend/tests -v
```

Run the isolated PostgreSQL integration tests:

```bash
bash scripts/test-postgresql.sh
```

### Validation Results

| Test category | Passed |
|---|---:|
| Application foundation | 5 |
| Database configuration and sessions | 7 |
| Incident database model | 5 |
| Incident schemas | 19 |
| Incident repository and service | 17 |
| Incident REST API | 21 |
| PostgreSQL integration | 6 |
| Total | 80 |

All 80 tests were successfully verified across standard and PostgreSQL integration test runs.

## Development Roadmap

| Phase | Scope | Status |
|---|---|---|
| 1 | Project foundation | Completed |
| 2 | Database and incident management | Implementation and testing completed |
| 3 | RabbitMQ and event-driven architecture | Planned |
| 4 | Infrastructure diagnostics and operational tools | Planned |
| 5 | AI investigation and RAG | Planned |
| 6 | LangGraph and MCP integration | Planned |
| 7 | Human approval and controlled remediation | Planned |
| 8 | Frontend operations workspace | Planned |
| 9 | Security, evaluation and observability | Planned |
| 10 | Container deployment, CI/CD and release | Planned |

## Current Limitations

The platform is currently a local development application. API authentication, autonomous AI investigation, event processing and production deployment have not yet been implemented.

The application should remain accessible only through the local development environment until appropriate security controls are introduced.

## Author

**Temitope Komolafe**

Enterprise Support, Cloud Infrastructure and AI Engineering.

- GitHub: https://github.com/komolafetemitope14
- Portfolio: https://komolafetemitope14.github.io/portfolio
