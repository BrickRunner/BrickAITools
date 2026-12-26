"""Git pre-commit hooks: Immutability Guard, deterministic PR review, and instruction budget."""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path
from typing import Any

from brickai.core.health import INSTRUCTION_FILES, check_instruction_budget
from brickai.core.patcher import _load_active_checkpoint_guards, _path_matches_any
from brickai.core.paths import repo_root
from brickai.core.pr_reviewer import review_diff_content

HOOK_MARKER = "# BEGIN BrickAITools pre-commit hook"
HOOK_SCRIPT = f"""#!/usr/bin/env bash
{HOOK_MARKER}
set -euo pipefail
if command -v brickai >/dev/null 2>&1; then
  exec brickai hooks run
else
  exec python3 -m brickai.cli hooks run
fi
# END BrickAITools pre-commit hook
"""


def _collect_staged_diff(workspace_root: Path) -> tuple[list[str], str]:
    names_proc = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
        cwd=str(workspace_root),
        capture_output=True,
        text=True,
        check=False,
    )
    if names_proc.returncode != 0:
        raise RuntimeError((names_proc.stderr or names_proc.stdout or "git diff --cached failed").strip())
    files = [line.strip() for line in names_proc.stdout.splitlines() if line.strip()]
    if not files:
        return [], ""
    diff_proc = subprocess.run(
        ["git", "diff", "--cached", "--unified=3"],
        cwd=str(workspace_root),
        capture_output=True,
        text=True,
        check=False,
    )
    return files, diff_proc.stdout if diff_proc.returncode == 0 else ""


def run_pre_commit_checks(
    root: Path | str | None = None,
    *,
    staged_files: list[str] | None = None,
    diff_text: str | None = None,
    strict_budget: bool = False,
) -> dict[str, Any]:
    """Run Immutability Guard, deterministic PR reviewer, and AGENTS.md budget on staged changes."""
    workspace_root = Path(root).resolve() if root is not None else repo_root()
    if staged_files is None or diff_text is None:
        git_files, git_diff = _collect_staged_diff(workspace_root)
        files = git_files if staged_files is None else staged_files
        diff = git_diff if diff_text is None else diff_text
    else:
        files = list(staged_files)
        diff = diff_text

    if not files:
        return {
            "ok": True,
            "staged_files": [],
            "locked_violations": [],
            "blocking_findings": [],
            "instruction_budget": check_instruction_budget(root=workspace_root),
            "message": "No staged files to check.",
        }

    # 1. Immutability Guard against active in_progress checkpoints
    locked_patterns, _ = _load_active_checkpoint_guards(workspace_root, task_id=None)
    locked_violations = [
        f for f in files if locked_patterns and _path_matches_any(f, locked_patterns)
    ]

    # 2. Deterministic PR review on staged diff (block on CRITICAL / HIGH)
    review = review_diff_content(files, diff, root=workspace_root) if diff else {"findings": []}
    blocking_findings = [
        f for f in review.get("findings", []) if f.get("severity") in {"CRITICAL", "HIGH"}
    ]

    # 3. Root instruction file budget check
    budget = check_instruction_budget(root=workspace_root)
    touched_instructions = [f for f in files if Path(f).name in INSTRUCTION_FILES]
    budget_blocked = bool(strict_budget and touched_instructions and not budget["ok"])

    ok = not locked_violations and not blocking_findings and not budget_blocked
    return {
        "ok": ok,
        "staged_files": files,
        "locked_violations": locked_violations,
        "blocking_findings": blocking_findings,
        "instruction_budget": budget,
        "budget_blocked": budget_blocked,
    }


def install_git_hooks(
    root: Path | str | None = None,
    *,
    force: bool = False,
) -> dict[str, Any]:
    """Install BrickAITools pre-commit hook into .git/hooks/pre-commit."""
    workspace_root = Path(root).resolve() if root is not None else repo_root()
    git_dir = workspace_root / ".git"
    if not git_dir.is_dir():
        return {
            "ok": False,
            "code": "NOT_A_GIT_REPO",
            "message": f"No .git directory found at '{workspace_root}'.",
        }

    hooks_dir = git_dir / "hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    hook_path = hooks_dir / "pre-commit"

    if hook_path.exists():
        existing = hook_path.read_text(encoding="utf-8", errors="ignore")
        if HOOK_MARKER not in existing and not force:
            return {
                "ok": False,
                "code": "HOOK_EXISTS",
                "hook_path": str(hook_path),
                "message": "Existing non-BrickAI pre-commit hook found; pass --force to overwrite.",
            }

    hook_path.write_text(HOOK_SCRIPT, encoding="utf-8")
    current_mode = hook_path.stat().st_mode
    os.chmod(hook_path, current_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return {
        "ok": True,
        "hook_path": str(hook_path),
        "message": f"Installed BrickAITools pre-commit hook at {hook_path}.",
    }
