# Agent tool permission matrix

This is the initial intended permission boundary. Actual tool registration must enforce it in code.

| Principal | Allowed capabilities | Explicitly denied |
|---|---|---|
| Orchestrator | Read user-approved preferences; create bounded tasks; invoke registered specialist agents; collect results | Arbitrary SQL, shell, unrestricted web access, changing approved preferences silently |
| Demographics agent | Read Census/ACS adapter tools and geography metadata | FBI/NOAA/BLS tools unless explicitly approved for a defined task; user profile writes |
| Safety agent | Read FBI crime data adapter, coverage metadata and geography crosswalks | Demographic composition as safety proxy; unrestricted database access |
| Climate agent | Read NOAA/NWS adapters and climate metadata | User profile writes; unrelated source access |
| Employment agent | Read BLS/O*NET adapters and labor-market metadata | Inferring guaranteed job offers; unrelated source access |
| Critic | Read task outputs, evidence references and policy rules; run validators | Mutating source data, changing user preferences, external side effects |
| Human user | View, correct and approve their own preferences/results according to authorization | Access to another user's private data |

## Enforcement rules

- Tool registry entries define input schema, output schema, allowed principals, timeout, rate limit, data classification and audit event.
- The backend checks principal, task scope and authorization on every call.
- Agents receive only the minimum data required for the task.
- All external requests use controlled adapters, not model-generated arbitrary URLs.
- Tool output is untrusted and validated before use.
- Database access is through repositories/application services, never raw model-generated SQL.
- Permission changes require code review and security tests.
