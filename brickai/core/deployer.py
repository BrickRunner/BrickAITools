"""Deploy preflight checks and deterministic platform config adapters."""

from __future__ import annotations

import fnmatch
import json
import os
from pathlib import Path, PurePosixPath
import re
from typing import Any

try:
    from brickai.core import security_audit
    from brickai.core.paths import resolve_within_root
except ModuleNotFoundError:  # direct script execution fallback
    import security_audit  # type: ignore[import-not-found, no-redef]
    from paths import resolve_within_root  # type: ignore[import-not-found, no-redef]

ALLOWED_PLATFORMS: tuple[str, ...] = ("cloudflare", "vercel", "docker", "fly")

_SKIP_SCAN_DIRS = frozenset(
    {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".brickai", "evaluation"}
)
_SAFE_ENV_FILENAMES = frozenset(
    {".env.example", ".env.sample", ".env.template", ".env.dist", ".env.defaults"}
)
_TEST_DIR_NAMES = frozenset({"tests", "test", "__tests__"})
_TEST_FILE_SUFFIXES: tuple[str, ...] = (
    "_test.py",
    ".test.ts",
    ".test.tsx",
    ".spec.ts",
    ".spec.tsx",
    ".test.js",
    ".test.jsx",
    ".spec.js",
    ".spec.jsx",
)


def _resolve_target_dir(target: str | Path, root: str | Path | None) -> tuple[Path, Path]:
    if root is not None:
        resolved, workspace_root = resolve_within_root(target, root)
    else:
        raw = Path(target)
        if raw.is_absolute():
            candidate = raw.resolve()
            base = candidate if candidate.is_dir() else candidate.parent
            resolved, workspace_root = resolve_within_root(candidate, base)
        else:
            resolved, workspace_root = resolve_within_root(raw, Path.cwd().resolve())

    if not resolved.exists():
        raise FileNotFoundError(f"Deploy target directory not found: {resolved}")
    if not resolved.is_dir():
        raise ValueError(f"Deploy target must be a directory: {resolved}")
    return resolved, workspace_root


def _is_test_code_path(rel_posix: str) -> bool:
    parts = [p.lower() for p in PurePosixPath(rel_posix).parts if p not in ("", ".")]
    if not parts:
        return False
    filename = parts[-1]
    dir_parts = parts[:-1]
    return (
        any(part in _TEST_DIR_NAMES for part in dir_parts)
        or filename.startswith("test_")
        or filename == "conftest.py"
        or filename.endswith(_TEST_FILE_SUFFIXES)
    )


def _is_env_file_name(filename: str) -> bool:
    lower = filename.lower()
    if lower in _SAFE_ENV_FILENAMES:
        return False
    return lower == ".env" or lower.startswith(".env.")


def _parse_gitignore_rules(gitignore_path: Path) -> list[tuple[bool, bool, bool, str]]:
    """Parse ``.gitignore`` lines into ``(negated, anchored, dir_only, pattern)`` tuples."""
    rules: list[tuple[bool, bool, bool, str]] = []
    try:
        content = gitignore_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return rules

    for raw_line in content.splitlines():
        if not raw_line or not raw_line.strip():
            continue
        if raw_line.startswith("#"):
            continue
        line = raw_line.rstrip()
        if not line:
            continue
        negated = line.startswith("!")
        if negated:
            line = line[1:]
        if not line:
            continue
        dir_only = line.endswith("/")
        trimmed = line.rstrip("/")
        if not trimmed:
            continue
        anchored = "/" in trimmed
        pattern = trimmed.lstrip("/")
        if pattern:
            rules.append((negated, anchored, dir_only, pattern))
    return rules


def _matches_gitignore_rule(
    rel_posix: str,
    *,
    anchored: bool,
    dir_only: bool,
    pattern: str,
) -> bool:
    rel_path = PurePosixPath(rel_posix)
    if dir_only:
        parent_parts = rel_path.parts[:-1]
        if not anchored:
            return any(fnmatch.fnmatch(part, pattern) for part in parent_parts)
        for idx in range(1, len(parent_parts) + 1):
            sub_dir = "/".join(parent_parts[:idx])
            if fnmatch.fnmatch(sub_dir, pattern):
                return True
        return False

    if not anchored:
        return fnmatch.fnmatch(rel_path.name, pattern)

    if pattern.startswith("**/"):
        sub_pat = pattern[3:]
        parts = rel_path.parts
        for idx in range(len(parts)):
            if fnmatch.fnmatch("/".join(parts[idx:]), sub_pat):
                return True
    return fnmatch.fnmatch(rel_posix, pattern)


