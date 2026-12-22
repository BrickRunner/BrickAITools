"""CLI subcommand registration and dispatcher for `brickai devops`."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from brickai.devops import bdi_enabled
from brickai.devops.service import DevOpsIntelligenceService


def register_devops_parser(subparsers: Any, json_parent: argparse.ArgumentParser) -> None:
    p_devops = subparsers.add_parser(
        "devops",
        parents=[json_parent],
        help="BrickAITools DevOps Intelligence (BDI) control plane commands.",
    )
    dev_sub = p_devops.add_subparsers(dest="devops_cmd", required=True)

    p_status = dev_sub.add_parser("status", parents=[json_parent], help="Show BDI status summary.")
    p_status.add_argument("--root", type=Path, default=None)

    p_connect = dev_sub.add_parser("connect", parents=[json_parent], help="Connect a repository.")
    p_connect.add_argument("--name", required=True, help="Project name.")
    p_connect.add_argument("--provider", choices=["local", "github"], default="local")
    p_connect.add_argument("--url", required=True, help="Local path or GitHub owner/repo.")
    p_connect.add_argument("--branch", default="main", help="Default branch.")
    p_connect.add_argument("--autonomy", choices=["L0", "L1", "L2", "L3"], default="L1")
    p_connect.add_argument("--root", type=Path, default=None)

    p_scan = dev_sub.add_parser("scan", parents=[json_parent], help="Read-only scan & maturity assessment.")
    p_scan.add_argument("--project-id", default=None, help="Existing project ID (optional for local scan).")
    p_scan.add_argument("--path", type=Path, default=None, help="Local repository path to scan.")
    p_scan.add_argument("--name", default=None, help="Optional project name for local scan.")
    p_scan.add_argument("--root", type=Path, default=None)

    p_profile = dev_sub.add_parser("profile", parents=[json_parent], help="Show latest project profile.")
    p_profile.add_argument("project_id")
    p_profile.add_argument("--root", type=Path, default=None)

    p_mat = dev_sub.add_parser("maturity", parents=[json_parent], help="Show latest maturity assessment.")
    p_mat.add_argument("project_id")
    p_mat.add_argument("--root", type=Path, default=None)

    p_plan = dev_sub.add_parser("plan", parents=[json_parent], help="Generate a validated CI/CD workflow plan.")
    p_plan.add_argument("project_id")
    p_plan.add_argument("--provider", default="github")
    p_plan.add_argument("--target-path", default=".github/workflows/brickai-ci.yml")
    p_plan.add_argument("--root", type=Path, default=None)

    p_validate = dev_sub.add_parser("validate", parents=[json_parent], help="Validate a generated workflow plan.")
    p_validate.add_argument("plan_id")
    p_validate.add_argument("--root", type=Path, default=None)

    p_tpl = dev_sub.add_parser("templates", parents=[json_parent], help="List versioned workflow templates.")
    p_tpl.add_argument("--provider", default=None)
    p_tpl.add_argument("--root", type=Path, default=None)

    p_pipe = dev_sub.add_parser("pipelines", parents=[json_parent], help="List tracked pipeline runs.")
    p_pipe.add_argument("project_id")
    p_pipe.add_argument("--root", type=Path, default=None)

    p_diag = dev_sub.add_parser("diagnose", parents=[json_parent], help="Diagnose a failed pipeline run.")
    p_diag.add_argument("run_id")
    p_diag.add_argument("--logs", required=True, help="Path to log file or inline text.")
    p_diag.add_argument("--job", default="ci")
    p_diag.add_argument("--root", type=Path, default=None)

    p_audit = dev_sub.add_parser("audit", parents=[json_parent], help="List append-only audit events.")
    p_audit.add_argument("--project-id", default=None)
    p_audit.add_argument("--limit", type=int, default=50)
    p_audit.add_argument("--root", type=Path, default=None)

    p_appr = dev_sub.add_parser("approvals", parents=[json_parent], help="List approval requests.")
    p_appr.add_argument("--project-id", default=None)
    p_appr.add_argument("--status", default=None)
    p_appr.add_argument("--root", type=Path, default=None)

    p_es = dev_sub.add_parser("emergency-stop", parents=[json_parent], help="Toggle global emergency stop.")
    p_es.add_argument("state", choices=["on", "off", "status"])
    p_es.add_argument("--reason", default="")
    p_es.add_argument("--root", type=Path, default=None)


def run_devops_cli(args: argparse.Namespace, workspace: Path) -> tuple[dict[str, Any], str, int]:
    """Execute a `brickai devops` subcommand. Returns (payload, text, exit_code)."""
    if not bdi_enabled():
        payload = {"ok": False, "code": "BDI_DISABLED", "message": "BRICKAI_BDI_ENABLED is disabled."}
        return payload, "ERROR: BDI is disabled via BRICKAI_BDI_ENABLED.", 1

    svc = DevOpsIntelligenceService(root=workspace)
    try:
        sub = args.devops_cmd
        if sub == "status":
            data = svc.status_summary()
            text = (
                f"BDI v{data['bdi_version']} | projects={data['project_count']} "
                f"| pending_approvals={data['pending_approvals']} "
                f"| emergency_stop={data['emergency_stop']}"
            )
            return {"ok": True, **data}, text, 0

        if sub == "connect":
            proj = svc.connect_project(
                name=args.name,
                provider=args.provider,
                repository_url=args.url,
                default_branch=args.branch,
                autonomy_level=args.autonomy,
            )
            return {"ok": True, "project": proj.to_dict()}, json.dumps(proj.to_dict(), indent=2), 0

        if sub == "scan":
            if args.project_id:
                prof, mat = svc.scan_project(args.project_id, repo_ref=str(args.path) if args.path else None)
                payload = {"ok": True, "profile": prof.to_dict(), "maturity": mat.to_dict()}
            else:
                target = args.path or workspace
                proj, prof, mat = svc.scan_local_workspace(target, name=args.name)
                payload = {
                    "ok": True,
                    "project": proj.to_dict(),
                    "profile": prof.to_dict(),
                    "maturity": mat.to_dict(),
                }
            text = (
                f"Scanned project_type={prof.detected_stack.get('project_type')} "
                f"(v{prof.profile_version}), profile_id={prof.id}, maturity_id={mat.id}"
            )
            return payload, text, 0

        if sub == "profile":
            prof = svc.store.get_latest_profile(args.project_id)
            if not prof:
                return {"ok": False, "code": "NOT_FOUND", "message": "Profile not found."}, "Profile not found.", 1
            return {"ok": True, "profile": prof.to_dict()}, json.dumps(prof.to_dict(), indent=2), 0

        if sub == "maturity":
            mat = svc.store.get_latest_maturity(args.project_id)
            if not mat:
                return {"ok": False, "code": "NOT_FOUND", "message": "Maturity assessment not found."}, "Maturity assessment not found.", 1
            return {"ok": True, "maturity": mat.to_dict()}, json.dumps(mat.to_dict(), indent=2), 0

        if sub == "plan":
            plan = svc.create_workflow_plan(
                args.project_id,
                provider=args.provider,
                target_path=args.target_path,
            )
            text = f"Plan {plan.id} status={plan.status} templates={plan.template_ids}\n{plan.diff_preview}"
            return {"ok": True, "workflow_plan": plan.to_dict()}, text, 0

        if sub == "validate":
            plan = svc.store.get_workflow_plan(args.plan_id)
            if not plan:
                return {"ok": False, "code": "NOT_FOUND", "message": "Workflow plan not found."}, "Workflow plan not found.", 1
            res = svc.workflow_architect.validate_plan(plan)
            svc.store.save_workflow_plan(plan)
            code = 0 if res["valid"] else 1
            return {"ok": res["valid"], "validation": res}, json.dumps(res, indent=2), code

        if sub == "templates":
            items = [t.to_dict() for t in svc.templates.list_templates(provider=args.provider)]
            return {"ok": True, "templates": items}, json.dumps(items, indent=2), 0

        if sub == "pipelines":
            runs = svc.pipeline_monitor.list_runs_with_freshness(args.project_id)
            return {"ok": True, "runs": runs}, json.dumps(runs, indent=2), 0

        if sub == "diagnose":
            log_path = Path(args.logs)
            raw_logs = log_path.read_text(encoding="utf-8", errors="replace") if log_path.is_file() else args.logs
            finding = svc.diagnose_run(args.run_id, raw_logs=raw_logs, job_name=args.job)
            return {"ok": True, "finding": finding.to_dict()}, json.dumps(finding.to_dict(), indent=2), 0

        if sub == "audit":
            events = [e.to_dict() for e in svc.store.list_audit_events(args.project_id, limit=args.limit)]
            return {"ok": True, "events": events}, json.dumps(events, indent=2), 0

        if sub == "approvals":
            items = [a.to_dict() for a in svc.store.list_approvals(project_id=args.project_id, status=args.status)]
            return {"ok": True, "approvals": items}, json.dumps(items, indent=2), 0

        if sub == "emergency-stop":
            if args.state == "status":
                stopped = svc.policy.is_emergency_stopped()
                return {"ok": True, "emergency_stop": stopped}, f"emergency_stop={stopped}", 0
            enabled = args.state == "on"
            svc.policy.set_emergency_stop(enabled, reason=args.reason)
            return {"ok": True, "emergency_stop": enabled}, f"emergency_stop={enabled}", 0

        return {"ok": False, "code": "UNKNOWN_CMD", "message": f"Unknown devops command: {sub}"}, f"Unknown command: {sub}", 2
    finally:
        svc.store.close()
