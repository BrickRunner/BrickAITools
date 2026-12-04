---
name: systematic-debugging
description: Diagnose defects via deterministic reproduction, root-cause isolation, surgical patching, and a permanent regression test.
tier: core
triggers:
  - bug
  - failing test
  - traceback
  - regression
  - unexpected behavior
required_tools:
  - brickai_get_symbol_map
  - brickai_patch
  - brickai_memory_query
  - brickai_memory_record
max_tokens: 900
---

# Systematic Debugging

## When to use

Use whenever tests fail, runtime errors occur, CI breaks, or observed behavior diverges from the specification.

## Procedure

1. **Reproduce deterministically first**:
   - Capture the exact failing command, input payload, environment state, and error output before editing any code.
   - If no automated test reproduces the defect, write a minimal failing test or script first.
2. **Isolate the root cause**:
   - Check `brickai_memory_query` for known recurring pitfalls in the affected subsystem.
   - Trace execution across boundaries using `brickai_get_symbol_map` and targeted log/state inspection; distinguish symptoms (downstream exceptions) from the triggering invariant violation.
   - Form one explicit hypothesis and verify it against observed state rather than guessing multiple edits.
3. **Apply a minimal surgical fix**:
   - Patch the root cause via `brickai_patch` without weakening assertions, skipping checks, or adding broad catch-all suppression.
   - Run `brickai autofix` on modified files.
4. **Lock in a regression test**:
   - Keep the failing-then-passing regression test covering the exact boundary condition.
   - Re-run the impacted suite and record non-obvious root causes via `brickai_memory_record`.

## Completion

Debugging is complete only when the original reproduction passes, the regression test is committed in the suite, and no unrelated tests regress.
