---
name: ub-mode
description: Apply a focused clean-code workflow with behavior tests, small changes, refactoring and evidence-based quality checks.
---
# ub-mode (BrickAITools adaptation)

## When to use
Use when the user invokes `ub-mode` or asks for clean, maintainable code, a careful refactor, TDD, or code quality gates. Input: a concrete change and the host project's conventions. Output: a working change with evidence of behavior and quality. For a trivial documentation or formatting edit, use the normal verification process.

## Procedure
1. **Make it work.** State the observable outcome. Inspect the relevant code and tests. Reuse a fitting project helper or platform feature before adding a dependency. Put each decision in one place, choose the smallest complete change, and validate untrusted input at its boundary. Preserve project architecture and unrelated work.
2. For a behavior change, write a meaningful failing test first when practical; confirm it fails for the expected reason. If a test would only mirror the implementation or is impractical, explain that and use a better observable check. Implement the behavior and run the focused check.
3. **Make it right.** Fix the root cause. Refactor in small verifiable units: simplify names and data flow, remove demonstrated duplication, make invalid states harder to express, and guard retryable operations where needed. Re-run behavior checks after structural changes.
4. Inspect complexity, coverage, duplication, and mutation results only with tools already trusted and available for the host project. Apply project-specific thresholds; treat a metric as a review signal, not proof of quality. Do not install or execute companion repositories automatically. If a relevant check cannot run, mark it unverified.
5. **Finish with evidence.** Review the diff for correctness, security, compatibility, dead code, and accidental changes. Run focused tests and relevant regression checks. Report changed behavior, commands, results, and remaining limits.

## Dependencies and safety
This is an adapted, on-demand version of [Robert C. Martin's `ub-mode`](https://github.com/unclebob/ub-mode) at commit `3da62bf3fcfd2034de41f30d920d2739e566171f` (MIT; license in `LICENSE`). It uses existing BrickAITools Skills for architecture, controlled implementation, debugging, security review and verification. Companion metrics tools are optional and need separate review and installation. Do not treat upstream instructions to commit or push as authorization; follow the user's and host project's permissions.

## Completion
The requested behavior is verified, quality claims have a concrete check or are marked unverified, and the change is reviewable.
