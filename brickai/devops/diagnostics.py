"""Failure Diagnostician: log redaction, classification, evidence-linked findings."""

from __future__ import annotations

import re
from typing import Any

from brickai.core.policy_guard import redact_secrets
from brickai.devops.models import PipelineFinding, PipelineRun, new_id
from brickai.devops.profiler import scan_text_for_prompt_injection

_CLASSIFIERS: tuple[tuple[str, str, re.Pattern[str], str, str], ...] = (
    (
        "dependency",
        "high",
        re.compile(r"(ModuleNotFoundError|ImportError|Cannot find module|ERR! code ERESOLVE|No matching distribution)", re.IGNORECASE),
        "Missing or incompatible dependency in CI environment.",
        "Verify lockfile and install step match project manifest dependencies.",
    ),
    (
        "syntax_or_type",
        "high",
        re.compile(r"(SyntaxError|IndentationError|error TS\d+|mypy.*error:|TypeError:)", re.IGNORECASE),
        "Syntax or static type error prevented build or test execution.",
        "Fix the reported syntax/type error and re-run local checks before pushing.",
    ),
    (
        "test_failure",
        "high",
        re.compile(r"(FAILED\s+tests/|AssertionError|pytest.*\bfailed\b|FAIL\s+\S+\.test\.)", re.IGNORECASE),
        "One or more automated tests failed.",
        "Reproduce the failing test locally using the referenced test path.",
    ),
    (
        "lint_format",
        "medium",
        re.compile(r"(ruff check|Found \d+ errors?|eslint|prettier.*forgot to run)", re.IGNORECASE),
        "Formatting or lint policy violation detected.",
        "Run the configured formatter/linter and verify zero remaining errors.",
    ),
    (
        "permissions",
        "high",
        re.compile(r"(Resource not accessible by integration|Permission denied|403 Forbidden|insufficient permission)", re.IGNORECASE),
        "Insufficient token or filesystem permissions for the CI job.",
        "Check minimal required workflow permissions without granting write-all.",
    ),
    (
        "timeout",
        "medium",
        re.compile(r"(exceeded the maximum execution time|timed out|TimeoutExpired)", re.IGNORECASE),
        "Job or command exceeded its configured timeout.",
        "Inspect slow steps, caching, or hung subprocesses/network waits.",
    ),
    (
        "provider_outage",
        "medium",
        re.compile(r"(502 Bad Gateway|503 Service Unavailable|504 Gateway Timeout|rate limit exceeded)", re.IGNORECASE),
        "External provider outage or rate limiting affected the run (not a code defect).",
        "Wait for provider recovery or rate-limit reset, then rerun the idempotent job.",
    ),
)


class FailureDiagnostician:
    """Produces deterministic, secret-redacted, evidence-backed diagnoses."""

    def diagnose(
        self,
        *,
        run: PipelineRun,
        raw_logs: str,
        job_name: str = "ci",
    ) -> PipelineFinding:
        safe_logs = redact_secrets(raw_logs or "")
        injection_warnings = scan_text_for_prompt_injection(f"logs:{run.id}:{job_name}", safe_logs)
        lines = safe_logs.splitlines()

        matched_category = "unknown"
        matched_severity = "medium"
        likely_cause = "Insufficient log evidence to determine root cause."
        recommended_action = "Retrieve full authorized logs for the failed job and inspect the last error output."
        evidence_refs: list[dict[str, Any]] = []

        if not lines:
            return PipelineFinding(
                id=new_id("pfind"),
                pipeline_run_id=run.id,
                category="unknown",
                severity="medium",
                title=f"No logs available for run {run.provider_run_id}",
                description="Log content was empty or unavailable; diagnosis cannot invent a cause.",
                evidence_refs=[],
                confidence={
                    "level": "low",
                    "explanation": "No log lines supplied; cause is explicitly unknown.",
                },
                likely_cause=likely_cause,
                alternative_hypotheses=["Logs may have expired or require higher read scope."],
                recommended_action=recommended_action,
                verification_plan="Fetch authorized job logs and re-run diagnosis.",
                uncertainty="Missing log evidence.",
            )

        for cat, sev, pattern, cause, rec in _CLASSIFIERS:
            hits: list[tuple[int, str]] = []
            for idx, line in enumerate(lines, 1):
                if pattern.search(line):
                    hits.append((idx, line.strip()[:240]))
                    if len(hits) >= 5:
                        break
            if hits:
                matched_category = cat
                matched_severity = sev
                likely_cause = cause
                recommended_action = rec
                for ln, snippet in hits:
                    evidence_refs.append(
                        {
                            "run_id": run.id,
                            "provider_run_id": run.provider_run_id,
                            "job": job_name,
                            "line": ln,
                            "excerpt": snippet,
                            "kind": "observed",
                        }
                    )
                break

        if not evidence_refs:
            # Capture tail excerpt transparently as observed context.
            tail_start = max(1, len(lines) - 4)
            for idx in range(tail_start, len(lines) + 1):
                evidence_refs.append(
                    {
                        "run_id": run.id,
                        "provider_run_id": run.provider_run_id,
                        "job": job_name,
                        "line": idx,
                        "excerpt": lines[idx - 1].strip()[:240],
                        "kind": "observed_tail",
                    }
                )

        conf_level = "medium" if matched_category != "unknown" else "low"
        uncertainty = (
            "Pattern match identifies failure class; confirm exact root cause in local reproduction."
            if matched_category != "unknown"
            else "No known failure signature matched the provided logs."
        )
        if injection_warnings:
            uncertainty += f" ({len(injection_warnings)} prompt-injection pattern(s) in logs ignored as untrusted data.)"

        return PipelineFinding(
            id=new_id("pfind"),
            pipeline_run_id=run.id,
            category=matched_category,
            severity=matched_severity,
            title=f"[{matched_category}] Pipeline run {run.provider_run_id} diagnosis",
            description=likely_cause,
            evidence_refs=evidence_refs,
            confidence={
                "level": conf_level,
                "explanation": "Rule-based evidence match over redacted log lines; not a calibrated probability.",
            },
            likely_cause=likely_cause,
            alternative_hypotheses=[
                "Transient runner/network issue",
                "Flaky test or environment drift",
            ]
            if matched_category in {"test_failure", "timeout", "unknown"}
            else [],
            recommended_action=recommended_action,
            verification_plan="Re-run the affected check in an isolated workspace and confirm exit code 0.",
            uncertainty=uncertainty,
        )
