---
name: product-docs
description: Author crisp RFCs, ADRs, synchronized OpenAPI/AsyncAPI specs, release changelogs, and measurable product experiments grounded in verified behavior.
tier: domain-pack
pack: product-docs
triggers:
  - rfc
  - adr
  - changelog
  - openapi
  - asyncapi
  - experiment
  - docs
required_tools:
  - brickai_get_symbol_map
  - brickai_verify_claim
  - brickai_patch
  - brickai_memory_query
max_tokens: 900
---

# Product & Technical Documentation

## When to use

Use when proposing features via RFCs, recording ADRs, synchronizing API specs with code, writing release changelogs, or designing product experiments.

## Procedure

1. **Ground every artifact in verified system state**:
   - Inspect actual endpoints, schemas, CLI flags, and tests via `brickai_get_symbol_map` and `brickai_verify_claim` before documenting behavior.
   - Never document planned flags or unverified commands as shipped.
2. **Author structured decision & spec documents**:
   - **RFCs**: State problem, success metrics, non-goals, proposed design, alternatives considered, rollout/rollback, and open questions.
   - **ADRs (`docs/adr/`)**: Record Context, Decision, Consequences, and Verification criteria concisely.
   - **OpenAPI / AsyncAPI Sync**: Diff spec paths, payloads, status codes, and event schemas directly against route handlers and validators so code and spec cannot drift.
3. **Publish actionable changelogs & experiments**:
   - Group changelogs by Breaking Changes, Added, Fixed, and Security with exact migration steps.
   - Define product experiments with hypothesis, primary/guardrail metrics, sample-size/duration bounds, and rollback trigger.

## Completion

Documentation is complete when specs validate cleanly against code, every command/path is verified, and decision or experiment criteria are unambiguous.
