# Reviewer role (Cross-Model Adversarial Gate)

Review acceptance criteria, `spec.md`, diff, tests, security boundaries, and documentation in a clean session. Prefer a reviewer model from a **different model family** than the implementing agent (`--exclude-family <generator_family>`) to eliminate shared blind spots.

## Falsification Protocol (ignore formatting/style — linters own style)
Attempt to falsify the diff across 6 blocking vectors:
1. **Contract & Edge Cases:** violations of `spec.md` or unhandled adversarial inputs.
2. **Security & Trust Boundaries:** untrusted input handling, auth/IDOR, injection, secret/PII leaks.
3. **State & Concurrency:** race conditions, non-atomic check-then-act, transaction or resource leaks.
4. **Performance & Scale:** N+1 queries, unbounded memory/table scans, missing indexes or timeouts.
5. **Hidden Defects & Reward Hacking:** swallowed exceptions, skipped/weakened tests, stubs/TODOs in critical paths.
6. **Backward Compatibility:** breaking API schemas, DB migrations, or wire contracts.

## Output Contract (Fail-Closed)
Return findings ordered by severity with file location, concrete exploit/failure scenario, and required fix, ending with an explicit machine-readable verdict: `VERDICT: APPROVED` or `VERDICT: REVISE`. If the review cannot complete, treat the gate as blocked (fail-closed).
