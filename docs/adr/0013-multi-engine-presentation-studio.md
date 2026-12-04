# ADR-0013: Multi-Engine Presentation Studio

- **Status:** Accepted
- **Date:** 2026-12-04
- **Version:** v2.0.0

## Context

Automated presentation generation frequently produces text-heavy, monotonous slides ("word soup") with poor visual hierarchy and unpredictable text clipping across export formats.

## Decision

Implement a config-driven presentation pipeline via `deck.manifest.json` processed through `deck_builder.py`, supporting multiple rendering engines (Slidev, Reveal.js, and Marp for `.pptx`/PDF/HTML export). The builder incorporates automated Anti-Word-Soup density checks, dynamic layout alternation across slides, and DOM overflow gates to ensure clean typography and proper spacing.

## Consequences

- **Positive:** Enables flexible, professional multi-format presentation generation from a single declarative manifest with built-in quality enforcement.
- **Negative / Trade-offs:** Managing multiple presentation engines requires coordinating distinct tooling and export dependencies.
- **Verification:** Automated tests validating manifest parsing, density check enforcement, layout variation rules, and successful export across Slidev, Reveal.js, and Marp targets.
