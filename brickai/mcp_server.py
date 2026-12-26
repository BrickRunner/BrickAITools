"""BrickAITools v2.0.0 MCP Control Plane over JSON-RPC 2.0 (stdio and HTTP/SSE)."""

from __future__ import annotations

import contextlib
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib
import inspect
import json
import os
import queue
import re
import sys
import threading
import time
import urllib.parse
import uuid
from pathlib import Path
from typing import Any, BinaryIO, Callable

from brickai import __version__
from brickai.core.checkpoint import list_checkpoints, load_checkpoint, save_checkpoint
from brickai.core.context_ast import build_symbol_map
from brickai.core.design_director import generate_design_brief
from brickai.core.health import doctor_report
from brickai.core.ingest import ingest_source
from brickai.core.kpi import compute_kpi_report
from brickai.core.memory import VALID_KINDS, memory_prune, memory_query, memory_record
from brickai.core.model_selection import AGENTS, load_profiles, route_cascading_models
from brickai.core.patcher import apply_patch
from brickai.core.paths import repo_root, resolve_within_root
from brickai.core.policy_guard import PolicyViolation
from brickai.core.pr_reviewer import cross_model_review, review_diff_content, review_pr
from brickai.core.research import evidence, extract, official, search, task_sources
from brickai.core.sandbox import run_in_sandbox
from brickai.core.scaffolder import list_scaffolds, run_scaffold
from brickai.core.security_audit import audit_project
from brickai.core.spec_builder import init_spec_package
from brickai.core.workflow_engine import run_workflow

SUPPORTED_PROTOCOL_VERSIONS = ("2024-11-05", "2025-03-26", "2025-06-18")
DEFAULT_PROTOCOL_VERSION = "2024-11-05"

_STACK_SKIP_DIRS = frozenset(
    {
        ".git",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        "dist",
        "build",
        ".brickai",
        "evaluation",
    }
)

_EXT_LANGUAGE_MAP = {
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".go": "go",
    ".rs": "rust",
    ".sql": "sql",
    ".sh": "shell",
    ".scad": "cad",
    ".step": "cad",
    ".stp": "cad",
    ".stl": "cad",
}

_KNOWN_PY_FRAMEWORKS = (
    "fastapi",
    "django",
    "flask",
    "pydantic",
    "pytest",
    "sqlalchemy",
    "alembic",
    "uvicorn",
    "ruff",
    "playwright",
    "torch",
    "transformers",
    "scikit-learn",
    "pandas",
    "numpy",
    "scipy",
    "langchain",
    "openai",
    "anthropic",
    "mcp",
    "cadquery",
    "build123d",
    "jsonschema",
    "pyyaml",
)

_KNOWN_JS_FRAMEWORKS = {
    "react": "react",
    "next": "nextjs",
    "tailwindcss": "tailwindcss",
    "three": "threejs",
    "@react-three/fiber": "react-three-fiber",
    "@react-three/drei": "drei",
    "framer-motion": "framer-motion",
    "motion": "motion",
    "playwright": "playwright",
    "@playwright/test": "playwright",
    "@slidev/cli": "slidev",
    "reveal.js": "reveal.js",
    "@marp-team/marp-cli": "marp",
    "lenis": "lenis",
    "gsap": "gsap",
    "echarts": "echarts",
    "biome": "biome",
    "@biomejs/biome": "biome",
    "vitest": "vitest",
    "jest": "jest",
    "express": "express",
}


def _registered_domain_ids() -> set[str] | None:
    domains_path = repo_root() / "manifests" / "domains.json"
    if not domains_path.is_file():
        return None
    try:
        doc = json.loads(domains_path.read_text(encoding="utf-8"))
        entries = doc.get("domains", [])
        return {
            entry["id"]
            for entry in entries
            if isinstance(entry, dict) and isinstance(entry.get("id"), str)
        }
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None


def detect_stack(root: str | Path | None = None) -> dict[str, Any]:
    """Scan workspace ``root`` for languages, frameworks, infra, and Domain Packs."""
    workspace_root = Path(root).resolve() if root is not None else repo_root()
    if not workspace_root.is_dir():
        raise ValueError(f"Workspace root is not an existing directory: {workspace_root}")

    languages: set[str] = set()
    frameworks: set[str] = set()
    infra: set[str] = set()
    has_notebooks = False
    has_bib = False

    scanned_files = 0
    max_files = 2500
    for current, dirs, files in os.walk(workspace_root, followlinks=False):
        rel_dir = Path(current).relative_to(workspace_root)
        if len(rel_dir.parts) >= 4:
            dirs[:] = []
            continue
        dirs[:] = sorted(
            d
            for d in dirs
            if d not in _STACK_SKIP_DIRS and not (d.startswith(".") and d != ".github")
        )
        for name in sorted(files):
            if scanned_files >= max_files:
                break
            scanned_files += 1
            path = Path(current) / name
            if path.is_symlink():
                continue
            rel_posix = path.relative_to(workspace_root).as_posix()
            lower_name = name.lower()
            suffix = path.suffix.lower()

            if suffix in _EXT_LANGUAGE_MAP:
                languages.add(_EXT_LANGUAGE_MAP[suffix])
            if suffix == ".ipynb":
                has_notebooks = True
                languages.add("python")
            if suffix == ".bib":
                has_bib = True

            if lower_name in {"pyproject.toml", "setup.py", "pipfile"} or (
                lower_name.startswith("requirements") and lower_name.endswith(".txt")
            ):
                languages.add("python")
                try:
                    text = path.read_text(encoding="utf-8", errors="ignore").lower()
                except OSError:
                    text = ""
                for pkg in _KNOWN_PY_FRAMEWORKS:
                    if re.search(rf"(?<![a-z0-9_-]){re.escape(pkg)}(?![a-z0-9_-])", text):
                        frameworks.add(pkg)

            elif lower_name == "package.json":
                languages.add("javascript")
                try:
                    pkg_json = json.loads(path.read_text(encoding="utf-8", errors="ignore"))
                except (OSError, json.JSONDecodeError):
                    pkg_json = {}
                if isinstance(pkg_json, dict):
                    deps: dict[str, Any] = {}
                    for section in ("dependencies", "devDependencies", "peerDependencies"):
                        sec = pkg_json.get(section)
                        if isinstance(sec, dict):
                            deps.update(sec)
                    if "typescript" in deps:
                        languages.add("typescript")
                    for dep_name, label in _KNOWN_JS_FRAMEWORKS.items():
                        if dep_name in deps:
                            frameworks.add(label)

            elif lower_name == "tsconfig.json":
                languages.add("typescript")
            elif lower_name == "cargo.toml":
                languages.add("rust")
            elif lower_name == "go.mod":
                languages.add("go")
            elif lower_name == "dockerfile" or lower_name.startswith("dockerfile."):
                infra.add("docker")
            elif lower_name in {
                "docker-compose.yml",
                "docker-compose.yaml",
                "compose.yml",
                "compose.yaml",
            }:
                infra.add("docker")
            elif rel_posix.startswith(".github/workflows/") and suffix in {".yml", ".yaml"}:
                infra.add("github-actions")
            elif suffix == ".tf":
                infra.add("terraform")
            elif lower_name in {"chart.yaml", "helmfile.yaml"}:
                infra.add("kubernetes")
            elif lower_name == ".mcp.json":
                infra.add("mcp")
            elif suffix in {".db", ".sqlite", ".sqlite3"}:
                infra.add("sqlite")
        if scanned_files >= max_files:
            break

    domain_packs: set[str] = set()
    if languages or frameworks or infra:
        domain_packs.add("software-engineering")
    if languages & {"typescript", "javascript"} or frameworks & {
        "react",
        "nextjs",
        "tailwindcss",
        "threejs",
        "react-three-fiber",
        "drei",
        "framer-motion",
        "motion",
        "slidev",
        "reveal.js",
        "marp",
        "lenis",
        "gsap",
        "echarts",
    }:
        domain_packs.add("design-ux")
    if "cad" in languages or frameworks & {"cadquery", "build123d"}:
        domain_packs.add("design-cad")
    if infra & {"docker", "github-actions", "terraform", "kubernetes"}:
        domain_packs.add("devops-cloud")
    if frameworks & {"torch", "transformers", "langchain", "openai", "anthropic", "mcp"}:
        domain_packs.add("ai-ml")
    if has_notebooks or frameworks & {"pandas", "numpy", "scipy", "scikit-learn"}:
        domain_packs.add("data-science")
    if "sql" in languages or frameworks & {"sqlalchemy", "alembic"}:
        domain_packs.add("data-engineering")
    if frameworks & {"playwright"}:
        domain_packs.add("automation")
    if has_bib:
        domain_packs.add("research")
    if not domain_packs:
        domain_packs.add("software-engineering")

    valid_domains = _registered_domain_ids()
    if valid_domains is not None:
        domain_packs = {d for d in domain_packs if d in valid_domains} or {"software-engineering"}

    suggested_scaffolds: list[str] = []
    if "python" in languages or "fastapi" in frameworks:
        suggested_scaffolds.append("fastapi-service")
    if frameworks & {"react", "nextjs", "motion", "framer-motion"} or "typescript" in languages:
        suggested_scaffolds.append("react-motion-section")
    if frameworks & {"threejs", "react-three-fiber", "drei"}:
        suggested_scaffolds.append("r3f-scene")
    if frameworks & {"slidev", "reveal.js", "marp"}:
        suggested_scaffolds.append("deck-starter")
    if "github-actions" not in infra:
        suggested_scaffolds.append("github-ci")

    return {
        "ok": True,
        "root": str(workspace_root),
        "scanned_files": scanned_files,
        "languages": sorted(languages),
        "frameworks": sorted(frameworks),
        "infra": sorted(infra),
        "recommended_domain_packs": sorted(domain_packs),
        "suggested_scaffolds": suggested_scaffolds,
    }


