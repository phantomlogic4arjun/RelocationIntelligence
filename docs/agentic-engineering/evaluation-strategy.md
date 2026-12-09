# Agent and model evaluation strategy

## Principles

Evaluate the complete system and each agent. Model fluency is not correctness. An LLM judge may assist qualitative review but must not be the sole evaluator or ground truth.

## Evaluation layers

1. Unit tests: deterministic business rules, validators, geography normalization and scoring.
2. Contract tests: agent inputs/outputs, provider adapters and tool schemas.
3. Integration tests: database, data-source adapters, orchestration and failure recovery.
4. Scenario evaluations: representative relocation journeys with fixed data snapshots.
5. Security evaluations: prompt injection, tool misuse, privilege abuse, poisoning and runaway execution.
6. Human review: expert review of factuality, usefulness, fairness and explanations.

## Required dimensions

- Factual correctness against source snapshots.
- Citation/evidence support and source traceability.
- Data freshness, period and geographic resolution.
- Missing-data and suppressed-data handling.
- Schema validity and task completion.
- Contradiction detection and uncertainty calibration.
- Fairness and prohibited-inference checks.
- Prompt-injection resistance and tool authorization.
- Reproducibility, latency, token use and estimated cost.

## Benchmark discipline

- Version scenarios, expected outcomes, source snapshots, prompts, model identifiers and scoring rubrics.
- Compare providers on the same tasks and same source data.
- Separate deterministic pass/fail metrics from human-rated dimensions.
- Track regressions over time; define release thresholds before running evaluations.
- Never use private user profiles as test fixtures. Use synthetic or properly de-identified data.
