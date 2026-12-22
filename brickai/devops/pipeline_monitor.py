"""Pipeline Orchestrator: webhook ingestion, deduplication, status normalization."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from brickai.devops.models import DomainEvent, PipelineRun, new_id, utc_now_iso
from brickai.devops.providers.base import ProviderAdapter
from brickai.devops.storage import DevOpsStore

_GITHUB_STATUS_MAP: dict[tuple[str, str], str] = {
    ("queued", ""): "queued",
    ("waiting", ""): "queued",
    ("requested", ""): "queued",
    ("in_progress", ""): "in_progress",
    ("completed", "success"): "success",
    ("completed", "failure"): "failure",
    ("completed", "cancelled"): "cancelled",
    ("completed", "timed_out"): "timed_out",
    ("completed", "action_required"): "failure",
    ("completed", "skipped"): "cancelled",
    ("completed", "neutral"): "success",
}


def normalize_pipeline_status(status: str, conclusion: str = "") -> str:
    s = (status or "").strip().lower()
    c = (conclusion or "").strip().lower()
    if (s, c) in _GITHUB_STATUS_MAP:
        return _GITHUB_STATUS_MAP[(s, c)]
    if s in {"queued", "in_progress", "success", "failure", "cancelled", "timed_out"}:
        return s
    return "unknown"


def is_run_stale(last_synced_at: str, *, max_age_seconds: int = 900) -> bool:
    try:
        ts = datetime.fromisoformat(last_synced_at)
        age = (datetime.now(timezone.utc) - ts).total_seconds()
        return age > max_age_seconds
    except ValueError:
        return True


class PipelineOrchestrator:
    """Normalizes provider events, deduplicates deliveries, tracks pipeline runs."""

    def __init__(self, store: DevOpsStore) -> None:
        self.store = store

    def ingest_webhook(
        self,
        *,
        provider: ProviderAdapter,
        project_id: str,
        payload: bytes,
        headers: dict[str, str],
        secret: str,
        correlation_id: str | None = None,
    ) -> dict[str, Any]:
        verify = provider.verify_webhook(payload, headers, secret)
        if not verify.ok:
            return {
                "accepted": False,
                "error_code": verify.error_code,
                "error_message": verify.error_message,
            }

        delivery_id = str(verify.data["delivery_id"])
        event_name = str(verify.data["event"])

        # Deduplicate using provider delivery ID.
        if not self.store.record_webhook_delivery(provider.provider_name, delivery_id, project_id):
            return {
                "accepted": True,
                "duplicate": True,
                "delivery_id": delivery_id,
                "event": event_name,
            }

        try:
            body = json.loads(payload.decode("utf-8", errors="replace"))
        except json.JSONDecodeError:
            return {
                "accepted": False,
                "error_code": "invalid_json",
                "error_message": "Webhook body is not valid JSON.",
            }

        if event_name == "ping":
            return {"accepted": True, "duplicate": False, "event": "ping", "delivery_id": delivery_id}

        corr = correlation_id or new_id("corr")
        wf_run = body.get("workflow_run") if isinstance(body, dict) else None
        if isinstance(wf_run, dict):
            run_id = str(wf_run.get("id", delivery_id))
            status = normalize_pipeline_status(
                str(wf_run.get("status", "")), str(wf_run.get("conclusion") or "")
            )
            event_ts = str(wf_run.get("updated_at") or wf_run.get("created_at") or utc_now_iso())
            run = PipelineRun(
                id=new_id("run"),
                project_id=project_id,
                provider=provider.provider_name,
                provider_run_id=run_id,
                workflow_name=str(wf_run.get("name", "workflow")),
                commit_sha=str(wf_run.get("head_sha", "")),
                branch=str(wf_run.get("head_branch", "")),
                status=status,
                started_at=str(wf_run.get("run_started_at") or wf_run.get("created_at") or event_ts),
                completed_at=wf_run.get("updated_at") if wf_run.get("status") == "completed" else None,
                provider_url=str(wf_run.get("html_url", "")),
                actor=str((wf_run.get("actor") or {}).get("login", "")),
                summary={"conclusion": wf_run.get("conclusion"), "event": event_name},
                event_timestamp=event_ts,
            )
            stored, updated = self.store.upsert_pipeline_run(run)
            domain_type = "pipeline.run.failed" if status == "failure" else "pipeline.run.completed"
            if status in {"queued", "in_progress"}:
                domain_type = "pipeline.run.started"
            self.store.emit_event(
                DomainEvent(
                    id=new_id("evt"),
                    event_type=domain_type,
                    schema_version="1.0",
                    occurred_at=utc_now_iso(),
                    project_id=project_id,
                    correlation_id=corr,
                    source=provider.provider_name,
                    payload={"run_id": stored.id, "status": stored.status, "updated": updated},
                    idempotency_key=f"{provider.provider_name}:{delivery_id}",
                )
            )
            return {
                "accepted": True,
                "duplicate": False,
                "updated": updated,
                "event": event_name,
                "delivery_id": delivery_id,
                "run": stored.to_dict(),
            }

        return {
            "accepted": True,
            "duplicate": False,
            "event": event_name,
            "delivery_id": delivery_id,
            "note": "Event recorded without pipeline run state transition.",
        }

    def list_runs_with_freshness(self, project_id: str, *, max_age_seconds: int = 900) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for run in self.store.list_pipeline_runs(project_id):
            d = run.to_dict()
            d["is_stale"] = is_run_stale(run.last_synced_at, max_age_seconds=max_age_seconds)
            out.append(d)
        return out
