# Repository Structure Specification

Use the tree in `MASTER_ASSIGNMENT.md` as the baseline.

## Directory contracts

- `bootstrap/`: shortest path from project discovery to toolkit use.
- `core/`: canonical task and context operating rules.
- `.agents/skills/`: canonical Agent Skills-compatible resources.
- `domains/`: domain-specific capabilities and procedures.
- `knowledge/`: reusable technical references and explanations.
- `tools/`: integration catalog, not credentials or installed binaries.
- `workflows/`: repeatable end-to-end procedures.
- `agents/`: role definitions and review checklists.
- `adapters/`: platform-specific instructions and compatibility notes.
- `standards/`: reusable engineering standards.
- `policies/`: trusted global policies.
- `templates/`: ADR, plans, reports and task templates.
- `manifests/`: machine-readable resource registries.
- `schemas/`: validation schemas.
- `evaluation/`: benchmark definitions and measurement harness.
- `tests/`: structural and content validation.
- `docs/`: user and maintainer documentation.

## Naming
Use lowercase kebab-case for directories and resource IDs. Use descriptive uppercase filenames for top-level specifications and reports. Avoid opaque abbreviations except established terms.

## Growth policy
Do not create empty directories merely to imply support. Add a domain when it has a defined owner/maintainer, scope, at least one meaningful resource and a validation path.