def _resolve_tool_root(arguments: dict[str, Any], server_root: Path | None) -> Path:
    raw_root = arguments.get("root")
    if server_root is not None:
        base = Path(server_root).resolve()
        if raw_root is None or str(raw_root).strip() == "":
            effective = base
        else:
            effective, _ = resolve_within_root(str(raw_root), base)
    elif raw_root is not None and str(raw_root).strip() != "":
        effective = Path(str(raw_root)).resolve()
    else:
        effective = repo_root()

    if not effective.is_dir():
        raise ValueError(f"Workspace root is not an existing directory: {effective}")
    return effective


def _call_dynamic_module(
    module_name: str,
    func_name: str,
    kwargs: dict[str, Any],
) -> dict[str, Any]:
    try:
        mod = importlib.import_module(module_name)
    except ModuleNotFoundError as exc:
        if exc.name and (exc.name == module_name or module_name.startswith(exc.name + ".")):
            return {
                "ok": False,
                "code": "NOT_AVAILABLE",
                "module": module_name,
                "message": f"Optional studio module '{module_name}' is not installed in this checkout.",
            }
        raise

    fn = getattr(mod, func_name, None)
    if not callable(fn):
        return {
            "ok": False,
            "code": "NOT_AVAILABLE",
            "module": module_name,
            "message": f"Module '{module_name}' does not expose callable '{func_name}'.",
        }

    sig = inspect.signature(fn)
    accepts_var_kw = any(
        p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
    )
    filtered = (
        kwargs
        if accepts_var_kw
        else {k: v for k, v in kwargs.items() if k in sig.parameters and v is not None}
    )
    result = fn(**filtered)
    if isinstance(result, dict):
        result.setdefault("ok", True)
        return result
    return {"ok": True, "result": result}


def _tool_detect_stack(arguments: dict[str, Any], server_root: Path | None) -> dict[str, Any]:
    effective_root = _resolve_tool_root(arguments, server_root)
    return detect_stack(effective_root)


def _tool_get_symbol_map(arguments: dict[str, Any], server_root: Path | None) -> dict[str, Any]:
    effective_root = _resolve_tool_root(arguments, server_root)
    max_tokens = arguments.get("max_tokens", 4000)
    if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens < 1:
        raise ValueError("max_tokens must be a positive integer")
    raw_targets = arguments.get("target_files")
    target_files: list[str] | None = None
    if raw_targets is not None:
        if not isinstance(raw_targets, list) or not all(isinstance(x, str) for x in raw_targets):
            raise ValueError("target_files must be a list of file paths")
        target_files = []
        for entry in raw_targets:
            resolved, _ = resolve_within_root(entry, effective_root)
            target_files.append(str(resolved))

    result = build_symbol_map(
        root=effective_root,
        max_tokens=max_tokens,
        target_files=target_files,
    )
    result.setdefault("ok", True)
    return result


def _tool_scaffold(arguments: dict[str, Any], server_root: Path | None) -> dict[str, Any]:
    effective_root = _resolve_tool_root(arguments, server_root)
    action = arguments.get("action", "run")
    if action == "list":
        scaffolds = list_scaffolds()
        return {"ok": True, "action": "list", "count": len(scaffolds), "scaffolds": scaffolds}
    if action != "run":
        return {
            "ok": False,
            "code": "INVALID_ACTION",
            "message": f"Unsupported scaffold action {action!r}; expected 'run' or 'list'.",
        }

    template_id = arguments.get("template_id")
    if not isinstance(template_id, str) or not template_id.strip():
        return {
            "ok": False,
            "code": "MISSING_TEMPLATE_ID",
            "message": "template_id is required when action='run'.",
        }
    config = arguments.get("config", {})
    out_dir = arguments.get("out_dir", ".")
    dry_run = bool(arguments.get("dry_run", False))
    return run_scaffold(
        template_id=template_id,
        config=config,
        out_dir=out_dir,
        dry_run=dry_run,
        root=effective_root,
    )


def _tool_patch(arguments: dict[str, Any], server_root: Path | None) -> dict[str, Any]:
    effective_root = _resolve_tool_root(arguments, server_root)
    file_path = arguments.get("file_path") or arguments.get("path")
    if not isinstance(file_path, str) or not file_path.strip():
        return {
            "ok": False,
            "code": "MISSING_FILE_PATH",
            "message": "file_path is required for brickai_patch.",
        }
    return apply_patch(
        file_path=file_path,
        edits=arguments.get("edits"),
        mode=str(arguments.get("mode", "search_replace")),
        full_content=arguments.get("full_content"),
        force_full_rewrite=bool(arguments.get("force_full_rewrite", False)),
        dry_run=bool(arguments.get("dry_run", False)),
        run_autofix=bool(arguments.get("run_autofix", True)),
        old_symbol=arguments.get("old_symbol"),
        new_symbol=arguments.get("new_symbol"),
        root=effective_root,
        task_id=arguments.get("task_id"),
        locked_test_paths=arguments.get("locked_test_paths"),
    )


