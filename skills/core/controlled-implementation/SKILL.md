---
name: controlled-implementation
description: Execute scoped code changes per ADR-0015 using brickai_scaffold, surgical brickai_patch edits, and brickai autofix validation.
tier: core
triggers:
  - implement
  - refactor
  - scaffold
  - patch
  - edit code
required_tools:
  - brickai_get_symbol_map
  - brickai_scaffold
  - brickai_patch
  - brickai_checkpoint
max_tokens: 900
---

# Controlled Implementation

## When to use

Use whenever creating or modifying source files after requirements and design boundaries are clear. Follow ADR-0015 deterministic tooling discipline.

## Procedure

1. **Orient with token-budgeted context**:
   - Call `brickai_get_symbol_map` to locate exact definitions and call sites before reading full files.
   - Checkpoint cleanly with `brickai_checkpoint` before risky multi-file edits.
2. **Generate deterministic structure first (`brickai_scaffold`)**:
   - When adding a new service, CI workflow, scene, or deck starter, invoke `brickai_scaffold` (or `brickai scaffold`) from `templates/scaffolds/` rather than hand-typing boilerplate.
3. **Apply surgical edits (`brickai_patch`)**:
   - Use `brickai_patch` (or `brickai patch`) for targeted search-and-replace or AST-aware modifications instead of full-file rewrites.
   - Keep functions small, preserve unrelated comments/docstrings, and avoid duplicating logic across modules.
   - Respect `brickai/core/policy_guard.py` boundaries: never write outside workspace scope or touch forbidden credential/system paths.
4. **Format and syntax-check immediately (`brickai autofix`)**:
   - Run `brickai autofix` (or `ruff` / language formatter + syntax check) after each cohesive edit batch.
   - Run targeted unit tests incrementally before moving to the next component.

## Completion

Implementation is complete when all scoped changes are applied via `brickai_scaffold`/`brickai_patch`, `brickai autofix` passes with zero syntax/lint errors, and the diff stays strictly within the Spec-Gate contract.
