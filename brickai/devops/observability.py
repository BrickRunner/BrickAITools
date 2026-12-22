"""Observability adapter, SLI/SLO checks, and opt-in privacy-safe cross-project insights."""

from __future__ import annotations

from typing import Any

from brickai.devops.models import utc_now_iso
from brickai.devops.storage import DevOpsStore


class ObservabilityManager:
    """Tracks health signals strictly from connected sources and opt-in aggregate stats."""

    def __init__(self, store: DevOpsStore) -> None:
        self.store = store

    def record_signal(
        self,
        *,
        project_id: str,
        source: str,
        metric: str,
        value: float,
        unit: str = "",
    ) -> dict[str, Any]:
        payload = {"metric": metric, "value": value, "unit": unit, "recorded_at": utc_now_iso()}
        signal_id = self.store.record_health_signal(project_id, source, payload)
        return {"id": signal_id, "project_id": project_id, "source": source, **payload}

    def get_health_summary(self, project_id: str) -> dict[str, Any]:
        signals = self.store.list_health_signals(project_id, limit=50)
        if not signals:
            return {
                "project_id": project_id,
                "monitoring_connected": False,
                "status": "unknown",
                "message": "No monitoring source connected; health cannot be claimed.",
                "signals": [],
            }
        latest = signals[0]
        return {
            "project_id": project_id,
            "monitoring_connected": True,
            "status": "reporting",
            "last_signal_at": latest["recorded_at"],
            "sources": sorted({s["source"] for s in signals}),
            "signal_count": len(signals),
            "signals": signals[:10],
        }

    def aggregate_insights(self, *, opt_in: bool = False) -> dict[str, Any]:
        """Return anonymized cross-project counts ONLY when explicitly opted in.

        Never exposes source code, secrets, logs, repository URLs, or project-specific findings.
        """
        if not opt_in:
            return {
                "enabled": False,
                "message": "Cross-project aggregate intelligence is opt-in and currently disabled.",
                "aggregates": {},
            }
        projects = self.store.list_projects(limit=1000)
        type_counts: dict[str, int] = {}
        profiled = 0
        for p in projects:
            prof = self.store.get_latest_profile(p.id)
            if prof:
                profiled += 1
                ptype = str(prof.detected_stack.get("project_type", "unknown"))
                type_counts[ptype] = type_counts.get(ptype, 0) + 1
        return {
            "enabled": True,
            "privacy_guarantee": "Aggregated counts only; no source, secrets, logs, or project IDs included.",
            "aggregates": {
                "total_projects": len(projects),
                "profiled_projects": profiled,
                "project_type_distribution": dict(sorted(type_counts.items())),
            },
        }
