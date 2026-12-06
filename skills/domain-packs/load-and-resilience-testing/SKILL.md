---
name: load-and-resilience-testing
description: Validate service throughput, p95/p99 latency budgets, API contracts, and timeout/retry/circuit-breaker resilience using k6, locust, and pytest-benchmark.
tier: domain-pack
pack: load-and-resilience-testing
triggers:
  - k6
  - locust
  - load test
  - stress test
  - latency
  - p95
  - p99
  - circuit breaker
  - resilience
required_tools:
  - brickai_detect_stack
  - brickai_patch
  - brickai_verify_claim
max_tokens: 900
---

# Load & Resilience Testing

## When to use

Use when benchmarking API/worker throughput, enforcing p95/p99 latency budgets, testing timeout/retry/circuit-breaker behavior under fault injection, or gating performance regressions.

## Procedure

1. **Define realistic load profiles and SLO budgets**:
   - Model steady-state, ramp-up, spike, and soak scenarios with `k6` or `locust` (or microbenchmarks with `pytest-benchmark`) using realistic payload sizes and auth headers.
   - Set explicit pass/fail thresholds: error rate (`< 0.1%` or agreed SLO), `p95`/`p99` latency budgets, and connection/memory stability without leaks.
2. **Test timeouts, retries, and circuit breakers**:
   - Inject downstream slowness, `5xx` bursts, and connection resets against staging or local harnesses.
   - Verify bounded timeouts, exponential backoff with jitter (only on idempotent operations), circuit-breaker open/half-open transitions, and graceful degradation/fallback responses.
3. **Gate API contracts and regressions**:
   - Run contract and schema checks alongside load scripts so fast failures don't mask malformed responses.
   - Record baseline metrics (RPS, `p50`/`p95`/`p99`, error rate) and compare subsequent runs against pinned regression thresholds.

## Completion

Load and resilience testing is complete when `k6`/`locust`/`pytest-benchmark` runs meet `p95`/`p99` and error-rate budgets, fault-injection checks confirm bounded recovery, and results are recorded.
