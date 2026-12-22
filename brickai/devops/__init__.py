"""BrickAITools DevOps Intelligence (BDI) control plane package."""

from __future__ import annotations

import os

BDI_VERSION = "1.0.0"


def bdi_enabled() -> bool:
    """Return whether BDI is enabled (enabled unless explicitly set to 0/false/off)."""
    raw = os.environ.get("BRICKAI_BDI_ENABLED", "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


from brickai.devops.models import (  # noqa: E402
    Approval,
    AuditEvent,
    Deployment,
    DomainEvent,
    MaturityAssessment,
    PipelineFinding,
    PipelineRun,
    Project,
    ProjectProfile,
    Release,
    Remediation,
    SecurityFinding,
    WorkflowPlan,
    api_error,
    api_success,
    new_id,
    utc_now_iso,
)
from brickai.devops.policy import PolicyDecision, PolicyEngine  # noqa: E402
from brickai.devops.storage import DevOpsStore  # noqa: E402

__all__ = [
    "Approval",
    "AuditEvent",
    "BDI_VERSION",
    "Deployment",
    "DevOpsStore",
    "DomainEvent",
    "MaturityAssessment",
    "PipelineFinding",
    "PipelineRun",
    "PolicyDecision",
    "PolicyEngine",
    "Project",
    "ProjectProfile",
    "Release",
    "Remediation",
    "SecurityFinding",
    "WorkflowPlan",
    "api_error",
    "api_success",
    "bdi_enabled",
    "new_id",
    "utc_now_iso",
]
