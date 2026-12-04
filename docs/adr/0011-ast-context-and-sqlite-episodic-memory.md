# ADR-0011: AST Context and SQLite Episodic Memory

- **Status:** Accepted
- **Date:** 2026-12-04
- **Version:** v2.0.0

## Context

Managing codebase context and past interaction memory typically requires heavy external vector databases (e.g., Chroma, Qdrant, Milvus) and daemon services, which introduce complex infrastructure requirements, container dependencies, and deployment friction for lightweight local coding agents.

## Decision

Adopt Python's built-in `ast` module alongside optional `tree-sitter` symbol mapping in `brickai/core/context_ast.py` for deterministic, zero-dependency code structure analysis. For interaction history and project learnings, implement local SQLite with FTS5 full-text search in `brickai/core/memory.py` as a self-contained, embedded episodic memory store requiring no external server or vector database daemons.

## Consequences

- **Positive:** Achieves complete zero-infra portability, instantaneous startup, predictable disk footprint, and robust exact/fuzzy text matching combined with AST-level symbol hierarchy.
- **Negative / Trade-offs:** Pure keyword and AST token matching lacks deep semantic vector embeddings for conceptual similarity queries, though FTS5 ranking and AST hierarchy compensate effectively for coding tasks.
- **Verification:** Unit tests verifying AST symbol extraction accuracy across Python and multi-language files, SQLite FTS5 query latency and indexing performance under concurrent agent workloads.
