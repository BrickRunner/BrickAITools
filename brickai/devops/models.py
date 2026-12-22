"""Core domain models, state machines, and API envelope helpers for BDI."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


def utc_now_iso() -> str:
    """Return the current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def new_id(prefix: str) -> str:
    """Generate a stable prefixed identifier."""
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


# --- Valid lifecycle states (Section 2.6) ---

PROJECT_STATES: frozenset[str] = frozenset(
    {
        "pending_connection",
        "connected",
        "scanning",
        "active",
        "degraded",
        "disconnected",
        "error",
    }
)

WORKFLOW_PLAN_STATES: frozenset[str] = frozenset(
    {
        "draft",
        "validating",
        "valid",
        "invalid",
        "approved",
        "applied",
        "superseded",
    }
)

PIPELINE_STATES: frozenset[str] = frozenset(
    {
        "queued",
        "in_progress",
        "success",
        "failure",
        "cancelled",
        "timed_out",
        "unknown",
    }
)

REMEDIATION_STATES: frozenset[str] = frozenset(
    {
        "proposed",
        "policy_blocked",
        "awaiting_approval",
        "workspace_created",
        "testing",
        "pr_created",
        "rejected",
        "merged",
        "closed",
        "failed",
    }
)

DEPLOYMENT_STATES: frozenset[str] = frozenset(
    {
        "pending",
        "awaiting_approval",
        "in_progress",
        "healthy",
        "degraded",
        "failed",
        "rolling_back",
        "rolled_back",
        "unknown",
    }
)

AUTONOMY_LEVELS: tuple[str, ...] = ("L0", "L1", "L2", "L3", "L4")
RISK_LEVELS: tuple[str, ...] = ("low", "medium", "high", "critical")
APPROVAL_STATUSES: frozenset[str] = frozenset({"pending", "approved", "rejected", "expired", "invalidated"})


def _to_dict(obj: Any) -> dict[str, Any]:
    return asdict(obj)


@dataclass
class Project:
    id: str
    name: str
    provider: str
    provider_project_id: str
    repository_url: str
    default_branch: str = "main"
    connection_id: str = ""
    status: str = "connected"
    autonomy_level: str = "L1"
    policy_id: str = "default"
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return _to_dict(self)


@dataclass
class ProjectProfile:
    id: str
    project_id: str
    profile_version: int
    detected_stack: dict[str, Any]
    architecture_facts: dict[str, Any]
    test_inventory: dict[str, Any]
    workflow_inventory: dict[str, Any]
    deployment_inventory: dict[str, Any]
    evidence: list[dict[str, Any]]
    confidence: dict[str, Any]
    scan_started_at: str
    scan_completed_at: str
    scanner_version: str = "1.0.0"
    unresolved_questions: list[str] = field(default_factory=list)
    security_warnings: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return _to_dict(self)


@dataclass
class MaturityAssessment:
    id: str
    project_id: str
    profile_id: str
    ruleset_version: str
    dimension_scores: dict[str, dict[str, Any]]
    findings: list[dict[str, Any]]
    unknowns: list[str]
    created_at: str = field(default_factory=utc_now_iso)
    prioritized_gaps: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return _to_dict(self)


@dataclass
class WorkflowPlan:
    id: str
    project_id: str
    provider: str
    template_ids: list[str]
    plan: dict[str, Any]
    generated_files: dict[str, str]
    validation_results: dict[str, Any]
    status: str = "draft"
    created_by: str = "workflow_architect"
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)
    conflicts: list[str] = field(default_factory=list)
    diff_preview: str = ""

    def to_dict(self) -> dict[str, Any]:
        return _to_dict(self)


@dataclass
class PipelineRun:
    id: str
    project_id: str
    provider: str
    provider_run_id: str
    workflow_name: str
    commit_sha: str
    branch: str
    status: str
    started_at: str
    completed_at: str | None
    provider_url: str
    summary: dict[str, Any]
    last_synced_at: str = field(default_factory=utc_now_iso)
    actor: str = ""
    duration_seconds: float | None = None
    event_timestamp: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return _to_dict(self)


@dataclass
class PipelineFinding:
    id: str
    pipeline_run_id: str
    category: str
    severity: str
    title: str
    description: str
    evidence_refs: list[dict[str, Any]]
    confidence: dict[str, Any]
    status: str = "open"
    likely_cause: str = ""
    alternative_hypotheses: list[str] = field(default_factory=list)
    recommended_action: str = ""
    verification_plan: str = ""
    uncertainty: str = ""
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return _to_dict(self)


@dataclass
class SecurityFinding:
    id: str
    project_id: str
    scanner: str
    scanner_finding_id: str
    category: str
    severity: str
    package_or_file: str
    description: str
    evidence: dict[str, Any]
    first_seen_at: str = field(default_factory=utc_now_iso)
    last_seen_at: str = field(default_factory=utc_now_iso)
    status: str = "open"

    def to_dict(self) -> dict[str, Any]:
        return _to_dict(self)


@dataclass
class Remediation:
    id: str
    project_id: str
    finding_id: str
    risk_level: str
    plan: dict[str, Any]
    branch_name: str = ""
    pull_request_url: str = ""
    test_results: dict[str, Any] = field(default_factory=dict)
    approval_id: str | None = None
    status: str = "proposed"
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return _to_dict(self)


@dataclass
class Release:
    id: str
    project_id: str
    version: str
    commit_sha: str
    artifact_digest: str
    provenance_ref: str = ""
    sbom_ref: str = ""
    status: str = "candidate"
    created_at: str = field(default_factory=utc_now_iso)
    gate_evaluation: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return _to_dict(self)


@dataclass
class Deployment:
    id: str
    release_id: str
    environment_id: str
    provider_deployment_id: str
    strategy: str
    status: str
    approval_id: str | None
    started_at: str = field(default_factory=utc_now_iso)
    completed_at: str | None = None
    health_summary: dict[str, Any] = field(default_factory=dict)
    project_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return _to_dict(self)


@dataclass
class Approval:
    id: str
    project_id: str
    action_type: str
    target: str
    requested_by: str
    approved_by: str | None = None
    status: str = "pending"
    expires_at: str = ""
    policy_version: str = "1.0.0"
    action_fingerprint: str = ""
    created_at: str = field(default_factory=utc_now_iso)
    decided_at: str | None = None
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return _to_dict(self)


@dataclass
class AuditEvent:
    id: str
    project_id: str
    actor_type: str
    actor_id: str
    action: str
    target: str
    policy_decision: str
    approval_id: str | None
    correlation_id: str
    result: str
    details: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return _to_dict(self)


@dataclass
class DomainEvent:
    id: str
    event_type: str
    schema_version: str
    occurred_at: str
    project_id: str
    correlation_id: str
    source: str
    payload: dict[str, Any]
    idempotency_key: str = ""

    def to_dict(self) -> dict[str, Any]:
        return _to_dict(self)


def api_success(data: Any, *, correlation_id: str | None = None, meta: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build standard BDI API success envelope (Section 6.5)."""
    envelope_meta: dict[str, Any] = {"correlation_id": correlation_id or new_id("corr")}
    if meta:
        envelope_meta.update(meta)
    return {"data": data, "meta": envelope_meta}


def api_error(
    code: str,
    message: str,
    *,
    details: dict[str, Any] | None = None,
    correlation_id: str | None = None,
) -> dict[str, Any]:
    """Build standard BDI API error envelope without leaking sensitive data."""
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details or {},
        },
        "meta": {"correlation_id": correlation_id or new_id("corr")},
    }
