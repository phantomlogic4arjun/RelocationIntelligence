# ADR-001: Start with a modular monolith

- Status: Accepted
- Date: 2026-11-25

## Context

The product is early-stage. Specialist agents share contracts, data adapters, persistence and orchestration. Independent deployment would add operational complexity without a demonstrated need.

## Decision

Use one backend deployable with explicit internal modules and one frontend application. Keep domain/application logic independent of framework and infrastructure adapters.

## Consequences

Positive: simple local setup, transactions, debugging, deployment and cross-platform collaboration.
Trade-off: module boundaries and dependency direction must be enforced by review and tests.
Revisit when independent scaling, deployment, security isolation or team ownership demonstrably requires service separation.
