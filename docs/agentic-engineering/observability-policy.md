# Agent observability policy

## Instrumentation

Use OpenTelemetry APIs and SDKs for traces, metrics and logs. Adopt GenAI semantic conventions carefully; they evolve, so pin versions and document deviations.

## Trace model

A user analysis is a root trace. Child spans represent orchestration, specialist agent runs, model calls, tool calls, data-source requests, validation and scoring.

Capture where available:
- Correlation, task and agent IDs.
- Agent/contract version.
- Model/provider/version and prompt-template version.
- Tool name/version and authorization outcome.
- Start/end time, status, retry count and error category.
- Token usage and estimated cost.
- Source IDs, data period and geography identifiers.

## Privacy and security

Do not log API keys, access tokens, full prompts by default, raw personal profiles or sensitive user inputs. Prefer redacted metadata and references. Define retention and access controls before production deployment.

## Reliability

Use structured logs, trace context propagation, bounded cardinality and explicit error categories. Observability must not become an unbounded data collection mechanism.
