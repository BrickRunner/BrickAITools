"""Durable SQLite persistence store for BrickAITools DevOps Intelligence."""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any

from brickai.core.paths import repo_root
from brickai.core.policy_guard import redact_secrets
from brickai.devops.models import (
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
    new_id,
    utc_now_iso,
)

SCHEMA_VERSION = 1

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    provider TEXT NOT NULL,
    provider_project_id TEXT NOT NULL,
    repository_url TEXT NOT NULL,
    default_branch TEXT NOT NULL,
    connection_id TEXT NOT NULL,
    status TEXT NOT NULL,
    autonomy_level TEXT NOT NULL,
    policy_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS project_profiles (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    profile_version INTEGER NOT NULL,
    payload_json TEXT NOT NULL,
    scan_completed_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);
CREATE INDEX IF NOT EXISTS idx_profiles_project ON project_profiles(project_id, profile_version DESC);

CREATE TABLE IF NOT EXISTS maturity_assessments (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    profile_id TEXT NOT NULL,
    ruleset_version TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);
CREATE INDEX IF NOT EXISTS idx_maturity_project ON maturity_assessments(project_id, created_at DESC);

CREATE TABLE IF NOT EXISTS workflow_plans (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    status TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);
CREATE INDEX IF NOT EXISTS idx_plans_project ON workflow_plans(project_id, created_at DESC);

CREATE TABLE IF NOT EXISTS pipeline_runs (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    provider_run_id TEXT NOT NULL,
    status TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    event_timestamp TEXT NOT NULL,
    last_synced_at TEXT NOT NULL,
    UNIQUE(project_id, provider, provider_run_id),
    FOREIGN KEY(project_id) REFERENCES projects(id)
);
CREATE INDEX IF NOT EXISTS idx_runs_project ON pipeline_runs(project_id, last_synced_at DESC);

