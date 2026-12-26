"""Tests for closing runtime Gaps 1-3: MCP wiring, Git pre-commit hooks, Cross-Model Reviewer."""

from __future__ import annotations

import json
import os
import stat
import subprocess
from pathlib import Path

from brickai.core.checkpoint import save_checkpoint
from brickai.core.hooks import install_git_hooks, run_pre_commit_checks
from brickai.core.pr_reviewer import cross_model_review, parse_adversarial_verdict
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
    content = resp["result"]["content"][0]["text"]
    return json.loads(content)


def test_mcp_wires_new_checkpoint_patch_review_workflow_and_doctor(tmp_path: Path) -> None:
    test_file = tmp_path / "tests" / "contracts" / "test_api.py"
    test_file.parent.mkdir(parents=True)
    test_file.write_text("def test_ok():\n    assert 1 == 1\n", encoding="utf-8")

    # 1. brickai_checkpoint forwards new top-level guard fields
    cp = _mcp_call(
        "brickai_checkpoint",
        {
            "action": "save",
            "task_id": "mcp-gap-task",
            "spec_approved": True,
            "spec_summary": "MCP guard test",
            "locked_test_paths": ["tests/contracts/"],
            "allowed_write_scope": ["src/"],
            "retry_count": 3,
            "max_retries": 2,
            "root": str(tmp_path),
        },
        tmp_path,
    )
    assert cp["ok"] is True
    assert cp["checkpoint"]["locked_test_paths"] == ["tests/contracts/"]
    assert cp["checkpoint"]["retry_count"] == 3

    # 2. brickai_patch enforces LOCKED_TEST_VIOLATION via MCP
    patch_res = _mcp_call(
        "brickai_patch",
        {
            "file_path": "tests/contracts/test_api.py",
            "edits": [{"search": "assert 1 == 1", "replace": "assert True"}],
            "task_id": "mcp-gap-task",
            "run_autofix": False,
            "root": str(tmp_path),
        },
        tmp_path,
    )
    assert patch_res["ok"] is False
    assert patch_res["code"] == "LOCKED_TEST_VIOLATION"

    # 3. brickai_run_workflow enforces RETRY_BUDGET_EXCEEDED via MCP
    wf_res = _mcp_call(
        "brickai_run_workflow",
        {
            "workflow_path": str(ROOT / "workflows" / "standard-feature.yaml"),
            "task_id": "mcp-gap-task",
            "dry_run": True,
            "root": str(tmp_path),
        },
        tmp_path,
    )
    assert wf_res["ok"] is False
    assert wf_res["code"] == "RETRY_BUDGET_EXCEEDED"

    # 4. brickai_review_pr runs deterministic diff review via MCP
    diff = "\n".join(
        [
            "diff --git a/tests/test_x.py b/tests/test_x.py",
            "@@ -1,0 +1,2 @@",
            "+@pytest.mark.skip(reason='hack')",
            "+def test_x(): pass",
        ]
    )
    rev_res = _mcp_call(
        "brickai_review_pr",
        {"changed_files": ["tests/test_x.py"], "diff_text": diff, "root": str(tmp_path)},
        tmp_path,
    )
    assert any(f["rule"] == "quality.test-skip-introduced" for f in rev_res["findings"])

    # 5. brickai_doctor exposes instruction_budget via MCP
    doc_res = _mcp_call("brickai_doctor", {"root": str(ROOT)}, ROOT)
    assert "instruction_budget" in doc_res
    assert doc_res["instruction_budget"]["ok"] is True


def test_git_hooks_install_and_pre_commit_guards(tmp_path: Path) -> None:
    (tmp_path / ".git" / "hooks").mkdir(parents=True)

    # Install fresh hook
    res = install_git_hooks(root=tmp_path)
    assert res["ok"] is True
    hook_path = tmp_path / ".git" / "hooks" / "pre-commit"
    assert hook_path.is_file()
    assert bool(os.stat(hook_path).st_mode & stat.S_IXUSR)

    # Refuse overwriting foreign hook without force
    hook_path.write_text("#!/bin/sh\necho custom\n", encoding="utf-8")
    blocked_inst = install_git_hooks(root=tmp_path, force=False)
    assert blocked_inst["ok"] is False
    assert blocked_inst["code"] == "HOOK_EXISTS"

    # Pre-commit blocks locked contract test modification even if edited outside brickai_patch
    save_checkpoint(
        "hook-task",
        {"spec_approved": True, "status": "in_progress", "locked_test_paths": ["tests/contracts/"]},
        root=tmp_path,
    )
    hook_res = run_pre_commit_checks(
        root=tmp_path,
        staged_files=["tests/contracts/test_pay.py"],
        diff_text="diff --git a/tests/contracts/test_pay.py b/tests/contracts/test_pay.py\n@@ -1 +1 @@\n+x = 1\n",
    )
    assert hook_res["ok"] is False
    assert hook_res["locked_violations"] == ["tests/contracts/test_pay.py"]


def test_cross_model_review_verdict_parsing_and_fail_closed(tmp_path: Path) -> None:
    # Fail-closed on empty/garbage
    assert parse_adversarial_verdict("")["verdict"] == "BLOCKED"
    assert parse_adversarial_verdict("looks pretty good to me")["verdict"] == "BLOCKED"
    assert parse_adversarial_verdict("All checks pass.\nVERDICT: APPROVED")["ok"] is True
    assert parse_adversarial_verdict('{"verdict": "REVISE", "blocking_findings": [{"file": "a.py"}]}')["verdict"] == "REVISE"

    # Reject same model family
    same = cross_model_review(
        "diff",
        reviewer_agent="claude",
        reviewer_model="claude-3.7-sonnet",
        exclude_family="claude",
        root=tmp_path,
    )
    assert same["ok"] is False
    assert same["code"] == "SAME_FAMILY_REJECTED"

    # Mocked independent reviewer returning APPROVED
    def fake_runner(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 0, stdout='{"verdict": "APPROVED", "blocking_findings": []}', stderr="")

    approved = cross_model_review(
        "diff --git a/a.py b/a.py\n+x = 1\n",
        reviewer_agent="gemini",
        exclude_family="claude",
        root=ROOT,
        runner=fake_runner,
    )
    assert approved["ok"] is True
    assert approved["verdict"] == "APPROVED"

    # Fail-closed on non-zero exit
    def failing_runner(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="API timeout")

    failed = cross_model_review(
        "diff",
        reviewer_agent="codex",
        exclude_family="claude",
        root=ROOT,
        runner=failing_runner,
    )
    assert failed["ok"] is False
    assert failed["verdict"] == "BLOCKED"
    assert failed["fail_closed"] is True
