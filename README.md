# Relocation Intelligence

**Find the place that fits your life.**

Relocation Intelligence is an independent, cross-platform application that helps people compare US metropolitan areas, cities and localities using transparent public data and user-defined preferences.

It is a standalone product and repository. It does not share application code, databases, credentials or infrastructure with Phantom Logic or GeoDocumentReviewer.

## Product principles

- Evidence before generated narrative.
- Users control preferences and trade-offs.
- Aggregate demographic information is descriptive, never a proxy for safety or suitability.
- Missing, stale or geographically mismatched data is disclosed, never silently treated as zero.
- Agents recommend and explain; people make relocation decisions.
- Data sources, periods, geographic levels and limitations remain visible.

## Architecture

The initial implementation is a modular monolith: React + TypeScript frontend, Python + FastAPI backend, PostgreSQL persistence, SQLAlchemy and Alembic. Specialist agents are modules in one backend process, not separate services. Ollama is the initial local model runtime; other providers are accessed through a provider-neutral gateway.

See [System architecture](docs/architecture/system-architecture.md), [Agent architecture](docs/architecture/agent-architecture.md), and the [standards baseline](docs/agentic-engineering/standards-baseline.md).

## Supported development platforms

macOS, Windows 10/11 and Linux are first-class development platforms. Setup instructions and scripts live in `docs/development/` and `scripts/`. CI validates supported operating systems.

## Repository status

Architecture and repository foundation. Product functionality is not implemented yet.

## Getting started

Prerequisites and exact setup steps will be maintained in [Development setup](docs/development/setup.md). Copy `.env.example` to `.env` and never commit `.env` or credentials.

## Quality

Backend: Python 3.12, `src` layout, type hints, Ruff and standard-library `unittest`.
Frontend: TypeScript strict mode, ESLint and Vite.
Database: PostgreSQL, SQLAlchemy 2.x and Alembic migrations.
CI: cross-platform checks plus database integration tests.

## Governance

Read [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), and `AGENTS.md` before contributing. Architecture decisions are recorded as ADRs in `docs/decisions/`.
