---
name: architecture-design
description: Define component boundaries, data ownership, failure modes, ADRs, and deterministic scaffolds before multi-file implementation.
tier: core
triggers:
  - architecture
  - design
  - component boundary
  - adr
  - multi-file change
required_tools:
  - brickai_get_symbol_map
  - brickai_scaffold
  - brickai_search_official_docs
  - brickai_memory_record
max_tokens: 900
---

# Architecture Design

## When to use

Use after the Spec-Gate contract is set whenever a change spans multiple modules, introduces new APIs/schemas, alters persistence, or changes system boundaries.

## Procedure

1. **Map current boundaries**:
   - Inspect symbol ownership and imports with `brickai_get_symbol_map` before introducing new modules.
   - Verify external library or protocol contracts via `brickai_search_official_docs` instead of relying on memory.
2. **Design explicit interfaces and failure modes**:
   - Define single-owner data structures, schema contracts (`schemas/*.json` or Pydantic/TypeScript types), and error propagation paths.
   - Specify timeouts, idempotency, retries, and rollback behavior at trust and I/O boundaries.
   - Prefer deterministic project templates (`brickai_scaffold` / `templates/scaffolds/`) over ad-hoc boilerplate.
3. **Record architectural decisions**:
   - For durable trade-offs or cross-cutting conventions, write a concise ADR in `docs/adr/` (Context, Decision, Consequences, Verification).
   - Store reusable architectural invariants via `brickai_memory_record` and save checkpoints with `brickai_checkpoint` for multi-stage rollouts.
4. **Independent critique**:
   - Run an `architecture-reviewer` pass to challenge one key assumption and verify failure and migration paths.

## Completion

Design is complete when component boundaries, contracts, failure modes, and scaffold targets are documented and reviewed against every Spec-Gate acceptance criterion.
