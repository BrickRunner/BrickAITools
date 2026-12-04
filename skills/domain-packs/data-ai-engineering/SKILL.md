---
name: data-ai-engineering
description: Build reproducible ETL/ELT pipelines, tuned warehouse SQL, local RAG evaluation harnesses, and versioned prompts/datasets with provenance and injection guards.
tier: domain-pack
pack: data-ai-engineering
triggers:
  - etl
  - elt
  - sql
  - rag
  - evaluation
  - dataset
  - prompt
required_tools:
  - brickai_get_symbol_map
  - brickai_patch
  - brickai_verify_claim
  - brickai_memory_record
max_tokens: 900
---

# Data & AI Engineering

## When to use

Use when developing batch/streaming ETL/ELT jobs, optimizing analytical SQL, building local RAG/retrieval pipelines, or evaluating LLM prompts and datasets.

## Procedure

1. **Enforce idempotent ETL/ELT and data contracts**:
   - Design pipelines around partition-keyed `MERGE`/upsert or atomic partition replacement so re-runs produce identical outputs.
   - Validate schema, nullability, uniqueness, and freshness checks at ingestion and curated-layer boundaries; quarantine malformed records with lineage metadata.
2. **Optimize warehouse SQL without semantic drift**:
   - Capture baseline query output and execution plan (`EXPLAIN ANALYZE`) before tuning; prune partitions, push down predicates, and eliminate skewed joins/CTEs.
   - Verify row counts, aggregate totals, and edge-case nulls match the baseline identically.
3. **Evaluate RAG and version prompts/datasets**:
   - Enforce chunk provenance (`doc_id`, `span`, `hash`), explicit abstention when context is missing, and prompt-injection isolation for untrusted retrieved text.
   - Version prompts, chunking params, and golden eval datasets together; track retrieval recall@k, groundedness, and latency against pinned local benchmarks.

## Completion

Data/AI work is complete when pipeline re-runs are idempotent, SQL semantics are verified equal to baseline, and RAG/prompt metrics meet pinned eval thresholds.
