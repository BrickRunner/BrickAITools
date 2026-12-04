---
name: verification
description: Validate changes with evidence-backed test, build, schema, and runtime checks and report exact scope and limits.
tier: core
triggers:
  - verify
  - test
  - validate
  - check
  - before completion
required_tools:
  - brickai_verify_claim
  - brickai_verify_web_ui
  - brickai_audit_security
max_tokens: 900
---

# Verification

## When to use

Use before declaring any task done, after refactoring, or before summarizing results to the user or parent agent.

## Procedure

1. **Select representative checks**:
   - Run the narrowest fast checks first (syntax, schema validation, unit tests), then integration, build, or UI/runtime verification.
   - For web outputs, run `brickai_verify_web_ui` (`brickai web-verify`); for factual/doc claims, run `brickai_verify_claim`.
2. **Run fresh checks after the final edit**:
   - Never rely on pre-edit test runs or memory of earlier passes.
   - Re-run `brickai autofix` and `brickai_audit_security` (`brickai audit`) if any code or config changed after the last check.
3. **Inspect raw output and edge cases**:
   - Verify exit codes, assertion counts, zero skipped/relaxed assertions, and runtime behavior under realistic inputs.
   - Invoke relevant specialist reviewers (`reviewer`, `performance-reviewer`, `design-critic`, `security-reviewer`) for cross-cutting changes.
4. **Report honest evidence and limits**:
   - State exact commands run, observed counts/results, and any unverified paths (e.g., mocked dependencies, missing external services).

## Completion

Verification is complete only when all applicable post-edit checks pass and every claim in the final report maps directly to observed tool output.