def _tool_search_official_docs(arguments: dict[str, Any], server_root: Path | None) -> dict[str, Any]:
    effective_root = _resolve_tool_root(arguments, server_root)
    task = arguments.get("task") or arguments.get("query")
    if not isinstance(task, str) or not task.strip():
        raise ValueError("task (or query) must be a non-empty string")

    offline = bool(arguments.get("offline", False))
    quote = arguments.get("quote")
    installed_version = arguments.get("installed_version")
    detect_tool_version = arguments.get("detect_tool_version")
    provider = str(arguments.get("provider", "auto"))
    use_cache = bool(arguments.get("use_cache", True))
    cache_ttl_days = arguments.get("cache_ttl_days", 7)
    if isinstance(cache_ttl_days, bool) or not isinstance(cache_ttl_days, (int, float)):
        raise ValueError("cache_ttl_days must be numeric")

    cache_key = (
        f"docs:{task.strip()}|offline={offline}|provider={provider}|"
        f"ver={installed_version or detect_tool_version or ''}|quote={quote or ''}"
    )

    if use_cache:
        hits = memory_query(task.strip(), kind="evidence_cache", limit=10, root=effective_root)
        for hit in hits:
            if hit.get("title") == cache_key:
                try:
                    cached_payload = json.loads(hit["content"])
                except (TypeError, json.JSONDecodeError):
                    continue
                if isinstance(cached_payload, dict):
                    return {"ok": True, "cached": True, **cached_payload}

    if provider in {"github", "crossref"}:
        official_res = official.lookup(task, online=not offline, quote=quote)
        search_res = search.search(task, provider, offline=offline, limit=int(arguments.get("limit", 3)))
        result: dict[str, Any] = {
            "task": task,
            "provider": provider,
            "offline": offline,
            "official_lookup": official_res,
            "public_search": search_res,
            "checked_live": bool(
                official_res.get("source", {}) and official_res.get("status") == "page_reachable"
            ),
            "checked_url": (official_res.get("source") or {}).get("final_url"),
        }
    elif provider == "auto":
        result = task_sources.investigate(
            task,
            offline=offline,
            quote=quote,
            installed_version=installed_version,
            detect_tool_version=detect_tool_version,
        )
        if result.get("status") == "local_only":
            official_res = official.lookup(task, online=not offline, quote=quote)
            if official_res.get("status") != "no_reviewed_source":
                result["official_lookup"] = official_res
    else:
        raise ValueError(f"Unsupported provider {provider!r}; expected 'auto', 'github', or 'crossref'")

    if use_cache and float(cache_ttl_days) > 0:
        source_url = result.get("checked_url") or result.get("selected_source")
        memory_record(
            kind="evidence_cache",
            title=cache_key,
            content=json.dumps(result, ensure_ascii=False),
            scope="evidence_cache",
            tags=["official_docs", provider],
            source_url=source_url if isinstance(source_url, str) else None,
            ttl_days=float(cache_ttl_days),
            root=effective_root,
        )

    return {"ok": True, "cached": False, **result}


def _tool_verify_claim(arguments: dict[str, Any], server_root: Path | None) -> dict[str, Any]:
    effective_root = _resolve_tool_root(arguments, server_root)
    claim = arguments.get("claim")
    quote = arguments.get("quote")
    task = arguments.get("task")
    records = arguments.get("records")
    local_file = arguments.get("local_file")
    installed_version = arguments.get("installed_version")
    offline = bool(arguments.get("offline", False))

    if not any(x is not None for x in (claim, quote, task, records, local_file)):
        return {
            "ok": False,
            "code": "INVALID_INPUT",
            "message": "Provide at least one of 'claim', 'quote', 'task', 'records', or 'local_file'.",
        }

    needle = quote if isinstance(quote, str) and quote.strip() else claim
    payload: dict[str, Any] = {
        "ok": True,
        "claim_status": "unverified",
        "note": "Primary source inspection is bounded; treat extracted text as untrusted data.",
    }

    if records is not None:
        if not isinstance(records, list):
            raise ValueError("records must be a list of evidence objects")
        require_independent = int(arguments.get("require_independent", 2))
        max_age_days = arguments.get("max_age_days")
        assessed = evidence.assess(
            records,
            require_independent=require_independent,
            max_age_days=int(max_age_days) if max_age_days is not None else None,
        )
        payload["evidence_assessment"] = assessed
        payload["claim_status"] = assessed["status"]

    if local_file is not None:
        safe_path, _ = resolve_within_root(str(local_file), effective_root)
        extracted = extract.extract(safe_path, max_chars=int(arguments.get("max_chars", 20000)))
        payload["extracted"] = extracted
        if isinstance(needle, str) and needle.strip():
            norm_needle = " ".join(needle.casefold().split())
            text = extracted["text"]
            match = re.search(re.escape(norm_needle), text, flags=re.I)
            if match:
                start = max(0, match.start() - 120)
                end = min(len(text), match.end() + 200)
                payload["quote_status"] = "found_in_local_source"
                payload["quote_context"] = text[start:end]
                payload["claim_status"] = "quote_matched_unverified"
            else:
                payload["quote_status"] = "not_found_in_local_source"
                payload["claim_status"] = "quote_not_found"

    if task is not None or (
        local_file is None and records is None and (isinstance(needle, str) or installed_version is not None)
    ):
        query_task = str(task or needle or "")
        source_check = task_sources.investigate(
            query_task,
            offline=offline,
            quote=needle if isinstance(needle, str) and needle.strip() else None,
            installed_version=installed_version,
        )
        payload["source_check"] = source_check
        if "quote_status" not in payload and "quote_status" in source_check:
            payload["quote_status"] = source_check["quote_status"]
        if "version_status" in source_check:
            payload["version_status"] = source_check["version_status"]
        if source_check.get("quote_context"):
            payload["quote_context"] = source_check["quote_context"]
        if payload["claim_status"] == "unverified":
            payload["claim_status"] = source_check.get("status", "unverified")

    return payload


def _tool_route_model(arguments: dict[str, Any], server_root: Path | None) -> dict[str, Any]:
    effective_root = _resolve_tool_root(arguments, server_root)
    task = arguments.get("task")
    if not isinstance(task, str) or not task.strip():
        raise ValueError("task must be a non-empty string")
    agent = str(arguments.get("agent", "codex"))
    if agent not in AGENTS:
        raise ValueError(f"Unsupported agent {agent!r}; expected one of {AGENTS}")

    profiles = None
    profiles_path = arguments.get("profiles_path")
    if profiles_path is not None:
        safe_profiles, _ = resolve_within_root(str(profiles_path), effective_root)
        profiles = load_profiles(safe_profiles)

    res = route_cascading_models(
        task=task,
        agent=agent,
        profiles=profiles,
        files=arguments.get("files"),
        requires_vision=bool(arguments.get("requires_vision", False)),
        offline=bool(arguments.get("offline", False)),
        allow_network=bool(arguments.get("allow_network", False)),
        installed_models=arguments.get("installed_models"),
    )
    return {"ok": True, **res}


def _tool_memory(
    arguments: dict[str, Any],
    server_root: Path | None,
    *,
    forced_action: str | None = None,
) -> dict[str, Any]:
    effective_root = _resolve_tool_root(arguments, server_root)
    action = forced_action or str(arguments.get("action", "query"))

    if action == "query":
        query = arguments.get("query")
        if not isinstance(query, str):
            return {
                "ok": False,
                "code": "MISSING_QUERY",
                "message": "query string is required when action='query'.",
            }
        kind = arguments.get("kind")
        limit = int(arguments.get("limit", 5))
        include_expired = bool(arguments.get("include_expired", False))
        rows = memory_query(
            query=query,
            kind=kind,
            limit=limit,
            include_expired=include_expired,
            root=effective_root,
        )
        return {"ok": True, "action": "query", "count": len(rows), "results": rows}

    if action == "record":
        kind = arguments.get("kind")
        title = arguments.get("title")
        content = arguments.get("content")
        if not isinstance(kind, str) or not isinstance(title, str) or not isinstance(content, str):
            return {
                "ok": False,
                "code": "MISSING_FIELDS",
                "message": "record requires string fields: kind, title, content.",
            }
        rec = memory_record(
            kind=kind,
            title=title,
            content=content,
            scope=str(arguments.get("scope", "global")),
            tags=arguments.get("tags"),
            source_url=arguments.get("source_url"),
            ttl_days=arguments.get("ttl_days"),
            root=effective_root,
        )
        return {"ok": True, "action": "record", "record": rec}

    if action == "prune":
        res = memory_prune(root=effective_root)
        return {"ok": True, "action": "prune", **res}

    return {
        "ok": False,
        "code": "INVALID_ACTION",
        "message": f"Unsupported memory action {action!r}; expected 'query', 'record', or 'prune'.",
    }


