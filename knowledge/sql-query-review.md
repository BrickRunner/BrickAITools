# SQL query review

Type: procedure. Scope: relational databases; engine-specific syntax must be verified. Project-authored, MIT; reviewed 2026-11-28; verification: reviewed, not benchmarked against a production database.

Capture query, schema, indexes, cardinalities, and a representative execution plan. First establish correctness and output semantics. Look for full scans, row-estimate errors, excessive sorts, nested-loop blowups, and repeated subqueries. Change one factor, compare plans and measured latency on representative data, and verify the result set is unchanged. Plans are estimates; use actual execution measurements where available. No universal index rule applies across engines. Source: original project guidance, informed by [PostgreSQL EXPLAIN documentation](https://www.postgresql.org/docs/current/using-explain.html); applicable PostgreSQL documentation accessed 2026-11-28, with engine-specific details requiring fresh verification.
