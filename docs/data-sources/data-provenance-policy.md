# Data provenance policy

Every displayed factual metric must be traceable to a source record or reproducible transformation.

## Provenance chain

Provider -> dataset/API response -> ingestion record -> normalized observation -> transformation -> metric -> agent finding -> user-facing explanation.

Retain identifiers and version information at each step. A narrative statement must not lose the evidence references supporting it.

## Source records

Store source name, dataset/table, endpoint, retrieval time, source period, geography, license/terms reference, response checksum where appropriate, transformation version and quality notes.

## Refresh and correction

Define refresh schedules by source. Record failed refreshes and stale-data status. Do not silently overwrite historical observations; preserve snapshots or versioned records where licensing and storage constraints permit.

## Attribution

Display provider attribution and links/metadata required by source terms. Review API terms, rate limits, privacy requirements and redistribution restrictions before integrating a source.
