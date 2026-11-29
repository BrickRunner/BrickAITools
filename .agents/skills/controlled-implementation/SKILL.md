---
name: controlled-implementation
description: Implement a scoped code change incrementally with behavior checks and a reviewable diff.
---
# Controlled implementation

## When to use
Use after requirements are clear and a project change is needed. Input: acceptance criteria and existing code. Output: working code and tests.

## Procedure
1. Inspect the relevant files, conventions, and current tests. Preserve unrelated work.
2. Before adding code or a dependency, check for a fitting project helper or pattern, then the standard library and installed dependencies. For behavior changes, write a meaningful failing check first when practical. Make the smallest complete change; update callers, schemas, and docs affected by the new behavior. Once it works, simplify the changed code and remove demonstrated duplication without changing behavior. For a focused clean-code review, load `../ub-mode/SKILL.md` on demand.
3. Test the changed behavior and meaningful edge cases. Investigate failures before broadening scope.
4. Review the diff for unintended changes, secret exposure, compatibility, and dead code.
5. Report what changed and the exact checks run, including any unverified environment.

## Dependencies and safety
Use only tools already available or approved. Review commands before execution and follow `../../../policies/TOOL_PERMISSION_POLICY.md`.

## Completion
Acceptance criteria pass, the diff is focused, and remaining limits are explicit.
