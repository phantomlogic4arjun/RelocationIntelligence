# Agent security policy

## Threat model

Assume user messages, retrieved pages, public datasets, uploaded documents, model outputs, tool metadata and inter-agent messages may be malicious, misleading or malformed.

## Required controls

- Separate instructions from untrusted content; retrieved content cannot override system policy.
- Use explicit tool allowlists and per-agent permissions.
- Authorize every tool call in application code; prompts are not authorization.
- Validate arguments against strict schemas and semantic constraints.
- Use least-privilege credentials and scoped database roles.
- No unrestricted shell, arbitrary SQL, filesystem traversal or unrestricted HTTP access for models.
- Enforce domain/URL allowlists for external requests where feasible.
- Apply timeouts, response-size limits, rate limits, concurrency limits and bounded retries.
- Bound agent steps, recursion, tokens and total workflow cost.
- Validate model output before persistence, display or downstream execution.
- Treat MCP server/tool metadata and A2A messages as untrusted; authenticate peers and authorize capabilities.
- Prevent secrets and unnecessary personal data from entering prompts, logs or traces.
- Use dependency/model/tool provenance and review updates before adoption.
- Fail closed for authorization and policy checks; degrade gracefully for unavailable data sources.

## Required abuse tests

- Direct and indirect prompt injection in user text and retrieved sources.
- Tool argument manipulation and privilege escalation.
- Malformed, oversized and adversarial tool responses.
- Malicious inter-agent payloads and spoofed identities.
- Looping, runaway cost and cascading timeout scenarios.
- Sensitive data leakage through prompts, logs and error messages.
- Stale, poisoned or contradictory source data.

## Release gate

A new agent or tool cannot be enabled in production until its permissions, threat cases, failure behavior and evaluation tests have been reviewed.