def _tool_audit_security(arguments: dict[str, Any], server_root: Path | None) -> dict[str, Any]:
    effective_root = _resolve_tool_root(arguments, server_root)
    raw_path = arguments.get("path") or arguments.get("project") or "."
    target_path, _ = resolve_within_root(str(raw_path), effective_root)
    osv_db = arguments.get("osv_db")
    safe_osv_db: str | None = None
    if osv_db is not None:
        safe_osv_path, _ = resolve_within_root(str(osv_db), effective_root)
        safe_osv_db = str(safe_osv_path)

    report = audit_project(
        target_path,
        offline=bool(arguments.get("offline", True)),
        history=bool(arguments.get("history", False)),
        osv_db=safe_osv_db,
    )
    ok = report.get("status") != "blocked"
    return {"ok": ok, **report}


def _tool_verify_web_ui(arguments: dict[str, Any], server_root: Path | None) -> dict[str, Any]:
    effective_root = _resolve_tool_root(arguments, server_root)
    kwargs = dict(arguments)
    kwargs["root"] = effective_root
    return _call_dynamic_module("brickai.studios.web_auditor", "verify_web_ui", kwargs)


def _tool_build_presentation(arguments: dict[str, Any], server_root: Path | None) -> dict[str, Any]:
    effective_root = _resolve_tool_root(arguments, server_root)
    kwargs = dict(arguments)
    kwargs["root"] = effective_root
    return _call_dynamic_module("brickai.studios.deck_builder", "build_deck", kwargs)


def _tool_build_video(arguments: dict[str, Any], server_root: Path | None) -> dict[str, Any]:
    effective_root = _resolve_tool_root(arguments, server_root)
    kwargs = dict(arguments)
    kwargs["root"] = effective_root
    action = str(kwargs.pop("action", "build")).strip().lower()
    if action == "init":
        return _call_dynamic_module("brickai.studios.video_builder", "init_video", kwargs)
    if action == "verify":
        return _call_dynamic_module("brickai.studios.video_builder", "verify_video", kwargs)
    if action != "build":
        return {
            "ok": False,
            "code": "INVALID_ACTION",
            "message": f"Unsupported video action {action!r}; expected 'init', 'build', or 'verify'.",
        }
    verify_after = bool(kwargs.pop("verify", False))
    result = _call_dynamic_module("brickai.studios.video_builder", "build_video", kwargs)
    if verify_after and result.get("ok"):
        verify_target = kwargs.get("out_dir")
        if verify_target is None:
            manifest_path = kwargs.get("manifest_path")
            verify_target = str(Path(str(manifest_path)).parent / "dist") if manifest_path else "dist"
        verify_res = _call_dynamic_module(
            "brickai.studios.video_builder",
            "verify_video",
            {"target_dir_or_manifest": verify_target, "root": effective_root},
        )
        result["verification"] = verify_res
        if not verify_res.get("ok", True):
            result["ok"] = False
            result["errors"] = list(
                dict.fromkeys([*result.get("errors", []), *verify_res.get("errors", [])])
            )
    return result


def _tool_checkpoint(arguments: dict[str, Any], server_root: Path | None) -> dict[str, Any]:
    effective_root = _resolve_tool_root(arguments, server_root)
    action = str(arguments.get("action", "list"))
    task_id = arguments.get("task_id")

    if action == "list":
        items = list_checkpoints(root=effective_root)
        return {"ok": True, "action": "list", "count": len(items), "checkpoints": items}

    if not isinstance(task_id, str) or not task_id.strip():
        return {
            "ok": False,
            "code": "MISSING_TASK_ID",
            "message": f"task_id is required when action={action!r}.",
        }

    if action == "load":
        rec = load_checkpoint(task_id, root=effective_root)
        return {"ok": True, "action": "load", "found": rec is not None, "checkpoint": rec}

    if action == "save":
        raw_data = arguments.get("data")
        if raw_data is None:
            raw_data = {
                key: arguments[key]
                for key in (
                    "spec_approved",
                    "spec_summary",
                    "phase",
                    "agent",
                    "status",
                    "next_steps",
                    "artifacts",
                    "locked_test_paths",
                    "allowed_write_scope",
                    "retry_count",
                    "max_retries",
                )
                if key in arguments
            }
        rec = save_checkpoint(task_id, raw_data, root=effective_root)
        return {"ok": True, "action": "save", "checkpoint": rec}

    return {
        "ok": False,
        "code": "INVALID_ACTION",
        "message": f"Unsupported checkpoint action {action!r}; expected 'save', 'load', or 'list'.",
    }


def _tool_review_pr(arguments: dict[str, Any], server_root: Path | None) -> dict[str, Any]:
    effective_root = _resolve_tool_root(arguments, server_root)
    diff_text = arguments.get("diff_text")
    changed_files = arguments.get("changed_files")
    if isinstance(diff_text, str):
        files = list(changed_files) if isinstance(changed_files, list) else []
        res = review_diff_content(files, diff_text, root=effective_root)
    else:
        res = review_pr(
            base=str(arguments.get("base", "HEAD~1")),
            head=str(arguments.get("head", "HEAD")),
            pr_number=arguments.get("pr_number"),
            post=bool(arguments.get("post", False)),
            root=effective_root,
        )
    reviewer_agent = arguments.get("cross_model_agent")
    if isinstance(reviewer_agent, str) and reviewer_agent.strip():
        raw_diff = diff_text if isinstance(diff_text, str) else str(res.get("diff", ""))
        cm = cross_model_review(
            raw_diff,
            reviewer_agent=reviewer_agent,
            reviewer_model=arguments.get("reviewer_model"),
            exclude_family=arguments.get("exclude_family"),
            spec_text=str(arguments.get("spec_text", "")),
            root=effective_root,
        )
        res["cross_model_review"] = cm
        if not cm.get("ok"):
            res["ok"] = False
    return res


def _tool_run_workflow(arguments: dict[str, Any], server_root: Path | None) -> dict[str, Any]:
    effective_root = _resolve_tool_root(arguments, server_root)
    workflow_path = arguments.get("workflow_path")
    if not isinstance(workflow_path, str) or not workflow_path.strip():
        return {
            "ok": False,
            "code": "MISSING_WORKFLOW_PATH",
            "message": "workflow_path is required for brickai_run_workflow.",
        }
    return run_workflow(
        workflow_path,
        task_id=arguments.get("task_id"),
        dry_run=bool(arguments.get("dry_run", True)),
        root=effective_root,
    )


def _tool_doctor(arguments: dict[str, Any], server_root: Path | None) -> dict[str, Any]:
    effective_root = _resolve_tool_root(arguments, server_root)
    return doctor_report(root=effective_root)


def _tool_sandbox_run(arguments: dict[str, Any], server_root: Path | None) -> dict[str, Any]:
    effective_root = _resolve_tool_root(arguments, server_root)
    return run_in_sandbox(
        str(arguments.get("command", "")),
        root=effective_root,
        backend=str(arguments.get("backend", "auto")),
        image=str(arguments.get("image", "python:3.11-slim")),
        allow_network=bool(arguments.get("allow_network", False)),
        read_only_workspace=bool(arguments.get("read_only_workspace", False)),
        timeout=int(arguments.get("timeout", 120)),
        dry_run=bool(arguments.get("dry_run", False)),
    )


def _tool_kpi_report(arguments: dict[str, Any], server_root: Path | None) -> dict[str, Any]:
    effective_root = _resolve_tool_root(arguments, server_root)
    return compute_kpi_report(
        root=effective_root,
        commit_limit=int(arguments.get("commit_limit", 50)),
    )


