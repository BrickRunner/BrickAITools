"""Deterministic Maturity Assessment Engine across 8 engineering dimensions."""

from __future__ import annotations

from typing import Any

from brickai.devops.models import MaturityAssessment, ProjectProfile, new_id

RULESET_VERSION = "1.0.0"

DIMENSIONS: tuple[str, ...] = (
    "source_control",
    "testing",
    "quality",
    "security",
    "build",
    "release",
    "observability",
    "recovery",
)


class MaturityEngine:
    """Evaluates a ProjectProfile deterministically with explicit unknowns."""

    def assess(self, profile: ProjectProfile) -> MaturityAssessment:
        obs = profile.architecture_facts.get("observed", {})
        stack = profile.detected_stack
        tests = profile.test_inventory
        wfs = profile.workflow_inventory
        deploy = profile.deployment_inventory

        scores: dict[str, dict[str, Any]] = {}
        unknowns: list[str] = []
        findings: list[dict[str, Any]] = []
        gaps: list[dict[str, Any]] = []

        # 1. Source control
        sc_score = 0
        sc_ev: list[str] = []
        if obs.get("has_gitignore"):
            sc_score += 40
            sc_ev.append(".gitignore present")
        if obs.get("has_docs"):
            sc_score += 30
            sc_ev.append(f"{obs.get('docs_count', 0)} documentation file(s)")
        if obs.get("has_codeowners"):
            sc_score += 30
            sc_ev.append("CODEOWNERS present")
        else:
            unknowns.append("Branch protection and required reviewer rules require provider API inspection.")
            gaps.append({"dimension": "source_control", "priority": "medium", "action": "Add CODEOWNERS and enforce PR reviews."})
        scores["source_control"] = {
            "score": sc_score,
            "status": "evaluated",
            "rule": "40 (.gitignore) + 30 (docs) + 30 (CODEOWNERS)",
            "evidence": sc_ev,
        }

        # 2. Testing
        test_count = int(tests.get("test_file_count", 0))
        if test_count >= 10:
            t_score = 100
        elif test_count >= 3:
            t_score = 70
        elif test_count >= 1:
            t_score = 40
        else:
            t_score = 0
            gaps.append({"dimension": "testing", "priority": "high", "action": "Add automated unit tests and CI test job."})
        scores["testing"] = {
            "score": t_score,
            "status": "evaluated",
            "rule": "0 (no tests), 40 (1-2 files), 70 (3-9 files), 100 (10+ files)",
            "evidence": [f"{test_count} test file(s)", f"frameworks={tests.get('frameworks', [])}"],
        }

        # 3. Quality
        q_score = 0
        q_ev: list[str] = []
        if obs.get("has_lint_config"):
            q_score += 50
            q_ev.append("lint/format tooling detected")
        else:
            gaps.append({"dimension": "quality", "priority": "medium", "action": "Configure linting/formatting (e.g. ruff/eslint)."})
        if obs.get("has_type_checking"):
            q_score += 50
            q_ev.append("type checking detected")
        else:
            gaps.append({"dimension": "quality", "priority": "low", "action": "Enable static type checking (mypy/pyright/tsc)."})
        scores["quality"] = {
            "score": q_score,
            "status": "evaluated",
            "rule": "50 (lint/format) + 50 (type checking)",
            "evidence": q_ev,
        }

        # 4. Security
        sec_score = 0
        sec_ev: list[str] = []
        if obs.get("has_security_config"):
            sec_score += 60
            sec_ev.append("security config/policy present")
        else:
            gaps.append({"dimension": "security", "priority": "high", "action": "Add secret/dependency scanning workflow and SECURITY.md."})
        if stack.get("lockfiles"):
            sec_score += 40
            sec_ev.append(f"lockfiles={stack.get('lockfiles')}")
        else:
            findings.append({"dimension": "security", "severity": "medium", "message": "No dependency lockfile detected."})
        if profile.security_warnings:
            findings.append(
                {
                    "dimension": "security",
                    "severity": "medium",
                    "message": f"{len(profile.security_warnings)} untrusted content prompt-injection warning(s) flagged.",
                }
            )
        scores["security"] = {
            "score": sec_score,
            "status": "evaluated",
            "rule": "60 (security config) + 40 (lockfile)",
            "evidence": sec_ev,
        }

        # 5. Build
        b_score = 0
        b_ev: list[str] = []
        if int(wfs.get("total_workflows", 0)) > 0:
            b_score += 60
            b_ev.append(f"{wfs.get('total_workflows')} CI workflow(s)")
        else:
            gaps.append({"dimension": "build", "priority": "high", "action": "Install a validated CI workflow via draft PR."})
        if stack.get("manifests"):
            b_score += 20
            b_ev.append(f"manifests={stack.get('manifests')}")
        if deploy.get("has_container_build"):
            b_score += 20
            b_ev.append("container definition present")
        scores["build"] = {
            "score": b_score,
            "status": "evaluated",
            "rule": "60 (CI workflow) + 20 (manifest) + 20 (container build)",
            "evidence": b_ev,
        }

        # 6. Release
        if deploy.get("has_container_build") or deploy.get("iac_files") or int(wfs.get("total_workflows", 0)) > 0:
            r_score = 50 if int(wfs.get("total_workflows", 0)) > 0 else 25
            if deploy.get("iac_files"):
                r_score += 25
            if deploy.get("has_container_build"):
                r_score += 25
            scores["release"] = {
                "score": min(100, r_score),
                "status": "evaluated",
                "rule": "50 (CI workflow) + 25 (IaC) + 25 (container artifact)",
                "evidence": [
                    f"workflows={wfs.get('total_workflows', 0)}",
                    f"iac_count={len(deploy.get('iac_files', []))}",
                ],
            }
        else:
            scores["release"] = {
                "score": None,
                "status": "unknown",
                "rule": "Insufficient release evidence in repository.",
                "evidence": [],
            }
            unknowns.append("Release pipeline and artifact promotion model are unknown.")

        # 7. Observability
        if obs.get("has_observability_hints"):
            scores["observability"] = {
                "score": 60,
                "status": "evaluated",
                "rule": "60 (observability SDK/config detected; live source not verified)",
                "evidence": ["observability dependency detected"],
            }
        else:
            scores["observability"] = {
                "score": None,
                "status": "unknown",
                "rule": "No monitoring provider or observability SDK configured locally.",
                "evidence": [],
            }
            unknowns.append("Observability status is unknown until a monitoring source is connected.")
            gaps.append({"dimension": "observability", "priority": "low", "action": "Connect health/metrics endpoint or monitoring provider."})

        # 8. Recovery
        if obs.get("has_rollback_or_runbook"):
            scores["recovery"] = {
                "score": 70,
                "status": "evaluated",
                "rule": "70 (runbook/rollback documentation present; drill status unknown)",
                "evidence": ["runbook/rollback doc found"],
            }
        else:
            scores["recovery"] = {
                "score": None,
                "status": "unknown",
                "rule": "No rollback or recovery runbook detected.",
                "evidence": [],
            }
            unknowns.append("Backup and rollback readiness are unknown.")
            gaps.append({"dimension": "recovery", "priority": "medium", "action": "Document rollback procedure and recovery runbook."})

        return MaturityAssessment(
            id=new_id("mat"),
            project_id=profile.project_id,
            profile_id=profile.id,
            ruleset_version=RULESET_VERSION,
            dimension_scores=scores,
            findings=findings,
            unknowns=unknowns,
            prioritized_gaps=gaps,
        )

    def compare_assessments(
        self, previous: MaturityAssessment, current: MaturityAssessment
    ) -> dict[str, Any]:
        deltas: dict[str, dict[str, Any]] = {}
        for dim in DIMENSIONS:
            prev_s = previous.dimension_scores.get(dim, {}).get("score")
            curr_s = current.dimension_scores.get(dim, {}).get("score")
            delta = (curr_s - prev_s) if (isinstance(prev_s, int) and isinstance(curr_s, int)) else None
            deltas[dim] = {"previous": prev_s, "current": curr_s, "delta": delta}
        return {
            "previous_profile_id": previous.profile_id,
            "current_profile_id": current.profile_id,
            "ruleset_version": current.ruleset_version,
            "dimensions": deltas,
        }
