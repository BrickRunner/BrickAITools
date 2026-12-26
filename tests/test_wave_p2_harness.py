"""Tests for Wave P2 Staff-Grade Harness upgrades (nodes #7, #8, #9)."""

from __future__ import annotations

from pathlib import Path

import pytest

from brickai.core.health import check_instruction_budget, doctor_report
from brickai.core.pr_reviewer import review_diff_content
from brickai.core.workflow_engine import load_workflow, validate_workflow

ROOT = Path(__file__).resolve().parents[1]


def test_instruction_budget_detects_bloated_agents_md(tmp_path: Path) -> None:
    (tmp_path / "AGENTS.md").write_text("\n".join(f"rule {i}" for i in range(180)), encoding="utf-8")
    (tmp_path / "CLAUDE.md").write_text("short rule\n", encoding="utf-8")

    res = check_instruction_budget(root=tmp_path, max_lines=150)
    assert res["ok"] is False
    assert res["bloated_files"] == ["AGENTS.md"]
    assert "Rule Graduation" in res["remediation"]

    # Current BrickAITools repo stays within the 150-line budget
    repo_budget = doctor_report(root=ROOT)["instruction_budget"]
    assert repo_budget["ok"] is True


@pytest.mark.parametrize("rel_path", ("workflows/standard-feature.yaml", "workflows/high-risk-change.yaml"))
def test_workflows_include_spec_sync_after_parallel_review(rel_path: str) -> None:
    loaded = load_workflow(ROOT / rel_path)
    validation = validate_workflow(loaded, root=ROOT)
    assert validation["ok"] is True, validation["errors"]
    stage_ids = [stage["id"] for stage in loaded["stages"]]
    assert "spec_sync" in stage_ids
    assert stage_ids.index("parallel_review") < stage_ids.index("spec_sync")


def test_pr_reviewer_flags_dependency_manifest_modification() -> None:
    diff = "\n".join(
        [
            "diff --git a/pyproject.toml b/pyproject.toml",
            "--- a/pyproject.toml",
            "+++ b/pyproject.toml",
            "@@ -10,0 +11,1 @@",
            '+dependencies = ["some-new-pkg>=1.0"]',
        ]
    )
    report = review_diff_content(["pyproject.toml"], diff)
    rules = {f["rule"] for f in report["findings"]}
    assert "security.dependency-manifest-modified" in rules