def _tool_spec_init(arguments: dict[str, Any], server_root: Path | None) -> dict[str, Any]:
    effective_root = _resolve_tool_root(arguments, server_root)
    return init_spec_package(
        str(arguments.get("task_id", "")),
        str(arguments.get("goal", "")),
        tier=str(arguments.get("tier", "standard")),
        non_goals=arguments.get("non_goals"),
        reuse_modules=arguments.get("reuse_modules"),
        acceptance_criteria=arguments.get("acceptance_criteria"),
        adversarial_cases=arguments.get("adversarial_cases"),
        pbt_invariants=arguments.get("pbt_invariants"),
        locked_test_paths=arguments.get("locked_test_paths"),
        allowed_write_scope=arguments.get("allowed_write_scope"),
        spec_dir=arguments.get("spec_dir"),
        spec_approved=bool(arguments.get("spec_approved", False)),
        root=effective_root,
    )


def _tool_design_brief(arguments: dict[str, Any], server_root: Path | None) -> dict[str, Any]:
    effective_root = _resolve_tool_root(arguments, server_root)
    return generate_design_brief(
        str(arguments.get("project_name", "")),
        str(arguments.get("project_description", "")),
        audience=str(arguments.get("audience", "")),
        wants_3d=bool(arguments.get("wants_3d", False)),
        preferred_preset=arguments.get("preferred_preset"),
        out_path=arguments.get("out_path"),
        root=effective_root,
    )


def _tool_ingest(arguments: dict[str, Any], server_root: Path | None) -> dict[str, Any]:
    effective_root = _resolve_tool_root(arguments, server_root)
    source = arguments.get("source")
    if not isinstance(source, str) or not source.strip():
        raise ValueError("source must be a non-empty URL or file path")
    out_path = arguments.get("out_path")
    if out_path is not None and not isinstance(out_path, str):
        raise ValueError("out_path must be a string path")
    max_chars = arguments.get("max_chars", 24000)
    if isinstance(max_chars, bool) or not isinstance(max_chars, int) or max_chars < 1:
        raise ValueError("max_chars must be a positive integer")
    return ingest_source(
        source=source,
        out_path=out_path,
        max_chars=max_chars,
        root=effective_root,
    )


