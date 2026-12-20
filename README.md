# Autonomous AI Enterprise Operations

An event-driven AI engineering platform for enterprise infrastructure monitoring, incident investigation, root cause analysis and controlled remediation.

## Project Overview

Enterprise operations teams receive alerts from infrastructure, applications, databases and distributed systems. Investigating these incidents often requires engineers to review multiple systems, examine logs, correlate events and manually determine appropriate remediation actions.

This project aims to automate parts of that process using AI agents, infrastructure diagnostic tools, event-driven architecture and human approval workflows.

The platform is designed to assist engineers while maintaining control, traceability and accountability over operational decisions.

## Project Objectives

- Receive and normalize infrastructure alerts.
- Investigate incidents across enterprise systems.
- Correlate logs, metrics and infrastructure events.
- Use AI agents to generate structured investigation plans.
- Integrate diagnostic tools through Model Context Protocol (MCP).
- Retrieve relevant operational knowledge and runbooks.
- Identify potential root causes.
- Recommend evidence-based remediation actions.
- Require human approval before sensitive infrastructure changes.
- Record investigations, decisions and remediation outcomes.

## Planned Architecture

```mermaid
flowchart TD
    A[Enterprise Systems] --> B[Monitoring and Alerting]
    B --> C[Event Ingestion API]
    C --> D[Incident Management]
    D --> E[AI Agent Orchestration]
    E --> F[MCP Diagnostic Tools]
    F --> G[Infrastructure Investigation]
    G --> H[Root Cause Analysis]
    H --> I[Recommended Remediation]
    I --> J{Human Approval}
    J -->|Approved| K[Controlled Remediation]
    J -->|Rejected| L[Manual Investigation]
    K --> M[Verification and Reporting]
    M --> N[Audit and Observability]
```

## Technology Stack

### Currently Implemented

| Technology | Purpose |
|---|---|
| Python 3.12 | Backend application development |
| FastAPI | REST API development |
| Uvicorn | ASGI application server |
| Pydantic Settings | Environment-based configuration |
| uv | Dependency and environment management |
| pytest | Automated testing |
| Ruff | Code formatting and quality checks |
| Git and GitHub | Version control |

### Planned Technologies

| Technology | Purpose |
|---|---|
| PostgreSQL | Incident and operational data storage |
| RabbitMQ | Event processing and asynchronous messaging |
| LangGraph | AI agent orchestration |
| MCP | Controlled infrastructure tool integration |
| Qdrant | Operational knowledge retrieval |
| Prometheus | Infrastructure monitoring |
| Grafana | Operational visualization |
| Docker | Application containerization |
| Kubernetes | Container orchestration |
| GitHub Actions | Continuous integration and deployment |

The planned technology stack may evolve as implementation progresses.

## Repository Structure

```text
Autonomous-AI-Enterprise-Operations/
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   └── routes/
│   │   ├── core/
│   │   ├── schemas/
│   │   ├── services/
│   │   └── main.py
│   └── tests/
├── docs/
├── .env.example
├── .gitignore
├── .python-version
├── pyproject.toml
├── uv.lock
└── README.md
```

## Getting Started

### Prerequisites

- Python 3.12
- uv
- Git

### Clone the Repository

```bash
git clone https://github.com/komolafetemitope14/Autonomous-AI-Enterprise-Operations.git

cd Autonomous-AI-Enterprise-Operations
```

### Install Dependencies

```bash
uv sync --locked
```

### Configure the Environment

```bash
cp .env.example .env
```

The application uses environment variables for configuration. Local environment files must not be committed to version control.

### Start the Backend

```bash
uv run --locked uvicorn backend.app.main:app \
    --host 127.0.0.1 \
    --port 8010
```

### Available Endpoints

| Endpoint | Description |
|---|---|
| /health | Application liveness check |
| /docs | Interactive API documentation |
| /redoc | Alternative API documentation |
| /openapi.json | OpenAPI specification |

API documentation is disabled when the application environment is configured for production.

### Health Check

```bash
curl http://127.0.0.1:8010/health
```

Expected response:

```json
{
    "status": "healthy"
}
```

## Testing and Code Quality

Run automated tests:

```bash
uv run --locked python -m pytest backend/tests -v
```

Check code quality:

```bash
uv run --locked ruff check backend
```

Verify formatting:

```bash
uv run --locked ruff format --check backend
```

Check dependency compatibility:

```bash
uv pip check
```

## Development Roadmap

- [x] Phase 1: Project and backend foundation
- [ ] Phase 2: Database and incident management
- [ ] Phase 3: Event ingestion and asynchronous processing
- [ ] Phase 4: Infrastructure monitoring and diagnostics
- [ ] Phase 5: AI reasoning and operational knowledge retrieval
- [ ] Phase 6: Agent orchestration and MCP integration
- [ ] Phase 7: Human approval and controlled remediation
- [ ] Phase 8: Frontend operations dashboard
- [ ] Phase 9: Security, AI evaluation and observability
- [ ] Phase 10: Containerization, CI/CD and deployment

## Security Principles

The platform will prioritize:

- Read-only investigation by default.
- Least privilege access.
- Validated and registered tool execution.
- Human approval for sensitive changes.
- Secure handling of credentials.
- Evidence-based recommendations.
- Auditability and operational traceability.

## Current Status

The project is in its initial development stage.

The backend foundation, environment configuration, health endpoint and automated tests have been implemented.

Five automated backend tests currently pass.

AI agents, infrastructure integrations and automated remediation are planned for subsequent development phases.

## Author

Komolafe Temitope Olumide

- GitHub: https://github.com/komolafetemitope14
- Portfolio: https://komolafetemitope14.github.io/portfolio

This project demonstrates practical engineering across enterprise operations, applied AI, infrastructure automation and Forward Deployed Engineering.
