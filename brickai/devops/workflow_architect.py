"""Workflow Architect: planning, GitHub Actions rendering, validation, and diffing."""

from __future__ import annotations

import difflib
import re
from typing import Any

from brickai.core.policy_guard import redact_secrets
from brickai.devops.models import ProjectProfile, WorkflowPlan, new_id
from brickai.devops.templates import TemplateRegistry, WorkflowTemplate

# Verified action versions matching the existing BrickAITools CI workflows.
PINNED_ACTIONS: dict[str, str] = {
    "checkout": "actions/checkout@v4",
    "setup_python": "actions/setup-python@v5",
    "setup_node": "actions/setup-node@v4",
}

_UNPINNED_ACTION_RE = re.compile(r"uses:\s*([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)(?:@(main|master|latest))?\s*$", re.MULTILINE)
_EMBEDDED_SECRET_RE = re.compile(
    r"(?:gh[pousr]_[A-Za-z0-9_]{16,}|AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9_-]{14,}|-----BEGIN\s+PRIVATE\s+KEY-----)"
)


def _render_python_jobs(template: WorkflowTemplate, *, has_ruff: bool, has_mypy: bool, project_type: str) -> str:
    py_ver = template.defaults.get("python_version", "3.11")
    timeout = int(template.defaults.get("timeout_minutes", 15))
    lint_cmd = "ruff check ." if has_ruff else "python -m compileall -q ."
    type_step = (
        "\n      - name: Run static type checks\n        run: mypy ."
        if has_mypy
        else ""
    )
    extra_job = ""
    if project_type == "trading-system":
        extra_job = f"""
  risk-checks:
    runs-on: ubuntu-latest
    timeout-minutes: {timeout}
    env:
      TRADING_MODE: dry-run
    steps:
      - uses: {PINNED_ACTIONS['checkout']}
      - uses: {PINNED_ACTIONS['setup_python']}
        with:
          python-version: "{py_ver}"
      - name: Install dependencies
        run: python -m pip install -e ".[dev]"
      - name: Run sandbox/mocked risk-limit checks (no live orders)
        run: python -m pytest -q -k "risk or replay or mock" || python -m pytest -q
"""
    elif project_type == "ai-agent":
        extra_job = f"""
  safety-checks:
    runs-on: ubuntu-latest
    timeout-minutes: {timeout}
    steps:
      - uses: {PINNED_ACTIONS['checkout']}
      - uses: {PINNED_ACTIONS['setup_python']}
        with:
          python-version: "{py_ver}"
      - name: Install dependencies
        run: python -m pip install -e ".[dev]"
      - name: Run deterministic safety and schema checks
        run: python -m pytest -q -k "policy or security or schema" || python -m pytest -q
"""
    return f"""name: BrickAI CI

on:
  pull_request:
    branches: [main]
  push:
    branches: [main]

permissions:
  contents: read

concurrency:
  group: ci-${{{{ github.workflow }}}}-${{{{ github.ref }}}}
  cancel-in-progress: true

jobs:
  quality:
    runs-on: ubuntu-latest
    timeout-minutes: {timeout}
    steps:
      - uses: {PINNED_ACTIONS['checkout']}
      - uses: {PINNED_ACTIONS['setup_python']}
        with:
          python-version: "{py_ver}"
      - name: Install dependencies
        run: python -m pip install --upgrade pip && pip install -e ".[dev]"
      - name: Run lint and syntax checks
        run: {lint_cmd}{type_step}

  tests:
    runs-on: ubuntu-latest
    timeout-minutes: {timeout}
    steps:
      - uses: {PINNED_ACTIONS['checkout']}
      - uses: {PINNED_ACTIONS['setup_python']}
        with:
          python-version: "{py_ver}"
      - name: Install dependencies
        run: python -m pip install --upgrade pip && pip install -e ".[dev]"
      - name: Run test suite
        run: python -m pytest -q

  security:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: {PINNED_ACTIONS['checkout']}
      - name: Check for committed secret patterns
        run: python -m brickai.cli audit --json || true
{extra_job}"""


def _render_typescript_jobs(template: WorkflowTemplate) -> str:
    node_ver = template.defaults.get("node_version", "20")
    timeout = int(template.defaults.get("timeout_minutes", 20))
    return f"""name: BrickAI CI

on:
  pull_request:
    branches: [main]
  push:
    branches: [main]

permissions:
  contents: read

concurrency:
  group: ci-${{{{ github.workflow }}}}-${{{{ github.ref }}}}
  cancel-in-progress: true

jobs:
  quality:
    runs-on: ubuntu-latest
    timeout-minutes: {timeout}
    steps:
      - uses: {PINNED_ACTIONS['checkout']}
      - uses: {PINNED_ACTIONS['setup_node']}
        with:
          node-version: "{node_ver}"
          cache: "npm"
      - name: Install dependencies (lockfile)
        run: npm ci
      - name: Lint and typecheck
        run: npm run lint --if-present && npm run typecheck --if-present

  tests:
    runs-on: ubuntu-latest
    timeout-minutes: {timeout}
    steps:
      - uses: {PINNED_ACTIONS['checkout']}
      - uses: {PINNED_ACTIONS['setup_node']}
        with:
          node-version: "{node_ver}"
          cache: "npm"
      - name: Install dependencies (lockfile)
        run: npm ci
      - name: Run tests
        run: npm test --if-present

  build:
    runs-on: ubuntu-latest
    timeout-minutes: {timeout}
    needs: [quality, tests]
    steps:
      - uses: {PINNED_ACTIONS['checkout']}
      - uses: {PINNED_ACTIONS['setup_node']}
        with:
          node-version: "{node_ver}"
          cache: "npm"
      - name: Install dependencies (lockfile)
        run: npm ci
      - name: Production build
        run: npm run build --if-present

  security:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: {PINNED_ACTIONS['checkout']}
      - uses: {PINNED_ACTIONS['setup_node']}
        with:
          node-version: "{node_ver}"
      - name: Dependency audit
        run: npm audit --audit-level=high || true
"""


