"""Tests for Wave P1 Staff-Grade Harness upgrades (nodes #2, #3, #4)."""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import patch

from brickai.core.autofix import _strip_noisy_output, autofix_files
from brickai.core.checkpoint import save_checkpoint
from brickai.core.workflow_engine import run_workflow

ROOT = Path(__file__).resolve().parents[1]


def test_noise_stripping_truncates_long_output_and_preserves_head_tail() -> None:
    lines = [f"line-{idx}" for idx in range(1, 61)]
    stripped = _strip_noisy_output("\n".join(lines), max_lines=20, max_chars=2000)
    assert "line-1" in stripped
    assert "line-10" in stripped
    assert "line-60" in stripped
    assert "truncated 40 noisy lines" in stripped
    assert "line-25" not in stripped


def test_autofix_runs_executable_architecture_checks_when_configured(tmp_path: Path) -> None:
    py_file = tmp_path / "app.py"
    ts_file = tmp_path / "app.ts"
    py_file.write_text("x = 1\n", encoding="utf-8")
    ts_file.write_text("export const x = 1;\n", encoding="utf-8")
    (tmp_path / ".importlinter").write_text("[importlinter]\nroot_package = app\n", encoding="utf-8")
    (tmp_path / ".dependency-cruiser.cjs").write_text("module.exports = {};\n", encoding="utf-8")
    (tmp_path / ".jscpd.json").write_text("{}\n", encoding="utf-8")

    calls: list[list[str]] = []

    def fake_which(name: str) -> str | None:
        if name in {"lint-imports", "depcruise", "jscpd"}:
            return f"/usr/local/bin/{name}"
        return None

    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        if cmd[0].endswith("lint-imports"):
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="Contract broken: api -> db")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    with (
        patch("brickai.core.autofix.shutil.which", side_effect=fake_which),
        patch("brickai.core.autofix.subprocess.run", side_effect=fake_run),
    ):
        result = autofix_files([py_file, ts_file], root=tmp_path)

    assert result["ok"] is False
    assert result["architecture_checks_run"] == ["import-linter", "dependency-cruiser", "jscpd"]
    assert any(err.get("tool") == "import-linter" and "Contract broken" in err["message"] for err in result["remaining_errors"])


def test_workflow_engine_blocks_when_retry_budget_exceeded(tmp_path: Path) -> None:
    wf_path = ROOT / "workflows" / "standard-feature.yaml"

    save_checkpoint(
        "retry-exceeded",
        {"spec_approved": True, "spec_summary": "Approved", "retry_count": 3, "max_retries": 2},
        root=tmp_path,
    )
    blocked = run_workflow(wf_path, task_id="retry-exceeded", dry_run=True, root=tmp_path)
    assert blocked["ok"] is False
    assert blocked["code"] == "RETRY_BUDGET_EXCEEDED"
    assert blocked["blocked_at"] == "retry_budget"

    save_checkpoint(
        "retry-within",
        {"spec_approved": True, "spec_summary": "Approved", "retry_count": 2, "max_retries": 2},
        root=tmp_path,
    )
    allowed = run_workflow(wf_path, task_id="retry-within", dry_run=True, root=tmp_path)
    assert allowed["ok"] is True
