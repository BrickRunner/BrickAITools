"""Offline Staff-Engineer KPI tracker from Git history and BrickAITools checkpoints."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any

from brickai.core.checkpoint import list_checkpoints
from brickai.core.health import check_instruction_budget
from brickai.core.paths import repo_root

_REVERT_RE = re.compile(r"\b(?:revert|hotfix|rollback)\b", re.IGNORECASE)
_STAT_RE = re.compile(r"(\d+)\s+insertion|(\d+)\s+deletion")
_OVERSIZED_DIFF_THRESHOLD = 300


def _collect_git_commits(workspace_root: Path, limit: int) -> list[dict[str, Any]]:
    proc = subprocess.run(
        ["git", "log", f"-n{limit}", "--shortstat", "--format=COMMIT:%H|%s"],
        cwd=str(workspace_root),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return []

    commits: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for raw in proc.stdout.splitlines():
        line = raw.strip()
        if line.startswith("COMMIT:"):
            if current is not None:
                commits.append(current)
            body = line[len("COMMIT:") :]
            sha, _, subject = body.partition("|")
            current = {
                "sha": sha,
                "subject": subject,
                "is_revert_or_hotfix": bool(_REVERT_RE.search(subject)),
                "insertions": 0,
                "deletions": 0,
            }
        elif current is not None and ("insertion" in line or "deletion" in line):
            ins = 0
            dels = 0
            for m in _STAT_RE.finditer(line):
                if m.group(1):
                    ins = int(m.group(1))
                if m.group(2):
                    dels = int(m.group(2))
            current["insertions"] = ins
            current["deletions"] = dels
    if current is not None:
        commits.append(current)
    return commits


def compute_kpi_report(
    root: Path | str | None = None,
    *,
    commit_limit: int = 50,
    commits_override: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Compute Staff-Engineer quality KPIs from recent commits and task checkpoints."""
    workspace_root = Path(root).resolve() if root is not None else repo_root()
    commits = (
        list(commits_override)
        if commits_override is not None
        else _collect_git_commits(workspace_root, max(1, commit_limit))
    )

    total_commits = len(commits)
    reverts = sum(1 for c in commits if c.get("is_revert_or_hotfix"))
    total_ins = sum(int(c.get("insertions", 0)) for c in commits)
    total_dels = sum(int(c.get("deletions", 0)) for c in commits)
    total_churn = total_ins + total_dels
    oversized = sum(
        1
        for c in commits
        if (int(c.get("insertions", 0)) + int(c.get("deletions", 0))) > _OVERSIZED_DIFF_THRESHOLD
    )

    revert_rate = round((reverts / total_commits) * 100.0, 2) if total_commits else 0.0
    avg_diff_lines = round(total_churn / total_commits, 1) if total_commits else 0.0
    oversized_rate = round((oversized / total_commits) * 100.0, 2) if total_commits else 0.0
    deletion_ratio = round((total_dels / total_churn) * 100.0, 2) if total_churn else 0.0

    checkpoints = list_checkpoints(root=workspace_root)
    total_cp = len(checkpoints)
    within_retry = sum(
        1 for cp in checkpoints if int(cp.get("retry_count", 0)) <= int(cp.get("max_retries", 2))
    )
    avg_retries = (
        round(sum(int(cp.get("retry_count", 0)) for cp in checkpoints) / total_cp, 2)
        if total_cp
        else 0.0
    )
    locked_tdd_rate = (
        round((sum(1 for cp in checkpoints if cp.get("locked_test_paths")) / total_cp) * 100.0, 2)
        if total_cp
        else 0.0
    )

    budget = check_instruction_budget(root=workspace_root)

    recommendations: list[str] = []
    if revert_rate > 5.0:
        recommendations.append(
            f"Revert/hotfix rate is {revert_rate}% (>5%). Enforce test_author + cross_model_review on Tier 2/3 tasks."
        )
    if oversized_rate > 25.0:
        recommendations.append(
            f"{oversized_rate}% of commits exceed {_OVERSIZED_DIFF_THRESHOLD} LoC. Break plans into smaller atomic todo.md steps and run Simplification Pass."
        )
    if total_cp > 0 and locked_tdd_rate < 50.0:
        recommendations.append(
            f"Only {locked_tdd_rate}% of checkpoints lock contract tests (locked_test_paths). Enable Test Author Red-commit discipline."
        )
    if not budget["ok"]:
        recommendations.append(budget["remediation"])

    if not recommendations and revert_rate <= 2.0 and budget["ok"]:
        grade = "staff"
    elif len(recommendations) <= 1 and revert_rate <= 5.0:
        grade = "senior"
    else:
        grade = "needs_attention"

    return {
        "ok": True,
        "grade": grade,
        "git": {
            "commits_analyzed": total_commits,
            "revert_or_hotfix_count": reverts,
            "revert_rate_pct": revert_rate,
            "avg_diff_lines": avg_diff_lines,
            "oversized_commit_rate_pct": oversized_rate,
            "deletion_ratio_pct": deletion_ratio,
        },
        "checkpoints": {
            "total": total_cp,
            "avg_retry_count": avg_retries,
            "within_retry_budget_pct": round((within_retry / total_cp) * 100.0, 2) if total_cp else 100.0,
            "locked_tdd_rate_pct": locked_tdd_rate,
        },
        "instruction_budget": budget,
        "recommendations": recommendations,
    }
