---
name: backend-distributed
description: Design and implement resilient backend services with OpenAPI/Pydantic scaffolds, REST/gRPC/GraphQL contracts, idempotency, outbox messaging, zero-downtime migrations, and EXPLAIN ANALYZE verification.
tier: domain-pack
pack: backend-distributed
triggers:
  - fastapi
  - rest api
  - grpc
  - graphql
  - migration
  - distributed system
required_tools:
  - brickai_scaffold
  - brickai_patch
  - brickai_search_official_docs
  - brickai_audit_security
max_tokens: 900
---

# Backend & Distributed Systems

## When to use

Use when building or modifying backend APIs (REST, gRPC, GraphQL), event-driven workers, database schemas, or distributed state transitions.

## Procedure

1. **Scaffold contracts and typed boundaries**:
   - Use `brickai_scaffold` (e.g., `fastapi-service`) for standardized service structure, health checks, and config loading.
   - Define strict OpenAPI, Protobuf, or GraphQL schemas alongside Pydantic/typed models; return structured error envelopes (`code`, `message`, `request_id`).
   - Enforce authz, rate limits, and input bounds at every operation boundary.
2. **Guarantee delivery and concurrency safety**:
   - Require `Idempotency-Key` support on non-idempotent mutations (`POST`, payments, state transitions) backed by unique constraints.
   - Use the transactional outbox pattern (DB write + outbox row in one atomic transaction) for reliable async event publishing with dead-letter handling.
   - Set explicit timeouts, bounded retries with jitter, and circuit breakers on all downstream calls.
3. **Ship zero-downtime migrations and tuned queries**:
   - Follow expand-and-contract migrations (add nullable/default column -> dual-write/backfill -> switch reads -> drop legacy column later); avoid long table locks.
   - Inspect hot queries with `EXPLAIN ANALYZE`, eliminate N+1 loops via batching/joins, and verify index selectivity before merging.

## Completion

Backend work is complete when contract tests, idempotency/failure-path tests, `EXPLAIN ANALYZE` checks on hot paths, and `brickai audit` all pass.
