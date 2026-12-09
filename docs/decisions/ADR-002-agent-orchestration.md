# ADR-002: Use explicit application-owned orchestration

- Status: Accepted
- Date: 2026-11-25

## Context

The workflow needs predictable task delegation, budgets, cancellation, auditability and human oversight. Unbounded agent-to-agent conversation is difficult to test and govern.

## Decision

The application owns a bounded workflow/state machine. The orchestrator delegates typed tasks to specialist modules through registered interfaces. Persist task state and results. Parallelize only independent tasks.

## Consequences

The workflow is inspectable and testable. Agent frameworks may be evaluated later behind an adapter, but no framework owns authorization or business rules.
