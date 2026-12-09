# Contributing

## Development principles

We use a modular monolith, explicit module boundaries, small reviewed changes and cross-platform compatibility from the first release.

## Before starting

- Read `README.md`, `AGENTS.md`, `SECURITY.md` and the relevant architecture/ADR documents.
- Check open issues and avoid duplicate work.
- For architecture, dependency, data-policy or agent-permission changes, propose an ADR or issue before implementation.

## Branches and pull requests

- Create a short-lived feature branch from `main`.
- Keep pull requests focused and explain the user-visible and architectural impact.
- Include tests and documentation for behavior changes.
- Include database migrations when persistence changes.
- Describe security, privacy, data provenance and cross-platform implications.
- Do not commit secrets, local databases, generated datasets, model weights or user relocation profiles.

## Code quality

- Python: type hints, Ruff formatting/linting, standard-library `unittest`.
- TypeScript: strict compiler settings, ESLint and project formatting rules.
- Validate external inputs and model outputs at boundaries.
- Prefer deterministic functions and explicit dependency injection.
- Avoid OS-specific paths, shell assumptions and environment-specific behavior.

## Review checklist

- [ ] Tests cover normal, edge and failure cases.
- [ ] macOS, Windows and Linux compatibility considered.
- [ ] No secrets or personal data in code, logs or fixtures.
- [ ] Data source, date, geography, units and limitations retained.
- [ ] Agent tools and permissions are least-privilege.
- [ ] Human approval requirements are preserved.
- [ ] Documentation and ADRs updated where necessary.
- [ ] No unrelated files or generated artifacts included.