CREATE TABLE IF NOT EXISTS pipeline_findings (
    id TEXT PRIMARY KEY,
    pipeline_run_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_pfindings_run ON pipeline_findings(pipeline_run_id);

CREATE TABLE IF NOT EXISTS security_findings (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    scanner TEXT NOT NULL,
    scanner_finding_id TEXT NOT NULL,
    severity TEXT NOT NULL,
    status TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    UNIQUE(project_id, scanner, scanner_finding_id)
);
CREATE INDEX IF NOT EXISTS idx_sfindings_project ON security_findings(project_id, severity);

CREATE TABLE IF NOT EXISTS remediations (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    finding_id TEXT NOT NULL,
    status TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_remediations_project ON remediations(project_id, created_at DESC);

CREATE TABLE IF NOT EXISTS releases (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    version TEXT NOT NULL,
    artifact_digest TEXT NOT NULL,
    status TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_releases_project ON releases(project_id, created_at DESC);

CREATE TABLE IF NOT EXISTS deployments (
    id TEXT PRIMARY KEY,
    release_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    environment_id TEXT NOT NULL,
    status TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    started_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_deployments_project ON deployments(project_id, started_at DESC);

CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    action_type TEXT NOT NULL,
    target TEXT NOT NULL,
    status TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_approvals_project ON approvals(project_id, status);

CREATE TABLE IF NOT EXISTS audit_events (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    actor_type TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    action TEXT NOT NULL,
    target TEXT NOT NULL,
    policy_decision TEXT NOT NULL,
    approval_id TEXT,
    correlation_id TEXT NOT NULL,
    result TEXT NOT NULL,
    details_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_project ON audit_events(project_id, created_at DESC);

CREATE TRIGGER IF NOT EXISTS audit_events_no_update
BEFORE UPDATE ON audit_events
BEGIN
    SELECT RAISE(ABORT, 'audit_events is append-only');
END;

CREATE TRIGGER IF NOT EXISTS audit_events_no_delete
BEFORE DELETE ON audit_events
BEGIN
    SELECT RAISE(ABORT, 'audit_events is append-only');
END;

CREATE TABLE IF NOT EXISTS webhook_deliveries (
    provider TEXT NOT NULL,
    delivery_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    received_at TEXT NOT NULL,
    PRIMARY KEY(provider, delivery_id)
);

CREATE TABLE IF NOT EXISTS domain_events (
    id TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    project_id TEXT NOT NULL,
    correlation_id TEXT NOT NULL,
    source TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    idempotency_key TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_domain_events_idem
    ON domain_events(idempotency_key) WHERE idempotency_key != '';

CREATE TABLE IF NOT EXISTS project_policies (
    scope TEXT NOT NULL,
    scope_id TEXT NOT NULL,
    policy_json TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY(scope, scope_id)
);

CREATE TABLE IF NOT EXISTS health_signals (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    source TEXT NOT NULL,
    signal_json TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_health_signals_project ON health_signals(project_id, recorded_at DESC);

CREATE TABLE IF NOT EXISTS control_flags (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def _safe_json(data: Any) -> str:
    """Serialize JSON and redact secrets before persisting."""
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False)
    return redact_secrets(raw)


def default_db_path(root: Path | str | None = None) -> Path:
    base = Path(root).resolve() if root is not None else repo_root().resolve()
    return base / ".brickai" / "devops.sqlite3"


class DevOpsStore:
    """Thread-safe SQLite store for BDI with append-only audit and dedup support."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else default_db_path()
        if str(self.db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            if str(self.db_path) != ":memory:":
                self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.executescript(_SCHEMA_SQL)
            self._conn.execute(
                "INSERT OR REPLACE INTO schema_meta(key, value) VALUES (?, ?)",
                ("schema_version", str(SCHEMA_VERSION)),
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # --- Control flags (e.g. emergency_stop) ---

    def set_flag(self, key: str, value: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO control_flags(key, value, updated_at) VALUES (?, ?, ?)",
                (key, value, utc_now_iso()),
            )
            self._conn.commit()

    def get_flag(self, key: str, default: str = "") -> str:
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM control_flags WHERE key = ?", (key,)
            ).fetchone()
            return str(row["value"]) if row else default

    # --- Projects ---

    def save_project(self, project: Project) -> Project:
        project.updated_at = utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO projects(
                    id, name, provider, provider_project_id, repository_url,
                    default_branch, connection_id, status, autonomy_level,
                    policy_id, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project.id,
                    redact_secrets(project.name),
                    project.provider,
                    project.provider_project_id,
                    redact_secrets(project.repository_url),
                    project.default_branch,
                    project.connection_id,
                    project.status,
                    project.autonomy_level,
                    project.policy_id,
                    project.created_at,
                    project.updated_at,
                ),
            )
            self._conn.commit()
        return project

    def get_project(self, project_id: str) -> Project | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM projects WHERE id = ?", (project_id,)
            ).fetchone()
        if not row:
            return None
        return Project(**dict(row))

    def list_projects(self, *, limit: int = 50, offset: int = 0) -> list[Project]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM projects ORDER BY updated_at DESC LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
        return [Project(**dict(r)) for r in rows]

    def disconnect_project(self, project_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "UPDATE projects SET status = 'disconnected', connection_id = '', updated_at = ? WHERE id = ?",
                (utc_now_iso(), project_id),
            )
            self._conn.commit()
            return cur.rowcount > 0

    # --- Profiles ---

    def next_profile_version(self, project_id: str) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT MAX(profile_version) AS mv FROM project_profiles WHERE project_id = ?",
                (project_id,),
            ).fetchone()
        return int(row["mv"] or 0) + 1

    def save_profile(self, profile: ProjectProfile) -> ProjectProfile:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO project_profiles(id, project_id, profile_version, payload_json, scan_completed_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    profile.id,
                    profile.project_id,
                    profile.profile_version,
                    _safe_json(profile.to_dict()),
                    profile.scan_completed_at,
                ),
            )
            self._conn.commit()
        return profile

    def get_latest_profile(self, project_id: str) -> ProjectProfile | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT payload_json FROM project_profiles
                WHERE project_id = ?
                ORDER BY profile_version DESC LIMIT 1
                """,
                (project_id,),
            ).fetchone()
        if not row:
            return None
        return ProjectProfile(**json.loads(row["payload_json"]))

    def list_profiles(self, project_id: str, *, limit: int = 20) -> list[ProjectProfile]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT payload_json FROM project_profiles
                WHERE project_id = ?
                ORDER BY profile_version DESC LIMIT ?
                """,
                (project_id, limit),
            ).fetchall()
        return [ProjectProfile(**json.loads(r["payload_json"])) for r in rows]

    # --- Maturity Assessments ---

    def save_maturity(self, assessment: MaturityAssessment) -> MaturityAssessment:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO maturity_assessments(id, project_id, profile_id, ruleset_version, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    assessment.id,
                    assessment.project_id,
                    assessment.profile_id,
                    assessment.ruleset_version,
                    _safe_json(assessment.to_dict()),
                    assessment.created_at,
                ),
            )
            self._conn.commit()
        return assessment

    def get_latest_maturity(self, project_id: str) -> MaturityAssessment | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT payload_json FROM maturity_assessments
                WHERE project_id = ?
                ORDER BY created_at DESC LIMIT 1
                """,
                (project_id,),
            ).fetchone()
        if not row:
            return None
        return MaturityAssessment(**json.loads(row["payload_json"]))

    # --- Workflow Plans ---

    def save_workflow_plan(self, plan: WorkflowPlan) -> WorkflowPlan:
        plan.updated_at = utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO workflow_plans(id, project_id, provider, status, payload_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    plan.id,
                    plan.project_id,
                    plan.provider,
                    plan.status,
                    _safe_json(plan.to_dict()),
                    plan.created_at,
                    plan.updated_at,
                ),
            )
            self._conn.commit()
        return plan

    def get_workflow_plan(self, plan_id: str) -> WorkflowPlan | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT payload_json FROM workflow_plans WHERE id = ?", (plan_id,)
            ).fetchone()
        if not row:
            return None
        return WorkflowPlan(**json.loads(row["payload_json"]))

    def list_workflow_plans(self, project_id: str, *, limit: int = 20) -> list[WorkflowPlan]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT payload_json FROM workflow_plans WHERE project_id = ? ORDER BY created_at DESC LIMIT ?",
                (project_id, limit),
            ).fetchall()
        return [WorkflowPlan(**json.loads(r["payload_json"])) for r in rows]

    # --- Pipeline Runs & Findings ---

    def upsert_pipeline_run(self, run: PipelineRun) -> tuple[PipelineRun, bool]:
        """Insert or update a pipeline run respecting event ordering.

        Returns ``(stored_run, updated)``. Older events never overwrite newer state.
        """
        with self._lock:
            existing = self._conn.execute(
                """
                SELECT id, event_timestamp, payload_json FROM pipeline_runs
                WHERE project_id = ? AND provider = ? AND provider_run_id = ?
                """,
                (run.project_id, run.provider, run.provider_run_id),
            ).fetchone()
            if existing:
                if run.event_timestamp < str(existing["event_timestamp"]):
                    return PipelineRun(**json.loads(existing["payload_json"])), False
                run.id = str(existing["id"])
            run.last_synced_at = utc_now_iso()
            self._conn.execute(
                """
                INSERT OR REPLACE INTO pipeline_runs(
                    id, project_id, provider, provider_run_id, status,
                    payload_json, event_timestamp, last_synced_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run.id,
                    run.project_id,
                    run.provider,
                    run.provider_run_id,
                    run.status,
                    _safe_json(run.to_dict()),
                    run.event_timestamp,
                    run.last_synced_at,
                ),
            )
            self._conn.commit()
        return run, True

    def get_pipeline_run(self, run_id: str) -> PipelineRun | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT payload_json FROM pipeline_runs WHERE id = ?", (run_id,)
            ).fetchone()
        if not row:
            return None
        return PipelineRun(**json.loads(row["payload_json"]))

    def list_pipeline_runs(self, project_id: str, *, limit: int = 50, offset: int = 0) -> list[PipelineRun]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT payload_json FROM pipeline_runs
                WHERE project_id = ?
                ORDER BY last_synced_at DESC LIMIT ? OFFSET ?
                """,
                (project_id, limit, offset),
            ).fetchall()
        return [PipelineRun(**json.loads(r["payload_json"])) for r in rows]

    def save_pipeline_finding(self, finding: PipelineFinding, *, project_id: str) -> PipelineFinding:
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO pipeline_findings(id, pipeline_run_id, project_id, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    finding.id,
                    finding.pipeline_run_id,
                    project_id,
                    _safe_json(finding.to_dict()),
                    finding.created_at,
                ),
            )
            self._conn.commit()
        return finding

    def list_pipeline_findings(self, pipeline_run_id: str) -> list[PipelineFinding]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT payload_json FROM pipeline_findings WHERE pipeline_run_id = ? ORDER BY created_at DESC",
                (pipeline_run_id,),
            ).fetchall()
        return [PipelineFinding(**json.loads(r["payload_json"])) for r in rows]

    # --- Security Findings ---

    def upsert_security_finding(self, finding: SecurityFinding) -> SecurityFinding:
        with self._lock:
            existing = self._conn.execute(
                """
                SELECT id, first_seen_at FROM security_findings
                WHERE project_id = ? AND scanner = ? AND scanner_finding_id = ?
                """,
                (finding.project_id, finding.scanner, finding.scanner_finding_id),
            ).fetchone()
            if existing:
                finding.id = str(existing["id"])
                finding.first_seen_at = str(existing["first_seen_at"])
            finding.last_seen_at = utc_now_iso()
            self._conn.execute(
                """
                INSERT OR REPLACE INTO security_findings(
                    id, project_id, scanner, scanner_finding_id, severity, status,
                    payload_json, first_seen_at, last_seen_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    finding.id,
                    finding.project_id,
                    finding.scanner,
                    finding.scanner_finding_id,
                    finding.severity,
                    finding.status,
                    _safe_json(finding.to_dict()),
                    finding.first_seen_at,
                    finding.last_seen_at,
                ),
            )
            self._conn.commit()
        return finding

    def list_security_findings(self, project_id: str, *, limit: int = 100) -> list[SecurityFinding]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT payload_json FROM security_findings WHERE project_id = ? ORDER BY last_seen_at DESC LIMIT ?",
                (project_id, limit),
            ).fetchall()
        return [SecurityFinding(**json.loads(r["payload_json"])) for r in rows]

    # --- Remediations ---

    def save_remediation(self, rem: Remediation) -> Remediation:
        rem.updated_at = utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO remediations(id, project_id, finding_id, status, payload_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rem.id,
                    rem.project_id,
                    rem.finding_id,
                    rem.status,
                    _safe_json(rem.to_dict()),
                    rem.created_at,
                    rem.updated_at,
                ),
            )
            self._conn.commit()
        return rem

    def get_remediation(self, remediation_id: str) -> Remediation | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT payload_json FROM remediations WHERE id = ?", (remediation_id,)
            ).fetchone()
        if not row:
            return None
        return Remediation(**json.loads(row["payload_json"]))

    def list_remediations(self, project_id: str, *, limit: int = 50) -> list[Remediation]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT payload_json FROM remediations WHERE project_id = ? ORDER BY created_at DESC LIMIT ?",
                (project_id, limit),
            ).fetchall()
        return [Remediation(**json.loads(r["payload_json"])) for r in rows]

    # --- Releases & Deployments ---

    def save_release(self, release: Release) -> Release:
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO releases(id, project_id, version, artifact_digest, status, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    release.id,
                    release.project_id,
                    release.version,
                    release.artifact_digest,
                    release.status,
                    _safe_json(release.to_dict()),
                    release.created_at,
                ),
            )
            self._conn.commit()
        return release

    def get_release(self, release_id: str) -> Release | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT payload_json FROM releases WHERE id = ?", (release_id,)
            ).fetchone()
        if not row:
            return None
        return Release(**json.loads(row["payload_json"]))

    def list_releases(self, project_id: str, *, limit: int = 50) -> list[Release]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT payload_json FROM releases WHERE project_id = ? ORDER BY created_at DESC LIMIT ?",
                (project_id, limit),
            ).fetchall()
        return [Release(**json.loads(r["payload_json"])) for r in rows]

    def save_deployment(self, deployment: Deployment) -> Deployment:
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO deployments(id, release_id, project_id, environment_id, status, payload_json, started_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    deployment.id,
                    deployment.release_id,
                    deployment.project_id,
                    deployment.environment_id,
                    deployment.status,
                    _safe_json(deployment.to_dict()),
                    deployment.started_at,
                ),
            )
            self._conn.commit()
        return deployment

    def get_deployment(self, deployment_id: str) -> Deployment | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT payload_json FROM deployments WHERE id = ?", (deployment_id,)
            ).fetchone()
        if not row:
            return None
        return Deployment(**json.loads(row["payload_json"]))

    def list_deployments(self, project_id: str, *, limit: int = 50) -> list[Deployment]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT payload_json FROM deployments WHERE project_id = ? ORDER BY started_at DESC LIMIT ?",
                (project_id, limit),
            ).fetchall()
        return [Deployment(**json.loads(r["payload_json"])) for r in rows]

    # --- Approvals ---

    def save_approval(self, approval: Approval) -> Approval:
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO approvals(id, project_id, action_type, target, status, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    approval.id,
                    approval.project_id,
                    approval.action_type,
                    approval.target,
                    approval.status,
                    _safe_json(approval.to_dict()),
                    approval.created_at,
                ),
            )
            self._conn.commit()
        return approval

    def get_approval(self, approval_id: str) -> Approval | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT payload_json FROM approvals WHERE id = ?", (approval_id,)
            ).fetchone()
        if not row:
            return None
        return Approval(**json.loads(row["payload_json"]))

    def list_approvals(
        self,
        *,
        project_id: str | None = None,
        status: str | None = None,
        limit: int = 50,
    ) -> list[Approval]:
        clauses: list[str] = []
        params: list[Any] = []
        if project_id:
            clauses.append("project_id = ?")
            params.append(project_id)
        if status:
            clauses.append("status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        with self._lock:
            rows = self._conn.execute(
                f"SELECT payload_json FROM approvals {where} ORDER BY created_at DESC LIMIT ?",
                params,
            ).fetchall()
        return [Approval(**json.loads(r["payload_json"])) for r in rows]

    # --- Append-only Audit Events ---

    def append_audit(self, event: AuditEvent) -> AuditEvent:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO audit_events(
                    id, project_id, actor_type, actor_id, action, target,
                    policy_decision, approval_id, correlation_id, result,
                    details_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.id,
                    event.project_id,
                    event.actor_type,
                    redact_secrets(event.actor_id),
                    event.action,
                    redact_secrets(event.target),
                    event.policy_decision,
                    event.approval_id,
                    event.correlation_id,
                    event.result,
                    _safe_json(event.details),
                    event.created_at,
                ),
            )
            self._conn.commit()
        return event

    def list_audit_events(self, project_id: str | None = None, *, limit: int = 100) -> list[AuditEvent]:
        with self._lock:
            if project_id:
                rows = self._conn.execute(
                    "SELECT * FROM audit_events WHERE project_id = ? ORDER BY created_at DESC LIMIT ?",
                    (project_id, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM audit_events ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        events: list[AuditEvent] = []
        for row in rows:
            d = dict(row)
            details = json.loads(d.pop("details_json", "{}"))
            d["details"] = details
            events.append(AuditEvent(**d))
        return events

    # --- Webhook Deduplication ---

    def record_webhook_delivery(self, provider: str, delivery_id: str, project_id: str) -> bool:
        """Record a webhook delivery. Returns False if it is a duplicate."""
        with self._lock:
            try:
                self._conn.execute(
                    "INSERT INTO webhook_deliveries(provider, delivery_id, project_id, received_at) VALUES (?, ?, ?, ?)",
                    (provider, delivery_id, project_id, utc_now_iso()),
                )
                self._conn.commit()
                return True
            except sqlite3.IntegrityError:
                return False

    # --- Domain Events (idempotent outbox) ---

    def emit_event(self, event: DomainEvent) -> bool:
        with self._lock:
            try:
                self._conn.execute(
                    """
                    INSERT INTO domain_events(
                        id, event_type, schema_version, occurred_at, project_id,
                        correlation_id, source, payload_json, idempotency_key
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        event.id,
                        event.event_type,
                        event.schema_version,
                        event.occurred_at,
                        event.project_id,
                        event.correlation_id,
                        event.source,
                        _safe_json(event.payload),
                        event.idempotency_key,
                    ),
                )
                self._conn.commit()
                return True
            except sqlite3.IntegrityError:
                return False

    def list_domain_events(self, project_id: str | None = None, *, limit: int = 100) -> list[DomainEvent]:
        with self._lock:
            if project_id:
                rows = self._conn.execute(
                    "SELECT * FROM domain_events WHERE project_id = ? ORDER BY occurred_at DESC LIMIT ?",
                    (project_id, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM domain_events ORDER BY occurred_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        out: list[DomainEvent] = []
        for row in rows:
            d = dict(row)
            d["payload"] = json.loads(d.pop("payload_json", "{}"))
            out.append(DomainEvent(**d))
        return out

    # --- Health Signals ---

    def record_health_signal(self, project_id: str, source: str, signal: dict[str, Any]) -> str:
        signal_id = new_id("sig")
        with self._lock:
            self._conn.execute(
                "INSERT INTO health_signals(id, project_id, source, signal_json, recorded_at) VALUES (?, ?, ?, ?, ?)",
                (signal_id, project_id, source, _safe_json(signal), utc_now_iso()),
            )
            self._conn.commit()
        return signal_id

    def list_health_signals(self, project_id: str, *, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, source, signal_json, recorded_at FROM health_signals WHERE project_id = ? ORDER BY recorded_at DESC LIMIT ?",
                (project_id, limit),
            ).fetchall()
        return [
            {
                "id": str(r["id"]),
                "source": str(r["source"]),
                "signal": json.loads(r["signal_json"]),
                "recorded_at": str(r["recorded_at"]),
            }
            for r in rows
        ]

    # --- Policies ---

    def set_policy(self, scope: str, scope_id: str, policy: dict[str, Any]) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO project_policies(scope, scope_id, policy_json, updated_at) VALUES (?, ?, ?, ?)",
                (scope, scope_id, _safe_json(policy), utc_now_iso()),
            )
            self._conn.commit()

    def get_policy(self, scope: str, scope_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT policy_json FROM project_policies WHERE scope = ? AND scope_id = ?",
                (scope, scope_id),
            ).fetchone()
        return json.loads(row["policy_json"]) if row else None
