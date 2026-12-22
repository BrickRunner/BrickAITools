"""Assisted Remediation Engine: isolated workspace, allowlisted patch, draft PR."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from brickai.core.paths import resolve_within_root
from brickai.core.policy_guard import redact_secrets
from brickai.devops.models import Remediation, new_id
from brickai.devops.policy import PolicyEngine
from brickai.devops.providers.base import ProviderAdapter
from brickai.devops.storage import DevOpsStore

_SAFE_ENV_KEYS = ("PATH", "HOME", "LANG", "LC_ALL", "TERM", "TMPDIR")


def _stripped_env(tmpdir: str) -> dict[str, str]:
    env = {k: os.environ[k] for k in _SAFE_ENV_KEYS if k in os.environ}
    env["TMPDIR"] = tmpdir
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


class RemediationEngine:
    """Prepares safe, isolated, policy-checked remediations ending in a draft PR."""

    def __init__(self, store: DevOpsStore, policy: PolicyEngine) -> None:
        self.store = store
        self.policy = policy

    def prepare_and_verify(
        self,
        *,
        project_id: str,
        finding_id: str,
        autonomy_level: str,
        repo_path: Path | str,
        patches: dict[str, str],
        allowlisted_paths: tuple[str, ...],
        test_argv: list[str] | None = None,
        timeout_seconds: int = 60,
        approval_id: str | None = None,
    ) -> Remediation:
        """Apply patches strictly inside an isolated copy and optionally run a bounded test command."""
        decision = self.policy.evaluate(
            project_id=project_id,
            action_type="create_remediation_pr",
            target=finding_id,
            autonomy_level=autonomy_level,
            approval_id=approval_id,
        )
        rem = Remediation(
            id=new_id("rem"),
            project_id=project_id,
            finding_id=finding_id,
            risk_level=decision.risk_level,
            plan={
                "files": sorted(patches.keys()),
                "allowlisted_paths": list(allowlisted_paths),
                "test_argv": list(test_argv) if test_argv else [],
                "policy_decision": decision.to_dict(),
            },
            approval_id=approval_id,
            status="proposed" if decision.allowed else "policy_blocked",
        )
        if not decision.allowed:
            self.store.save_remediation(rem)
            self.policy.record_audit(
                project_id=project_id,
                actor_type="agent",
                actor_id="remediation_engineer",
                action="remediation.prepare",
                target=finding_id,
                policy_decision=decision.decision,
                approval_id=approval_id,
                result="blocked",
                details={"reason": decision.reason},
            )
            return rem

        # Verify all target paths are allowlisted and contain no traversal.
        for rel_path in patches.keys():
            norm = Path(rel_path).as_posix()
            if norm.startswith("/") or ".." in Path(norm).parts:
                rem.status = "policy_blocked"
                rem.test_results = {"error": f"Path traversal blocked: {norm}"}
                self.store.save_remediation(rem)
                return rem
            if not any(norm == prefix or norm.startswith(prefix.rstrip("/") + "/") for prefix in allowlisted_paths):
                rem.status = "policy_blocked"
                rem.test_results = {"error": f"Path '{norm}' is outside allowlisted paths."}
                self.store.save_remediation(rem)
                return rem

        src_root = Path(repo_path).resolve()
        tmp_dir = tempfile.mkdtemp(prefix="brickai-bdi-ws-")
        try:
            ws_root = Path(tmp_dir) / "repo"
            shutil.copytree(
                src_root,
                ws_root,
                symlinks=False,
                ignore=shutil.ignore_patterns(".git", "node_modules", ".venv", "__pycache__"),
            )
            rem.status = "workspace_created"
            for rel_path, content in patches.items():
                dest, _ = resolve_within_root(rel_path, ws_root)
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(content, encoding="utf-8")

            # Honest verification: never claim tests passed unless actually executed and exit 0.
            if test_argv:
                rem.status = "testing"
                try:
                    proc = subprocess.run(
                        test_argv,
                        cwd=str(ws_root),
                        env=_stripped_env(tmp_dir),
                        stdin=subprocess.DEVNULL,
                        capture_output=True,
                        text=True,
                        timeout=timeout_seconds,
                        check=False,
                    )
                    rem.test_results = {
                        "ran": True,
                        "exit_code": proc.returncode,
                        "passed": proc.returncode == 0,
                        "stdout_excerpt": redact_secrets(proc.stdout[-2000:]),
                        "stderr_excerpt": redact_secrets(proc.stderr[-2000:]),
                    }
                    rem.status = "proposed" if proc.returncode == 0 else "failed"
                except subprocess.TimeoutExpired:
                    rem.test_results = {"ran": True, "passed": False, "error": "timeout"}
                    rem.status = "failed"
                except OSError as exc:
                    rem.test_results = {"ran": False, "passed": False, "error": str(exc)}
                    rem.status = "failed"
            else:
                rem.test_results = {"ran": False, "passed": None, "note": "No verification command executed."}
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

        self.store.save_remediation(rem)
        self.policy.record_audit(
            project_id=project_id,
            actor_type="agent",
            actor_id="remediation_engineer",
            action="remediation.prepare",
            target=finding_id,
            policy_decision="allow",
            approval_id=approval_id,
            result=rem.status,
            details={"files": sorted(patches.keys()), "tests_passed": rem.test_results.get("passed")},
        )
        return rem

    def publish_draft_pr(
        self,
        *,
        remediation: Remediation,
        provider: ProviderAdapter,
        repo_ref: str,
        default_branch: str,
        patches: dict[str, str],
        title: str,
        body: str,
    ) -> Remediation:
        """Create a dedicated branch and draft PR (never writes default branch, never auto-merges)."""
        branch_name = f"bdi/fix-{remediation.id}"
        br_res = provider.create_branch(repo_ref, branch_name, default_branch)
        if not br_res.ok:
            remediation.status = "failed"
            remediation.test_results["pr_error"] = br_res.error_message
            self.store.save_remediation(remediation)
            return remediation

        for path, content in patches.items():
            up_res = provider.upsert_file_on_branch(
                repo_ref,
                branch_name,
                path,
                content,
                f"fix(bdi): apply remediation {remediation.id} to {path}",
                default_branch=default_branch,
            )
            if not up_res.ok:
                remediation.status = "failed"
                remediation.test_results["pr_error"] = up_res.error_message
                self.store.save_remediation(remediation)
                return remediation

        pr_res = provider.create_draft_pull_request(
            repo_ref, title, body, branch_name, default_branch
        )
        if pr_res.ok and isinstance(pr_res.data, dict):
            remediation.branch_name = branch_name
            remediation.pull_request_url = str(pr_res.data.get("html_url", ""))
            remediation.status = "pr_created"
        else:
            remediation.status = "failed"
            remediation.test_results["pr_error"] = pr_res.error_message
        self.store.save_remediation(remediation)
        return remediation