def _is_gitignored(file_path: Path, target_dir: Path, workspace_root: Path) -> bool:
    """Evaluate top-down ``.gitignore`` rules from root down to ``file_path.parent``."""
    root_anchor = workspace_root if target_dir.is_relative_to(workspace_root) else target_dir
    rel_dirs = file_path.parent.relative_to(root_anchor).parts
    search_dirs: list[Path] = [root_anchor]
    current = root_anchor
    for part in rel_dirs:
        current = current / part
        search_dirs.append(current)

    ignored = False
    for gi_dir in search_dirs:
        gi_file = gi_dir / ".gitignore"
        if not gi_file.is_file() or gi_file.is_symlink():
            continue
        rel_from_gi = file_path.relative_to(gi_dir).as_posix()
        for negated, anchored, dir_only, pattern in _parse_gitignore_rules(gi_file):
            if _matches_gitignore_rule(
                rel_from_gi,
                anchored=anchored,
                dir_only=dir_only,
                pattern=pattern,
            ):
                ignored = not negated
    return ignored


def _check_exposed_env(target_dir: Path, workspace_root: Path) -> dict[str, Any]:
    exposed: list[str] = []
    ignored: list[str] = []
    for current, dirs, files in os.walk(target_dir, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_SCAN_DIRS)
        for fname in sorted(files):
            if not _is_env_file_name(fname):
                continue
            fpath = Path(current) / fname
            rel = fpath.relative_to(target_dir).as_posix()
            if _is_gitignored(fpath, target_dir, workspace_root):
                ignored.append(rel)
            else:
                exposed.append(rel)

    warnings = [
        f"Exposed env file '{rel}' is not excluded by .gitignore."
        for rel in exposed
    ]
    return {
        "ok": len(exposed) == 0,
        "exposed_files": exposed,
        "ignored_files": ignored,
        "warnings": warnings,
    }


def _check_security_scan(target_dir: Path) -> dict[str, Any]:
    scan_res = security_audit.builtin_scan(target_dir)
    findings = scan_res.get("findings", [])
    blocking_findings: list[dict[str, Any]] = []
    test_findings: list[dict[str, Any]] = []
    non_blocking_findings: list[dict[str, Any]] = []

    for finding in findings:
        if not isinstance(finding, dict):
            continue
        severity = str(finding.get("severity", "")).strip().upper()
        rel_path = str(finding.get("path", ""))
        is_high = severity in {"HIGH", "CRITICAL"}
        if _is_test_code_path(rel_path):
            if is_high:
                test_findings.append(finding)
            continue
        if is_high:
            blocking_findings.append(finding)
        else:
            non_blocking_findings.append(finding)

    return {
        "ok": len(blocking_findings) == 0,
        "scanned_files": int(scan_res.get("scanned_files", 0)),
        "blocking_findings": blocking_findings,
        "ignored_test_findings": test_findings,
        "warnings": non_blocking_findings,
    }


def _slugify_project_name(raw: str) -> str:
    slug = re.sub(r"[^a-z0-9-]+", "-", raw.strip().lower()).strip("-")
    return slug or "brickai-app"


def _detect_project_profile(target_dir: Path, project_name: str | None) -> dict[str, Any]:
    raw_name = project_name.strip() if isinstance(project_name, str) and project_name.strip() else ""
    pkg_json_path = target_dir / "package.json"
    pyproject_path = target_dir / "pyproject.toml"
    site_manifest_path = target_dir / "site.manifest.json"

    if not raw_name and pkg_json_path.is_file():
        try:
            pkg = json.loads(pkg_json_path.read_text(encoding="utf-8"))
            if isinstance(pkg, dict) and isinstance(pkg.get("name"), str) and pkg["name"].strip():
                raw_name = pkg["name"].strip().lstrip("@").replace("/", "-")
        except (OSError, ValueError):
            pass

    if not raw_name and site_manifest_path.is_file():
        try:
            manifest = json.loads(site_manifest_path.read_text(encoding="utf-8"))
            if (
                isinstance(manifest, dict)
                and isinstance(manifest.get("project_name"), str)
                and manifest["project_name"].strip()
            ):
                raw_name = manifest["project_name"].strip()
        except (OSError, ValueError):
            pass

    if not raw_name and pyproject_path.is_file():
        try:
            pyproject_text = pyproject_path.read_text(encoding="utf-8")
            m = re.search(r'(?m)^\s*name\s*=\s*["\']([^"\']+)["\']', pyproject_text)
            if m:
                raw_name = m.group(1).strip()
        except OSError:
            pass

    if not raw_name:
        raw_name = target_dir.name

    has_node = pkg_json_path.is_file()
    has_python = (
        pyproject_path.is_file()
        or (target_dir / "requirements.txt").is_file()
        or any(target_dir.glob("*.py"))
    )
    has_dist_html = (target_dir / "dist" / "index.html").is_file()
    has_root_html = (target_dir / "index.html").is_file()
    static_dir = "./dist" if (has_dist_html or (site_manifest_path.is_file() and not has_root_html)) else "."
    worker_entry = next(
        (
            candidate
            for candidate in ("src/index.ts", "src/index.js", "src/worker.ts", "worker.js")
            if (target_dir / candidate).is_file()
        ),
        None,
    )

    runtime = "node" if has_node else ("python" if has_python else "static")
    port = 3000 if runtime == "node" else (8000 if runtime == "python" else 8080)

    return {
        "slug": _slugify_project_name(raw_name),
        "runtime": runtime,
        "port": port,
        "static_dir": static_dir,
        "worker_entry": worker_entry,
    }


