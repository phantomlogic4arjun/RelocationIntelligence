# Relocation Intelligence

A cross-platform, multi-agent relocation intelligence platform that combines authoritative public data, deterministic analysis, and AI-assisted research to help people evaluate potential places to live.

## 1. Project Objectives

The objective is to build a geographic research and decision-support platform that:

- Evaluates locations using multiple dimensions of quality of life.
- Integrates authoritative public datasets from government sources.
- Uses specialist AI agents to investigate different research areas.
- Produces evidence-backed findings, trade-offs, and data limitations.
- Supports geographic comparisons at multiple levels.
- Maintains transparent research processes and explicit human oversight.
- Supports local AI execution while remaining model-provider neutral.

The platform is designed to inform decisions, not make relocation decisions on behalf of people.

## 2. Technology Stack

| Component | Technology |
|---|---|
| Backend language | Python 3.12 |
| Backend framework | FastAPI |
| Frontend | React 19 |
| Frontend language | TypeScript |
| Frontend build tooling | Vite |
| Database | PostgreSQL |
| ORM | SQLAlchemy |
| Database migrations | Alembic |
| Local AI inference | Ollama |
| Optional AI provider | OpenRouter |
| HTTP client | HTTPX |
| Geographic data processing | PyShp |
| Spreadsheet processing | OpenPyXL |
| Backend testing | Python unittest |
| Python linting | Ruff |
| Python dependency management | uv |
| Frontend dependency management | npm |
| Live event communication | Server-Sent Events (SSE) |

## 3. Repository Structure

```text
RelocationIntelligence/
│
├── backend/
│   ├── src/
│   │   └── relocation_intelligence/
│   │       ├── api/
│   │       ├── application/
│   │       ├── domain/
│   │       ├── infrastructure/
│   │       │   ├── database/
│   │       │   └── llm/
│   │       └── orchestration/
│   │
│   ├── tests/
│   │   ├── unit/
│   │   └── integration/
│   │
│   ├── alembic/
│   └── pyproject.toml
│
├── frontend/
│   ├── src/
│   ├── public/
│   ├── package.json
│   └── vite.config.ts
│
├── data/
│   └── reference/
│
├── docs/
│   └── agentic-engineering/
│
├── scripts/
│
├── .env.example
├── .gitignore
└── README.md
```

The backend follows a layered architecture separating API endpoints, application services, domain models, infrastructure integrations, and agent orchestration.

The frontend provides the conversational investigation workspace and live visibility into agent activity.

## 4. Data Sources

The platform prioritizes authoritative public datasets and government statistical sources.

### 4.1 Integrated Data Sources

| Source | Dataset / Program | Intended Use |
|---|---|---|
| U.S. Census Bureau | American Community Survey (ACS) | Population, demographics, income, education, poverty, housing |
| U.S. Census Bureau | TIGER/Line | Geographic boundaries and geographic identifiers |
| U.S. Census Bureau / OMB | Geographic and statistical area definitions | Metropolitan and micropolitan classifications |
| Bureau of Labor Statistics | Local Area Unemployment Statistics (LAUS) | Employment and unemployment |
| NOAA | nClimDiv | Historical temperature and precipitation |
| FBI | Crime Data Explorer | Agency-level crime statistics |

### 4.2 Planned Data Sources

The following sources are candidates for future integration:

| Source | Potential Research Area |
|---|---|
| Bureau of Economic Analysis (BEA) | Regional economic activity and personal income |
| Department of Housing and Urban Development (HUD) | Housing affordability and housing market data |
| Federal Emergency Management Agency (FEMA) | Disaster risk and hazard exposure |
| Environmental Protection Agency (EPA) | Environmental quality and pollution |
| Centers for Disease Control and Prevention (CDC) | Community health indicators |
| Department of Transportation (DOT) | Transportation and infrastructure |
| Federal Housing Finance Agency (FHFA) | Housing price indexes |
| Federal Communications Commission (FCC) | Broadband availability |
| Energy Information Administration (EIA) | Energy prices and energy infrastructure |

Additional sources will be evaluated for availability, geographic coverage, reporting frequency, historical depth, and data quality before integration.

## 5. Data Engineering Approach

The platform uses a structured data pipeline to convert public datasets into standardized, geographically linked observations.

### Pipeline

1. Identify authoritative source datasets.
2. Retrieve source files or API responses.
3. Preserve source metadata, reporting periods, and dataset versions.
4. Normalize geographic identifiers.
5. Transform source records into standardized observations.
6. Store datasets, geographies, relationships, and observations in PostgreSQL.
7. Retrieve evidence using geographic and temporal constraints.
8. Validate evidence before it is used in research findings.

### Engineering Principles

- Prefer authoritative primary sources.
- Preserve source provenance and reporting periods.
- Maintain explicit dataset and geographic vintages.
- Separate source observations from derived indicators.
- Use deterministic calculations for statistics and comparisons.
- Avoid fabricated values and unsupported assumptions.
- Make missing data and geographic coverage limitations visible.
- Keep data retrieval and validation independent of AI-generated interpretations.

## 6. Geographic Data Model

The platform is designed to support multiple geographic levels.

| Geographic Level | Example Application |
|---|---|
| State | Statewide relocation research |
| County | County-level demographics, climate, and other indicators |
| Place | City and community-level research |
| Metropolitan area | Regional labor markets and economic analysis |
| Micropolitan area | Smaller regional economic analysis |
| Law enforcement agency | Public safety source coverage |

Geographic relationships connect datasets that report information at different geographic levels.

The platform preserves geographic identifiers and vintage information to avoid treating different geographic definitions as interchangeable.

