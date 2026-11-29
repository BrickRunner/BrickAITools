---
name: sql-optimization
description: Diagnose a slow relational query with representative plans and measurements while preserving result semantics.
---
# SQL optimization

## When to use
Use when a concrete query is slow and the database engine and schema are known. Input: query, representative data, schema/indexes, performance target. Output: measured change and equivalence evidence.

## Procedure
1. Capture the exact query and parameters, engine/version, row counts, existing indexes, current latency distribution, and a representative execution plan. Mask sensitive values in evidence.
2. Verify what the result must mean: filters, null handling, ordering, pagination, grouping, and transaction visibility. Save a baseline result or checksum on controlled data.
3. Identify the dominant cost from actual row counts and plan operators. Test one plausible improvement at a time: predicate shape, join order, index, aggregation, or data layout. Do not create indexes by habit.
4. Compare the new plan and measured latency on similar data and concurrency. Account for index write/storage cost and plan changes under different parameter values.
5. Re-run result equivalence and regression checks; record before/after plan, timing method, and rollback path.

## Dependencies and safety
Use the [SQL query review](../../../knowledge/sql-query-review.md) for plan interpretation. Database access is optional; without it, report a proposed optimization as unverified. Avoid `EXPLAIN ANALYZE` on costly production writes or schema changes without appropriate authorization.

## Completion
Measured performance improves under representative conditions, results remain equivalent, and operational tradeoffs are recorded.
