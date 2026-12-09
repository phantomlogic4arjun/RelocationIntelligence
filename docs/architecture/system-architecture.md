# System architecture

## Status

Proposed baseline. Material changes require an Architecture Decision Record (ADR).

## Architectural style

Start as a modular monolith with one deployable FastAPI backend and one React frontend. The specialist agents are Python modules with explicit contracts. Do not introduce microservices, message brokers, distributed orchestration or Kubernetes until measured requirements justify them.

## Logical layers

1. Presentation: React UI, maps, comparison views and agent activity.
2. API: FastAPI routes, request/response validation and authentication boundary.
3. Application: use cases, orchestration and transaction boundaries.
4. Domain: preferences, geography references, evidence, recommendation rules and scoring policies.
5. Agent modules: bounded specialist responsibilities and schemas.
6. Infrastructure: PostgreSQL repositories, model gateway, HTTP data clients and telemetry.

Dependencies point inward. Domain and application logic must not depend on FastAPI, provider SDKs or database implementations.

## Runtime flow

1. The user describes relocation needs conversationally.
2. The application stores explicit preferences and asks for clarification where required.
3. The orchestrator creates a bounded analysis plan.
4. Specialist agents request approved tools through the tool registry.
5. Data adapters retrieve source data and attach provenance.
6. Deterministic services normalize geographies, validate data and calculate metrics/scores.
7. The critic/evaluation layer checks completeness, evidence and policy compliance.
8. The orchestrator synthesizes a traceable comparison.
9. The user reviews evidence, limitations and trade-offs.

## Persistence

PostgreSQL is the system of record. Use SQLAlchemy 2.x and Alembic. Separate logical schemas may be introduced through migrations as domain boundaries become concrete. PostGIS is optional and should be enabled when spatial queries/boundary operations are implemented. Do not create unused schemas preemptively.

## Model gateway

Application code calls a provider-neutral interface. Provider adapters implement Ollama and optional OpenRouter. Model identity, version, parameters, prompt version, token usage and latency are recorded when available. Never let provider-specific response types leak into domain contracts.

## Geographic correctness

Every metric carries a geography identifier/type, boundary vintage where relevant, period, unit and methodology. Do not label county or metro data as neighborhood data. Crosswalks and boundary changes must be explicit and versioned.

## Resilience

Use timeouts, bounded retries with backoff, idempotency where appropriate, concurrency limits, cancellation and partial-result states. Missing data is represented explicitly, not coerced to zero.
