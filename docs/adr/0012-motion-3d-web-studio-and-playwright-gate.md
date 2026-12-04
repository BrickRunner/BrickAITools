# ADR-0012: Motion 3D Web Studio and Playwright Gate

- **Status:** Accepted
- **Date:** 2026-12-04
- **Version:** v2.0.0

## Context

Generating rich 3D and animated web interfaces often results in inconsistent aesthetic quality, broken WebGL contexts, hydration errors, and uncontrolled layout overflows when handled purely through unstructured LLM code generation.

## Decision

Adopt a config-driven architecture centered on `site.manifest.json` processed by `web_builder.py`. The builder integrates modern UI component libraries and animation frameworks (Magic UI, React Bits, Motion Primitives, React Three Fiber/Drei, GSAP, Lenis) across 4 curated design presets. All generated outputs must pass a strict automated Playwright verification gate (`web_auditor.py`) enforcing visual correctness, WebGL initialization, and zero layout overflow within a bounded retry loop (`max_iterations=3`).

## Consequences

- **Positive:** Guarantees high-fidelity, polished, and responsive web applications with automated self-healing against visual and layout regressions.
- **Negative / Trade-offs:** Strict Playwright auditing adds build-time overhead and requires headless browser availability in the execution environment.
- **Verification:** Integration test pipeline rendering sample `site.manifest.json` configs, executing `web_builder.py`, and verifying that `web_auditor.py` successfully catches and remediates overflow/WebGL faults within the iteration bound.
