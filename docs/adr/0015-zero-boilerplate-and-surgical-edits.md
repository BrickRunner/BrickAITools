# ADR-0015: Zero-Boilerplate and Surgical Edits

- **Status:** Accepted
- **Date:** 2026-12-04
- **Version:** v2.0.0

## Context

LLMs tend to generate repetitive boilerplate code and perform large, destructive full-file rewrites that introduce regressions, merge conflicts, and loss of existing docstrings or comments.

## Decision

Explicitly ban LLM boilerplate generation and full-file rewrites exceeding 80 lines. Enforce deterministic code production via Deterministic CLI Scaffolding (`scaffolder.py`), Config-Driven Renderers, a Mandatory Spec-Gate, surgical `SEARCH/REPLACE` blocks and AST Codemods (`patcher.py`), Linter-First Auto-Fix (`autofix.py`), and an Architect+Editor Model Cascading strategy (`model_selection.py`).

## Consequences

- **Positive:** Dramatically reduces token waste, eliminates redundant code generation, preserves existing documentation and formatting, and ensures precise, verifiable code modifications.
- **Negative / Trade-offs:** Requires strict adherence to surgical patch formatting and robust linter integration.
- **Verification:** Automated tests enforcing the 80-line rewrite limit, verifying patch application correctness via `patcher.py`, and checking linter-first auto-fix execution prior to test validation.
