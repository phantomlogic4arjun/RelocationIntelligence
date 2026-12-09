# Human oversight policy

## Product boundary

Relocation Intelligence is decision support, not a decision-maker. It provides comparisons and evidence; the person relocating decides where to live.

## User control

- Gather preferences conversationally and show the structured interpretation for correction.
- Ask before treating ambiguous statements as hard constraints.
- Let users edit priorities and weights and show how rankings change.
- Preserve a record of user-approved constraints and explain when an analysis uses them.
- Never silently change a preference or override a user's explicit choice.
- Provide a way to stop/cancel a running analysis.

## Approval

Human confirmation is required before:
- Any external side effect beyond read-only public-data retrieval.
- Saving or sharing a profile beyond the user's explicit request.
- Changing user-approved preferences or constraints.
- Taking irreversible actions.

## Explanation

Every recommendation must expose:
- Underlying metrics and evidence references.
- Source, period, geographic level and unit.
- Missingness, reporting coverage and limitations.
- Scoring dimensions, weights and deterministic calculation method.
- Uncertainty and reasons a comparison may be weak.

Do not imply that a recommendation is objectively best or guarantees safety, employment or quality of life.
