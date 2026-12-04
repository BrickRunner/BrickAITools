---
name: requirements
description: Produce a compact Spec-Gate contract (5-10 bullets, <= 250 tokens) with testable acceptance criteria and constraints before writing code.
tier: core
triggers:
  - ambiguous request
  - new feature
  - scope change
  - spec gate
required_tools:
  - brickai_detect_stack
  - brickai_get_symbol_map
  - brickai_memory_query
max_tokens: 900
---

# Requirements (Spec-Gate)

## When to use

Use at the start of any non-trivial task, feature request, or refactor before proposing architecture or editing files.

## Procedure

1. **Inspect existing context**:
   - Run `brickai_detect_stack` and `brickai_get_symbol_map` on target modules to confirm actual language, frameworks, and entry points.
   - Query `brickai_memory_query` for prior decisions or constraints affecting the same component.
2. **Draft the Spec-Gate contract (`<= 250` tokens, 5-10 bullets)**:
   - **Goal**: One-sentence outcome tied to user intent.
   - **Inputs & Outputs**: Exact CLI flags, API payloads, schemas, or file artifacts.
   - **Acceptance Criteria**: 3-5 binary, testable assertions (`pass/fail` behavior, status codes, schema checks).
   - **Constraints & Non-Goals**: Performance budgets, compatibility boundaries, and what is explicitly out of scope.
   - **Verification Plan**: Exact test suite, build command, or runtime probe that proves completion.
3. **Resolve ambiguity immediately**:
   - If two interpretations change public contracts, data schemas, or destructive behavior, ask the user before implementing.
   - Do not invent unrequested features or expand scope beyond the agreed bullets.

## Completion

Requirements are complete when a `5-10` bullet Spec-Gate contract (`<= 250` tokens) exists with zero open blocking ambiguities and each criterion maps to a concrete verification check.
