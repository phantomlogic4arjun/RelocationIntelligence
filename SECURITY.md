# Security policy

## Reporting a vulnerability

Do not report exploitable vulnerabilities in public issues. Contact the repository maintainers privately through the GitHub repository's security reporting facility. Include affected versions, impact, reproduction steps and any suggested mitigation. Do not include real user data or secrets.

## Security design requirements

- Follow the OWASP Top 10 for Agentic Applications 2026 and OWASP GenAI LLM Top 10 2026 as security threat references.
- Apply NIST AI RMF risk-management practices proportionate to product risk.
- Treat all external content as untrusted, including public datasets, web pages, uploaded files and tool responses.
- Enforce authorization in application code, never by relying on prompt instructions.
- Give each agent only the tools and data required for its task.
- Validate tool arguments, enforce allowlists, timeouts, quotas and output limits.
- Keep secrets in environment-specific secret stores; never log or commit them.
- Use parameterized database operations and restricted database roles.
- Do not expose arbitrary SQL, shell, filesystem or unrestricted HTTP tools to models.
- Record security-relevant events with correlation IDs while minimizing personal data.
- Require explicit human approval before consequential external side effects.
- Pin and review dependencies; assess model, prompt, tool and data-source supply chains.

## Relocation-specific protections

- Never use protected-class characteristics as proxies for crime, safety, desirability or neighborhood recommendations.
- Do not equate missing crime records with zero crime.
- Disclose crime reporting coverage and geographic limitations.
- Do not present metro-level data as neighborhood-level data.
- Avoid collecting sensitive personal information unless necessary; explain purpose and retention.
- Clearly label estimates, generated explanations and uncertainty.

## Scope

This policy is an engineering baseline, not a claim of certification or a guarantee that the application is secure.
