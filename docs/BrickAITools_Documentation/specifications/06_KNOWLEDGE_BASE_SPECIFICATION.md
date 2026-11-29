# Knowledge Base Specification

## Purpose
Provide locally available, structured, source-attributed technical knowledge that Skills and workflows can selectively retrieve.

## Resource types
- `official-summary`
- `concept-guide`
- `pattern`
- `procedure`
- `reference`
- `example`
- `checklist`
- `research-note`
- `experimental-hypothesis`

## Required metadata
ID, title, domain, type, description, source URL or provenance, license, applicable product/version, created/updated dates, last reviewed date, verification state and related resources.

## Trust labels
- `verified`: validated against authoritative source or reproducible test.
- `reviewed`: technically reviewed but not fully reproduced.
- `experimental`: exploratory and not a normative source.
- `deprecated`: outdated; retained only where migration context is useful.
- `unverified`: provenance or correctness not yet checked.

## Content rules
Do not copy entire copyrighted documentation. Prefer original concise explanations, limited quotations where permitted, links to official sources and examples created by the project. Respect licenses and attribution requirements.

## Offline-first
Essential summaries and core procedures must be local. External links supplement local knowledge; they must not be the only source for critical bootstrap behavior.

## Freshness
Version-sensitive content must state the applicable version/date. Define review intervals by volatility and risk.
