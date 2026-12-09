# Data quality policy

## Core rule

No metric is suitable for comparison until its definition, source, period, geography, unit and known limitations are understood.

## Required metadata

Each imported dataset/metric should retain:
- Provider and dataset/table identifier.
- Source URL or documented API endpoint.
- Retrieval timestamp.
- Publication/reference period.
- Geographic level and stable geography identifiers.
- Unit, denominator and methodology where applicable.
- Transformation/version and relevant license/terms.
- Missingness/suppression and coverage indicators.

## Comparability

- Do not compare different geographic levels as if equivalent.
- Do not combine incompatible periods without a documented method.
- Do not interpret absent observations as zero.
- Preserve suppressed, unavailable, not-applicable and true-zero states separately.
- Display confidence/quality warnings based on documented rules, not invented model confidence.
- Track boundary vintage and crosswalk methodology when geographies change.

## Domain-specific safeguards

Crime: disclose reporting coverage, participating agencies, period and geography; never equate missing reporting with zero crime.
Demographics: aggregate descriptive context only; protected traits must not be used as safety or suitability proxies.
Employment: distinguish occupational employment/wages, industry employment, unemployment and actual job postings. Do not imply a job is available to a particular user.
Climate: distinguish normals, historical observations, forecasts and active alerts.
