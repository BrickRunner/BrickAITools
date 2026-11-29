# Testing Strategy

## Test layers
1. Unit tests for validators and helper scripts.
2. Schema tests for registries.
3. Structural tests for required paths and files.
4. Integration tests for discovery and cross-references.
5. Agent fixture tests for platform loading.
6. Domain benchmark tasks.
7. Token efficiency benchmarks.
8. Security checks.

## Benchmark task format
Every task includes scenario, input, environment, expected artifacts, acceptance criteria, scoring rubric, validation procedure and baseline.

## Reproducibility
Record model/provider/version, agent version, settings, commit hash, task version and measurement method. If any variable differs, label the comparison accordingly.

## Reporting
Report passed, failed, skipped and blocked tests separately. Include exact commands and logs or concise evidence.
