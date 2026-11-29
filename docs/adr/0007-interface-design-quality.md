# ADR 0007: Selective interface-design workflow and source gates

Date: 2026-11-29. Status: implemented for local selection and source catalog; generated-design quality remains unmeasured.

## Context

BrickAITools had `domains/design-ux/usability-review.md` for a narrow interactive-flow audit and an optional Playwright MCP pilot. It had no design brief, visual-direction or rendered-review procedure for building a web or mobile interface. The earlier default-router experiment increased input tokens, so a large design Skill must not be injected into every coding task.

## Decision

Add one project-authored `interface-design` Skill with a small on-demand source guide, plus a project-authored standards summary. The Skill asks an agent to inspect the host product, choose a task-specific visual direction, establish/reuse tokens, implement real content and states, then review screenshots and behavior. The five source catalogs are separated by purpose: UI Craft for a static check, Hallmark for new-page art direction, SmoothUI for a fitting React component, Bencho's MIT free repository for a microinteraction, and Hero Guide for inspiration only. The latter four are catalog-only; Hero Guide's reuse rights are unverified and fail admission. `core/context.py` now applies the same admission gate as `core/task_router.py` for implicit selection; an exact ID remains available for manual review.

Existing `usability-review` and `design-cad` routes remain specialized. Browser tools and external code are not auto-installed, auto-connected or made mandatory. A full UI Craft or Hallmark Skill copy would duplicate the project workflow and enlarge context. Hallmark's optional Together AI path and separately licensed photographs are outside the free core. Bencho Pro and its MCP are paid and excluded. Originkit's permanent free tier is limited and its code reuse terms need exact-item review, so it was not added.

## Optional UI Craft pilot

`ui-craft-detect@0.13.0` was downloaded with `npm pack --ignore-scripts` into `/tmp`; the tarball SHA-256, package metadata and scan CLI were inspected. It declares MIT, Node >=18 and no runtime dependencies. The unmodified package ran against three controlled local cases: a CSS file with `transition: all` and a purple/blue gradient returned code 1 with two expected findings; a simple tokenized CSS file returned 0 with complete coverage; an absent path returned 2. No hooks, installer, network URL scan or `--fix` ran. The package also contains file-mutating subcommands, so any future integration must keep an explicit read-only command boundary. Its heuristics can flag legitimate brand choices and cannot prove visual quality or WCAG conformance.

## Acceptance and limits

Structural validation, route tests, host-entry generation and the regression suite are required. Codex prompt-input visibility is a discovery check, not task execution. The design workflow is currently strongest for digital product interfaces; CAD retains its own guide, and other visual deliverables need domain-specific evaluation. A same-model paired design benchmark with rendered screenshots, independent human review, accessibility checks and real token telemetry is required before claiming reduced slop or enabling more default context.
