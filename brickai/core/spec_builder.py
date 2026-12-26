"""Spec-Driven Interview and CONTRACT.md / todo.md / Spec-Gate generator."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from brickai.core.checkpoint import save_checkpoint
from brickai.core.paths import repo_root, resolve_within_root

VALID_TIERS: tuple[str, ...] = ("low", "standard", "high")
TASK_ID_RE = re.compile(r"^[a-zA-Z0-9_-]+$")


def build_interview_questions(goal: str, *, tier: str = "standard") -> list[dict[str, str]]:
    """Return focused 1-question-at-a-time Spec Interview prompts calibrated by blast radius."""
    questions = [
        {
            "id": "non_goals",
            "question": f"For '{goal}', what is explicitly OUT of scope (non-goals) so the agent does not over-engineer?",
        },
        {
            "id": "reuse_modules",
            "question": "Which existing modules/helpers in this repository should be reused instead of writing new ones?",
        },
        {
            "id": "contracts",
            "question": "What are the exact inputs, outputs, error codes, and backward-compatibility constraints?",
        },
        {
            "id": "adversarial_cases",
            "question": "What adversarial inputs or failure modes must be handled (empty/null, limits, duplicates, timeouts, auth)?",
        },
    ]
    if tier == "high":
        questions.extend(
            [
                {
                    "id": "concurrency_invariants",
                    "question": "What concurrency/idempotency invariants or Property-Based Testing (PBT) properties must hold?",
                },
                {
                    "id": "rollback_plan",
                    "question": "How is this change safely rolled back (zero-downtime migration / feature flag)?",
                },
            ]
        )
    return questions


def _render_contract_md(
    task_id: str,
    goal: str,
    tier: str,
    *,
    non_goals: list[str],
    reuse_modules: list[str],
    acceptance_criteria: list[str],
    adversarial_cases: list[str],
    pbt_invariants: list[str],
    locked_test_paths: list[str],
) -> str:
    def _bullets(items: list[str], placeholder: str) -> str:
        return "\n".join(f"- {item}" for item in items) if items else f"- {placeholder}"

    adv_rows = (
        "\n".join(f"| Case {i} | {case} | Defined & tested |" for i, case in enumerate(adversarial_cases, 1))
        if adversarial_cases
        else "| Empty / Null | Empty or missing input | Explicit validation error (no crash) |\n"
        "| Boundary | Max size / negative / zero | Rejected or bounded cleanly |\n"
        "| Idempotency | Duplicate request | Safe repeat without side-effect duplication |"
    )

    return (
        f"# CONTRACT: {task_id}\n\n"
        f"**Blast Radius Tier:** `{tier}`\n\n"
        f"## 1. Goal (Observable Behavior)\n{goal}\n\n"
        f"## 2. Explicit Non-Goals\n{_bullets(non_goals, 'None specified — keep scope strictly minimal.')}\n\n"
        f"## 3. Reuse Discovery\n{_bullets(reuse_modules, 'Inspect symbol map before creating any new helper.')}\n\n"
        f"## 4. Acceptance Criteria\n{_bullets(acceptance_criteria, 'Observable behavior passes locked contract tests.')}\n\n"
        f"## 5. Adversarial Input Matrix\n"
        f"| Risk Class | Scenario | Expected Contract |\n"
        f"| :--- | :--- | :--- |\n"
        f"{adv_rows}\n\n"
        f"## 6. Property-Based Invariants\n{_bullets(pbt_invariants, 'Round-trip / idempotency / boundary safety where applicable.')}\n\n"
        f"## 7. Locked Contract Tests\n{_bullets(locked_test_paths, 'tests/contracts/ (to be locked before implementation)')}\n\n"
        f"## 8. Explicit Unknowns\n- Record any unverified environments, external APIs, or load limits here before PR sign-off.\n"
    )


def _render_todo_md(task_id: str, tier: str, contract_rel: str) -> str:
    steps = [
        f"- [ ] **Step 1 (spec_gate):** Review and approve `{contract_rel}`.",
        "- [ ] **Step 2 (test_author):** Write failing contract/PBT tests (Red) and lock `locked_test_paths`.",
        "- [ ] **Step 3 (implement):** Implement minimal code in `allowed_write_scope` (retry budget <= 2).",
        "- [ ] **Step 4 (verify):** Run deterministic checks (`autofix`, types, boundaries, `pytest`).",
        "- [ ] **Step 5 (simplify):** Run `agents/simplifier.md` pass and re-run deterministic checks.",
    ]
    if tier in {"standard", "high"}:
        steps.append("- [ ] **Step 6 (parallel_review):** Run `brickai_review_pr` + cross-model adversarial review (`--exclude-family`).")
        steps.append(f"- [ ] **Step 7 (spec_sync):** Confirm `{contract_rel}` matches final diff and record Proof-Carrying PR.")
    return f"# Ephemeral Task Plan: {task_id}\n\n" + "\n".join(steps) + "\n"


def init_spec_package(
    task_id: str,
    goal: str,
    *,
    tier: str = "standard",
    non_goals: list[str] | None = None,
    reuse_modules: list[str] | None = None,
    acceptance_criteria: list[str] | None = None,
    adversarial_cases: list[str] | None = None,
    pbt_invariants: list[str] | None = None,
    locked_test_paths: list[str] | None = None,
    allowed_write_scope: list[str] | None = None,
    spec_dir: str | None = None,
    spec_approved: bool = False,
    root: Path | str | None = None,
) -> dict[str, Any]:
    """Generate CONTRACT.md, ephemeral todo.md, interview checklist, and Spec-Gate checkpoint."""
    if not isinstance(task_id, str) or not TASK_ID_RE.fullmatch(task_id):
        raise ValueError(f"Invalid task_id {task_id!r}; must match ^[a-zA-Z0-9_-]+$.")
    if not isinstance(goal, str) or not goal.strip():
        raise ValueError("goal must be a non-empty string.")
    if tier not in VALID_TIERS:
        raise ValueError(f"Invalid tier {tier!r}; expected one of {VALID_TIERS}.")

    workspace_root = Path(root).resolve() if root is not None else repo_root()
    target_dir_rel = Path(spec_dir) if spec_dir else Path(".brickai") / "specs" / task_id
    target_dir, _ = resolve_within_root(target_dir_rel, workspace_root)
    target_dir.mkdir(parents=True, exist_ok=True)

    contract_path = target_dir / "CONTRACT.md"
    todo_path = target_dir / "todo.md"
    contract_rel = contract_path.relative_to(workspace_root).as_posix()
    todo_rel = todo_path.relative_to(workspace_root).as_posix()

    contract_text = _render_contract_md(
        task_id,
        goal.strip(),
        tier,
        non_goals=list(non_goals or []),
        reuse_modules=list(reuse_modules or []),
        acceptance_criteria=list(acceptance_criteria or []),
        adversarial_cases=list(adversarial_cases or []),
        pbt_invariants=list(pbt_invariants or []),
        locked_test_paths=list(locked_test_paths or []),
    )
    todo_text = _render_todo_md(task_id, tier, contract_rel)

    contract_path.write_text(contract_text, encoding="utf-8")
    todo_path.write_text(todo_text, encoding="utf-8")

    checkpoint = save_checkpoint(
        task_id,
        {
            "spec_approved": spec_approved,
            "spec_summary": f"[{tier}] {goal.strip()}",
            "phase": "spec_gate",
            "status": "in_progress",
            "artifacts": [contract_rel, todo_rel],
            "locked_test_paths": list(locked_test_paths or []),
            "allowed_write_scope": list(allowed_write_scope or []),
            "retry_count": 0,
            "max_retries": 2,
            "next_steps": [
                f"Complete interview & approve {contract_rel}",
                "Write and lock contract tests (test_author)",
            ],
        },
        root=workspace_root,
    )

    return {
        "ok": True,
        "task_id": task_id,
        "tier": tier,
        "contract_path": str(contract_path),
        "todo_path": str(todo_path),
        "interview_questions": build_interview_questions(goal.strip(), tier=tier),
        "checkpoint": checkpoint,
    }
