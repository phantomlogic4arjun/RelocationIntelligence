# Agent architecture

## Initial roles

- Orchestrator: conversational intake, planning, delegation, synthesis and clarification.
- Demographics specialist: descriptive aggregate Census/ACS indicators.
- Safety specialist: crime data quality, reporting coverage and appropriately scoped statistics.
- Climate specialist: NOAA/NWS historical climate and relevant weather information.
- Employment specialist: BLS occupational, wage, industry and labor-market indicators.
- Critic/quality evaluator: checks evidence completeness, schema validity, contradictions and policy compliance. It does not replace deterministic validators.

## Agent contract

Every agent declares:
- Stable agent ID and contract version.
- Purpose, non-goals and permitted data/tools.
- Typed input and output schemas.
- Timeout, token, iteration and cost budgets.
- Failure and partial-result semantics.
- Evaluation cases and measurable acceptance criteria.

Agent results include task/correlation IDs, location/geography IDs, findings, metrics, evidence references, source periods, confidence rationale, limitations, status and errors where applicable.

## Orchestration

The orchestrator owns the workflow state machine and task delegation. Agents do not recursively create unlimited agents or grant permissions. Prefer parallel execution for independent specialists; define explicit dependencies and cancellation behavior.

Do not use unconstrained agent-to-agent chat as the workflow engine. Structured task messages and persisted state are authoritative.

## Deterministic versus generative work

Deterministic code performs arithmetic, normalization, geographic matching, validation, ranking calculations and policy enforcement. Models may classify user intent, propose questions, summarize evidence and explain trade-offs. Model output never becomes a verified measurement without independent validation.

## Human control

The user can inspect and revise preferences, weights, evidence and recommendations. Human confirmation is required before external side effects, irreversible actions or changes to user-approved constraints.
