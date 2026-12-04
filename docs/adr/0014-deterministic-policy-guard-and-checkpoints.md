# ADR-0014: Deterministic Policy Guard and Checkpoints

- **Status:** Accepted
- **Date:** 2026-12-04
- **Version:** v2.0.0

## Context

Running autonomous agent workflows and tool calls across diverse environments creates risks of unauthorized file modifications, accidental secret leakage, SSRF attacks, and loss of state during multi-agent handoffs.

## Decision

Enforce strict runtime sandbox modes (`read-only`, `workspace-write`, `gated-network`) alongside comprehensive secret redaction and validation guards (`policy_guard.py`) covering path traversal, command injection, and SSRF. Additionally, implement structured cross-agent JSON handoff checkpoints (`checkpoint.py`) to persist and verify state between agent steps.

## Consequences

- **Positive:** Provides robust security boundaries and verifiable execution state, preventing malicious or accidental out-of-bounds actions by agents.
- **Negative / Trade-offs:** Strict guardrails can occasionally block legitimate edge-case operations, requiring explicit policy adjustments or whitelisting.
- **Verification:** Security test suite validating policy guard enforcement against path traversal, command injection, and secret exfiltration, alongside checkpoint round-trip integrity tests.
