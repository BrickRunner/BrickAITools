# ADR 0001: Filesystem core and JSON registry

Status: accepted. Date: 2026-11-28.

## Context
The toolkit must work offline with minimal setup and filter resources before reading their full instructions.

## Decision
Use Markdown for human-facing resources, a single JSON registry and JSON Schema for metadata, and a Python standard-library CLI for deterministic discovery and validation. Canonical Skills use Agent Skills-style `SKILL.md` frontmatter; richer metadata lives in the registry.

## Alternatives
YAML registries require a parser; a vector database or service adds setup and privacy cost; copied platform-specific Skills drift.

## Consequences
Search is lexical and may miss synonyms. Adapter files remain short. Token claims require separate measurement. Local policy remains authoritative over imported content.