def _render_cloudflare(profile: dict[str, Any]) -> dict[str, str]:
    lines = [
        f'name = "{profile["slug"]}"',
        'compatibility_date = "2025-01-01"',
    ]
    if profile["worker_entry"]:
        lines.append(f'main = "{profile["worker_entry"]}"')
    else:
        lines.append(f'pages_build_output_dir = "{profile["static_dir"]}"')
    lines.extend(
        [
            "",
            "[vars]",
            'ENVIRONMENT = "production"',
            "",
        ]
    )
    return {"wrangler.toml": "\n".join(lines)}


def _render_vercel(profile: dict[str, Any]) -> dict[str, str]:
    config: dict[str, Any] = {
        "$schema": "https://openapi.vercel.sh/vercel.json",
        "version": 2,
        "name": profile["slug"],
        "cleanUrls": True,
        "headers": [
            {
                "source": "/(.*)",
                "headers": [
                    {"key": "X-Content-Type-Options", "value": "nosniff"},
                    {"key": "X-Frame-Options", "value": "DENY"},
                    {"key": "Referrer-Policy", "value": "strict-origin-when-cross-origin"},
                ],
            }
        ],
    }
    if profile["static_dir"] == "./dist":
        config["outputDirectory"] = "dist"
    return {"vercel.json": json.dumps(config, indent=2) + "\n"}


def _render_docker(profile: dict[str, Any]) -> dict[str, str]:
    runtime = profile["runtime"]
    if runtime == "node":
        dockerfile = "\n".join(
            [
                "FROM node:22-slim",
                "",
                "ENV NODE_ENV=production",
                "",
                "WORKDIR /app",
                "",
                "COPY package*.json ./",
                "RUN if [ -f package-lock.json ]; then npm ci --omit=dev; elif [ -f package.json ]; then npm install --omit=dev; fi",
                "",
                "COPY --chown=node:node . .",
                "",
                "USER node",
                "",
                "EXPOSE 3000",
                'CMD ["npm", "start"]',
                "",
            ]
        )
    elif runtime == "python":
        dockerfile = "\n".join(
            [
                "FROM python:3.12-slim",
                "",
                "ENV PYTHONDONTWRITEBYTECODE=1 \\",
                "    PYTHONUNBUFFERED=1",
                "",
                "WORKDIR /app",
                "",
                "RUN addgroup --system appgroup && adduser --system --ingroup appgroup appuser",
                "",
                "COPY requirements*.txt pyproject.toml* ./",
                "RUN if [ -f requirements.txt ]; then pip install --no-cache-dir -r requirements.txt; fi",
                "",
                "COPY --chown=appuser:appgroup . .",
                "",
                "USER appuser",
                "",
                "EXPOSE 8000",
                'CMD ["python3", "-m", "http.server", "8000"]',
                "",
            ]
        )
    else:
        dockerfile = "\n".join(
            [
                "FROM python:3.12-slim",
                "",
                "WORKDIR /app",
                "",
                "RUN addgroup --system appgroup && adduser --system --ingroup appgroup appuser",
                "",
                "COPY --chown=appuser:appgroup . .",
                "",
                "USER appuser",
                "",
                "EXPOSE 8080",
                'CMD ["python3", "-m", "http.server", "8080"]',
                "",
            ]
        )

    dockerignore = "\n".join(
        [
            ".git",
            ".gitignore",
            ".env",
            ".env.*",
            "!.env.example",
            ".venv",
            "venv",
            "__pycache__",
            "*.pyc",
            ".pytest_cache",
            ".ruff_cache",
            "node_modules",
            ".brickai",
            ".DS_Store",
            "",
        ]
    )
    return {
        "Dockerfile": dockerfile,
        ".dockerignore": dockerignore,
    }