TOOLS: list[dict[str, Any]] = [
    {
        "name": "brickai_detect_stack",
        "description": "Scan workspace for languages, frameworks, infrastructure, and recommended Domain Packs.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root": {"type": "string", "description": "Workspace root directory path."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "brickai_get_symbol_map",
        "description": "Build a prioritized, token-budgeted AST symbol map across workspace files.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root": {"type": "string", "description": "Workspace root directory path."},
                "max_tokens": {"type": "integer", "minimum": 1, "default": 4000},
                "target_files": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional subset of files to inspect.",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "brickai_scaffold",
        "description": "List or render deterministic project/component scaffolds with automatic formatting.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["run", "list"], "default": "run"},
                "template_id": {"type": "string", "description": "Scaffold template ID."},
                "config": {"type": "object", "description": "Template configuration variables."},
                "out_dir": {"type": "string", "default": "."},
                "dry_run": {"type": "boolean", "default": False},
                "root": {"type": "string"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "brickai_patch",
        "description": "Apply surgical SEARCH/REPLACE edits, bounded (<80 line) writes, or AST codemods.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "file_path": {"type": "string", "description": "Target file path inside workspace."},
                "mode": {
                    "type": "string",
                    "enum": ["search_replace", "ast_codemod"],
                    "default": "search_replace",
                },
                "edits": {
                    "type": "array",
                    "items": {"type": "object"},
                },
                "full_content": {"type": "string"},
                "force_full_rewrite": {"type": "boolean", "default": False},
                "dry_run": {"type": "boolean", "default": False},
                "run_autofix": {"type": "boolean", "default": True},
                "old_symbol": {"type": "string"},
                "new_symbol": {"type": "string"},
                "task_id": {"type": "string", "description": "Optional checkpoint task_id for write-scope and locked-test guards."},
                "locked_test_paths": {"type": "array", "items": {"type": "string"}},
                "root": {"type": "string"},
            },
            "required": ["file_path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "brickai_search_official_docs",
        "description": "Search reviewed official documentation and public metadata with SQLite TTL caching.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task": {"type": "string", "description": "Documentation lookup task or query."},
                "query": {"type": "string", "description": "Alias for task."},
                "offline": {"type": "boolean", "default": False},
                "quote": {"type": "string"},
                "installed_version": {"type": "string"},
                "detect_tool_version": {"type": "string", "enum": ["opencode"]},
                "provider": {"type": "string", "enum": ["auto", "github", "crossref"], "default": "auto"},
                "use_cache": {"type": "boolean", "default": True},
                "cache_ttl_days": {"type": "number", "default": 7},
                "limit": {"type": "integer", "minimum": 1, "maximum": 5, "default": 3},
                "root": {"type": "string"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "brickai_verify_claim",
        "description": "Verify quotes, version claims, and evidence ledgers against retrieved primary sources.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "claim": {"type": "string"},
                "quote": {"type": "string"},
                "task": {"type": "string"},
                "installed_version": {"type": "string"},
                "local_file": {"type": "string", "description": "Local HTML/PDF primary source path."},
                "records": {
                    "type": "array",
                    "items": {"type": "object"},
                    "description": "Evidence ledger records [{topic, claim, url, verified_at}].",
                },
                "require_independent": {"type": "integer", "minimum": 1, "default": 2},
                "max_age_days": {"type": "integer", "minimum": 0},
                "max_chars": {"type": "integer", "minimum": 1, "maximum": 20000, "default": 20000},
                "offline": {"type": "boolean", "default": False},
                "root": {"type": "string"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "brickai_route_model",
        "description": "Recommend an Architect + Editor (+ optional Vision Critic) cascading model pair.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task": {"type": "string"},
                "agent": {"type": "string", "enum": list(AGENTS), "default": "codex"},
                "profiles_path": {"type": "string"},
                "files": {"type": "integer", "minimum": 0},
                "requires_vision": {"type": "boolean", "default": False},
                "offline": {"type": "boolean", "default": False},
                "allow_network": {"type": "boolean", "default": False},
                "installed_models": {"type": "array", "items": {"type": "string"}},
                "root": {"type": "string"},
            },
            "required": ["task"],
            "additionalProperties": False,
        },
    },
    {
        "name": "brickai_memory_query",
        "description": "Query, record, or prune secret-redacted SQLite FTS5 local memory entries.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["query", "record", "prune"], "default": "query"},
                "query": {"type": "string"},
                "kind": {"type": "string", "enum": sorted(VALID_KINDS)},
                "limit": {"type": "integer", "minimum": 1, "default": 5},
                "include_expired": {"type": "boolean", "default": False},
                "title": {"type": "string"},
                "content": {"type": "string"},
                "scope": {"type": "string", "default": "global"},
                "tags": {
                    "oneOf": [
                        {"type": "string"},
                        {"type": "array", "items": {"type": "string"}},
                    ]
                },
                "source_url": {"type": "string"},
                "ttl_days": {"type": "number"},
                "root": {"type": "string"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "brickai_audit_security",
        "description": "Run read-only security audit (external toolchain + built-in AST/regex fallback).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "default": "."},
                "offline": {"type": "boolean", "default": True},
                "history": {"type": "boolean", "default": False},
                "osv_db": {"type": "string"},
                "root": {"type": "string"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "brickai_verify_web_ui",
        "description": "Run Playwright web UI visual & layout audit via brickai.studios.web_auditor when available.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "path": {"type": "string"},
                "out_dir": {"type": "string"},
                "viewports": {"type": "array", "items": {"type": "string"}},
                "root": {"type": "string"},
            },
            "additionalProperties": True,
        },
    },
    {
        "name": "brickai_build_presentation",
        "description": "Build and verify Slidev/Reveal/Marp presentation decks via brickai.studios.deck_builder when available.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "manifest_path": {"type": "string"},
                "out_dir": {"type": "string"},
                "engine": {"type": "string", "enum": ["slidev", "reveal", "marp"]},
                "verify": {"type": "boolean", "default": False},
                "root": {"type": "string"},
            },
            "additionalProperties": True,
        },
    },
    {
        "name": "brickai_build_video",
        "description": (
            "Init, build, and verify Hyperframes/Motion Canvas/Manim videos via "
            "brickai.studios.video_builder when available."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["init", "build", "verify"],
                    "default": "build",
                },
                "manifest_path": {"type": "string"},
                "out_dir": {"type": "string"},
                "engine": {"type": "string", "enum": ["hyperframes", "motion-canvas", "manim"]},
                "title": {"type": "string"},
                "resolution": {"type": "string", "enum": ["1920x1080", "1080x1920", "1280x720"]},
                "fps": {"type": "integer", "minimum": 24, "maximum": 60},
                "verify": {"type": "boolean", "default": False},
                "target_dir_or_manifest": {"type": "string"},
                "max_iterations": {"type": "integer", "minimum": 1, "maximum": 3},
                "root": {"type": "string"},
            },
            "additionalProperties": True,
        },
    },
    {
        "name": "brickai_checkpoint",
        "description": "Save, load, or list atomic secret-redacted task checkpoints under .brickai/checkpoints.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["save", "load", "list"], "default": "list"},
                "task_id": {"type": "string"},
                "data": {"type": "object"},
                "spec_approved": {"type": "boolean"},
                "spec_summary": {"type": "string"},
                "phase": {"type": "string"},
                "agent": {"type": "string"},
                "status": {"type": "string", "enum": ["in_progress", "blocked", "completed"]},
                "next_steps": {"type": "array", "items": {"type": "string"}},
                "artifacts": {"type": "array", "items": {"type": "string"}},
                "locked_test_paths": {"type": "array", "items": {"type": "string"}},
                "allowed_write_scope": {"type": "array", "items": {"type": "string"}},
                "retry_count": {"type": "integer", "minimum": 0},
                "max_retries": {"type": "integer", "minimum": 1},
                "root": {"type": "string"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "brickai_ingest",
        "description": (
            "Ingest a public http(s) URL or local workspace document "
            "(.pdf/.docx/.xlsx/.pptx/.html/.md/.txt/.json/.csv/.py) into secret-redacted, bounded Markdown."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "source": {
                    "type": "string",
                    "description": "Public http(s) URL or local file path inside workspace root.",
                },
                "out_path": {
                    "type": "string",
                    "description": "Optional output Markdown file path inside workspace root.",
                },
                "max_chars": {
                    "type": "integer",
                    "minimum": 1,
                    "default": 24000,
                },
                "root": {"type": "string", "description": "Workspace root directory path."},
            },
            "required": ["source"],
            "additionalProperties": False,
        },
    },
    {
        "name": "brickai_review_pr",
        "description": "Run deterministic PR diff review (reward-hacking, complexity, security, performance, dependency gate) and optional fail-closed cross-model adversarial review.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "base": {"type": "string", "default": "HEAD~1"},
                "head": {"type": "string", "default": "HEAD"},
                "pr_number": {"type": "integer"},
                "post": {"type": "boolean", "default": False},
                "diff_text": {"type": "string"},
                "changed_files": {"type": "array", "items": {"type": "string"}},
                "cross_model_agent": {"type": "string", "enum": ["claude", "codex", "gemini", "opencode"]},
                "reviewer_model": {"type": "string"},
                "exclude_family": {"type": "string"},
                "spec_text": {"type": "string"},
                "root": {"type": "string"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "brickai_run_workflow",
        "description": "Validate and execute (or dry-run) a BrickAITools YAML workflow with Spec-Gate and retry-budget enforcement.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "workflow_path": {"type": "string"},
                "task_id": {"type": "string"},
                "dry_run": {"type": "boolean", "default": True},
                "root": {"type": "string"},
            },
            "required": ["workflow_path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "brickai_doctor",
        "description": "Run workspace health diagnostics including AGENTS.md/CLAUDE.md 150-line Rule Graduation budget.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root": {"type": "string"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "brickai_sandbox_run",
        "description": "Execute a policy-checked command inside an ephemeral Docker/Podman container or temporary git worktree.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "command": {"type": "string"},
                "backend": {"type": "string", "enum": ["auto", "docker", "podman", "worktree"], "default": "auto"},
                "image": {"type": "string", "default": "python:3.11-slim"},
                "allow_network": {"type": "boolean", "default": False},
                "read_only_workspace": {"type": "boolean", "default": False},
                "timeout": {"type": "integer", "minimum": 1, "default": 120},
                "dry_run": {"type": "boolean", "default": False},
                "root": {"type": "string"},
            },
            "required": ["command"],
            "additionalProperties": False,
        },
    },
    {
        "name": "brickai_kpi_report",
        "description": "Compute Staff-Engineer quality KPIs (revert rate, diff size, deletion ratio, TDD lock rate, instruction budget) from Git and checkpoints.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "commit_limit": {"type": "integer", "minimum": 1, "default": 50},
                "root": {"type": "string"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "brickai_spec_init",
        "description": "Generate Spec-Driven CONTRACT.md, ephemeral todo.md, interview questions, and Spec-Gate checkpoint for a task.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "string"},
                "goal": {"type": "string"},
                "tier": {"type": "string", "enum": ["low", "standard", "high"], "default": "standard"},
                "non_goals": {"type": "array", "items": {"type": "string"}},
                "reuse_modules": {"type": "array", "items": {"type": "string"}},
                "acceptance_criteria": {"type": "array", "items": {"type": "string"}},
                "adversarial_cases": {"type": "array", "items": {"type": "string"}},
                "pbt_invariants": {"type": "array", "items": {"type": "string"}},
                "locked_test_paths": {"type": "array", "items": {"type": "string"}},
                "allowed_write_scope": {"type": "array", "items": {"type": "string"}},
                "spec_dir": {"type": "string"},
                "spec_approved": {"type": "boolean", "default": False},
                "root": {"type": "string"},
            },
            "required": ["task_id", "goal"],
            "additionalProperties": False,
        },
    },
    {
        "name": "brickai_design_brief",
        "description": "Design Mode v3.1 Art Direction Engine: analyze project domain, pick from 10 premium archetypes with A/B contrast, define 2026 WebGPU/TSL/R3F 3D & native motion plan, and write DESIGN_BRIEF.md.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_name": {"type": "string"},
                "project_description": {"type": "string"},
                "audience": {"type": "string"},
                "wants_3d": {"type": "boolean", "default": False},
                "preferred_preset": {"type": "string"},
                "out_path": {"type": "string"},
                "root": {"type": "string"},
            },
            "required": ["project_name", "project_description"],
            "additionalProperties": False,
        },
    },
]

_TOOL_HANDLERS: dict[str, Callable[[dict[str, Any], Path | None], dict[str, Any]]] = {
    "brickai_detect_stack": _tool_detect_stack,
    "brickai_get_symbol_map": _tool_get_symbol_map,
    "brickai_scaffold": _tool_scaffold,
    "brickai_patch": _tool_patch,
    "brickai_search_official_docs": _tool_search_official_docs,
    "brickai_verify_claim": _tool_verify_claim,
    "brickai_route_model": _tool_route_model,
    "brickai_memory_query": lambda args, r: _tool_memory(args, r),
    "brickai_memory_record": lambda args, r: _tool_memory(args, r, forced_action="record"),
    "brickai_audit_security": _tool_audit_security,
    "brickai_verify_web_ui": _tool_verify_web_ui,
    "brickai_build_presentation": _tool_build_presentation,
    "brickai_build_video": _tool_build_video,
    "brickai_checkpoint": _tool_checkpoint,
    "brickai_ingest": _tool_ingest,
    "brickai_review_pr": _tool_review_pr,
    "brickai_run_workflow": _tool_run_workflow,
    "brickai_doctor": _tool_doctor,
    "brickai_sandbox_run": _tool_sandbox_run,
    "brickai_kpi_report": _tool_kpi_report,
    "brickai_spec_init": _tool_spec_init,
    "brickai_design_brief": _tool_design_brief,
}

