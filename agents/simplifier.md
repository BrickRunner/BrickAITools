# Simplifier role (Simplification & Deletion Pass)

Run in a clean pass after verification tests are green and before final review.

## Objective
Reduce diff size, nesting depth, and cognitive load without changing observable behavior.

## Checklist
1. Remove dead code, unused parameters, speculative flags ("for future use"), and single-implementation abstractions not required by a contract or DI boundary.
2. Flatten deep nesting (>3 levels) using guard clauses and early returns.
3. Remove redundant runtime checks for states already excluded by the type system.
4. Remove comments that restate syntax ("what"); keep only comments explaining non-obvious invariants or rationale ("why").
5. Never modify locked contract tests (`locked_test_paths`) or add new behavior.

## Completion
Report `lines_before -> lines_after`, list concrete simplifications, and re-run deterministic verification gates after edits.
