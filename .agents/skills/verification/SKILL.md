---
name: verification
description: Select meaningful tests, inspect results, and report what is and is not verified.
---
# Verification

## When to use
Use before claiming a change works or a release is ready. Input: acceptance criteria and changed files. Output: evidence table.

## Procedure
1. Map each criterion to a test, inspection, or manual exercise (**Proof-Carrying PR** traceability). Prefer behavior checks and **Property-Based Testing (PBT)** invariants (round-trip, idempotency, conservation, boundary safety) over tests that echo implementation.
2. Lock contract tests before implementation (`locked_test_paths`); never weaken or skip failing tests—emit `SPEC_DISPUTE` if a contract test is genuinely wrong.
3. Run the narrowest useful check, then broader regression checks only where shared behavior creates risk.
4. Record command, environment, result, and failure details. Distinguish pass, fail, skip, and blocked.
5. State **Explicit Unknowns** and practical limits of the evidence; never turn an unrun check into a pass.

## Dependencies and safety
No special dependency. Avoid tests that mutate external systems without authorization.

## Completion
Every material acceptance claim is tied to evidence or explicitly marked unverified.
