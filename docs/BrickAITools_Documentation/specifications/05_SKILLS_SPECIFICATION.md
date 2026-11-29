# Skills Specification

## Format
Use the Agent Skills format as the canonical baseline where supported. A Skill is a self-contained directory with a `SKILL.md` and optional references, scripts and assets.

## Design rules
- One primary capability per Skill.
- Compact metadata and description.
- Explicit use conditions.
- Actionable steps.
- Clear inputs and outputs.
- Targeted references rather than embedded encyclopedias.
- Explicit dependencies and safety constraints.
- Verifiable completion criteria.

## Suggested layout
```text
skill-id/
├── SKILL.md
├── references/
├── scripts/
└── assets/
```

## Required metadata
Unique ID/name, concise description, domain, tags, version, source/owner, license, compatibility, verification status and last-reviewed date.

## Quality review
Check scope clarity, usefulness, duplication, safety, source attribution, token footprint, examples and tests.

## Anti-patterns
Do not create giant general-purpose Skills, copy vendor docs wholesale, embed secrets, make unsupported claims, or load all references by default.
