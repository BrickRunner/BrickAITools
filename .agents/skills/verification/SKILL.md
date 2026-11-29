---
name: verification
description: Select meaningful tests, inspect results, and report what is and is not verified.
---
# Verification

## When to use
Use before claiming a change works or a release is ready. Input: acceptance criteria and changed files. Output: evidence table.

## Procedure
1. Map each criterion to a test, inspection, or manual exercise. Prefer behavior checks over tests that echo implementation.
2. Run the narrowest useful check, then broader regression checks only where shared behavior creates risk.
3. Record command, environment, result, and failure details. Distinguish pass, fail, skip, and blocked.
4. Review edge cases, compatibility, security, and documentation claims.
5. State the practical limits of the evidence; never turn an unrun check into a pass.

## Dependencies and safety
No special dependency. Avoid tests that mutate external systems without authorization.

## Completion
Every material acceptance claim is tied to evidence or explicitly marked unverified.
