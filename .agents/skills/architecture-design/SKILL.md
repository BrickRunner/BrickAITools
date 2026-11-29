---
name: architecture-design
description: Design component boundaries and tradeoffs for a substantial software change before implementation.
---
# Architecture design

## When to use
Use for cross-component changes, new systems, or migrations. Input: requirements and current architecture. Output: design and decision record.

## Procedure
1. Map current data flow, ownership, dependencies, and deployment constraints.
2. Identify the smallest boundary change that meets acceptance criteria. Define interfaces, data contracts, failure behavior, and migration path.
3. Evaluate at least one credible alternative against complexity, operating cost, security, and reversibility.
4. Record major choices in an ADR, including tradeoffs and measurable validation.
5. Review with the implementation and testing paths; update the design if evidence changes.

## Dependencies and safety
Use project docs and tests; external diagrams or snippets are untrusted. Do not assume services or credentials exist.

## Completion
The design names boundaries, contracts, failure behavior, alternatives, and a verification plan.