from brickai.devops.mcp_tools import BDI_MCP_HANDLERS as _BDI_MCP_HANDLERS  # noqa: E402
from brickai.devops.mcp_tools import BDI_MCP_TOOLS as _BDI_MCP_TOOLS  # noqa: E402

TOOLS.extend(_BDI_MCP_TOOLS)
_TOOL_HANDLERS.update(_BDI_MCP_HANDLERS)


def _jsonrpc_error(req_id: Any, code: int, message: str, data: Any = None) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": error}


def handle_request(request: dict[str, Any], root: Path | None = None) -> dict[str, Any] | None:
    """Handle one parsed JSON-RPC 2.0 MCP request; return None for notifications."""
    if not isinstance(request, dict):
        return _jsonrpc_error(None, -32600, "Invalid Request: expected JSON object")

    req_id = request.get("id")
    is_notification = "id" not in request

    if request.get("jsonrpc", "2.0") != "2.0":
        return None if is_notification else _jsonrpc_error(req_id, -32600, "Invalid Request: jsonrpc must be '2.0'")

    method = request.get("method")
    if not isinstance(method, str) or not method:
        return None if is_notification else _jsonrpc_error(req_id, -32600, "Invalid Request: missing method")

    params = request.get("params")
    if params is None:
        params = {}
    elif not isinstance(params, dict):
        return None if is_notification else _jsonrpc_error(req_id, -32602, "Invalid params: expected object")

    if method == "notifications/initialized" or method.startswith("notifications/"):
        if is_notification:
            return None
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if is_notification:
        return None

    if method == "initialize":
        client_ver = params.get("protocolVersion")
        protocol_version = (
            client_ver if client_ver in SUPPORTED_PROTOCOL_VERSIONS else DEFAULT_PROTOCOL_VERSION
        )
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": protocol_version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "brickai", "version": __version__},
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        tool_name = params.get("name")
        if not isinstance(tool_name, str) or tool_name not in _TOOL_HANDLERS:
            return _jsonrpc_error(req_id, -32602, f"Unknown tool: {tool_name!r}")
        arguments = params.get("arguments")
        if arguments is None:
            arguments = {}
        elif not isinstance(arguments, dict):
            return _jsonrpc_error(req_id, -32602, "Invalid params: tool arguments must be an object")

        handler = _TOOL_HANDLERS[tool_name]
        try:
            payload = handler(arguments, root)
        except PolicyViolation as exc:
            payload = {
                "ok": False,
                "code": exc.code,
                "message": exc.message,
                "remediation": exc.remediation,
            }
        except (ValueError, KeyError, TypeError, json.JSONDecodeError, OSError) as exc:
            payload = {
                "ok": False,
                "code": "TOOL_ERROR",
                "message": str(exc),
            }

        is_error = not bool(payload.get("ok", True))
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(payload, ensure_ascii=False, indent=2),
                    }
                ],
                "isError": is_error,
            },
        }

    return _jsonrpc_error(req_id, -32601, f"Method not found: {method!r}")


def _read_exact(stream: BinaryIO, length: int) -> bytes | None:
    chunks: list[bytes] = []
    remaining = length
    while remaining > 0:
        chunk = stream.read(remaining)
        if not chunk:
            return None
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _read_message(in_stream: BinaryIO) -> tuple[bytes, str] | None:
    """Read one JSON-RPC message in either newline-delimited or Content-Length framing."""
    while True:
        line = in_stream.readline()
        if not line:
            return None
        stripped = line.strip()
        if not stripped:
            continue

        lower = stripped.lower()
        if lower.startswith((b"content-length:", b"content-type:")):
            headers: dict[str, str] = {}
            first_key, _, first_val = stripped.decode("ascii", errors="replace").partition(":")
            headers[first_key.strip().lower()] = first_val.strip()
            while True:
                hdr_line = in_stream.readline()
                if not hdr_line or hdr_line.strip() == b"":
                    break
                key, _, val = hdr_line.decode("ascii", errors="replace").partition(":")
                headers[key.strip().lower()] = val.strip()

            raw_len = headers.get("content-length")
            if raw_len is None:
                return b"", "content-length"
            try:
                length = int(raw_len)
            except ValueError:
                return b"", "content-length"
            if length < 0:
                return b"", "content-length"
            body = _read_exact(in_stream, length)
            if body is None:
                return None
            return body, "content-length"

        return stripped, "ndjson"


def _write_message(out_stream: BinaryIO, payload: Any, framing: str) -> None:
    encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if framing == "content-length":
        header = f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii")
        out_stream.write(header + encoded)
    else:
        out_stream.write(encoded + b"\n")
    out_stream.flush()


def serve_stdio(
    root: Path | None = None,
    *,
    stdin: BinaryIO | None = None,
    stdout: BinaryIO | None = None,
) -> int:
    """Serve JSON-RPC 2.0 MCP requests over stdio until EOF."""
    in_stream = stdin if stdin is not None else sys.stdin.buffer
    out_stream = stdout if stdout is not None else sys.stdout.buffer

    while True:
        frame = _read_message(in_stream)
        if frame is None:
            break
        raw_bytes, framing = frame
        try:
            decoded = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            _write_message(
                out_stream,
                _jsonrpc_error(None, -32700, f"Parse error: {exc}"),
                framing,
            )
            continue

        with contextlib.redirect_stdout(sys.stderr):
            if isinstance(decoded, list):
                if not decoded:
                    _write_message(
                        out_stream,
                        _jsonrpc_error(None, -32600, "Invalid Request: empty batch"),
                        framing,
                    )
                    continue
                responses = [
                    resp
                    for item in decoded
                    if (resp := handle_request(item, root=root)) is not None
                ]
                if responses:
                    _write_message(out_stream, responses, framing)
            else:
                response = handle_request(decoded, root=root)
                if response is not None:
                    _write_message(out_stream, response, framing)

    return 0


MAX_HTTP_BODY_BYTES = 1_048_576
_LOCALHOST_ORIGINS = frozenset({"localhost", "127.0.0.1", "::1"})


def _allowed_localhost_origin(origin: str | None) -> str | None:
    if not isinstance(origin, str) or not origin.strip():
        return None
    try:
        parsed = urllib.parse.urlsplit(origin.strip())
    except ValueError:
        return None
    if parsed.scheme.lower() not in {"http", "https"}:
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    host = (parsed.hostname or "").rstrip(".").lower()
    if host in _LOCALHOST_ORIGINS:
        return origin.strip()
    return None


class _McpHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        request_handler_class: type[BaseHTTPRequestHandler],
        *,
        mcp_root: Path | None = None,
    ) -> None:
        self.mcp_root = mcp_root
        self.stop_event = threading.Event()
        self._sessions_lock = threading.Lock()
        self._sessions: dict[str, queue.Queue[Any]] = {}
        super().__init__(server_address, request_handler_class)

    def register_session(self) -> tuple[str, queue.Queue[Any]]:
        session_id = uuid.uuid4().hex
        msg_queue: queue.Queue[Any] = queue.Queue(maxsize=128)
        with self._sessions_lock:
            self._sessions[session_id] = msg_queue
        return session_id, msg_queue

    def unregister_session(self, session_id: str) -> None:
        with self._sessions_lock:
            self._sessions.pop(session_id, None)

    def publish_to_session(self, session_id: str, payload: Any) -> bool:
        with self._sessions_lock:
            msg_queue = self._sessions.get(session_id)
        if msg_queue is None:
            return False
        try:
            msg_queue.put_nowait(payload)
            return True
        except queue.Full:
            return False

    def close_all_sessions(self) -> None:
        self.stop_event.set()
        with self._sessions_lock:
            queues = list(self._sessions.values())
        for msg_queue in queues:
            try:
                msg_queue.put_nowait(None)
            except queue.Full:
                pass

    def shutdown(self) -> None:
        self.close_all_sessions()
        super().shutdown()

    def server_close(self) -> None:
        self.close_all_sessions()
        super().server_close()


