"""Deterministic Policy Enforcement Engine, Approvals, and Audit helpers."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from brickai.devops.models import Approval, AuditEvent, new_id, utc_now_iso
from brickai.devops.storage import DevOpsStore

POLICY_VERSION = "1.0.0"

# Permanently prohibited actions unless explicit platform override (never allowed by default).
HARD_BLOCKED_ACTIONS: frozenset[str] = frozenset(
    {
        "direct_write_default_branch",
        "auto_merge_pr",
        "live_trading_order",
        "live_financial_action",
        "expose_secrets_to_llm",
        "destructive_db_migration_auto",
    }
)

ACTION_RISK_MAP: dict[str, str] = {
    "read_metadata": "low",
    "scan_repository": "low",
    "analyze_logs": "low",
    "generate_report": "low",
    "generate_workflow_plan": "low",
    "validate_workflow": "low",
    "rerun_idempotent_job": "low",
    "create_branch": "medium",
    "create_draft_pr": "medium",
    "update_workflow_branch": "medium",
    "create_remediation_pr": "medium",
    "modify_ci_permissions": "high",
    "update_deployment_config": "high",
    "change_critical_dependencies": "high",
    "staging_deployment": "high",
    "rollback_request": "high",
    "production_deployment": "critical",
    "secret_rotation": "critical",
    "access_control_change": "critical",
    "destructive_migration": "critical",
    "direct_write_default_branch": "critical",
    "auto_merge_pr": "critical",
    "live_trading_order": "critical",
    "live_financial_action": "critical",
    "expose_secrets_to_llm": "critical",
}

_AUTONOMY_RANK: dict[str, int] = {"L0": 0, "L1": 1, "L2": 2, "L3": 3, "L4": 4}


def compute_action_fingerprint(action_type: str, target: str, details: dict[str, Any] | None = None) -> str:
    """Bind an approval to a specific action, target, and material payload."""
    payload = json.dumps(
        {"action_type": action_type, "target": target, "details": details or {}},
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


@dataclass
class PolicyDecision:
    allowed: bool
    decision: str  # allow | require_approval | deny
    risk_level: str
    reason: str
    policy_version: str = POLICY_VERSION
    code: str = "POLICY_ALLOWED"
    matched_rule: str = ""
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "decision": self.decision,
            "risk_level": self.risk_level,
            "reason": self.reason,
            "policy_version": self.policy_version,
            "code": self.code,
            "matched_rule": self.matched_rule,
            "details": self.details,
        }


class PolicyEngine:
    """Deterministic authorization & safety engine outside any LLM.

    Precedence (Section 5.9):
      1. Platform hard safety constraints (emergency stop, HARD_BLOCKED_ACTIONS)
      2. Organization policy
      3. Project policy
      4. Environment policy
      5. User session preference
    A lower-level policy can only tighten, never weaken, a mandatory constraint.
    """

    def __init__(self, store: DevOpsStore) -> None:
        self.store = store

    def is_emergency_stopped(self) -> bool:
        return self.store.get_flag("emergency_stop", "0") == "1"

    def set_emergency_stop(self, enabled: bool, *, actor_id: str = "user", reason: str = "") -> None:
        self.store.set_flag("emergency_stop", "1" if enabled else "0")
        self.record_audit(
            project_id="global",
            actor_type="user",
            actor_id=actor_id,
            action="emergency_stop.enable" if enabled else "emergency_stop.disable",
            target="global",
            policy_decision="allow",
            result="success",
            details={"reason": reason},
        )

    def evaluate(
        self,
        *,
        project_id: str,
        action_type: str,
        target: str,
        autonomy_level: str = "L1",
        environment: str | None = None,
        approval_id: str | None = None,
        action_details: dict[str, Any] | None = None,
    ) -> PolicyDecision:
        risk = ACTION_RISK_MAP.get(action_type, "high")

        # 1. Hard safety constraints
        if action_type in HARD_BLOCKED_ACTIONS:
            return PolicyDecision(
                allowed=False,
                decision="deny",
                risk_level="critical",
                reason=f"Action '{action_type}' is permanently prohibited by platform hard safety policy.",
                code="POLICY_HARD_BLOCKED",
                matched_rule="platform.hard_safety",
                details={"action_type": action_type, "target": target},
            )

        if self.is_emergency_stopped() and risk != "low":
            return PolicyDecision(
                allowed=False,
                decision="deny",
                risk_level=risk,
                reason="Global emergency stop is active; all mutating actions are blocked.",
                code="POLICY_EMERGENCY_STOP",
                matched_rule="platform.emergency_stop",
                details={"action_type": action_type, "target": target},
            )

        # Effective autonomy can only be tightened by org/project/env policies.
        effective_level = autonomy_level if autonomy_level in _AUTONOMY_RANK else "L0"
        blocked_actions: set[str] = set()
        for scope, scope_id in (
            ("org", "default"),
            ("project", project_id),
            ("environment", f"{project_id}:{environment}" if environment else ""),
        ):
            if not scope_id:
                continue
            pol = self.store.get_policy(scope, scope_id)
            if not pol:
                continue
            max_level = pol.get("max_autonomy_level")
            if max_level in _AUTONOMY_RANK and _AUTONOMY_RANK[max_level] < _AUTONOMY_RANK[effective_level]:
                effective_level = max_level
            for item in pol.get("blocked_actions", []):
                blocked_actions.add(str(item))

        if action_type in blocked_actions:
            return PolicyDecision(
                allowed=False,
                decision="deny",
                risk_level=risk,
                reason=f"Action '{action_type}' is blocked by configured policy.",
                code="POLICY_ACTION_BLOCKED",
                matched_rule="policy.blocked_actions",
                details={"action_type": action_type, "target": target},
            )

        # Low risk is allowed in all modes (L0+).
        if risk == "low":
            return PolicyDecision(
                allowed=True,
                decision="allow",
                risk_level="low",
                reason="Low-risk read/analysis action is permitted.",
                code="POLICY_ALLOWED",
                matched_rule="default.low_risk",
            )

        # Medium risk requires at least L2 (assisted) or explicit approval.
        if risk == "medium":
            if _AUTONOMY_RANK[effective_level] >= _AUTONOMY_RANK["L2"]:
                return PolicyDecision(
                    allowed=True,
                    decision="allow",
                    risk_level="medium",
                    reason=f"Medium-risk action permitted at autonomy level {effective_level}.",
                    code="POLICY_ALLOWED",
                    matched_rule="default.medium_assisted",
                )
            if self._valid_approval(approval_id, project_id, action_type, target, action_details):
                return PolicyDecision(
                    allowed=True,
                    decision="allow",
                    risk_level="medium",
                    reason="Medium-risk action permitted via explicit action-specific approval.",
                    code="POLICY_ALLOWED",
                    matched_rule="approval.verified",
                )
            return PolicyDecision(
                allowed=False,
                decision="require_approval",
                risk_level="medium",
                reason=f"Medium-risk action '{action_type}' requires L2 (assisted) mode or explicit approval.",
                code="POLICY_APPROVAL_REQUIRED",
                matched_rule="default.medium_requires_l2_or_approval",
                details={"action_type": action_type, "autonomy_level": effective_level},
            )

        # High and Critical actions always require explicit, action-specific approval.
        if self._valid_approval(approval_id, project_id, action_type, target, action_details):
            return PolicyDecision(
                allowed=True,
                decision="allow",
                risk_level=risk,
                reason=f"{risk.capitalize()}-risk action permitted via explicit action-specific approval.",
                code="POLICY_ALLOWED",
                matched_rule="approval.verified",
            )

        return PolicyDecision(
            allowed=False,
            decision="require_approval",
            risk_level=risk,
            reason=f"{risk.capitalize()}-risk action '{action_type}' requires explicit, action-specific approval.",
            code="POLICY_APPROVAL_REQUIRED",
            matched_rule=f"default.{risk}_requires_approval",
            details={"action_type": action_type, "target": target, "environment": environment},
        )

    def _valid_approval(
        self,
        approval_id: str | None,
        project_id: str,
        action_type: str,
        target: str,
        action_details: dict[str, Any] | None,
    ) -> bool:
        if not approval_id:
            return False
        approval = self.store.get_approval(approval_id)
        if not approval or approval.status != "approved":
            return False
        if approval.project_id != project_id:
            return False
        if approval.action_type != action_type or approval.target != target:
            return False
        if approval.expires_at:
            try:
                exp = datetime.fromisoformat(approval.expires_at)
                if exp < datetime.now(timezone.utc):
                    approval.status = "expired"
                    self.store.save_approval(approval)
                    return False
            except ValueError:
                return False
        if approval.action_fingerprint:
            expected = compute_action_fingerprint(action_type, target, action_details)
            if approval.action_fingerprint != expected:
                approval.status = "invalidated"
                approval.reason = "Action payload materially changed since approval."
                self.store.save_approval(approval)
                return False
        return True

    def request_approval(
        self,
        *,
        project_id: str,
        action_type: str,
        target: str,
        requested_by: str,
        ttl_minutes: int = 60,
        action_details: dict[str, Any] | None = None,
        reason: str = "",
    ) -> Approval:
        expires_at = (datetime.now(timezone.utc) + timedelta(minutes=max(1, ttl_minutes))).isoformat()
        approval = Approval(
            id=new_id("apr"),
            project_id=project_id,
            action_type=action_type,
            target=target,
            requested_by=requested_by,
            status="pending",
            expires_at=expires_at,
            policy_version=POLICY_VERSION,
            action_fingerprint=compute_action_fingerprint(action_type, target, action_details),
            reason=reason,
        )
        self.store.save_approval(approval)
        self.record_audit(
            project_id=project_id,
            actor_type="user",
            actor_id=requested_by,
            action="approval.requested",
            target=f"{action_type}:{target}",
            policy_decision="require_approval",
            approval_id=approval.id,
            result="pending",
        )
        return approval

    def decide_approval(
        self,
        approval_id: str,
        *,
        decision: str,
        approver_id: str,
        reason: str = "",
    ) -> Approval:
        if decision not in {"approved", "rejected"}:
            raise ValueError("Approval decision must be 'approved' or 'rejected'.")
        approval = self.store.get_approval(approval_id)
        if not approval:
            raise KeyError(f"Approval not found: {approval_id}")
        if approval.status != "pending":
            raise ValueError(f"Approval {approval_id} is already '{approval.status}'.")
        approval.status = decision
        approval.approved_by = approver_id
        approval.decided_at = utc_now_iso()
        approval.reason = reason or approval.reason
        self.store.save_approval(approval)
        self.record_audit(
            project_id=approval.project_id,
            actor_type="user",
            actor_id=approver_id,
            action=f"approval.{decision}",
            target=f"{approval.action_type}:{approval.target}",
            policy_decision="allow" if decision == "approved" else "deny",
            approval_id=approval.id,
            result=decision,
            details={"reason": reason},
        )
        return approval

    def record_audit(
        self,
        *,
        project_id: str,
        actor_type: str,
        actor_id: str,
        action: str,
        target: str,
        policy_decision: str,
        result: str,
        approval_id: str | None = None,
        correlation_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> AuditEvent:
        event = AuditEvent(
            id=new_id("aud"),
            project_id=project_id,
            actor_type=actor_type,
            actor_id=actor_id,
            action=action,
            target=target,
            policy_decision=policy_decision,
            approval_id=approval_id,
            correlation_id=correlation_id or new_id("corr"),
            result=result,
            details=details or {},
        )
        return self.store.append_audit(event)
