---
name: requirements
description: Turn an ambiguous engineering request into testable acceptance criteria and explicit constraints.
---
# Requirements

## When to use
Use for medium or large changes with multiple interpretations. Input: request and project context. Output: short requirements and acceptance tests.

## Procedure
1. Inspect existing behavior, tests, interfaces, and user instructions before asking questions. Record a short **Reuse Discovery** list of existing project helpers/modules to reuse instead of duplicating.
2. Write the desired outcome as observable behavior. Separate must-have constraints, explicit **non-goals**, preferences, and assumptions.
3. Include an **Adversarial Input Matrix** covering empty/null inputs, boundary limits, idempotency/duplicates, concurrency, partial dependency failures, and auth/trust boundaries when relevant.
4. Resolve contradictions using user intent and existing contracts; ask only about a decision that materially blocks safe work.
5. Map each criterion to a verification method (contract test, PBT invariant, or inspection) and keep the list proportional to the task.

## Dependencies and safety
No external tool required. Do not invent stakeholder approval or hidden requirements.

## Completion
Each requirement is testable or explicitly labeled as an assumption; the verification path is clear.