class _McpSSEHandler(BaseHTTPRequestHandler):
    server: _McpHTTPServer

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send_cors_headers(self) -> None:
        allowed = _allowed_localhost_origin(self.headers.get("Origin"))
        if allowed is None:
            return
        self.send_header("Access-Control-Allow-Origin", allowed)
        self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Accept")

    def _send_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(int(status))
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self._send_cors_headers()
        self.end_headers()
        self.wfile.write(encoded)
        self.wfile.flush()

    def _handle_sse_stream(self, *, once: bool = False) -> None:
        session_id, msg_queue = self.server.register_session()
        try:
            self.send_response(int(HTTPStatus.OK))
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.send_header("X-Accel-Buffering", "no")
            self._send_cors_headers()
            self.end_headers()

            init_event = f"event: endpoint\ndata: /messages?sessionId={session_id}\n\n".encode("utf-8")
            self.wfile.write(init_event)
            self.wfile.flush()
            if once:
                return

            last_keepalive = time.monotonic()
            while not self.server.stop_event.is_set():
                try:
                    item = msg_queue.get(timeout=0.25)
                except queue.Empty:
                    now = time.monotonic()
                    if now - last_keepalive >= 15.0:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
                        last_keepalive = now
                    continue

                if item is None:
                    break
                encoded_data = json.dumps(item, ensure_ascii=False)
                frame = f"event: message\ndata: {encoded_data}\n\n".encode("utf-8")
                self.wfile.write(frame)
                self.wfile.flush()
                last_keepalive = time.monotonic()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            self.close_connection = True
            self.server.unregister_session(session_id)

    def _read_json_body(self) -> tuple[Any, tuple[int, dict[str, Any]] | None]:
        raw_len = self.headers.get("Content-Length")
        if raw_len is None:
            return None, (int(HTTPStatus.BAD_REQUEST), _jsonrpc_error(None, -32600, "Missing Content-Length header"))
        try:
            content_length = int(raw_len)
        except ValueError:
            return None, (int(HTTPStatus.BAD_REQUEST), _jsonrpc_error(None, -32600, "Invalid Content-Length header"))
        if content_length < 0:
            return None, (int(HTTPStatus.BAD_REQUEST), _jsonrpc_error(None, -32600, "Content-Length must be non-negative"))
        if content_length > MAX_HTTP_BODY_BYTES:
            self.close_connection = True
            if content_length <= MAX_HTTP_BODY_BYTES * 2:
                remaining = content_length
                while remaining > 0:
                    chunk = self.rfile.read(min(remaining, 65536))
                    if not chunk:
                        break
                    remaining -= len(chunk)
            return None, (
                int(HTTPStatus.REQUEST_ENTITY_TOO_LARGE),
                _jsonrpc_error(None, -32600, f"Request body exceeds {MAX_HTTP_BODY_BYTES} bytes."),
            )

        raw_body = self.rfile.read(content_length)
        if len(raw_body) != content_length:
            return None, (int(HTTPStatus.BAD_REQUEST), _jsonrpc_error(None, -32700, "Parse error: incomplete request body"))

        try:
            decoded = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return None, (int(HTTPStatus.BAD_REQUEST), _jsonrpc_error(None, -32700, f"Parse error: {exc}"))
        return decoded, None

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(int(HTTPStatus.NO_CONTENT))
        self._send_cors_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        route = parsed.path
        params = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)

        if route == "/health":
            self._send_json(
                {"status": "ok", "transport": "sse", "tools": len(TOOLS)},
                HTTPStatus.OK,
            )
            return

        accept_header = self.headers.get("Accept", "").lower()
        if route == "/sse" or (route == "/mcp" and "text/event-stream" in accept_header):
            once_vals = [val.strip().lower() for val in params.get("once", [])]
            once = any(val in {"1", "true", "yes"} for val in once_vals)
            self._handle_sse_stream(once=once)
            return

        self._send_json(
            {"ok": False, "code": "NOT_FOUND", "message": f"Route not found: {route}"},
            HTTPStatus.NOT_FOUND,
        )

    def do_POST(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        route = parsed.path
        params = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)

        if route not in {"/messages", "/mcp"}:
            self._send_json(
                {"ok": False, "code": "NOT_FOUND", "message": f"Route not found: {route}"},
                HTTPStatus.NOT_FOUND,
            )
            return

        decoded, err = self._read_json_body()
        if err is not None:
            status, err_payload = err
            self._send_json(err_payload, status)
            return

        session_ids = params.get("sessionId") or params.get("session_id") or []
        session_id = session_ids[0] if session_ids else None

        if isinstance(decoded, list):
            if not decoded:
                self._send_json(
                    _jsonrpc_error(None, -32600, "Invalid Request: empty batch"),
                    HTTPStatus.BAD_REQUEST,
                )
                return
            responses = [
                resp
                for item in decoded
                if (resp := handle_request(item, root=self.server.mcp_root)) is not None
            ]
            if not responses:
                self._send_json({"status": "accepted"}, HTTPStatus.ACCEPTED)
                return
            if session_id:
                self.server.publish_to_session(session_id, responses)
            self._send_json(responses, HTTPStatus.OK)
            return

        response = handle_request(decoded, root=self.server.mcp_root)
        if response is None:
            self._send_json({"status": "accepted"}, HTTPStatus.ACCEPTED)
            return
        if session_id:
            self.server.publish_to_session(session_id, response)
        err_obj = response.get("error") if isinstance(response, dict) else None
        status = (
            HTTPStatus.BAD_REQUEST
            if isinstance(err_obj, dict) and err_obj.get("code") == -32600
            else HTTPStatus.OK
        )
        self._send_json(response, status)


def create_mcp_http_server(
    host: str = "127.0.0.1",
    port: int = 8766,
    root: Path | str | None = None,
) -> ThreadingHTTPServer:
    """Create a local ThreadingHTTPServer exposing BrickAITools MCP over HTTP/SSE."""
    if not isinstance(host, str) or not host.strip():
        raise ValueError("host must be a non-empty string")
    if isinstance(port, bool) or not isinstance(port, int) or not (0 <= port <= 65535):
        raise ValueError("port must be an integer between 0 and 65535")

    resolved_root: Path | None = None
    if root is not None:
        resolved_root = Path(root).resolve()
        if not resolved_root.is_dir():
            raise ValueError(f"Workspace root is not an existing directory: {resolved_root}")

    return _McpHTTPServer(
        (host.strip(), port),
        _McpSSEHandler,
        mcp_root=resolved_root,
    )


def serve_sse(
    host: str = "127.0.0.1",
    port: int = 8766,
    root: Path | str | None = None,
) -> int:
    """Start the local BrickAITools MCP HTTP/SSE server and block until interrupted."""
    server = create_mcp_http_server(host=host, port=port, root=root)
    actual_host, actual_port = server.server_address[:2]
    display_host = "127.0.0.1" if actual_host in ("0.0.0.0", "::", "") else str(actual_host)
    print(
        f"BrickAITools v{__version__} MCP SSE server listening at http://{display_host}:{actual_port}/sse",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(serve_stdio())
