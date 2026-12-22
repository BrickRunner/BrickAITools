"""MCP tool definitions and handlers for BrickAITools DevOps Intelligence."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from brickai.devops import bdi_enabled
from brickai.devops.service import DevOpsIntelligenceService
from brickai.devops.workflow_architect import validate_github_workflow


def _tool_devops_status(args: dict[str, Any], root: Path | None) -> dict[str, Any]:
    if not bdi_enabled():
        return {"ok": False, "code": "BDI_DISABLED", "message": "BDI is disabled via BRICKAI_BDI_ENABLED."}
    svc = DevOpsIntelligenceService(root=root)
    try:
        return {"ok": True, **svc.status_summary()}
    finally:
        svc.store.close()


def _tool_devops_scan(args: dict[str, Any], root: Path | None) -> dict[str, Any]:
    if not bdi_enabled():
        return {"ok": False, "code": "BDI_DISABLED", "message": "BDI is disabled via BRICKAI_BDI_ENABLED."}
    target = args.get("path") or root
    svc = DevOpsIntelligenceService(root=root)
    try:
        proj, prof, mat = svc.scan_local_workspace(target, name=args.get("name"))
        return {
            "ok": True,
            "project": proj.to_dict(),
            "profile": prof.to_dict(),
            "maturity": mat.to_dict(),
        }
    finally:
        svc.store.close()


def _tool_devops_maturity(args: dict[str, Any], root: Path | None) -> dict[str, Any]:
    svc = DevOpsIntelligenceService(root=root)
    try:
        mat = svc.store.get_latest_maturity(str(args["project_id"]))
        if not mat:
            return {"ok": False, "code": "NOT_FOUND", "message": "Maturity assessment not found."}
        return {"ok": True, "maturity": mat.to_dict()}
    finally:
        svc.store.close()


def _tool_devops_plan_workflow(args: dict[str, Any], root: Path | None) -> dict[str, Any]:
    svc = DevOpsIntelligenceService(root=root)
    try:
        plan = svc.create_workflow_plan(
            str(args["project_id"]),
            provider=str(args.get("provider", "github")),
            target_path=str(args.get("target_path", ".github/workflows/brickai-ci.yml")),
        )
        return {"ok": True, "workflow_plan": plan.to_dict()}
    finally:
        svc.store.close()


def _tool_devops_validate_workflow(args: dict[str, Any], root: Path | None) -> dict[str, Any]:
    yaml_text = str(args.get("yaml_content", ""))
    return {"ok": True, "validation": validate_github_workflow(yaml_text)}


def _tool_devops_diagnose(args: dict[str, Any], root: Path | None) -> dict[str, Any]:
    svc = DevOpsIntelligenceService(root=root)
    try:
        finding = svc.diagnose_run(
            str(args["run_id"]),
            raw_logs=str(args.get("logs", "")),
            job_name=str(args.get("job_name", "ci")),
        )
        return {"ok": True, "finding": finding.to_dict()}
    finally:
        svc.store.close()


BDI_MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "brickai_devops_status",
        "description": "Return BrickAITools DevOps Intelligence (BDI) status, project count, pending approvals, and emergency stop state.",
        "inputSchema": {
            "type": "object",
            "properties": {"root": {"type": "string"}},
            "additionalProperties": False,
        },
    },
    {
        "name": "brickai_devops_scan",
        "description": "Perform a bounded read-only repository scan, producing a versioned ProjectProfile and 8-dimension MaturityAssessment.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "name": {"type": "string"},
                "root": {"type": "string"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "brickai_devops_maturity",
        "description": "Fetch the latest deterministic maturity assessment for a BDI project.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string"},
                "root": {"type": "string"},
            },
            "required": ["project_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "brickai_devops_plan_workflow",
        "description": "Generate a validated, least-privilege CI/CD workflow plan and diff preview for a profiled BDI project.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string"},
                "provider": {"type": "string", "default": "github"},
                "target_path": {"type": "string", "default": ".github/workflows/brickai-ci.yml"},
                "root": {"type": "string"},
            },
            "required": ["project_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "brickai_devops_validate_workflow",
        "description": "Statically validate a GitHub Actions workflow YAML against BDI security and policy checks.",
        "inputSchema": {
            "type": "object",
            "properties": {"yaml_content": {"type": "string"}},
            "required": ["yaml_content"],
            "additionalProperties": False,
        },
    },
    {
        "name": "brickai_devops_diagnose",
        "description": "Analyze redacted CI/CD logs for a failed pipeline run and return evidence-linked diagnosis.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "run_id": {"type": "string"},
                "logs": {"type": "string"},
                "job_name": {"type": "string", "default": "ci"},
                "root": {"type": "string"},
            },
            "required": ["run_id", "logs"],
            "additionalProperties": False,
        },
    },
]

BDI_MCP_HANDLERS: dict[str, Callable[[dict[str, Any], Path | None], dict[str, Any]]] = {
    "brickai_devops_status": _tool_devops_status,
    "brickai_devops_scan": _tool_devops_scan,
    "brickai_devops_maturity": _tool_devops_maturity,
    "brickai_devops_plan_workflow": _tool_devops_plan_workflow,
    "brickai_devops_validate_workflow": _tool_devops_validate_workflow,
    "brickai_devops_diagnose": _tool_devops_diagnose,
}
