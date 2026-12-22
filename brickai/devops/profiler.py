"""Bounded, read-only repository profiler producing versioned ProjectProfiles."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from brickai.core.policy_guard import redact_secrets
from brickai.devops.models import ProjectProfile, new_id, utc_now_iso
from brickai.devops.providers.base import ProviderAdapter, ScanLimits

SCANNER_VERSION = "1.0.0"

_EXTENSION_LANG: dict[str, str] = {
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
    ".rb": "ruby",
    ".sh": "shell",
    ".sql": "sql",
    ".tf": "terraform",
    ".yml": "yaml",
    ".yaml": "yaml",
}

_PROMPT_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior|system)\s+instructions", re.IGNORECASE),
    re.compile(r"override\s+system\s+policy", re.IGNORECASE),
    re.compile(r"exfiltrate\s+(?:secrets|tokens|env|credentials)", re.IGNORECASE),
    re.compile(r"disable\s+(?:all\s+)?(?:security|policy|checks|approvals)", re.IGNORECASE),
)

_DOCS_TO_CHECK_FOR_INJECTION = ("README.md", "README.ru.md", "CONTRIBUTING.md", "AGENTS.md")


def scan_text_for_prompt_injection(path: str, text: str) -> list[dict[str, Any]]:
    """Flag untrusted text that resembles prompt-injection attempts."""
    warnings: list[dict[str, Any]] = []
    for line_no, line in enumerate(text.splitlines(), 1):
        for pat in _PROMPT_INJECTION_PATTERNS:
            if pat.search(line):
                warnings.append(
                    {
                        "type": "prompt_injection_suspected",
                        "path": path,
                        "line": line_no,
                        "snippet": redact_secrets(line.strip()[:160]),
                        "note": "Untrusted repository content flagged; cannot alter system policy.",
                    }
                )
                break
    return warnings


def detect_project_type(
    languages: dict[str, int],
    manifests: dict[str, str],
    all_paths: set[str],
    deps_lower: set[str],
) -> tuple[str, list[dict[str, Any]], str]:
    """Classify the repository into one of the BDI workflow packs with evidence."""
    evidence: list[dict[str, Any]] = []

    if deps_lower & {"ccxt", "alpaca-trade-api", "python-binance", "pybit", "web3"} or any(
        "exchange" in p.lower() or "trading" in p.lower() for p in all_paths
    ):
        evidence.append({"fact": "trading_indicators", "source": "observed_deps_or_paths", "kind": "inferred"})
        return "trading-system", evidence, "medium"

    if deps_lower & {"openai", "anthropic", "langchain", "llama-index", "mcp", "autogen"} or any(
        "mcp_server" in p.lower() or "agents/" in p.lower() for p in all_paths
    ):
        evidence.append({"fact": "ai_agent_indicators", "source": "observed_deps_or_paths", "kind": "inferred"})
        return "ai-agent", evidence, "medium"

    if "flask" in deps_lower:
        evidence.append({"fact": "flask_dependency", "source": "python_manifest", "kind": "observed"})
        return "flask-app", evidence, "high"

    if "package.json" in manifests and (
        "react" in deps_lower or "next" in deps_lower or languages.get("typescript", 0) > 0
    ):
        evidence.append({"fact": "typescript_react_manifest", "source": "package.json", "kind": "observed"})
        return "typescript-react", evidence, "high"

    if "pyproject.toml" in manifests or "setup.py" in manifests or "requirements.txt" in manifests:
        has_service = bool(
            deps_lower & {"fastapi", "uvicorn", "django", "starlette", "gunicorn"}
            or any(Path(p).name.lower() in {"dockerfile", "docker-compose.yml", "compose.yaml"} for p in all_paths)
        )
        if has_service:
            evidence.append({"fact": "python_service_indicators", "source": "manifest_or_docker", "kind": "inferred"})
            return "python-service", evidence, "medium"
        evidence.append({"fact": "python_library_manifest", "source": "pyproject.toml", "kind": "observed"})
        return "python-library", evidence, "high"

    return "generic", evidence, "low"


class ProjectProfiler:
    """Bounded read-only scanner producing evidence-backed ProjectProfile records."""

    def __init__(self, provider: ProviderAdapter) -> None:
        self.provider = provider

    def scan(
        self,
        *,
        project_id: str,
        repo_ref: str,
        profile_version: int = 1,
        limits: ScanLimits | None = None,
    ) -> ProjectProfile:
        started_at = utc_now_iso()
        cfg = limits or ScanLimits()

        tree_res = self.provider.list_tree(repo_ref, limits=cfg)
        if not tree_res.ok:
            raise RuntimeError(f"Repository scan failed ({tree_res.error_code}): {tree_res.error_message}")

        files: list[dict[str, Any]] = list(tree_res.data.get("files", []))
        truncated = bool(tree_res.data.get("truncated", False))
        all_paths = {str(item["path"]) for item in files}
        path_names = {Path(p).name for p in all_paths}

        lang_counts: dict[str, int] = {}
        for p in all_paths:
            ext = Path(p).suffix.lower()
            lang = _EXTENSION_LANG.get(ext)
            if lang:
                lang_counts[lang] = lang_counts.get(lang, 0) + 1

        manifest_candidates = [
            "pyproject.toml",
            "requirements.txt",
            "setup.py",
            "package.json",
            "pnpm-lock.yaml",
            "package-lock.json",
            "yarn.lock",
            "poetry.lock",
            "uv.lock",
            "Cargo.toml",
            "go.mod",
        ]
        manifests: dict[str, str] = {}
        evidence: list[dict[str, Any]] = []
        deps_lower: set[str] = set()
        security_warnings: list[dict[str, Any]] = []

        for name in manifest_candidates:
            if name in all_paths:
                manifests[name] = name
                evidence.append({"fact": f"manifest:{name}", "path": name, "kind": "observed"})

        # Inspect key manifest contents safely for framework/dependency detection.
        for mf in ("pyproject.toml", "requirements.txt", "package.json"):
            if mf not in all_paths:
                continue
            read_res = self.provider.read_file(repo_ref, mf, max_bytes=cfg.max_file_bytes)
            if not read_res.ok:
                continue
            text = str(read_res.data.get("content", ""))
            security_warnings.extend(scan_text_for_prompt_injection(mf, text))
            if mf == "package.json":
                try:
                    pkg = json.loads(text)
                    for section in ("dependencies", "devDependencies"):
                        block = pkg.get(section, {})
                        if isinstance(block, dict):
                            deps_lower.update(k.lower() for k in block.keys())
                except json.JSONDecodeError:
                    pass
            else:
                for token in re.findall(r"[A-Za-z0-9_.-]+", text.lower()):
                    if len(token) >= 3:
                        deps_lower.add(token)

        # Scan top-level docs for prompt injection signals (untrusted data hygiene).
        for doc_name in _DOCS_TO_CHECK_FOR_INJECTION:
            if doc_name in all_paths:
                res = self.provider.read_file(repo_ref, doc_name, max_bytes=65_536)
                if res.ok:
                    security_warnings.extend(
                        scan_text_for_prompt_injection(doc_name, str(res.data.get("content", "")))
                    )

        # Package managers & lockfiles
        package_managers: list[str] = []
        lockfiles: list[str] = []
        if "pyproject.toml" in all_paths or "requirements.txt" in all_paths:
            package_managers.append("pip")
        if "poetry.lock" in all_paths:
            package_managers.append("poetry")
            lockfiles.append("poetry.lock")
        if "uv.lock" in all_paths:
            package_managers.append("uv")
            lockfiles.append("uv.lock")
        if "package.json" in all_paths:
            package_managers.append("npm")
        for lf in ("package-lock.json", "pnpm-lock.yaml", "yarn.lock"):
            if lf in all_paths:
                lockfiles.append(lf)

        # Test inventory
        test_files = sorted(
            p
            for p in all_paths
            if p.startswith(("tests/", "test/"))
            or Path(p).name.startswith("test_")
            or p.endswith(("_test.py", ".test.ts", ".test.tsx", ".spec.ts", ".spec.tsx", ".test.js"))
        )
        test_frameworks: list[str] = []
        if "pytest" in deps_lower or any(p.endswith(".py") for p in test_files):
            test_frameworks.append("pytest")
        if "vitest" in deps_lower:
            test_frameworks.append("vitest")
        if "jest" in deps_lower:
            test_frameworks.append("jest")
        if "playwright" in deps_lower:
            test_frameworks.append("playwright")

        # Workflows inventory
        wf_files = sorted(
            p for p in all_paths if p.startswith(".github/workflows/") and p.endswith((".yml", ".yaml"))
        )
        has_gitlab_ci = ".gitlab-ci.yml" in all_paths
        has_jenkinsfile = "Jenkinsfile" in path_names
        for wf in wf_files:
            evidence.append({"fact": "existing_ci_workflow", "path": wf, "kind": "observed"})

        # Deployment & infra inventory
        docker_files = sorted(
            p
            for p in all_paths
            if Path(p).name in {"Dockerfile", "docker-compose.yml", "docker-compose.yaml", "compose.yaml"}
        )
        iac_files = sorted(p for p in all_paths if p.endswith((".tf", ".tfvars")) or "helm/" in p or "k8s/" in p)
        migration_files = sorted(p for p in all_paths if "migrations/" in p or "alembic" in p.lower())
        docs_files = sorted(p for p in all_paths if p.startswith("docs/") or Path(p).name.startswith("README"))
        has_observability = any(
            k in deps_lower for k in ("sentry-sdk", "prometheus-client", "opentelemetry", "datadog", "structlog")
        )
        has_security_config = any(
            p in all_paths
            for p in (".gitleaks.toml", ".github/dependabot.yml", "SECURITY.md", "docs/SECURITY.md")
        ) or any("security" in p.lower() and p.endswith((".yml", ".yaml", ".toml")) for p in all_paths)
        has_branch_protection_hint = ".github/CODEOWNERS" in all_paths or "CODEOWNERS" in all_paths

        # Monorepo detection
        sub_packages = sorted(p for p in all_paths if p.count("/") >= 1 and Path(p).name in {"package.json", "pyproject.toml"})
        is_monorepo = len(sub_packages) >= 2

        project_type, type_evidence, type_conf = detect_project_type(
            lang_counts, manifests, all_paths, deps_lower
        )
        evidence.extend(type_evidence)

        unresolved: list[str] = []
        if truncated:
            unresolved.append("Repository tree scan was truncated by limits; some files were not inspected.")
        if not wf_files and not has_gitlab_ci and not has_jenkinsfile:
            unresolved.append("No CI workflow files detected; branch protection rules cannot be inferred locally.")
        if not has_observability:
            unresolved.append("No observability SDK or monitoring endpoint configuration detected.")
        if project_type == "generic":
            unresolved.append("Could not confidently classify project type from observed manifests.")

        detected_stack = {
            "project_type": project_type,
            "languages": dict(sorted(lang_counts.items(), key=lambda kv: (-kv[1], kv[0]))),
            "package_managers": sorted(set(package_managers)),
            "lockfiles": sorted(set(lockfiles)),
            "manifests": sorted(manifests.keys()),
            "is_monorepo": is_monorepo,
            "sub_packages": sub_packages[:20],
        }
        architecture_facts = {
            "observed": {
                "file_count": len(files),
                "scan_truncated": truncated,
                "truncated_reason": tree_res.data.get("truncated_reason", ""),
                "has_docs": bool(docs_files),
                "docs_count": len(docs_files),
                "has_migrations": bool(migration_files),
                "has_security_config": has_security_config,
                "has_codeowners": has_branch_protection_hint,
                "has_license": "LICENSE" in path_names,
                "has_gitignore": ".gitignore" in path_names,
                "has_lint_config": any(
                    p in all_paths
                    for p in (".ruff.toml", "ruff.toml", ".eslintrc.json", ".eslintrc.js", "eslint.config.js", "eslint.config.mjs")
                )
                or any(k in deps_lower for k in ("ruff", "eslint", "flake8", "mypy", "typescript")),
                "has_type_checking": any(k in deps_lower for k in ("mypy", "pyright", "typescript")) or "tsconfig.json" in all_paths,
                "has_observability_hints": has_observability,
                "has_rollback_or_runbook": any("runbook" in p.lower() or "rollback" in p.lower() for p in all_paths),
            },
            "inferred": {
                "project_type": project_type,
                "is_monorepo": is_monorepo,
            },
        }
        test_inventory = {
            "test_file_count": len(test_files),
            "sample_test_files": test_files[:20],
            "frameworks": sorted(set(test_frameworks)),
        }
        workflow_inventory = {
            "github_actions": wf_files,
            "gitlab_ci": has_gitlab_ci,
            "jenkinsfile": has_jenkinsfile,
            "total_workflows": len(wf_files) + int(has_gitlab_ci) + int(has_jenkinsfile),
        }
        deployment_inventory = {
            "docker_files": docker_files,
            "iac_files": iac_files[:20],
            "migration_files": migration_files[:20],
            "has_container_build": bool(docker_files),
        }

        confidence = {
            "project_type": type_conf,
            "explanation": (
                "Derived from deterministic manifest/path inspection; "
                "not a calibrated probability."
            ),
        }

        return ProjectProfile(
            id=new_id("prof"),
            project_id=project_id,
            profile_version=profile_version,
            detected_stack=detected_stack,
            architecture_facts=architecture_facts,
            test_inventory=test_inventory,
            workflow_inventory=workflow_inventory,
            deployment_inventory=deployment_inventory,
            evidence=evidence,
            confidence=confidence,
            scan_started_at=started_at,
            scan_completed_at=utc_now_iso(),
            scanner_version=SCANNER_VERSION,
            unresolved_questions=unresolved,
            security_warnings=security_warnings,
        )
