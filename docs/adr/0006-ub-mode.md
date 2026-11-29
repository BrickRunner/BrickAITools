# ADR 0006: Selective clean-code Skill from ub-mode

Date: 2026-11-29. Status: implemented for local resource selection; agent behavior and quality impact unmeasured.

## Evidence and overlap

Reviewed [`unclebob/ub-mode`](https://github.com/unclebob/ub-mode) at commit `3da62bf3fcfd2034de41f30d920d2739e566171f`: a 152-line `SKILL.md`, README and MIT license (Copyright 2026 Robert C. Martin). It has no executable component. Its work/right/practice phases emphasize TDD, domain boundaries, root causes, behavior tests, refactoring and quality measurements. BrickAITools already has `architecture-design`, `controlled-implementation`, `systematic-debugging`, `verification`, `security-review`, and `workflows/standard-task.md`; copying all instructions into every task would duplicate them and enlarge context.

## Decision

Add a concise, attributed `ub-mode` adaptation as one on-demand Skill in the existing registry. Its specific purpose is a clean-code sequence: observable outcome, meaningful failing test when practical, smallest behavior change, focused refactoring, trusted quality checks, diff review and evidence. The MIT text accompanies the Skill. The resource is discoverable through `core/task_router.py`, `core/context.py`, and generated host entries. Add one test-first/refactor step to the existing `controlled-implementation` Skill so ordinary coding tasks use the core practice without loading the full adaptation. No third-party code runs, no dependency is installed, and no upstream instruction grants permission to commit or push.

## Companion tools and limits

The upstream README recommends [Crapper](https://github.com/unclebob/crapper), [Dryer](https://github.com/unclebob/dryer), [Mutator](https://github.com/unclebob/mutator) and [UML Viewer](https://github.com/unclebob/uml-viewer). Crapper, Dryer and Mutator show 0BSD licenses in their official repositories; their launchers create a virtual environment and install dependencies on first run. Mutator also runs project tests and expects a sibling Crapper checkout. They are not bundled or run automatically. The upstream `CRAP < 10` and duplication `0.8` targets are guidance, not universal acceptance gates; Crapper's own README describes 5–30 as worth review, and Dryer defaults to 0.82. Tool setup, language support, thresholds, output reliability and execution permissions require a separate pilot before any automatic gate. UML Viewer is only a visualization option, with no need in the core workflow. Local Skill use costs no API fee, registration or bank card; agent inference and optional local computation still have their own resource costs.

## Validation

Registry schema validation, targeted resource routing and host-entry tests, and the full unit suite passed. `codex debug prompt-input` contained `ub-mode` in model-visible input, but did not execute a task. OpenCode's diagnostic output was truncated and could not establish new-Skill discovery; Claude and Gemini were not retested. These establish discoverability and structural compatibility, not that agents follow the Skill or write measurably better code. A paired same-model quality and token benchmark is needed before making it a default instruction. The generated host index adds one short description; the full Skill loads only when selected.