def _render_fly(profile: dict[str, Any]) -> dict[str, str]:
    lines = [
        f'app = "{profile["slug"]}"',
        'primary_region = "iad"',
        "",
        "[build]",
        "",
        "[http_service]",
        f'  internal_port = {profile["port"]}',
        "  force_https = true",
        '  auto_stop_machines = "stop"',
        "  auto_start_machines = true",
        "  min_machines_running = 0",
        '  processes = ["app"]',
        "",
        "[[vm]]",
        '  memory = "512mb"',
        '  cpu_kind = "shared"',
        "  cpus = 1",
        "",
    ]
    return {"fly.toml": "\n".join(lines)}


def _render_platform_configs(platform: str, profile: dict[str, Any]) -> dict[str, str]:
    if platform == "cloudflare":
        return _render_cloudflare(profile)
    if platform == "vercel":
        return _render_vercel(profile)
    if platform == "docker":
        return _render_docker(profile)
    if platform == "fly":
        return _render_fly(profile)
    raise ValueError(f"Unsupported platform {platform!r}; expected one of {list(ALLOWED_PLATFORMS)}.")


def deploy_preflight(
    platform: str,
    target: str | Path = ".",
    *,
    apply: bool = False,
    dry_run: bool = False,
    project_name: str | None = None,
    root: str | Path | None = None,
) -> dict[str, Any]:
    """Run blocking preflight checks and generate deterministic deploy configs."""
    if not isinstance(platform, str) or platform not in ALLOWED_PLATFORMS:
        raise ValueError(
            f"Unsupported platform {platform!r}; expected one of {list(ALLOWED_PLATFORMS)}."
        )

    target_dir, workspace_root = _resolve_target_dir(target, root)
    env_check = _check_exposed_env(target_dir, workspace_root)
    security_check = _check_security_scan(target_dir)

    blocking_reasons: list[str] = []
    if not env_check["ok"]:
        blocking_reasons.append(
            "Exposed .env file(s) not ignored in .gitignore: "
            + ", ".join(env_check["exposed_files"])
        )
    if not security_check["ok"]:
        blocking_reasons.append(
            f"Found {len(security_check['blocking_findings'])} HIGH/CRITICAL security finding(s) in non-test code."
        )

    preflight_ok = env_check["ok"] and security_check["ok"]
    warnings: list[str] = list(env_check["warnings"])
    for item in security_check["warnings"]:
        warnings.append(
            f"{item.get('rule', 'finding')} ({item.get('path', '?')}:{item.get('line', '?')}) [{item.get('severity', 'MEDIUM')}]"
        )

    preflight: dict[str, Any] = {
        "ok": preflight_ok,
        "env": env_check,
        "security": security_check,
        "blocking_reasons": blocking_reasons,
        "warnings": warnings,
    }

    profile = _detect_project_profile(target_dir, project_name)
    rendered = _render_platform_configs(platform, profile)

    planned_dests: list[tuple[Path, str]] = []
    for rel_path, content in rendered.items():
        dest_path, _ = resolve_within_root(target_dir / rel_path, workspace_root)
        planned_dests.append((dest_path, content))

    planned_files = [str(dest) for dest, _ in planned_dests]
    written_files: list[str] = []

    effective_apply = bool(apply and not dry_run)
    if preflight_ok and effective_apply:
        for dest_path, content in planned_dests:
            if dest_path.is_symlink():
                raise ValueError(f"Refusing to write through symlink: {dest_path}")
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            dest_path.write_text(content, encoding="utf-8")
            written_files.append(str(dest_path))

    result: dict[str, Any] = {
        "ok": preflight_ok,
        "platform": platform,
        "target": str(target_dir),
        "project_name": profile["slug"],
        "dry_run": not effective_apply,
        "preflight": preflight,
        "planned_files": planned_files,
        "written_files": written_files,
        "rendered": rendered,
    }
    if not preflight_ok:
        result["code"] = (
            "DEPLOY_BLOCKED_SECURITY" if not security_check["ok"] else "DEPLOY_BLOCKED_ENV"
        )
        result["message"] = "; ".join(blocking_reasons)
    return result
