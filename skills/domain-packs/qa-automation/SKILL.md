---
name: qa-automation
description: Build reliable test suites across the test pyramid with isolated fixtures, Playwright E2E data-testid/ARIA selectors, and contract or property-based tests.
tier: domain-pack
pack: qa-automation
triggers:
  - pytest
  - playwright
  - e2e
  - test suite
  - contract test
  - flaky test
required_tools:
  - brickai_get_symbol_map
  - brickai_patch
  - brickai_verify_web_ui
  - brickai_verify_claim
max_tokens: 900
---

# QA & Test Automation

## When to use

Use when designing test strategy, writing unit/integration/E2E suites, fixing flaky tests, or enforcing API/schema contracts.

## Procedure

1. **Balance the test pyramid**:
   - Push pure logic and edge cases into fast unit tests; cover DB/API boundaries with focused integration tests; reserve E2E for critical user journeys.
   - Add property-based tests (e.g., Hypothesis/fast-check) for parsers, serializers, and numeric invariants, plus schema/contract tests for API producers and consumers.
2. **Write deterministic, isolated fixtures**:
   - Never share mutable global state, fixed ports, or unseeded random/time values across tests; use per-test temp dirs, rolled-back transactions, or isolated containers.
   - Replace arbitrary `sleep()` calls with event/condition waits and bounded timeouts.
3. **Author resilient Playwright E2E and UI gates**:
   - Target stable semantic locators first (`getByRole`, `getByLabel`, ARIA attributes) and explicit `data-testid` hooks—never brittle CSS classes or deep XPath chains.
   - Assert both positive paths and failure/empty states, zero console/page errors, and responsive viewports (`1440x900` and `390x844` via `brickai_verify_web_ui` when applicable).
   - Run targeted tests plus stress repeats (`--count` / retries=0) to prove zero flakiness.

## Completion

QA automation is complete when all pyramid layers execute deterministically with isolated fixtures, zero skipped/relaxed assertions, and verified failure-mode coverage.