def validate_github_workflow(yaml_text: str) -> dict[str, Any]:
    """Static syntax & security policy validator for generated GitHub Actions YAML."""
    errors: list[str] = []
    warnings: list[str] = []

    if not yaml_text.strip():
        errors.append("Workflow file is empty.")
        return {"valid": False, "errors": errors, "warnings": warnings}

    for required_key in ("name:", "on:", "jobs:", "permissions:"):
        if required_key not in yaml_text:
            errors.append(f"Missing required top-level key '{required_key[:-1]}'.")

    if "write-all" in yaml_text or "permissions:\n  contents: write" in yaml_text:
        errors.append("Excessive token permissions detected; PR workflows must use minimal read-only permissions.")

    if "pull_request_target" in yaml_text:
        errors.append("Unsafe 'pull_request_target' trigger detected in generated workflow.")

    if "timeout-minutes:" not in yaml_text:
        warnings.append("Jobs should specify explicit timeout-minutes.")

    if "concurrency:" not in yaml_text:
        warnings.append("Workflow should define concurrency controls to avoid duplicate runs.")

    if _EMBEDDED_SECRET_RE.search(yaml_text):
        errors.append("Embedded secret pattern detected in workflow YAML.")

    for match in _UNPINNED_ACTION_RE.finditer(yaml_text):
        action_name = match.group(1)
        ref = match.group(2)
        if not ref:
            continue
        errors.append(f"Unpinned action reference '{action_name}@{ref}' is prohibited.")

    if re.search(r"uses:\s*[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\s*$", yaml_text, re.MULTILINE):
        errors.append("Action reference without version tag/SHA detected.")

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "checked_by": "bdi.static_policy_validator.v1",
    }


class WorkflowArchitect:
    """Builds provider-neutral workflow plans, renders GitHub Actions, validates, and diffs."""

    def __init__(self, registry: TemplateRegistry | None = None) -> None:
        self.registry = registry or TemplateRegistry()

    def create_plan(
        self,
        profile: ProjectProfile,
        *,
        provider: str = "github",
        target_path: str = ".github/workflows/brickai-ci.yml",
        existing_workflows: dict[str, str] | None = None,
    ) -> WorkflowPlan:
        project_type = str(profile.detected_stack.get("project_type", "python-library"))
        template = self.registry.select_for_project(project_type, provider=provider)
        obs = profile.architecture_facts.get("observed", {})

        if project_type == "typescript-react":
            yaml_text = _render_typescript_jobs(template)
        else:
            yaml_text = _render_python_jobs(
                template,
                has_ruff=bool(obs.get("has_lint_config")),
                has_mypy=bool(obs.get("has_type_checking")),
                project_type=project_type,
            )

        existing = existing_workflows or {}
        conflicts: list[str] = []
        if target_path in existing:
            conflicts.append(f"Target workflow '{target_path}' already exists and will not be overwritten silently.")
        for wf_path in profile.workflow_inventory.get("github_actions", []):
            if wf_path != target_path:
                conflicts.append(f"Existing workflow preserved: {wf_path}")

        old_content = existing.get(target_path, "")
        diff_lines = list(
            difflib.unified_diff(
                old_content.splitlines(),
                yaml_text.splitlines(),
                fromfile=f"a/{target_path}",
                tofile=f"b/{target_path}",
                lineterm="",
            )
        )
        diff_preview = redact_secrets("\n".join(diff_lines))

        plan_spec: dict[str, Any] = {
            "provider": provider,
            "project_type": project_type,
            "template_id": template.template_id,
            "template_version": template.version,
            "triggers": ["pull_request", "push:main"],
            "permissions": dict(template.required_permissions),
            "stages": list(template.stages),
            "concurrency": {"cancel_in_progress": True},
            "security_notes": list(template.security_notes),
        }

        validation = validate_github_workflow(yaml_text)
        status = "valid" if validation["valid"] else "invalid"

        return WorkflowPlan(
            id=new_id("plan"),
            project_id=profile.project_id,
            provider=provider,
            template_ids=[f"{template.template_id}@{template.version}"],
            plan=plan_spec,
            generated_files={target_path: yaml_text},
            validation_results=validation,
            status=status,
            conflicts=conflicts,
            diff_preview=diff_preview,
        )

    def validate_plan(self, plan: WorkflowPlan) -> dict[str, Any]:
        all_errors: list[str] = []
        all_warnings: list[str] = []
        for path, content in plan.generated_files.items():
            res = validate_github_workflow(content)
            for err in res["errors"]:
                all_errors.append(f"{path}: {err}")
            for warn in res["warnings"]:
                all_warnings.append(f"{path}: {warn}")
        result = {
            "valid": len(all_errors) == 0,
            "errors": all_errors,
            "warnings": all_warnings,
            "checked_by": "bdi.static_policy_validator.v1",
        }
        plan.validation_results = result
        plan.status = "valid" if result["valid"] else "invalid"
        return result
