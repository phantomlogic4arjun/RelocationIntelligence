# Development setup

## Supported platforms

- macOS
- Windows 10/11 with PowerShell
- Linux

The application code must remain OS-independent. Setup scripts may differ by shell/OS.

## Prerequisites

- Python 3.12
- Node.js LTS supported by the frontend toolchain
- PostgreSQL supported release
- Git
- Ollama for local model execution (optional during initial API/UI development)

## Database

Create a dedicated local PostgreSQL database and least-privilege application role for Relocation Intelligence. Do not reuse another product's database, credentials or schemas. Configure `DATABASE_URL` in the local `.env`.

PostGIS is not required until spatial operations are implemented.

## Environment

Copy `.env.example` to `.env`, then edit local values. Never commit `.env`. Use platform-appropriate virtual-environment activation; application scripts must not assume `.venv/bin` on Windows.

## Setup scripts

`scripts/` contains platform-specific setup entry points. They must check prerequisites, create a virtual environment, install backend/frontend dependencies and report missing services without silently changing machine-wide configuration.

## Reproducibility

Use committed dependency lockfiles once dependencies are selected and resolved. Keep Python and Node version policies explicit. Avoid floating production dependencies; update versions through reviewed changes and CI.

## Verification

Run backend unit/contract tests, Ruff checks, frontend type-check/build/lint and database migration/integration checks. See CI workflows for the authoritative commands.
