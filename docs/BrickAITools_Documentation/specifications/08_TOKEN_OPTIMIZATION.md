# Token Optimization Specification

## Goal
Maximize useful task performance per token while preserving correctness, safety and completeness.

## Context levels
- L0: bootstrap (target 300–700 tokens).
- L1: relevant resource index (filtered, compact).
- L2: Skill descriptions (shortlist).
- L3: full selected Skill instructions.
- L4: targeted reference sections.
- L5: supporting examples/assets only when needed.

## Required mechanisms
1. Compact root entry point.
2. Filterable registries.
3. Short Skill descriptions.
4. References split by topic.
5. Shared canonical policies.
6. Duplicate detection.
7. Task summaries/checkpoints.
8. Targeted file inspection.
9. Output proportionality guidance.
10. Optional token measurement scripts.

## Measurement
Use an actual tokenizer when available and record tokenizer/model. If unavailable, label estimates and methodology. Compare baseline and toolkit on identical tasks and model settings.

## Metrics
Input tokens, output tokens, bootstrap tokens, discovery tokens, files read, repeated content, task quality, test pass rate and completion time.

## Acceptance
Demonstrate measurable savings on a defined benchmark without reducing task quality. A 30% reduction is a target for selected tasks, not a guaranteed universal result.

## Safety exception
Never omit required security constraints, user requirements, critical context or verification evidence merely to reduce tokens.
