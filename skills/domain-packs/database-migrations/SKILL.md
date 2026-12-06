---
name: database-migrations
description: Ship zero-downtime expand/contract database migrations across Alembic, Prisma, and Drizzle with lock-timeout safety, foreign-key/index verification, and N+1 query prevention.
tier: domain-pack
pack: database-migrations
triggers:
  - alembic
  - prisma
  - drizzle
  - migration
  - schema
  - foreign key
  - index
  - n+1
required_tools:
  - brickai_get_symbol_map
  - brickai_patch
  - brickai_verify_claim
max_tokens: 900
---

# Database Migrations

## When to use

Use when authoring or reviewing relational schema changes, data backfills, Alembic/Prisma/Drizzle migrations, index additions, or ORM query patterns.

## Procedure

1. **Follow zero-downtime expand-and-contract**:
   - **Expand**: Add new columns/tables as nullable or with safe defaults; avoid `NOT NULL` without a default or column renames/drops while old code is still running.
   - **Backfill & dual-write**: Backfill existing rows in bounded batches with throttling so replication lag and I/O stay within budget.
   - **Contract**: Switch reads/writes to the new schema first, then drop legacy columns or constraints in a separate follow-up migration.
2. **Guard against table locks and slow DDL**:
   - Set explicit `lock_timeout` and `statement_timeout` in migration transactions so blocked DDL fails fast instead of queuing production traffic.
   - Create indexes concurrently where supported (e.g., `CREATE INDEX CONCURRENTLY` outside transactions in PostgreSQL) and validate `NOT VALID` constraints in a second step.
3. **Verify indexes, foreign keys, and query plans**:
   - Ensure foreign keys have supporting indexes on referencing columns and check `ON DELETE` behavior (`RESTRICT`, `CASCADE`, `SET NULL`).
   - Run `EXPLAIN ANALYZE` on modified queries and eliminate N+1 ORM loops with eager loading (`selectinload`/`joinedload` or batched `IN` queries).

## Completion

Migration work is complete when up/down or forward-fix paths are tested against representative data, lock-timeout guards are in place, and hot queries show expected index usage without N+1 regressions.
