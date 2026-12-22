"""HTTP JSON route dispatcher for /api/v1/devops/... mounted in brickai.ui_server."""

from __future__ import annotations

import json
import os
import re
from typing import Any

from brickai.devops import bdi_enabled
from brickai.devops.models import api_error, api_success, new_id
from brickai.devops.providers.github import GitHubProvider
from brickai.devops.service import DevOpsIntelligenceService

_RE_PROJECTS = re.compile(r"^/api/v1/devops/projects$")
_RE_PROJECT = re.compile(r"^/api/v1/devops/projects/([^/]+)$")
_RE_PROJECT_DISCONNECT = re.compile(r"^/api/v1/devops/projects/([^/]+)/connection$")
_RE_PROJECT_SCANS = re.compile(r"^/api/v1/devops/projects/([^/]+)/scans$")
_RE_PROJECT_PROFILE = re.compile(r"^/api/v1/devops/projects/([^/]+)/profile$")
_RE_PROJECT_MATURITY = re.compile(r"^/api/v1/devops/projects/([^/]+)/maturity$")
_RE_PROJECT_PLANS = re.compile(r"^/api/v1/devops/projects/([^/]+)/workflow-plans$")
_RE_PLAN = re.compile(r"^/api/v1/devops/workflow-plans/([^/]+)$")
_RE_PLAN_VALIDATE = re.compile(r"^/api/v1/devops/workflow-plans/([^/]+)/validate$")
_RE_PROJECT_PIPELINES = re.compile(r"^/api/v1/devops/projects/([^/]+)/pipelines$")
_RE_PIPELINE_DIAGNOSE = re.compile(r"^/api/v1/devops/pipelines/([^/]+)/diagnose$")
_RE_PROJECT_REMEDIATIONS = re.compile(r"^/api/v1/devops/projects/([^/]+)/remediations$")
_RE_PROJECT_RELEASES = re.compile(r"^/api/v1/devops/projects/([^/]+)/releases$")
_RE_RELEASE_EVALUATE = re.compile(r"^/api/v1/devops/releases/([^/]+)/evaluate$")
_RE_RELEASE_DEPLOY = re.compile(r"^/api/v1/devops/releases/([^/]+)/deploy$")
_RE_DEP_ROLLBACK = re.compile(r"^/api/v1/devops/deployments/([^/]+)/rollback-request$")
_RE_APPROVALS = re.compile(r"^/api/v1/devops/approvals$")
_RE_APPROVAL_DECIDE = re.compile(r"^/api/v1/devops/approvals/([^/]+)/decision$")
_RE_WEBHOOK = re.compile(r"^/api/v1/devops/webhooks/([^/]+)$")
_RE_STATUS = re.compile(r"^/api/v1/devops/status$")
_RE_AUDIT = re.compile(r"^/api/v1/devops/audit$")
_RE_TEMPLATES = re.compile(r"^/api/v1/devops/templates$")


