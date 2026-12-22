"""High-level DevOpsIntelligenceService facade used by CLI, MCP, and Web UI API."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from brickai.core.paths import repo_root
from brickai.devops.diagnostics import FailureDiagnostician
from brickai.devops.maturity import MaturityEngine
from brickai.devops.models import (
    DomainEvent,
    MaturityAssessment,
    PipelineFinding,
    Project,
    ProjectProfile,
    Release,
    Remediation,
    WorkflowPlan,
    new_id,
    utc_now_iso,
)
from brickai.devops.observability import ObservabilityManager
from brickai.devops.pipeline_monitor import PipelineOrchestrator
from brickai.devops.policy import PolicyEngine
from brickai.devops.profiler import ProjectProfiler
from brickai.devops.providers.base import ProviderAdapter, ScanLimits
from brickai.devops.providers.github import GitHubProvider
from brickai.devops.providers.local import LocalRepoProvider
from brickai.devops.releases import ReleaseManager, SecurityNormalizer
from brickai.devops.remediation import RemediationEngine
from brickai.devops.storage import DevOpsStore
from brickai.devops.templates import TemplateRegistry
from brickai.devops.workflow_architect import WorkflowArchitect


class DevOpsIntelligenceService:
    """Coordinates all BDI domain modules with policy checks, audit trail, and events."""

    def __init__(
        self,
        *,
        db_path: Path | str | None = None,
        root: Path | str | None = None,
    ) -> None:
        self.root = Path(root).resolve() if root is not None else repo_root().resolve()
        self.store = DevOpsStore(db_path or (self.root / ".brickai" / "devops.sqlite3"))
        self.policy = PolicyEngine(self.store)
        self.maturity_engine = MaturityEngine()
        self.templates = TemplateRegistry()
        self.workflow_architect = WorkflowArchitect(self.templates)
        self.pipeline_monitor = PipelineOrchestrator(self.store)
        self.diagnostician = FailureDiagnostician()
        self.remediation_engine = RemediationEngine(self.store, self.policy)
        self.security_normalizer = SecurityNormalizer(self.store)
        self.release_manager = ReleaseManager(self.store, self.policy)
        self.observability = ObservabilityManager(self.store)

    def _emit(self, event_type: str, project_id: str, payload: dict[str, Any], *, source: str = "bdi") -> None:
        self.store.emit_event(
            DomainEvent(
                id=new_id("evt"),
                event_type=event_type,
                schema_version="1.0",
                occurred_at=utc_now_iso(),
                project_id=project_id,
                correlation_id=new_id("corr"),
                source=source,
                payload=payload,
            )
        )

    def _make_provider(self, provider: str, *, token: str | None = None) -> ProviderAdapter:
        if provider == "local":
            return LocalRepoProvider()
        if provider == "github":
            return GitHubProvider(token=token)
        raise ValueError(f"Unsupported provider: {provider!r}")

    def connect_project(
        self,
        *,
        name: str,
        provider: str,
        repository_url: str,
        provider_project_id: str = "",
        default_branch: str = "main",
        autonomy_level: str = "L1",
        actor_id: str = "user",
    ) -> Project:
        if autonomy_level not in {"L0", "L1", "L2", "L3"}:
            raise ValueError("autonomy_level must be one of L0, L1, L2, L3 (L4 is disabled by default).")
        proj = Project(
            id=new_id("prj"),
            name=name,
            provider=provider,
            provider_project_id=provider_project_id or name,
            repository_url=repository_url,
            default_branch=default_branch,
            connection_id=new_id("conn"),
            status="connected",
            autonomy_level=autonomy_level,
        )
        self.store.save_project(proj)
        self.policy.record_audit(
            project_id=proj.id,
            actor_type="user",
            actor_id=actor_id,
            action="project.connect",
            target=proj.repository_url,
            policy_decision="allow",
            result="connected",
        )
        self._emit("project.connected", proj.id, {"provider": provider, "name": name})
        return proj

    def scan_project(
        self,
        project_id: str,
        *,
        provider_adapter: ProviderAdapter | None = None,
        repo_ref: str | None = None,
        token: str | None = None,
        limits: ScanLimits | None = None,
        actor_id: str = "user",
    ) -> tuple[ProjectProfile, MaturityAssessment]:
        proj = self.store.get_project(project_id)
        if not proj:
            raise KeyError(f"Project not found: {project_id}")
        adapter = provider_adapter or self._make_provider(proj.provider, token=token)
        target_ref = repo_ref or proj.repository_url
        profiler = ProjectProfiler(adapter)
        version = self.store.next_profile_version(proj.id)
        profile = profiler.scan(
            project_id=proj.id,
            repo_ref=target_ref,
            profile_version=version,
            limits=limits,
        )
        self.store.save_profile(profile)
        assessment = self.maturity_engine.assess(profile)
        self.store.save_maturity(assessment)
        proj.status = "active"
        self.store.save_project(proj)
        self.policy.record_audit(
            project_id=proj.id,
            actor_type="user",
            actor_id=actor_id,
            action="project.scan",
            target=proj.id,
            policy_decision="allow",
            result="completed",
            details={"profile_version": version, "project_type": profile.detected_stack.get("project_type")},
        )
        self._emit("project.profile.updated", proj.id, {"profile_id": profile.id, "version": version})
        return profile, assessment

    def scan_local_workspace(
        self,
        path: Path | str | None = None,
        *,
        name: str | None = None,
        actor_id: str = "user",
    ) -> tuple[Project, ProjectProfile, MaturityAssessment]:
        target = Path(path).resolve() if path is not None else self.root
        proj = self.connect_project(
            name=name or target.name,
            provider="local",
            repository_url=str(target),
            actor_id=actor_id,
        )
        profile, assessment = self.scan_project(
            proj.id,
            provider_adapter=LocalRepoProvider(),
            repo_ref=str(target),
            actor_id=actor_id,
        )
        return proj, profile, assessment

    def create_workflow_plan(
        self,
        project_id: str,
        *,
        provider: str = "github",
        target_path: str = ".github/workflows/brickai-ci.yml",
        existing_workflows: dict[str, str] | None = None,
        actor_id: str = "user",
    ) -> WorkflowPlan:
        profile = self.store.get_latest_profile(project_id)
        if not profile:
            raise KeyError(f"No profile found for project '{project_id}'. Run a scan first.")
        plan = self.workflow_architect.create_plan(
            profile,
            provider=provider,
            target_path=target_path,
            existing_workflows=existing_workflows,
        )
        self.store.save_workflow_plan(plan)
        self.policy.record_audit(
            project_id=project_id,
            actor_type="agent",
            actor_id="workflow_architect",
            action="workflow.plan.created",
            target=plan.id,
            policy_decision="allow",
            result=plan.status,
            details={"requested_by": actor_id, "template_ids": plan.template_ids},
        )
        self._emit("workflow.plan.created", project_id, {"plan_id": plan.id, "status": plan.status})
        return plan

    def apply_workflow_plan(
        self,
        plan_id: str,
        *,
        provider_adapter: ProviderAdapter,
        repo_ref: str,
        default_branch: str = "main",
        approval_id: str | None = None,
        actor_id: str = "user",
    ) -> dict[str, Any]:
        plan = self.store.get_workflow_plan(plan_id)
        if not plan:
            raise KeyError(f"Workflow plan not found: {plan_id}")
        proj = self.store.get_project(plan.project_id)
        if not proj:
            raise KeyError(f"Project not found: {plan.project_id}")

        validation = self.workflow_architect.validate_plan(plan)
        if not validation["valid"]:
            self.store.save_workflow_plan(plan)
            return {"applied": False, "error_code": "WORKFLOW_INVALID", "validation": validation}

        decision = self.policy.evaluate(
            project_id=proj.id,
            action_type="create_draft_pr",
            target=plan.id,
            autonomy_level=proj.autonomy_level,
            approval_id=approval_id,
        )
        if not decision.allowed:
            return {"applied": False, "error_code": decision.code, "policy_decision": decision.to_dict()}

        branch_name = f"bdi/workflow-{plan.id}"
        br_res = provider_adapter.create_branch(repo_ref, branch_name, default_branch)
        if not br_res.ok:
            return {"applied": False, "error_code": br_res.error_code, "message": br_res.error_message}

        for path, content in plan.generated_files.items():
            up = provider_adapter.upsert_file_on_branch(
                repo_ref,
                branch_name,
                path,
                content,
                f"ci(bdi): add validated workflow plan {plan.id}",
                default_branch=default_branch,
            )
            if not up.ok:
                return {"applied": False, "error_code": up.error_code, "message": up.error_message}

        pr_res = provider_adapter.create_draft_pull_request(
            repo_ref,
            f"ci: add BDI workflow plan ({', '.join(plan.template_ids)})",
            "Generated and validated by BrickAITools DevOps Intelligence (BDI).\n\nReview diff and checks before merging.",
            branch_name,
            default_branch,
        )
        if not pr_res.ok:
            return {"applied": False, "error_code": pr_res.error_code, "message": pr_res.error_message}

        plan.status = "applied"
        self.store.save_workflow_plan(plan)
        pr_url = str((pr_res.data or {}).get("html_url", ""))
        self.policy.record_audit(
            project_id=proj.id,
            actor_type="user",
            actor_id=actor_id,
            action="workflow.plan.applied",
            target=plan.id,
            policy_decision="allow",
            approval_id=approval_id,
            result="draft_pr_created",
            details={"branch": branch_name, "pr_url": pr_url},
        )
        self._emit("workflow.applied", proj.id, {"plan_id": plan.id, "branch": branch_name, "pr_url": pr_url})
        return {"applied": True, "branch": branch_name, "pull_request_url": pr_url, "plan_status": plan.status}

    def diagnose_run(self, run_id: str, *, raw_logs: str, job_name: str = "ci") -> PipelineFinding:
        run = self.store.get_pipeline_run(run_id)
        if not run:
            raise KeyError(f"Pipeline run not found: {run_id}")
        finding = self.diagnostician.diagnose(run=run, raw_logs=raw_logs, job_name=job_name)
        self.store.save_pipeline_finding(finding, project_id=run.project_id)
        self.policy.record_audit(
            project_id=run.project_id,
            actor_type="agent",
            actor_id="pipeline_diagnostician",
            action="pipeline.diagnose",
            target=run.id,
            policy_decision="allow",
            result=finding.category,
        )
        return finding

    def status_summary(self) -> dict[str, Any]:
        projects = self.store.list_projects(limit=100)
        pending_approvals = self.store.list_approvals(status="pending", limit=100)
        return {
            "bdi_version": "1.0.0",
            "emergency_stop": self.policy.is_emergency_stopped(),
            "db_path": str(self.store.db_path),
            "project_count": len(projects),
            "pending_approvals": len(pending_approvals),
            "templates_count": len(self.templates.list_templates()),
            "projects": [p.to_dict() for p in projects[:10]],
        }
