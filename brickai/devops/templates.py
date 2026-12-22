"""Versioned, reviewed workflow template registry for BDI."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class WorkflowTemplate:
    template_id: str
    version: str
    project_type: str
    provider: str
    title: str
    description: str
    required_permissions: dict[str, str]
    stages: tuple[str, ...]
    security_notes: tuple[str, ...]
    defaults: dict[str, Any] = field(default_factory=dict)
    deprecated: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "template_id": self.template_id,
            "version": self.version,
            "project_type": self.project_type,
            "provider": self.provider,
            "title": self.title,
            "description": self.description,
            "required_permissions": dict(self.required_permissions),
            "stages": list(self.stages),
            "security_notes": list(self.security_notes),
            "defaults": dict(self.defaults),
            "deprecated": self.deprecated,
        }


DEFAULT_TEMPLATES: tuple[WorkflowTemplate, ...] = (
    WorkflowTemplate(
        template_id="gh-python-library",
        version="1.0.0",
        project_type="python-library",
        provider="github",
        title="Python Library CI",
        description="Lint, type check, pytest, coverage, package build, and security checks.",
        required_permissions={"contents": "read"},
        stages=("quality", "tests", "security", "build"),
        security_notes=(
            "Pinned GitHub Actions versions.",
            "Read-only GITHUB_TOKEN permissions.",
            "No secrets passed to pull request jobs.",
        ),
        defaults={"python_version": "3.11", "timeout_minutes": 15},
    ),
    WorkflowTemplate(
        template_id="gh-python-service",
        version="1.0.0",
        project_type="python-service",
        provider="github",
        title="Python Service CI",
        description="Python checks, unit/integration tests, container build validation, migration check, security.",
        required_permissions={"contents": "read"},
        stages=("quality", "tests", "security", "build"),
        security_notes=(
            "Pinned GitHub Actions versions.",
            "Staging/production deployments remain separate and approval-gated.",
        ),
        defaults={"python_version": "3.11", "timeout_minutes": 20},
    ),
    WorkflowTemplate(
        template_id="gh-typescript-react",
        version="1.0.0",
        project_type="typescript-react",
        provider="github",
        title="TypeScript / React CI",
        description="Lockfile install, ESLint, TypeScript check, unit tests, production build, dependency scan.",
        required_permissions={"contents": "read"},
        stages=("quality", "tests", "security", "build"),
        security_notes=(
            "Enforces npm ci lockfile installation.",
            "Minimal read-only token scope.",
        ),
        defaults={"node_version": "20", "timeout_minutes": 20},
    ),
    WorkflowTemplate(
        template_id="gh-flask-app",
        version="1.0.0",
        project_type="flask-app",
        provider="github",
        title="Flask Application CI",
        description="Lint, type checks, unit/API tests, migration checks, container build, security scan.",
        required_permissions={"contents": "read"},
        stages=("quality", "tests", "security", "build"),
        security_notes=(
            "Database migration verification runs against isolated test DB.",
            "No production credentials in PR workflows.",
        ),
        defaults={"python_version": "3.11", "timeout_minutes": 20},
    ),
    WorkflowTemplate(
        template_id="gh-ai-agent",
        version="1.0.0",
        project_type="ai-agent",
        provider="github",
        title="AI Agent / LLM Application CI",
        description="Deterministic unit tests, mocked provider tests, tool schema checks, prompt-injection safety tests.",
        required_permissions={"contents": "read"},
        stages=("quality", "tests", "safety", "security"),
        security_notes=(
            "No live LLM API keys exposed to untrusted PR runs.",
            "Runs deterministic safety and prompt-injection regression checks.",
        ),
        defaults={"python_version": "3.11", "timeout_minutes": 20},
    ),
    WorkflowTemplate(
        template_id="gh-trading-system",
        version="1.0.0",
        project_type="trading-system",
        provider="github",
        title="Trading System CI (Sandbox Only)",
        description="Unit/property tests, mocked exchange contract tests, replay/risk-limit checks. Never places live orders.",
        required_permissions={"contents": "read"},
        stages=("quality", "tests", "risk_checks", "security"),
        security_notes=(
            "CI must NEVER place live trading orders or hold live exchange credentials.",
            "Only mocks/sandboxes permitted in automated runs.",
        ),
        defaults={"python_version": "3.11", "timeout_minutes": 20},
    ),
)


class TemplateRegistry:
    """In-memory versioned template registry."""

    def __init__(self, templates: tuple[WorkflowTemplate, ...] = DEFAULT_TEMPLATES) -> None:
        self._by_id: dict[str, WorkflowTemplate] = {t.template_id: t for t in templates}

    def list_templates(self, *, provider: str | None = None) -> list[WorkflowTemplate]:
        items = list(self._by_id.values())
        if provider:
            items = [t for t in items if t.provider == provider]
        return items

    def get(self, template_id: str) -> WorkflowTemplate | None:
        return self._by_id.get(template_id)

    def select_for_project(self, project_type: str, *, provider: str = "github") -> WorkflowTemplate:
        for t in self._by_id.values():
            if t.provider == provider and t.project_type == project_type and not t.deprecated:
                return t
        return self._by_id["gh-python-library"]
