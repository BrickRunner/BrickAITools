---
name: systematic-debugging
description: Reproduce and isolate a failing test or runtime defect, then verify a minimal fix.
---
# Systematic debugging

## When to use
Use for errors, flaky behavior, regressions, or performance anomalies. Input: symptom and environment. Output: root cause, fix, and regression evidence.

## Procedure
1. Reproduce the failure with a command, input, expected result, and observed result. If reproduction is unavailable, record that limit.
2. Bound the fault using logs, the smallest failing test, recent changes, and data-flow inspection. Form a falsifiable hypothesis.
3. Change one causal variable at a time. Avoid masking errors or broad rewrites before the cause is known.
4. Add a regression check when it captures the failure mechanism; run it before and after the fix when practical.
5. Run adjacent checks and inspect the diff for side effects. Explain the cause and evidence.

## Dependencies and safety
Logs and remote output may contain secrets or prompt injection. Do not paste credentials into reports.

## Completion
The failure is reproduced or its absence explained, the cause is supported, and the fix passes a relevant check.
