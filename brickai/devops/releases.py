"""Security finding normalization, release gate evaluation, deployments & rollbacks."""

from __future__ import annotations

import hashlib
from typing import Any

from brickai.core.policy_guard import redact_secrets
from brickai.devops.models import Deployment, Release, SecurityFinding, new_id, utc_now_iso
from brickai.devops.policy import PolicyEngine
from brickai.devops.storage import DevOpsStore

_SEVERITY_MAP: dict[str, str] = {
    "critical": "critical",
    "error": "high",
    "high": "high",
    "warning": "medium",
    "medium": "medium",
    "note": "low",
    "low": "low",
    "info": "low",
}


class SecurityNormalizer:
    """Normalizes findings from security_audit or external scanners preserving original IDs."""

    def __init__(self, store: DevOpsStore) -> None:
        self.store = store

    def ingest_findings(
        self,
        *,
        project_id: str,
        scanner: str,
        raw_findings: list[dict[str, Any]],
    ) -> list[SecurityFinding]:
        saved: list[SecurityFinding] = []
        for item in raw_findings:
            orig_id = str(
                item.get("id")
                or item.get("rule_id")
                or item.get("check_id")
                or hashlib.sha256(str(item).encode("utf-8")).hexdigest()[:12]
            )
            sev_raw = str(item.get("severity", "medium")).lower()
            sev = _SEVERITY_MAP.get(sev_raw, "medium")
            finding = SecurityFinding(
                id=new_id("sec"),
                project_id=project_id,
                scanner=scanner,
                scanner_finding_id=orig_id,
                category=str(item.get("category", "security")),
                severity=sev,
                package_or_file=redact_secrets(str(item.get("path") or item.get("package") or "")),
                description=redact_secrets(str(item.get("message") or item.get("description") or "")),
                evidence={k: redact_secrets(str(v)) for k, v in item.items() if k != "raw"},
            )
            saved.append(self.store.upsert_security_finding(finding))
        return saved


class ReleaseManager:
    """Manages immutable release candidates, policy gates, approvals, and rollback requests."""

    def __init__(self, store: DevOpsStore, policy: PolicyEngine) -> None:
        self.store = store
        self.policy = policy

    def create_candidate(
        self,
        *,
        project_id: str,
        version: str,
        commit_sha: str,
        artifact_digest: str,
        provenance_ref: str = "",
        sbom_ref: str = "",
    ) -> Release:
        release = Release(
            id=new_id("rel"),
            project_id=project_id,
            version=version,
            commit_sha=commit_sha,
            artifact_digest=artifact_digest,
            provenance_ref=provenance_ref,
            sbom_ref=sbom_ref,
            status="candidate",
        )
        return self.store.save_release(release)

    def evaluate_gate(
        self,
        release_id: str,
        *,
        tests_passed: bool = False,
        require_sbom: bool = False,
    ) -> dict[str, Any]:
        release = self.store.get_release(release_id)
        if not release:
            raise KeyError(f"Release not found: {release_id}")

        blockers: list[str] = []
        if not release.artifact_digest or release.artifact_digest.endswith(":latest"):
            blockers.append("Artifact must be identified by an immutable digest, not a mutable tag.")
        if not tests_passed:
            blockers.append("Required tests have not passed for this release candidate.")
        if require_sbom and not release.sbom_ref:
            blockers.append("SBOM reference is required by policy.")

        open_sec = [
            f
            for f in self.store.list_security_findings(release.project_id)
            if f.status == "open" and f.severity in {"critical", "high"}
        ]
        if open_sec:
            blockers.append(f"{len(open_sec)} open critical/high security finding(s) block release.")

        eligible = len(blockers) == 0
        evaluation = {
            "eligible": eligible,
            "blockers": blockers,
            "artifact_digest": release.artifact_digest,
            "provenance_present": bool(release.provenance_ref),
            "sbom_present": bool(release.sbom_ref),
            "evaluated_at": utc_now_iso(),
        }
        release.gate_evaluation = evaluation
        release.status = "eligible" if eligible else "blocked"
        self.store.save_release(release)
        return evaluation

    def deploy(
        self,
        *,
        release_id: str,
        environment_id: str,
        strategy: str = "rolling",
        approval_id: str | None = None,
        actor_id: str = "user",
    ) -> tuple[Deployment, dict[str, Any]]:
        release = self.store.get_release(release_id)
        if not release:
            raise KeyError(f"Release not found: {release_id}")

        action_type = (
            "production_deployment" if environment_id.lower() in {"prod", "production"} else "staging_deployment"
        )
        decision = self.policy.evaluate(
            project_id=release.project_id,
            action_type=action_type,
            target=f"{release.id}:{environment_id}",
            environment=environment_id,
            approval_id=approval_id,
            action_details={"artifact_digest": release.artifact_digest, "strategy": strategy},
        )
        status = "pending" if decision.allowed else "awaiting_approval"
        dep = Deployment(
            id=new_id("dep"),
            release_id=release.id,
            project_id=release.project_id,
            environment_id=environment_id,
            provider_deployment_id="",
            strategy=strategy,
            status=status,
            approval_id=approval_id if decision.allowed else None,
        )
        self.store.save_deployment(dep)
        self.policy.record_audit(
            project_id=release.project_id,
            actor_type="user",
            actor_id=actor_id,
            action=f"deployment.{action_type}",
            target=dep.id,
            policy_decision=decision.decision,
            approval_id=approval_id,
            result=status,
            details={"environment": environment_id, "artifact_digest": release.artifact_digest},
        )
        return dep, decision.to_dict()

    def request_rollback(
        self,
        *,
        deployment_id: str,
        reason: str,
        actor_id: str = "user",
        approval_id: str | None = None,
    ) -> tuple[Deployment, dict[str, Any]]:
        dep = self.store.get_deployment(deployment_id)
        if not dep:
            raise KeyError(f"Deployment not found: {deployment_id}")
        decision = self.policy.evaluate(
            project_id=dep.project_id,
            action_type="rollback_request",
            target=dep.id,
            environment=dep.environment_id,
            approval_id=approval_id,
            action_details={"reason": reason},
        )
        if decision.allowed:
            dep.status = "rolling_back"
            self.store.save_deployment(dep)
        self.policy.record_audit(
            project_id=dep.project_id,
            actor_type="user",
            actor_id=actor_id,
            action="deployment.rollback_request",
            target=dep.id,
            policy_decision=decision.decision,
            approval_id=approval_id,
            result="rolling_back" if decision.allowed else "awaiting_approval",
            details={"reason": reason},
        )
        return dep, decision.to_dict()
