# ADR-004: Defer MCP and A2A until a concrete integration requires them

- Status: Accepted
- Date: 2026-11-25

## Context

MCP standardizes model/tool/resource integration. A2A standardizes interoperability between independently operated agents. Initial agents are modules in one backend and internal tools can use typed Python interfaces.

## Decision

Do not add MCP or A2A to the initial runtime solely for novelty. Adopt MCP when external tool interoperability provides clear value and its security model can be enforced. Adopt A2A only when agents need independent runtime/vendor interoperability.

## Consequences

The initial product remains simpler. Internal interfaces should be designed so protocol adapters can be added later without changing domain logic.
