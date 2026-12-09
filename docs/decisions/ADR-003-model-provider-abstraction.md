# ADR-003: Isolate model providers behind a gateway

- Status: Accepted
- Date: 2026-11-25

## Context

Local Ollama is the initial preference; OpenRouter or other providers may be used for comparison. Provider SDKs and response formats must not leak into domain logic.

## Decision

Define a provider-neutral model gateway and explicit provider adapters. Record provider/model/version, prompt version, parameters, usage, latency and errors where available. Provider choice is configuration, not agent business logic.

## Consequences

Providers can be compared and replaced. The gateway must expose only the capabilities required by the application and must not imply that different models are behaviorally equivalent.
