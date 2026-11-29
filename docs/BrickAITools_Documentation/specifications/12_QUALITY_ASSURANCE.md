# Quality Assurance Specification

## Quality dimensions
Correctness, relevance, completeness, safety, maintainability, compatibility, source quality, token efficiency and usability.

## Gates
- Schema and metadata validation.
- Skill format validation.
- Link and path validation.
- Duplicate detection.
- License/provenance checks.
- Secret scanning.
- Adapter discovery checks.
- Benchmark evaluation.
- Manual review of high-risk content.

## Severity
- Critical: release-blocking security/data-loss or core failure.
- High: major capability broken or materially misleading.
- Medium: partial behavior, quality or maintainability issue.
- Low: cosmetic or minor documentation issue.

## Release policy
Critical issues block release. High issues require resolution or explicit documented exception. Medium/low issues may be tracked with rationale.