## 7. Multi-Agent Architecture

The investigation system uses an orchestrator to coordinate specialist agents.

### Agent Responsibilities

| Agent | Responsibility |
|---|---|
| Orchestrator | Coordinates investigations, delegates research, and manages workflow |
| Demographics Agent | Evaluates population, demographic, education, income, and housing evidence |
| Employment Agent | Examines labor market and employment evidence |
| Climate Agent | Evaluates historical temperature and precipitation patterns |
| Safety Agent | Examines available public safety evidence |
| Critic Agent | Evaluates report structure, evidence references, and identified limitations |

### Orchestration Approach

1. A human submits an investigation request.
2. The orchestrator interprets the request.
3. Research tasks are assigned to specialist agents.
4. Specialists retrieve and evaluate available evidence.
5. Reports and evidence references are persisted.
6. Validation checks are performed.
7. Findings and limitations are consolidated.
8. The investigation is presented for human review.

The architecture is designed to support additional specialist agents as new datasets and research capabilities become available.

### Separation of Responsibilities

AI agents are responsible for research assistance, interpretation, and explanation.

Deterministic application services are responsible for:

- Data retrieval
- Geographic resolution
- Statistical calculations
- Evidence validation
- Report persistence
- Workflow state management

AI-generated output is not treated as a substitute for verified source data.

## 8. AI Provider Strategy

The platform is designed to be model-provider neutral.

### Ollama

Ollama is the default provider for local model execution.

Benefits:

- Local inference
- Greater control over model selection
- Reduced dependence on external AI services
- Support for locally hosted models

### OpenRouter

OpenRouter is an optional provider for remotely hosted models.

The provider abstraction allows model configuration without coupling the orchestration layer to a specific model vendor.

### Design Principles

- Provider-neutral interfaces.
- Configurable model selection.
- Local-first execution.
- Optional external model access.
- Explicit provider error handling.
- Structured outputs where required.
- Validation before accepting agent reports.

The application does not require the OpenAI API.

## 9. Investigation Workflow and Human Oversight

Investigations are persisted as structured workflows rather than isolated AI conversations.

The event system records:

- Human messages
- Investigation status changes
- Orchestrator assignments
- Specialist-agent activity
- Evidence requests and responses
- Research findings
- Evaluation and validation events
- Reasoning summaries
- Human review state

The backend exposes investigation APIs and Server-Sent Events (SSE) to deliver live activity updates to the frontend.

### Human Oversight

The platform follows a human-directed approach:

- People initiate investigations.
- Agents conduct research and explain findings.
- Evidence and limitations remain visible.
- People review the results.
- People retain responsibility for final decisions.

**Humans decide. Evidence informs.**

## 10. Evidence and Research Standards

The platform aims to make research traceable and reproducible.

Each finding should be supported by available evidence and retain relevant source references.

Research outputs should distinguish between:

- Verified evidence
- Derived indicators
- Limited evidence
- Missing evidence
- Model-generated interpretation
- Known methodological limitations

A lack of data must not be interpreted as a positive or negative finding.

Comparisons should only be produced when the underlying evidence is sufficiently comparable in geographic scope, reporting period, and methodology.

## 11. Current Development Status

The project is an early-stage working prototype.

### Implemented Foundations

- PostgreSQL-backed geographic and observation models.
- Dataset and observation persistence.
- Geographic relationships and identifiers.
- Initial Census, BLS, NOAA, and FBI data integrations.
- Data import and validation workflows.
- FastAPI backend.
- React and TypeScript frontend.
- Multi-agent investigation orchestration.
- Specialist-agent report persistence.
- Ollama provider integration.
- Optional OpenRouter provider integration.
- Structured investigation event persistence.
- Server-Sent Events for live activity updates.
- Evidence-linked research reports.
- Initial deterministic investigation summaries.
- Human review workflow.

### Areas Under Development

- Broader public data coverage.
- Additional geographic and statistical integrations.
- More comprehensive evidence validation.
- Improved specialist-agent reliability.
- Expanded comparison capabilities.
- More sophisticated research evaluation.
- Additional investigation workflows.

Data availability and analytical coverage vary by source and geography. The platform should report these limitations rather than infer unsupported conclusions.

## 12. Getting Started

### Prerequisites

- Python 3.12
- Node.js and npm
- PostgreSQL
- Ollama for local AI execution

### Backend Setup

```bash
cd backend

uv sync
source .venv/bin/activate
```

Configure the application environment using the root `.env.example` as a reference.

Set the PostgreSQL connection details and the required application settings before starting the backend.

Run database migrations:

```bash
alembic upgrade head
```

Start the API:

```bash
uvicorn relocation_intelligence.main:app --reload --host 127.0.0.1 --port 8000
```

### Frontend Setup

Open a separate terminal:

```bash
cd frontend

npm install
npm run dev
```

## 13. Testing and Code Quality

### Backend Tests

```bash
cd backend

source .venv/bin/activate

python3 -m unittest discover -s tests
```

### Backend Linting

```bash
ruff check src tests
```

### Frontend Production Build

```bash
cd frontend

npm run build
```

## 14. Configuration

Application configuration is managed through environment variables.

The `.env.example` file provides a template for local configuration.

Configuration includes:

- PostgreSQL connection
- LLM provider selection
- Ollama endpoint and model
- OpenRouter model and API key
- External data-source API credentials where required
- Application service settings

Actual credentials and local environment files must never be committed to the repository.

## 15. Documentation

Technical documentation, architecture notes, data documentation, and engineering standards are maintained in the `docs/` directory.

---

**Relocation Intelligence**

*Find the place that fits your life.*

**Humans decide. Evidence informs.**