def handle_devops_request(
    service: DevOpsIntelligenceService,
    *,
    method: str,
    path: str,
    query: dict[str, list[str]] | None = None,
    raw_body: bytes = b"",
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, Any]] | None:
    """Dispatch a /api/v1/devops/... HTTP request. Returns None if path is not a BDI route."""
    if not path.startswith("/api/v1/devops/"):
        return None

    corr = new_id("corr")
    if not bdi_enabled():
        return 503, api_error("BDI_DISABLED", "DevOps Intelligence feature flag is disabled.", correlation_id=corr)

    q = query or {}
    hdrs = {k.lower(): v for k, v in (headers or {}).items()}

    def _body_json() -> dict[str, Any]:
        if not raw_body:
            return {}
        data = json.loads(raw_body.decode("utf-8", errors="replace"))
        return data if isinstance(data, dict) else {}

    try:
        if method == "GET" and _RE_STATUS.match(path):
            return 200, api_success(service.status_summary(), correlation_id=corr)

        if method == "GET" and _RE_TEMPLATES.match(path):
            return 200, api_success([t.to_dict() for t in service.templates.list_templates()], correlation_id=corr)

        if method == "GET" and _RE_AUDIT.match(path):
            pid = (q.get("project_id") or [None])[0]
            events = [e.to_dict() for e in service.store.list_audit_events(pid, limit=100)]
            return 200, api_success(events, correlation_id=corr)

        if _RE_PROJECTS.match(path):
            if method == "GET":
                projects = [p.to_dict() for p in service.store.list_projects()]
                return 200, api_success(projects, correlation_id=corr)
            if method == "POST":
                body = _body_json()
                proj = service.connect_project(
                    name=str(body.get("name", "")).strip() or "unnamed",
                    provider=str(body.get("provider", "local")),
                    repository_url=str(body.get("repository_url", str(service.root))),
                    default_branch=str(body.get("default_branch", "main")),
                    autonomy_level=str(body.get("autonomy_level", "L1")),
                )
                return 201, api_success(proj.to_dict(), correlation_id=corr)

        m = _RE_PROJECT.match(path)
        if m and method == "GET":
            proj = service.store.get_project(m.group(1))
            if not proj:
                return 404, api_error("NOT_FOUND", "Project not found.", correlation_id=corr)
            return 200, api_success(proj.to_dict(), correlation_id=corr)

        m = _RE_PROJECT_DISCONNECT.match(path)
        if m and method == "DELETE":
            ok = service.store.disconnect_project(m.group(1))
            if not ok:
                return 404, api_error("NOT_FOUND", "Project not found.", correlation_id=corr)
            return 200, api_success({"disconnected": True, "project_id": m.group(1)}, correlation_id=corr)

        m = _RE_PROJECT_SCANS.match(path)
        if m and method == "POST":
            body = _body_json()
            profile, assessment = service.scan_project(
                m.group(1),
                repo_ref=body.get("repo_ref"),
            )
            return 201, api_success(
                {"profile": profile.to_dict(), "maturity": assessment.to_dict()},
                correlation_id=corr,
            )

        m = _RE_PROJECT_PROFILE.match(path)
        if m and method == "GET":
            profile = service.store.get_latest_profile(m.group(1))
            if not profile:
                return 404, api_error("NOT_FOUND", "Project profile not found.", correlation_id=corr)
            return 200, api_success(profile.to_dict(), correlation_id=corr)

        m = _RE_PROJECT_MATURITY.match(path)
        if m and method == "GET":
            mat = service.store.get_latest_maturity(m.group(1))
            if not mat:
                return 404, api_error("NOT_FOUND", "Maturity assessment not found.", correlation_id=corr)
            return 200, api_success(mat.to_dict(), correlation_id=corr)

        m = _RE_PROJECT_PLANS.match(path)
        if m and method == "POST":
            body = _body_json()
            plan = service.create_workflow_plan(
                m.group(1),
                provider=str(body.get("provider", "github")),
                target_path=str(body.get("target_path", ".github/workflows/brickai-ci.yml")),
            )
            return 201, api_success(plan.to_dict(), correlation_id=corr)

        m = _RE_PLAN.match(path)
        if m and method == "GET":
            plan = service.store.get_workflow_plan(m.group(1))
            if not plan:
                return 404, api_error("NOT_FOUND", "Workflow plan not found.", correlation_id=corr)
            return 200, api_success(plan.to_dict(), correlation_id=corr)

        m = _RE_PLAN_VALIDATE.match(path)
        if m and method == "POST":
            plan = service.store.get_workflow_plan(m.group(1))
            if not plan:
                return 404, api_error("NOT_FOUND", "Workflow plan not found.", correlation_id=corr)
            res = service.workflow_architect.validate_plan(plan)
            service.store.save_workflow_plan(plan)
            return 200, api_success(res, correlation_id=corr)

        m = _RE_PROJECT_PIPELINES.match(path)
        if m and method == "GET":
            runs = service.pipeline_monitor.list_runs_with_freshness(m.group(1))
            return 200, api_success(runs, correlation_id=corr)

        m = _RE_PIPELINE_DIAGNOSE.match(path)
        if m and method == "POST":
            body = _body_json()
            finding = service.diagnose_run(
                m.group(1),
                raw_logs=str(body.get("logs", "")),
                job_name=str(body.get("job_name", "ci")),
            )
            return 200, api_success(finding.to_dict(), correlation_id=corr)

        m = _RE_PROJECT_REMEDIATIONS.match(path)
        if m and method == "GET":
            rems = [r.to_dict() for r in service.store.list_remediations(m.group(1))]
            return 200, api_success(rems, correlation_id=corr)

        m = _RE_PROJECT_RELEASES.match(path)
        if m and method == "GET":
            rels = [r.to_dict() for r in service.store.list_releases(m.group(1))]
            return 200, api_success(rels, correlation_id=corr)

        m = _RE_RELEASE_EVALUATE.match(path)
        if m and method == "POST":
            body = _body_json()
            ev = service.release_manager.evaluate_gate(
                m.group(1),
                tests_passed=bool(body.get("tests_passed", False)),
                require_sbom=bool(body.get("require_sbom", False)),
            )
            return 200, api_success(ev, correlation_id=corr)

        m = _RE_RELEASE_DEPLOY.match(path)
        if m and method == "POST":
            body = _body_json()
            dep, decision = service.release_manager.deploy(
                release_id=m.group(1),
                environment_id=str(body.get("environment_id", "staging")),
                strategy=str(body.get("strategy", "rolling")),
                approval_id=body.get("approval_id"),
            )
            status_code = 202 if decision["allowed"] else 403
            return status_code, api_success(
                {"deployment": dep.to_dict(), "policy_decision": decision},
                correlation_id=corr,
            )

        m = _RE_DEP_ROLLBACK.match(path)
        if m and method == "POST":
            body = _body_json()
            dep, decision = service.release_manager.request_rollback(
                deployment_id=m.group(1),
                reason=str(body.get("reason", "Manual rollback requested")),
                approval_id=body.get("approval_id"),
            )
            return (202 if decision["allowed"] else 403), api_success(
                {"deployment": dep.to_dict(), "policy_decision": decision},
                correlation_id=corr,
            )

        if _RE_APPROVALS.match(path) and method == "GET":
            pid = (q.get("project_id") or [None])[0]
            st = (q.get("status") or [None])[0]
            items = [a.to_dict() for a in service.store.list_approvals(project_id=pid, status=st)]
            return 200, api_success(items, correlation_id=corr)

        m = _RE_APPROVAL_DECIDE.match(path)
        if m and method == "POST":
            body = _body_json()
            appr = service.policy.decide_approval(
                m.group(1),
                decision=str(body.get("decision", "")),
                approver_id=str(body.get("approver_id", "user")),
                reason=str(body.get("reason", "")),
            )
            return 200, api_success(appr.to_dict(), correlation_id=corr)

        m = _RE_WEBHOOK.match(path)
        if m and method == "POST":
            provider_name = m.group(1)
            if provider_name != "github":
                return 400, api_error("UNSUPPORTED_PROVIDER", f"Unsupported webhook provider: {provider_name}", correlation_id=corr)
            project_id = (q.get("project_id") or ["default"])[0]
            secret = os.environ.get("BRICKAI_GITHUB_WEBHOOK_SECRET", "")
            res = service.pipeline_monitor.ingest_webhook(
                provider=GitHubProvider(),
                project_id=project_id,
                payload=raw_body,
                headers=hdrs,
                secret=secret,
                correlation_id=corr,
            )
            if not res.get("accepted"):
                return 401, api_error(
                    str(res.get("error_code", "WEBHOOK_REJECTED")).upper(),
                    str(res.get("error_message", "Webhook rejected.")),
                    correlation_id=corr,
                )
            return 202, api_success(res, correlation_id=corr)

        return 404, api_error("NOT_FOUND", f"Unknown BDI endpoint: {method} {path}", correlation_id=corr)
    except KeyError as exc:
        return 404, api_error("NOT_FOUND", str(exc), correlation_id=corr)
    except ValueError as exc:
        return 400, api_error("BAD_REQUEST", str(exc), correlation_id=corr)
    except Exception as exc:
        return 500, api_error("INTERNAL_ERROR", f"{type(exc).__name__}: {exc}", correlation_id=corr)
