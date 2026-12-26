"""Tests for final 100% completion: Ephemeral Sandbox, KPI Tracker, Spec-Driven Interview/Generator."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from unittest.mock import patch

from brickai.core.checkpoint import save_checkpoint
from brickai.core.kpi import compute_kpi_report
from brickai.core.sandbox import build_container_argv, run_in_sandbox
from brickai.core.spec_builder import init_spec_package
from brickai.mcp_server import handle_request

ROOT = Path(__file__).resolve().parents[1]


def _mcp_call(name: str, arguments: dict[str, object], root: Path) -> dict[str, object]:
    resp = handle_request(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        },
        root=root,
    )
    assert resp is not None and "result" in resp
    return json.loads(resp["result"]["content"][0]["text"])


def test_sandbox_container_hardening_policy_guard_and_worktree_fallback(tmp_path: Path) -> None:
    # 1. Policy guard blocks destructive commands before touching any runtime
    blocked = run_in_sandbox("rm -rf /", root=tmp_path, backend="auto", dry_run=True)
    assert blocked["ok"] is False

    # 2. Hardened Docker argv includes network=none, cap-drop=ALL, no-new-privileges
    argv = build_container_argv("/usr/bin/docker", "pytest -q", tmp_path, allow_network=False, read_only_workspace=True)
    assert "--network=none" in argv
    assert "--cap-drop=ALL" in argv
    assert "--security-opt=no-new-privileges" in argv
    assert f"{tmp_path}:/workspace:ro" in argv

    # 3. Docker requested when unavailable fails-closed with remediation
    with patch("brickai.core.sandbox.shutil.which", return_value=None):
        no_docker = run_in_sandbox("pytest -q", root=tmp_path, backend="docker")
    assert no_docker["ok"] is False
    assert no_docker["code"] == "CONTAINER_RUNTIME_UNAVAILABLE"

    # 4. Auto falls back to worktree dry-run in a git repo when docker/podman absent
    (tmp_path / ".git").mkdir()
    with patch("brickai.core.sandbox.shutil.which", return_value=None):
        wt_dry = run_in_sandbox("pytest -q", root=tmp_path, backend="auto", dry_run=True)
    assert wt_dry["ok"] is True
    assert wt_dry["backend"] == "worktree"

    # 5. Mocked container execution returns stripped output
    def fake_runner(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 0, stdout="12 passed in 0.4s\n", stderr="")

    with patch("brickai.core.sandbox.shutil.which", return_value="/usr/bin/docker"):
        ran = run_in_sandbox("pytest -q", root=tmp_path, backend="docker", runner=fake_runner)
    assert ran["ok"] is True
    assert ran["backend"] == "docker"
    assert "12 passed" in ran["output"]


def test_kpi_tracker_grades_staff_and_detects_regressions(tmp_path: Path) -> None:
    (tmp_path / "AGENTS.md").write_text("short rules\n", encoding="utf-8")
    save_checkpoint(
        "t1",
        {"spec_approved": True, "locked_test_paths": ["tests/contracts/"], "retry_count": 0, "max_retries": 2},
        root=tmp_path,
    )
    clean_commits = [
        {"sha": "a1", "subject": "feat: add billing", "is_revert_or_hotfix": False, "insertions": 80, "deletions": 20},
        {"sha": "a2", "subject": "refactor: simplify charge", "is_revert_or_hotfix": False, "insertions": 15, "deletions": 45},
    ]
    staff = compute_kpi_report(root=tmp_path, commits_override=clean_commits)
    assert staff["ok"] is True
    assert staff["grade"] == "staff"
    assert staff["git"]["revert_rate_pct"] == 0.0
    assert staff["checkpoints"]["locked_tdd_rate_pct"] == 100.0

    noisy_commits = [
        {"sha": "b1", "subject": "Revert feat: broken", "is_revert_or_hotfix": True, "insertions": 400, "deletions": 10},
        {"sha": "b2", "subject": "hotfix: crash", "is_revert_or_hotfix": True, "insertions": 350, "deletions": 5},
    ]
    bad = compute_kpi_report(root=tmp_path, commits_override=noisy_commits)
    assert bad["grade"] == "needs_attention"
    assert len(bad["recommendations"]) >= 2


def test_spec_builder_generates_contract_todo_checkpoint_and_mcp_works(tmp_path: Path) -> None:
    res = init_spec_package(
        "billing-v2",
        "Add idempotent charge endpoint",
        tier="high",
        non_goals=["No multi-currency conversion"],
        reuse_modules=["src/shared/money.py"],
        locked_test_paths=["tests/contracts/test_billing.py"],
        allowed_write_scope=["src/billing/"],
        root=tmp_path,
    )
    assert res["ok"] is True
    contract = Path(res["contract_path"]).read_text(encoding="utf-8")
    todo = Path(res["todo_path"]).read_text(encoding="utf-8")
    assert "Adversarial Input Matrix" in contract
    assert "No multi-currency conversion" in contract
    assert "Step 2 (test_author)" in todo
    assert len(res["interview_questions"]) == 6  # high tier includes concurrency + rollback
    assert res["checkpoint"]["locked_test_paths"] == ["tests/contracts/test_billing.py"]

    # Verify all 3 new MCP tools work end-to-end
    mcp_spec = _mcp_call(
        "brickai_spec_init",
        {"task_id": "mcp-spec-1", "goal": "Test spec via MCP", "root": str(tmp_path)},
        tmp_path,
    )
    assert mcp_spec["ok"] is True

    mcp_kpi = _mcp_call("brickai_kpi_report", {"commit_limit": 5, "root": str(ROOT)}, ROOT)
    assert mcp_kpi["ok"] is True
    assert "grade" in mcp_kpi

    mcp_sbx = _mcp_call(
        "brickai_sandbox_run",
        {"command": "pytest -q", "backend": "worktree", "dry_run": True, "root": str(ROOT)},
        ROOT,
    )
    assert mcp_sbx["ok"] is True
    assert mcp_sbx["backend"] == "worktree"
