"""Tests for brickai.core.workflow_engine and CLI workflow integration."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from brickai.cli import main as cli_main
from brickai.core.checkpoint import save_checkpoint
from brickai.core.workflow_engine import (
    aggregate_reviews,
    load_workflow,
    run_workflow,
    validate_workflow,
)

ROOT = Path(__file__).resolve().parents[1]

WORKFLOW_FILES = (
    "workflows/standard-feature.yaml",
    "workflows/high-risk-change.yaml",
    "workflows/web-studio-build.yaml",
    "workflows/presentation-build.yaml",
)


@pytest.mark.parametrize("rel_path", WORKFLOW_FILES)
def test_all_builtin_workflows_load_and_validate(rel_path: str) -> None:
    wf_path = ROOT / rel_path
    loaded = load_workflow(wf_path)
    assert isinstance(loaded, dict)
    assert loaded.get("name")
    assert loaded.get("stages")

    validation = validate_workflow(loaded, root=ROOT)
    assert validation["ok"] is True, f"{rel_path} failed validation: {validation['errors']}"
    assert validation["errors"] == []
    assert validation["stage_count"] == len(loaded["stages"])
    assert validation["resolved_reviewers"]


def test_validate_workflow_enforces_spec_gate_invariants() -> None:
    missing_gate = {
        "name": "bad-wf",
        "version": "2.0",
        "stages": [{"id": "implement", "requires": []}],
    }
    res_missing = validate_workflow(missing_gate, root=ROOT)
    assert res_missing["ok"] is False
    assert any("spec_gate" in err for err in res_missing["errors"])

    non_blocking_gate = {
        "name": "bad-gate",
        "version": "2.0",
        "stages": [
            {"id": "spec_gate", "blocking": False, "requires_approval": False},
            {"id": "implement", "requires": ["spec_gate"]},
        ],
    }
    res_non_blocking = validate_workflow(non_blocking_gate, root=ROOT)
    assert res_non_blocking["ok"] is False
    assert any("blocking: true" in err for err in res_non_blocking["errors"])
    assert any("requires_approval: true" in err for err in res_non_blocking["errors"])


def test_spec_gate_blocks_when_missing_or_unapproved(tmp_path: Path) -> None:
    wf_path = ROOT / "workflows" / "standard-feature.yaml"

    # No checkpoint exists for task_id
    res_missing = run_workflow(wf_path, task_id="missing-task", dry_run=True, root=tmp_path)
    assert res_missing["ok"] is False
    assert res_missing["code"] == "SPEC_GATE_BLOCKED"
    assert res_missing["blocked_at"] == "spec_gate"

    # Checkpoint exists with spec_approved: False
    save_checkpoint(
        "unapproved-task",
        {"spec_approved": False, "spec_summary": "Draft spec"},
        root=tmp_path,
    )
    res_unapproved = run_workflow(wf_path, task_id="unapproved-task", dry_run=False, root=tmp_path)
    assert res_unapproved["ok"] is False
    assert res_unapproved["code"] == "SPEC_GATE_BLOCKED"
    assert res_unapproved["blocked_at"] == "spec_gate"


def test_spec_gate_advances_when_approved_dry_run_and_mocked_gate_runner(tmp_path: Path) -> None:
    wf_path = ROOT / "workflows" / "standard-feature.yaml"
    save_checkpoint(
        "approved-task",
        {"spec_approved": True, "spec_summary": "Approved spec"},
        root=tmp_path,
    )

    # Dry-run advances past spec_gate and simulates all stages
    dry_res = run_workflow(wf_path, task_id="approved-task", dry_run=True, root=tmp_path)
    assert dry_res["ok"] is True
    assert dry_res["spec_approved"] is True
    assert [s["status"] for s in dry_res["stages"]] == ["simulated"] * len(dry_res["stages"])

    # Non-dry-run with mocked gate_runner
    seen_stages: list[str] = []

    def fake_gate_runner(stage_id: str, **kwargs: object) -> dict[str, object]:
        seen_stages.append(stage_id)
        if stage_id == "parallel_review":
            return {
                "ok": True,
                "findings": [
                    {"rule": "R001", "file": "app.py", "line": 12, "severity": "MEDIUM"},
                    {"rule": "R001", "file": "app.py", "line": 12, "severity": "MEDIUM"},
                ],
            }
        return {"ok": True, "findings": []}

    live_res = run_workflow(
        wf_path,
        task_id="approved-task",
        dry_run=False,
        root=tmp_path,
        gate_runner=fake_gate_runner,
    )
    assert live_res["ok"] is True
    assert live_res["spec_approved"] is True
    assert live_res["stages"][0]["id"] == "spec_gate"
    assert live_res["stages"][0]["status"] == "passed"
    assert "autofix" in seen_stages
    assert "verify" in seen_stages
    assert "parallel_review" in seen_stages
    assert live_res["review_summary"]["total"] == 1
    assert live_res["review_summary"]["duplicates_removed"] == 1


def test_aggregate_reviews_deduplicates_and_sorts_by_severity() -> None:
    findings = [
        {"title": "Minor style", "file": "a.py", "line": 5, "severity": "LOW"},
        {"rule": "SQLI", "file": "db.py", "line": 42, "severity": "HIGH"},
        {"rule": "SQLI", "file": "db.py", "line": 42, "severity": "CRITICAL"},
        {"title": "Missing check", "file": "b.py", "line": 10, "severity": "MEDIUM"},
        {"title": "Minor style", "file": "a.py", "line": 5, "severity": "LOW"},
    ]

    summary = aggregate_reviews(findings)
    assert summary["ok"] is True
    assert summary["total"] == 3
    assert summary["duplicates_removed"] == 2
    assert summary["has_critical"] is True
    assert summary["counts"] == {"CRITICAL": 1, "HIGH": 0, "MEDIUM": 1, "LOW": 1}
    assert [item["severity"] for item in summary["findings"]] == ["CRITICAL", "MEDIUM", "LOW"]


def test_cli_workflow_run_integration(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    wf_rel = "workflows/standard-feature.yaml"

    # Unapproved task_id blocks via CLI
    rc_blocked = cli_main(
        ["workflow", "run", wf_rel, "--task-id", "cli-missing", "--root", str(tmp_path), "--json"]
    )
    assert rc_blocked == 1
    blocked_payload = json.loads(capsys.readouterr().out)
    assert blocked_payload["ok"] is False
    assert blocked_payload["code"] == "SPEC_GATE_BLOCKED"

    # Approved task_id with --dry-run succeeds via CLI
    save_checkpoint(
        "cli-approved",
        {"spec_approved": True, "spec_summary": "CLI approved"},
        root=tmp_path,
    )
    rc_ok = cli_main(
        [
            "workflow",
            "run",
            wf_rel,
            "--task-id",
            "cli-approved",
            "--dry-run",
            "--root",
            str(tmp_path),
            "--json",
        ]
    )
    assert rc_ok == 0
    ok_payload = json.loads(capsys.readouterr().out)
    assert ok_payload["ok"] is True
    assert ok_payload["workflow"] == "standard-feature"
    assert ok_payload["spec_approved"] is True
