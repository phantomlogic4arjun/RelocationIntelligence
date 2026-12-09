# Agentic engineering standards baseline

**Review date:** 2026-11-25
**Status:** Adopted project guidance; not a certification claim.

There is no single universally accepted standard for the complete engineering lifecycle of multi-agent applications. This project combines published standards, security frameworks, interoperability protocols and engineering practices. Their status must not be conflated.

## Adopted references

### OWASP Top 10 for Agentic Applications 2026

Primary agent-specific threat taxonomy. Map each risk to controls and tests: goal hijack, tool misuse, identity/privilege abuse, supply-chain vulnerabilities, unexpected code execution, memory/context poisoning, insecure inter-agent communication, cascading failures, human-agent trust exploitation and rogue agents.

Official: https://genai.owasp.org/top-10-for-agentic-applications-2026/

### OWASP GenAI Top 10 for LLM Applications 2026

Use alongside the agentic list. It covers LLM application risks that remain relevant inside agents. Re-check the current OWASP GenAI project release during security reviews.

Official project: https://genai.owasp.org/

### NIST AI Risk Management Framework

Use the Govern, Map, Measure and Manage functions to structure risk ownership, context, measurement and treatment. Use NIST AI 600-1, the Generative AI Profile, as a companion reference. NIST indicates that AI RMF 1.0 is under revision; check for successor releases before major governance reviews.

Official: https://www.nist.gov/itl/ai-risk-management-framework
GenAI Profile: https://doi.org/10.6028/NIST.AI.600-1

### OpenTelemetry

Use OpenTelemetry traces, metrics and logs for application and agent observability. GenAI semantic conventions are evolving; pin the convention/schema version used by instrumentation and avoid treating experimental attributes as stable contracts.

Official: https://opentelemetry.io/
GenAI conventions: https://github.com/open-telemetry/semantic-conventions-genai

### Model Context Protocol (MCP)

Use MCP where standardized tool/resource integration materially helps. As of this review, the 2026-07-28 specification is published. Pin compatible protocol/SDK versions, validate server identity and tool schemas, apply authorization, and treat tool descriptions/results as untrusted. MCP is not itself a security boundary.

Specification: https://modelcontextprotocol.io/specification/2026-07-28

### Agent2Agent (A2A)

A2A v1.0 is an interoperability option for communication between independently operated agents. It is not required for in-process modules. Reconsider only when there is a concrete cross-runtime, cross-vendor or independently deployed agent use case.

Official: https://a2a-protocol.org/latest/

## Supporting references

- ISO/IEC 23894: AI risk management guidance.
- ISO/IEC 42001: AI management system requirements; relevant if organizational governance/certification becomes a goal.
- ISO/IEC 5338: AI system lifecycle processes.
- MITRE ATLAS: adversarial threat knowledge base for AI systems.

These are reference materials, not claims of compliance.

## Project policy

1. Maintain a risk register and threat model.
2. Map OWASP risks to implemented controls, tests and owners.
3. Use NIST functions to document governance and risk treatment.
4. Instrument agent/model/tool execution with privacy-conscious telemetry.
5. Use MCP/A2A only where the use case justifies protocol complexity.
6. Reassess this baseline at least every six months and before major releases.
